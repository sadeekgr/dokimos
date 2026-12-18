use crate::broker::fills::{Bars, Sessions};
use crate::broker::ways::questions::Bar;
use crate::information::point_in_time_index::rows_known_by;

// When one value of a bar becomes known, as its dataset states it.
#[derive(Clone, Copy)]
pub enum KnownFrom<'a> {
    // A step after the bar's own start. That is by the clock: the same whether or not a bar is there.
    AfterItsStart(i64),
    // As the bar ends. By the clock too.
    AsItEnds,
    // At a moment stated for each bar, the moments of one security in the order of its bars. Where a stretch has no
    // bar, that is certain as the hours of its day end, where the dataset says a value with no moment counts from then;
    // otherwise only once a later bar of the security is known.
    At { moments: &'a [i64], absent_by_the_end_of_the_day_s_hours: bool },
}

// The moment after everything: what is known by it is everything.
pub const AFTER_EVERYTHING: i64 = i64::MAX;

// The bars of a run, kept behind what is known. Nothing else in the engine holds them: this file's fields are its own.
// It is asked with two moments, a date and a moment of knowledge, and hands out only what lies at or before both: the
// bars of a security that had ended by the date and are known whole by the moment, as a view that stops there; and the
// first price of the bar under way at the date, where that price is known by the moment. Whoever is handed these has
// nothing later to read. When each value of a bar is known is its dataset's to state: its first price, and the rest of
// it, which is whole once both are known.
pub struct Tape<'a> {
    bars: Vec<Bars<'a>>,
    first_price_known: Vec<KnownFrom<'a>>,
    rest_known: Vec<KnownFrom<'a>>,
    sessions: Option<&'a Sessions<'a>>,
    // Where every security's first prices, or other prices, are known by one and the same rule of the clock: that rule.
    first_price_known_by_the_clock: Option<KnownFrom<'a>>,
    rest_known_by_the_clock: Option<KnownFrom<'a>>,
}

// The one rule of the clock by which every security's value is known, where there is one.
fn one_rule_of_the_clock<'a>(of_each: &[KnownFrom<'a>]) -> Option<KnownFrom<'a>> {
    let first = of_each.first()?;
    for known in of_each {
        let the_same = match (first, known) {
            (KnownFrom::AfterItsStart(one), KnownFrom::AfterItsStart(other)) => one == other,
            (KnownFrom::AsItEnds, KnownFrom::AsItEnds) => true,
            _ => false,
        };
        if !the_same {
            return None;
        }
    }
    Some(*first)
}

// The moment a value of a stretch is known by a rule of the clock, whether or not the stretch has a bar.
fn by_the_clock(known: &KnownFrom, start: i64, end: i64) -> i64 {
    match known {
        KnownFrom::AfterItsStart(step) => start + step,
        _ => end,
    }
}

// The moment a value of one bar is known.
fn known_at(known: &KnownFrom, bars: &Bars, bar_number: usize) -> i64 {
    match known {
        KnownFrom::AfterItsStart(step) => bars.starts[bar_number] + step,
        KnownFrom::AsItEnds => bars.end_of(bar_number),
        KnownFrom::At { moments, .. } => moments[bar_number],
    }
}

// How many bars of a security have a value known by a moment: the first so many, since the moments rise.
fn number_known_by(known: &KnownFrom, bars: &Bars, moment: i64) -> usize {
    match known {
        KnownFrom::AfterItsStart(step) => rows_known_by(bars.starts, moment.saturating_sub(*step)),
        KnownFrom::AsItEnds => bars.first_that_ends_after(moment),
        KnownFrom::At { moments, .. } => rows_known_by(moments, moment),
    }
}

impl<'a> Tape<'a> {
    // Refuses moments that do not match the bars, that lie before what they are the known time of, or that go back from
    // one bar of a security to the next: the bars known by a moment are then no longer the first so many.
    pub fn new(bars: Vec<Bars<'a>>, first_price_known: Vec<KnownFrom<'a>>, rest_known: Vec<KnownFrom<'a>>, sessions: Option<&'a Sessions<'a>>) -> Result<Tape<'a>, String> {
        if first_price_known.len() != bars.len() || rest_known.len() != bars.len() {
            return Err(format!("{} securities have bars, and the moments their values are known are stated for {} and {}", bars.len(), first_price_known.len(), rest_known.len()));
        }
        for (security, of_one) in bars.iter().enumerate() {
            for (known, said) in [(&first_price_known[security], "first price"), (&rest_known[security], "other prices")] {
                if let KnownFrom::At { moments, .. } = known
                    && moments.len() != of_one.starts.len()
                {
                    return Err(format!("security {security} has {} bars, and {} moments its bars' {said} are known at", of_one.starts.len(), moments.len()));
                }
            }
            let (mut first_before, mut rest_before) = (i64::MIN, i64::MIN);
            for bar_number in 0..of_one.starts.len() {
                let (first, rest) = (known_at(&first_price_known[security], of_one, bar_number), known_at(&rest_known[security], of_one, bar_number));
                if first < of_one.starts[bar_number] || rest < of_one.end_of(bar_number) {
                    return Err(format!("a bar of security {security} is stated as known before it: its first price before it starts, or its other prices before it ends"));
                }
                if first < first_before || rest < rest_before {
                    return Err(format!("the bars of security {security} hold prices known before the prices of an earlier bar"));
                }
                (first_before, rest_before) = (first, rest);
            }
        }
        let (first_price_known_by_the_clock, rest_known_by_the_clock) = (one_rule_of_the_clock(&first_price_known), one_rule_of_the_clock(&rest_known));
        Ok(Tape { bars, first_price_known, rest_known, sessions, first_price_known_by_the_clock, rest_known_by_the_clock })
    }

    pub fn securities(&self) -> usize {
        self.bars.len()
    }

    // The bars of a security that had ended by a date and are known whole by a moment.
    pub fn handed(&self, security: usize, ended_by: i64, known_by: i64) -> Bars<'a> {
        let whole = &self.bars[security];
        let ended = whole
            .first_that_ends_after(ended_by)
            .min(number_known_by(&self.first_price_known[security], whole, known_by))
            .min(number_known_by(&self.rest_known[security], whole, known_by));
        let ends = match whole.ends {
            Some(ends) => Some(&ends[..ended]),
            None => None,
        };
        let highs = match whole.highs {
            Some(highs) => Some(&highs[..ended]),
            None => None,
        };
        let lows = match whole.lows {
            Some(lows) => Some(&lows[..ended]),
            None => None,
        };
        Bars { starts: &whole.starts[..ended], ends, length: whole.length, opens: &whole.opens[..ended], highs, lows, closes: &whole.closes[..ended], finer: whole.finer }
    }

    // The bar of a security under way at a date, as it is known at its start, its first price alone, with its place
    // among the security's bars: where that price is known by a moment.
    pub fn first_price_of_the_bar_under_way(&self, security: usize, at: i64, known_by: i64) -> Option<(usize, Bar)> {
        let whole = &self.bars[security];
        let under_way = whole.first_that_ends_after(at);
        if under_way < whole.starts.len() && whole.starts[under_way] <= at && known_at(&self.first_price_known[security], whole, under_way) <= known_by {
            Some((under_way, whole.bar(under_way).at_its_open()))
        } else {
            None
        }
    }

    // The bar of a security that starts in a stretch, where it has one.
    fn bar_of_the_stretch(&self, security: usize, start: i64, end: i64) -> Option<usize> {
        let starts = self.bars[security].starts;
        let first_from_it = rows_known_by(starts, start - 1);
        if first_from_it < starts.len() && starts[first_from_it] < end { Some(first_from_it) } else { None }
    }

    // Whether it is certain by a moment that a stretch with no bar of a security has none, as far as one value's known
    // time says: by the clock where the value is known by the clock. Where each bar states its own moment: once a later
    // bar of the security is known, since the moments never go back, so an earlier bar would be known too; as the hours
    // of the stretch's day end, where the dataset says a value with no moment counts from then; or after everything.
    fn no_bar_is_certain(&self, known: &KnownFrom, security: usize, start: i64, end: i64, known_by: i64) -> bool {
        match known {
            KnownFrom::AfterItsStart(step) => start + step <= known_by,
            KnownFrom::AsItEnds => end <= known_by,
            KnownFrom::At { moments, absent_by_the_end_of_the_day_s_hours } => {
                if known_by == AFTER_EVERYTHING {
                    return true;
                }
                let first_after_it = rows_known_by(self.bars[security].starts, end - 1);
                if first_after_it < moments.len() && moments[first_after_it] <= known_by {
                    return true;
                }
                if *absent_by_the_end_of_the_day_s_hours
                    && let Some(sessions) = self.sessions
                {
                    let days_begun = rows_known_by(sessions.pre_market_starts, start);
                    return days_begun == 0 || sessions.after_hours_ends[days_begun - 1] <= known_by;
                }
                false
            }
        }
    }

    // Whether a stretch has no bar of a security, and that is certain by a moment.
    pub fn it_is_known_to_have_no_bar(&self, security: usize, start: i64, end: i64, known_by: i64) -> bool {
        self.bar_of_the_stretch(security, start, end).is_none()
            && (self.no_bar_is_certain(&self.first_price_known[security], security, start, end, known_by) || self.no_bar_is_certain(&self.rest_known[security], security, start, end, known_by))
    }

    // Whether the first price of a stretch is settled for a security by a moment: its bar's first price is known, or it
    // is certain that the stretch has no bar.
    pub fn first_price_is_settled(&self, security: usize, start: i64, end: i64, known_by: i64) -> bool {
        match self.bar_of_the_stretch(security, start, end) {
            Some(bar_number) => known_at(&self.first_price_known[security], &self.bars[security], bar_number) <= known_by,
            None => self.it_is_known_to_have_no_bar(security, start, end, known_by),
        }
    }

    // Whether a stretch is settled for a security by a moment: its bar is known whole, or it is certain that it has none.
    pub fn whole_bar_is_settled(&self, security: usize, start: i64, end: i64, known_by: i64) -> bool {
        match self.bar_of_the_stretch(security, start, end) {
            Some(bar_number) => {
                let of_one = &self.bars[security];
                known_at(&self.first_price_known[security], of_one, bar_number).max(known_at(&self.rest_known[security], of_one, bar_number)) <= known_by
            }
            None => self.it_is_known_to_have_no_bar(security, start, end, known_by),
        }
    }

    // The moment from which a stretch is settled for every security at once, where the clock alone says so: its first
    // price, or the whole of its bar. None where a security's prices are known at moments stated for each bar.
    pub fn settled_for_every_security_from(&self, start: i64, end: i64, the_whole_bar: bool) -> Option<i64> {
        let first = by_the_clock(self.first_price_known_by_the_clock.as_ref()?, start, end);
        if !the_whole_bar {
            return Some(first);
        }
        Some(first.max(by_the_clock(self.rest_known_by_the_clock.as_ref()?, start, end)))
    }

    // For a table that states no clock: whether every bar of a security that had ended by a date is known whole by a
    // moment.
    pub fn bars_that_ended_by_are_known(&self, security: usize, ended_by: i64, known_by: i64) -> bool {
        let whole = &self.bars[security];
        whole.first_that_ends_after(ended_by) <= number_known_by(&self.first_price_known[security], whole, known_by).min(number_known_by(&self.rest_known[security], whole, known_by))
    }

    // The length of the table's bars, nought where each bar states its own end: half of the table's clock. The other
    // half is the dataset's sessions.
    pub fn length(&self) -> i64 {
        match self.bars.first() {
            Some(bars) => bars.length,
            None => 0,
        }
    }

    // The moment the last bar ends: after it nothing is handed out, and the replay looks no more.
    pub fn ends_at(&self) -> i64 {
        let mut last = i64::MIN;
        for bars in &self.bars {
            if !bars.starts.is_empty() {
                last = last.max(bars.end_of(bars.starts.len() - 1));
            }
        }
        last
    }

    // For a table that states no clock (its bars state their ends, and its dataset no sessions): the end of the next bar
    // of any security after a moment. It reads the bars to come, which a table with a clock never needs.
    pub fn next_end_with_no_clock_after(&self, moment: i64) -> Option<i64> {
        let mut next = None;
        for bars in &self.bars {
            let ended = bars.first_that_ends_after(moment);
            if ended < bars.starts.len() {
                let end = bars.end_of(ended);
                next = match next {
                    Some(so_far) if so_far <= end => Some(so_far),
                    _ => Some(end),
                };
            }
        }
        next
    }

    // For a table that states no clock: the end of the bar of a security under way at a moment, where there is one.
    pub fn end_of_a_bar_under_way_with_no_clock(&self, security: usize, moment: i64) -> Option<i64> {
        let bars = &self.bars[security];
        let under_way = bars.first_that_ends_after(moment);
        if under_way < bars.starts.len() && bars.starts[under_way] < moment { Some(bars.end_of(under_way)) } else { None }
    }
}

// The stretches of a table of bars, by the clock its dataset states: one after another of the bars' length, or one for
// each session where the bars are by the day. Whether a bar is there plays no part.
pub struct Stretches<'a> {
    pub length: i64,
    pub sessions: Option<&'a Sessions<'a>>,
}

impl Stretches<'_> {
    pub fn it_states_a_clock(&self) -> bool {
        self.length > 0 || self.sessions.is_some()
    }

    // Whether a stretch of the bars' length that starts at a moment lies in the hours the dataset's sessions state.
    fn its_hours_hold(&self, start: i64) -> bool {
        match self.sessions {
            Some(sessions) => {
                let days_begun = rows_known_by(sessions.pre_market_starts, start);
                days_begun > 0 && start < sessions.after_hours_ends[days_begun - 1]
            }
            None => true,
        }
    }

    // The start and the end of the stretch under way at a moment: the one the moment lies strictly inside. None at a
    // stretch's edge; outside the hours the dataset's sessions state, where no bar can lie; and outside the sessions of
    // a table by the day.
    pub fn under_way_at(&self, moment: i64) -> Option<(i64, i64)> {
        if self.length > 0 {
            let into = moment.rem_euclid(self.length);
            if into == 0 || !self.its_hours_hold(moment - into) {
                return None;
            }
            Some((moment - into, moment - into + self.length))
        } else {
            let sessions = self.sessions?;
            let started = rows_known_by(sessions.session_starts, moment - 1);
            if started > 0 && moment < sessions.session_ends[started - 1] { Some((sessions.session_starts[started - 1], sessions.session_ends[started - 1])) } else { None }
        }
    }

    // The stretch that starts at a moment, where one does.
    pub fn starting_at(&self, moment: i64) -> Option<(i64, i64)> {
        if self.length > 0 {
            if moment.rem_euclid(self.length) == 0 && self.its_hours_hold(moment) { Some((moment, moment + self.length)) } else { None }
        } else {
            let sessions = self.sessions?;
            let started = rows_known_by(sessions.session_starts, moment);
            if started > 0 && sessions.session_starts[started - 1] == moment { Some((moment, sessions.session_ends[started - 1])) } else { None }
        }
    }

    // The stretch that ends at a moment, where one does.
    pub fn ending_at(&self, moment: i64) -> Option<(i64, i64)> {
        if self.length > 0 {
            self.starting_at(moment - self.length)
        } else {
            let sessions = self.sessions?;
            let ended = rows_known_by(sessions.session_ends, moment);
            if ended > 0 && sessions.session_ends[ended - 1] == moment { Some((sessions.session_starts[ended - 1], moment)) } else { None }
        }
    }

    // The first stretch that starts at a moment or after it, where there is one.
    pub fn first_starting_from(&self, moment: i64) -> Option<(i64, i64)> {
        if self.length > 0 {
            let into = moment.rem_euclid(self.length);
            let start = if into == 0 { moment } else { moment - into + self.length };
            if self.its_hours_hold(start) {
                return Some((start, start + self.length));
            }
            let sessions = self.sessions?;
            let days_begun = rows_known_by(sessions.pre_market_starts, start);
            if days_begun == sessions.pre_market_starts.len() {
                return None;
            }
            let opens = sessions.pre_market_starts[days_begun];
            let into = opens.rem_euclid(self.length);
            let first = if into == 0 { opens } else { opens - into + self.length };
            Some((first, first + self.length))
        } else {
            let sessions = self.sessions?;
            let started_before = rows_known_by(sessions.session_starts, moment - 1);
            if started_before < sessions.session_starts.len() { Some((sessions.session_starts[started_before], sessions.session_ends[started_before])) } else { None }
        }
    }

    // The next moment a stretch ends or starts after a moment, among the hours bars can lie in.
    pub fn next_edge_after(&self, moment: i64) -> Option<i64> {
        if self.length > 0 {
            let end = moment - moment.rem_euclid(self.length) + self.length;
            if self.sessions.is_none() || self.its_hours_hold(end - self.length) {
                return Some(end);
            }
            match self.first_starting_from(end) {
                Some((start, _)) => Some(start),
                None => None,
            }
        } else {
            let sessions = self.sessions?;
            let ended = rows_known_by(sessions.session_ends, moment);
            let next_end = if ended < sessions.session_ends.len() { Some(sessions.session_ends[ended]) } else { None };
            let started = rows_known_by(sessions.session_starts, moment);
            let next_start = if started < sessions.session_starts.len() { Some(sessions.session_starts[started]) } else { None };
            match (next_end, next_start) {
                (Some(end), Some(start)) => Some(end.min(start)),
                (Some(end), None) => Some(end),
                (None, start) => start,
            }
        }
    }

    // Whether an order whose type fills in the session types given can fill in a stretch that starts at a moment.
    pub fn it_can_fill_from(&self, start: i64, types_that_fill: &[bool; 3]) -> bool {
        match self.sessions {
            Some(sessions) => match sessions.type_of(start) {
                Some(session_type) => types_that_fill[session_type],
                None => false,
            },
            None => true,
        }
    }
}

#[cfg(test)]
#[path = "../../tests/dokimos/engine/tape.rs"]
mod tests;

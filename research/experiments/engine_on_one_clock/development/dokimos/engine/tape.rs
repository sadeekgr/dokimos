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
// It hands out a bar's first price, and the whole of a bar, each from the moment it is learned and never before. When
// each value of a bar is known is its dataset's to state. The bars of one security are learned in the order they
// happened in: a bar's first price is learned no sooner than the bar before it is learned whole, and the whole of a bar
// no sooner than its first price. So where a dataset states a later price as known before an earlier one, the later one
// waits; nothing is ever handed out before its own stated moment.
pub struct Tape<'a> {
    bars: Vec<Bars<'a>>,
    first_price_known: Vec<KnownFrom<'a>>,
    rest_known: Vec<KnownFrom<'a>>,
    sessions: Option<&'a Sessions<'a>>,
    first_price_learned_at: Vec<Vec<i64>>,
    whole_bar_learned_at: Vec<Vec<i64>>,
}

// The moment a value of one bar is known, as its dataset states it.
fn known_at(known: &KnownFrom, bars: &Bars, bar_number: usize) -> i64 {
    match known {
        KnownFrom::AfterItsStart(step) => bars.starts[bar_number] + step,
        KnownFrom::AsItEnds => bars.end_of(bar_number),
        KnownFrom::At { moments, .. } => moments[bar_number],
    }
}

impl<'a> Tape<'a> {
    // Refuses moments that do not match the bars, or that lie before what they are the known time of.
    pub fn new(bars: Vec<Bars<'a>>, first_price_known: Vec<KnownFrom<'a>>, rest_known: Vec<KnownFrom<'a>>, sessions: Option<&'a Sessions<'a>>) -> Result<Tape<'a>, String> {
        if first_price_known.len() != bars.len() || rest_known.len() != bars.len() {
            return Err(format!("{} securities have bars, and the moments their values are known are stated for {} and {}", bars.len(), first_price_known.len(), rest_known.len()));
        }
        let (mut first_price_learned_at, mut whole_bar_learned_at) = (Vec::with_capacity(bars.len()), Vec::with_capacity(bars.len()));
        for (security, of_one) in bars.iter().enumerate() {
            for (known, said) in [(&first_price_known[security], "first price"), (&rest_known[security], "other prices")] {
                if let KnownFrom::At { moments, .. } = known
                    && moments.len() != of_one.starts.len()
                {
                    return Err(format!("security {security} has {} bars, and {} moments its bars' {said} are known at", of_one.starts.len(), moments.len()));
                }
            }
            let (mut first_of_each, mut whole_of_each, mut learned_so_far) = (Vec::with_capacity(of_one.starts.len()), Vec::with_capacity(of_one.starts.len()), i64::MIN);
            for bar_number in 0..of_one.starts.len() {
                let (first, rest) = (known_at(&first_price_known[security], of_one, bar_number), known_at(&rest_known[security], of_one, bar_number));
                if first < of_one.starts[bar_number] || rest < of_one.end_of(bar_number) {
                    return Err(format!("a bar of security {security} is stated as known before it: its first price before it starts, or its other prices before it ends"));
                }
                learned_so_far = learned_so_far.max(first);
                first_of_each.push(learned_so_far);
                learned_so_far = learned_so_far.max(rest);
                whole_of_each.push(learned_so_far);
            }
            first_price_learned_at.push(first_of_each);
            whole_bar_learned_at.push(whole_of_each);
        }
        Ok(Tape { bars, first_price_known, rest_known, sessions, first_price_learned_at, whole_bar_learned_at })
    }

    pub fn securities(&self) -> usize {
        self.bars.len()
    }

    // The bars of a security that had ended by a date and are learned whole by a moment.
    pub fn handed(&self, security: usize, ended_by: i64, known_by: i64) -> Bars<'a> {
        let whole = &self.bars[security];
        let ended = whole.first_that_ends_after(ended_by).min(self.whole_bars_known_by(security, known_by));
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

    // The start of a bar of a security and the moment its first price is learned, where the security has that bar and
    // the moment is at or before `known_by`.
    pub fn first_price_known(&self, security: usize, bar_number: usize, known_by: i64) -> Option<(i64, i64)> {
        let learned_at = self.first_price_learned_at[security].get(bar_number)?;
        if *learned_at <= known_by { Some((self.bars[security].starts[bar_number], *learned_at)) } else { None }
    }

    // The end of a bar of a security and the moment the whole of it is learned, where the security has that bar and the
    // moment is at or before `known_by`.
    pub fn whole_bar_known(&self, security: usize, bar_number: usize, known_by: i64) -> Option<(i64, i64)> {
        let learned_at = self.whole_bar_learned_at[security].get(bar_number)?;
        if *learned_at <= known_by { Some((self.bars[security].end_of(bar_number), *learned_at)) } else { None }
    }

    // A bar of a security as it is known at its start, its first price alone, where that price is learned by a moment.
    pub fn first_price_of(&self, security: usize, bar_number: usize, known_by: i64) -> Option<Bar> {
        match self.first_price_known(security, bar_number, known_by) {
            Some(_) => Some(self.bars[security].bar(bar_number).at_its_open()),
            None => None,
        }
    }

    // How many bars of a security had their first price learned before a moment, and how many were learned whole by it:
    // an order decided at that moment can fill in none of them.
    pub fn first_prices_known_before(&self, security: usize, moment: i64) -> usize {
        rows_known_by(&self.first_price_learned_at[security], moment - 1)
    }

    pub fn whole_bars_known_by(&self, security: usize, moment: i64) -> usize {
        rows_known_by(&self.whole_bar_learned_at[security], moment)
    }

    // Whether every bar of a security that started before a date is learned whole by a moment.
    pub fn bars_that_started_before_are_known(&self, security: usize, started_before: i64, known_by: i64) -> bool {
        rows_known_by(self.bars[security].starts, started_before - 1) <= self.whole_bars_known_by(security, known_by)
    }

    // The bar of a security that starts in a stretch, where it has one.
    fn bar_of_the_stretch(&self, security: usize, start: i64, end: i64) -> Option<usize> {
        let starts = self.bars[security].starts;
        let first_from_it = rows_known_by(starts, start - 1);
        if first_from_it < starts.len() && starts[first_from_it] < end { Some(first_from_it) } else { None }
    }

    // Whether it is certain by a moment that a stretch with no bar of a security has none, as far as one value's known
    // time says: by the clock where the value is known by the clock. Where each bar states its own moment: once a later
    // bar of the security is learned; as the hours of the stretch's day end, where the dataset says a value with no
    // moment counts from then; or after everything.
    fn no_bar_is_certain(&self, known: &KnownFrom, learned_at: &[i64], security: usize, start: i64, end: i64, known_by: i64) -> bool {
        match known {
            KnownFrom::AfterItsStart(step) => start + step <= known_by,
            KnownFrom::AsItEnds => end <= known_by,
            KnownFrom::At { absent_by_the_end_of_the_day_s_hours, .. } => {
                if known_by == AFTER_EVERYTHING {
                    return true;
                }
                let first_after_it = rows_known_by(self.bars[security].starts, end - 1);
                if first_after_it < learned_at.len() && learned_at[first_after_it] <= known_by {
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
            && (self.no_bar_is_certain(&self.first_price_known[security], &self.first_price_learned_at[security], security, start, end, known_by)
                || self.no_bar_is_certain(&self.rest_known[security], &self.whole_bar_learned_at[security], security, start, end, known_by))
    }

    // Whether a stretch is settled for a security by a moment: its bar is learned whole, or it is certain that it has none.
    pub fn whole_bar_is_settled(&self, security: usize, start: i64, end: i64, known_by: i64) -> bool {
        match self.bar_of_the_stretch(security, start, end) {
            Some(bar_number) => self.whole_bar_learned_at[security][bar_number] <= known_by,
            None => self.it_is_known_to_have_no_bar(security, start, end, known_by),
        }
    }

    // The length of the table's bars, nought where each bar states its own end: half of the table's clock. The other
    // half is the dataset's sessions.
    pub fn length(&self) -> i64 {
        match self.bars.first() {
            Some(bars) => bars.length,
            None => 0,
        }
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

    // The last stretch that starts before a moment, where there is one.
    pub fn last_starting_before(&self, moment: i64) -> Option<(i64, i64)> {
        if self.length > 0 {
            let start = (moment - 1) - (moment - 1).rem_euclid(self.length);
            if self.its_hours_hold(start) {
                return Some((start, start + self.length));
            }
            let sessions = self.sessions?;
            let days_begun = rows_known_by(sessions.pre_market_starts, start);
            if days_begun == 0 {
                return None;
            }
            let hours_end = sessions.after_hours_ends[days_begun - 1];
            let last = (hours_end - 1) - (hours_end - 1).rem_euclid(self.length);
            if self.its_hours_hold(last) { Some((last, last + self.length)) } else { None }
        } else {
            let sessions = self.sessions?;
            let started_before = rows_known_by(sessions.session_starts, moment - 1);
            if started_before > 0 { Some((sessions.session_starts[started_before - 1], sessions.session_ends[started_before - 1])) } else { None }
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

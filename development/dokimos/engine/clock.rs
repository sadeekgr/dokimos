// It alone holds the bars, so every price is handed out as of now. A bar comes in two parts: its first price, then its
// other prices (high, low, last).
// - A part takes effect once every earlier slot has its bar or is past its deadline. Deadlines rise from slot to slot.
// - A part published after its slot's deadline is listed as late and never handed out.
// - Other prices wait for their first price until the deadline; past it, the bar is known by its last price alone.
// - A first price made at the instant it takes effect is handed out only once the strategy has been asked then.
// - The official close a closing auction ends a session with takes its place among a security's prices in the order
//   made: after the other prices of a bar that ends as it is made, before the first price of a bar that starts then. A
//   session with no closing auction is known to have none once its close's deadline has passed.
// - A place waited on in a security's line, such as where a cancel ends an order, is handed out once its moment has
//   come and every price of the security before it is known or past its deadline; never where it lies past the data.
// - Finer bars, which settle a bar that cannot tell, are handed out for a bar only once it is over.

use std::cmp::Reverse;
use std::collections::BinaryHeap;

use arrow::buffer::ScalarBuffer;
use arrow::datatypes::ArrowNativeType;

use crate::broker::fills::{BarPrices, Known, PartOfABar};
use crate::broker::orders::{FinerBars, HoldsFinerBars};
use crate::broker::models::questions::Bar;
use crate::information::point_in_time_index::rows_known_by;

#[derive(Clone)]
pub enum KnownAt {
    AfterItsStart(i64),
    AfterItsEnd(i64),
    AtEach(ScalarBuffer<i64>),
}

fn length_if_given<T: ArrowNativeType>(column: &Option<ScalarBuffer<T>>) -> Option<usize> {
    match column {
        Some(column) => Some(column.len()),
        None => None,
    }
}

fn moment_known(known: &KnownAt, start: i64, end: i64, number: usize) -> i64 {
    match known {
        KnownAt::AfterItsStart(step) => start + step,
        KnownAt::AfterItsEnd(step) => end + step,
        KnownAt::AtEach(moments) => moments[number],
    }
}

// One row a day, the days in order. Hours: from the pre-market's start to the after-hours' end. Session: the regular
// one.
#[derive(Clone)]
pub struct Days {
    pub hours_start: Vec<i64>,
    pub session_start: Vec<i64>,
    pub session_end: Vec<i64>,
    pub hours_end: Vec<i64>,
}

impl Days {
    fn day_of(&self, moment: i64) -> Option<usize> {
        match rows_known_by(&self.hours_start, moment) {
            0 => None,
            begun => Some(begun - 1),
        }
    }
}

// `length` nought: each day's session is one slot. Otherwise slots of `length` run back to back from the start of each
// day's hours, or with no break where no days are given.
pub struct Slots {
    pub length: i64,
    pub days: Option<Days>,
}

impl Slots {
    fn slot_of(&self, start: i64) -> Option<(i64, i64)> {
        if self.length > 0 {
            return Some((start, start + self.length));
        }
        let days = self.days.as_ref()?;
        let day = days.day_of(start)?;
        Some((days.session_start[day], days.session_end[day]))
    }

    // The last slot that started before `moment`. Where no days are given, slots of `length` run from moment nought.
    fn last_started_before(&self, moment: i64) -> Option<(i64, i64)> {
        let Some(days) = &self.days else {
            let start = moment - 1 - (moment - 1).rem_euclid(self.length);
            return Some((start, start + self.length));
        };
        let day = days.day_of(moment - 1)?;
        if self.length > 0 {
            let start = days.hours_start[day] + (moment - 1 - days.hours_start[day]) / self.length * self.length;
            let start = start.min(days.hours_end[day] - self.length);
            return Some((start, start + self.length));
        }
        if days.session_start[day] < moment {
            return Some((days.session_start[day], days.session_end[day]));
        }
        if day == 0 { None } else { Some((days.session_start[day - 1], days.session_end[day - 1])) }
    }
}

pub enum Deadline {
    AfterItsEnd(i64),
    AtTheEndOfItsDaysHours,
}

pub struct BarsOfOneSecurity {
    pub starts: ScalarBuffer<i64>,
    pub ends: Option<ScalarBuffer<i64>>,
    pub length: i64,
    pub opens: ScalarBuffer<f64>,
    pub highs: Option<ScalarBuffer<f64>>,
    pub lows: Option<ScalarBuffer<f64>>,
    pub closes: ScalarBuffer<f64>,
    pub first_price_known: KnownAt,
    pub other_prices_known: KnownAt,
}

impl BarsOfOneSecurity {
    fn number_of_bars(&self) -> usize {
        self.starts.len()
    }

    fn end_of(&self, bar_number: usize) -> i64 {
        match &self.ends {
            Some(ends) => ends[bar_number],
            None => self.starts[bar_number] + self.length,
        }
    }

    fn one_starts_in(&self, slot: (i64, i64)) -> bool {
        let started = rows_known_by(&self.starts, slot.1 - 1);
        started > 0 && self.starts[started - 1] >= slot.0
    }

    fn first_price_published_at(&self, bar_number: usize) -> i64 {
        moment_known(&self.first_price_known, self.starts[bar_number], self.end_of(bar_number), bar_number)
    }

    fn other_prices_published_at(&self, bar_number: usize) -> i64 {
        moment_known(&self.other_prices_known, self.starts[bar_number], self.end_of(bar_number), bar_number)
    }

    fn whole(&self, bar_number: usize) -> Bar {
        let high = match &self.highs {
            Some(highs) => highs[bar_number],
            None => f64::NAN,
        };
        let low = match &self.lows {
            Some(lows) => lows[bar_number],
            None => f64::NAN,
        };
        let prices = BarPrices { open: self.opens[bar_number], high, low, close: self.closes[bar_number] };
        Bar { start: self.starts[bar_number], end: self.end_of(bar_number), prices, finer: false }
    }

    fn checked(&self, security: usize, slots: &Slots) -> Result<(), String> {
        let bars = self.number_of_bars();
        let lengths = [
            ("opens", Some(self.opens.len())),
            ("closes", Some(self.closes.len())),
            ("highs", length_if_given(&self.highs)),
            ("lows", length_if_given(&self.lows)),
            ("ends", length_if_given(&self.ends)),
        ];
        for (what, length) in lengths {
            if let Some(length) = length
                && length != bars
            {
                return Err(format!("security {security} has {bars} bars and {length} {what}"));
            }
        }
        for (said, known) in [("first prices", &self.first_price_known), ("other prices", &self.other_prices_known)] {
            if let KnownAt::AtEach(moments) = known
                && moments.len() != bars
            {
                return Err(format!("security {security} has {bars} bars, and the moments their {said} are known at are {}", moments.len()));
            }
        }
        for bar_number in 0..bars {
            let (start, end) = (self.starts[bar_number], self.end_of(bar_number));
            if end <= start {
                return Err(format!("bar {bar_number} of security {security} ends as it starts or before"));
            }
            if bar_number > 0 && start < self.end_of(bar_number - 1) {
                return Err(format!("bar {bar_number} of security {security} starts before the bar before it ends"));
            }
            if slots.slot_of(start).is_none() || (slots.length > 0 && !within_the_hours(slots, start)) {
                return Err(format!("bar {bar_number} of security {security} starts outside the hours its table states"));
            }
            if self.first_price_published_at(bar_number) < start {
                return Err(format!("bar {bar_number} of security {security} states its first price as known before the bar starts"));
            }
            if self.other_prices_published_at(bar_number) < end {
                return Err(format!("bar {bar_number} of security {security} states its other prices as known before the bar ends"));
            }
        }
        Ok(())
    }
}

fn within_the_hours(slots: &Slots, start: i64) -> bool {
    let Some(days) = &slots.days else {
        return true;
    };
    match days.day_of(start) {
        Some(day) => start < days.hours_end[day],
        None => false,
    }
}

pub struct OfficialPricesOfOneSecurity {
    pub made_at: ScalarBuffer<i64>,
    pub known: KnownAt,
    pub prices: ScalarBuffer<f64>,
}

impl OfficialPricesOfOneSecurity {
    fn known_at(&self, number: usize) -> i64 {
        moment_known(&self.known, self.made_at[number], self.made_at[number], number)
    }

    fn checked(&self, security: usize) -> Result<(), String> {
        let prices = self.made_at.len();
        if self.prices.len() != prices {
            return Err(format!("security {security} has {prices} official prices made and {} prices", self.prices.len()));
        }
        if let KnownAt::AtEach(moments) = &self.known
            && moments.len() != prices
        {
            return Err(format!("security {security} has {prices} official prices, and the moments they are known at are {}", moments.len()));
        }
        for number in 0..prices {
            if number > 0 && self.made_at[number] <= self.made_at[number - 1] {
                return Err(format!("official price {number} of security {security} is made no later than the one before it"));
            }
            if self.known_at(number) < self.made_at[number] {
                return Err(format!("official price {number} of security {security} is stated as known before it was made"));
            }
            if number > 0 && self.known_at(number) < self.known_at(number - 1) {
                return Err(format!("official price {number} of security {security} is stated as known before the one before it"));
            }
        }
        Ok(())
    }
}

// The official close each session ends with where a closing auction made it, each made as its session ends; and by
// when a session's official close is known at the latest, whether or not one comes.
pub struct ClosingAuctions {
    pub of_each_security: Vec<OfficialPricesOfOneSecurity>,
    pub known_by: Deadline,
}

fn closing_auctions_checked(auctions: &ClosingAuctions, slots: &Slots, securities: usize) -> Result<(), String> {
    let Some(days) = &slots.days else {
        return Err("an official close ends a session, and the table states no days".to_string());
    };
    if auctions.of_each_security.len() != securities {
        return Err(format!("{securities} securities have bars, and {} have closing auctions", auctions.of_each_security.len()));
    }
    for (security, of_one) in auctions.of_each_security.iter().enumerate() {
        of_one.checked(security)?;
        for number in 0..of_one.made_at.len() {
            let made_at = of_one.made_at[number];
            if !matches!(days.day_of(made_at - 1), Some(day) if days.session_end[day] == made_at) {
                return Err(format!("closing auction {number} of security {security} is made as no session ends"));
            }
        }
    }
    Ok(())
}

pub struct FinerBarsOfOneSecurity {
    pub starts: ScalarBuffer<i64>,
    pub length: i64,
    pub opens: ScalarBuffer<f64>,
    pub highs: ScalarBuffer<f64>,
    pub lows: ScalarBuffer<f64>,
    pub closes: ScalarBuffer<f64>,
}

impl FinerBarsOfOneSecurity {
    fn checked(&self, security: usize) -> Result<(), String> {
        let bars = self.starts.len();
        for (what, length) in [("opens", self.opens.len()), ("highs", self.highs.len()), ("lows", self.lows.len()), ("closes", self.closes.len())] {
            if length != bars {
                return Err(format!("security {security} has {bars} finer bars and {length} {what}"));
            }
        }
        if self.length <= 0 {
            return Err(format!("the finer bars of security {security} last {} nanoseconds", self.length));
        }
        for bar_number in 1..bars {
            if self.starts[bar_number] < self.starts[bar_number - 1] + self.length {
                return Err(format!("finer bar {bar_number} of security {security} starts before the bar before it ends"));
            }
        }
        Ok(())
    }
}

// `made_at` is the bar's start for its first price and its end for its other prices; for an official close, the end of
// its session.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct PricePoint {
    pub made_at: i64,
    pub known: Known,
    pub security: usize,
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub struct OfficialPrice {
    pub made_at: i64,
    pub security: usize,
    pub number: usize,
    pub price: f64,
}

// A security's line of prices, as far as it has been put in line. `settled`: when everything put in line so far is
// settled, slots and official closes. `next_day`: the first day whose official close is still to be put in line;
// `next_auction`, the first of the security's closing auctions. `in_line`: what is in line now, and not yet taken out.
#[derive(Clone, Copy)]
struct Line {
    bar_number: usize,
    first_price_out: bool,
    settled: i64,
    first_price_takes_effect: i64,
    next_day: usize,
    next_auction: usize,
    in_line: Option<(i64, Coming)>,
}

// In the order they are made at one moment: the other prices of a bar that ends then, the official price made then, as
// what a holding is valued at and then as a price orders fill at, the first price of a bar that starts then. A place
// waited on comes right after what it is placed after.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Debug)]
enum Coming {
    OtherPrices,
    PlaceAfterOtherPrices,
    OfficialPrice,
    OfficialClose,
    PlaceAfterOfficialClose,
    FirstPrice,
}

// A place in a security's line of prices: after every price made before `moment`, and after those made at it up to,
// and with, `upto`.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Place {
    pub moment: i64,
    pub upto: Upto,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Upto {
    OtherPrices,
    OfficialClose,
}

impl Place {
    fn in_line(&self) -> (i64, Coming) {
        match self.upto {
            Upto::OtherPrices => (self.moment, Coming::PlaceAfterOtherPrices),
            Upto::OfficialClose => (self.moment, Coming::PlaceAfterOfficialClose),
        }
    }
}

fn it_comes_before(place: Place, next: Option<(i64, Coming)>) -> bool {
    match next {
        Some(next) => place.in_line() < next,
        None => true,
    }
}

// What a step of a line does: put a price in line, or settle what hands out nothing, a part that comes after its
// deadline or a session with no closing auction.
enum Step {
    Put(NextToCome),
    Settled,
}

fn coming(part: PartOfABar) -> Coming {
    match part {
        PartOfABar::OtherPrices => Coming::OtherPrices,
        PartOfABar::FirstPrice => Coming::FirstPrice,
    }
}

// (moment it takes effect, moment made, what comes, security, bar, price number or tag)
type NextToCome = Reverse<(i64, i64, Coming, usize, usize)>;

pub struct Clock {
    bars: Vec<BarsOfOneSecurity>,
    official: Vec<OfficialPricesOfOneSecurity>,
    slots: Slots,
    deadline: Deadline,
    lines: Vec<Line>,
    as_last_taken_out: Vec<Line>,
    places_waited_on: Vec<Vec<(Place, usize)>>,
    places_reached_now: Vec<(usize, usize)>,
    data_ends_at: i64,
    next_official_price: Vec<usize>,
    with_first_price_known: Vec<usize>,
    known_whole: Vec<usize>,
    late_of_each_security: Vec<Vec<(usize, PartOfABar)>>,
    next_to_come: BinaryHeap<NextToCome>,
    late_to_come: BinaryHeap<NextToCome>,
    now: i64,
    known_now: Vec<PricePoint>,
    valued_now: Vec<OfficialPrice>,
    late_now: Vec<PricePoint>,
    first_prices_made_now: Vec<PricePoint>,
    finer: Vec<FinerBarsOfOneSecurity>,
    closing_auctions: Option<ClosingAuctions>,
}

impl Clock {
    // `finer`: none, or the finer bars of every security. `closing_auctions`: none where the account is valued on no
    // bars of whole sessions, so no official close comes.
    pub fn new(
        bars: Vec<BarsOfOneSecurity>,
        official: Vec<OfficialPricesOfOneSecurity>,
        finer: Vec<FinerBarsOfOneSecurity>,
        slots: Slots,
        deadline: Deadline,
        closing_auctions: Option<ClosingAuctions>,
    ) -> Result<Clock, String> {
        if official.len() != bars.len() {
            return Err(format!("{} securities have bars, and {} have official prices", bars.len(), official.len()));
        }
        if !finer.is_empty() && finer.len() != bars.len() {
            return Err(format!("{} securities have bars, and {} have finer bars", bars.len(), finer.len()));
        }
        for (security, of_one) in finer.iter().enumerate() {
            of_one.checked(security)?;
        }
        if slots.days.is_none() && (slots.length <= 0 || matches!(deadline, Deadline::AtTheEndOfItsDaysHours)) {
            return Err("a table whose slots are its days, or whose deadline is the end of a day's hours, states its days".to_string());
        }
        for (security, of_one) in bars.iter().enumerate() {
            of_one.checked(security, &slots)?;
        }
        for (security, of_one) in official.iter().enumerate() {
            of_one.checked(security)?;
        }
        if let Some(auctions) = &closing_auctions {
            closing_auctions_checked(auctions, &slots, bars.len())?;
        }
        let securities = bars.len();
        let mut data_ends_at = i64::MIN;
        for of_one in &bars {
            if of_one.number_of_bars() > 0 {
                data_ends_at = data_ends_at.max(of_one.end_of(of_one.number_of_bars() - 1));
            }
        }
        if let Some(auctions) = &closing_auctions {
            for of_one in &auctions.of_each_security {
                if let Some(last) = of_one.made_at.last() {
                    data_ends_at = data_ends_at.max(*last);
                }
            }
        }
        let line = Line { bar_number: 0, first_price_out: false, settled: i64::MIN, first_price_takes_effect: i64::MIN, next_day: 0, next_auction: 0, in_line: None };
        let mut clock = Clock {
            bars,
            official,
            slots,
            deadline,
            lines: vec![line; securities],
            as_last_taken_out: vec![line; securities],
            places_waited_on: vec![Vec::new(); securities],
            places_reached_now: Vec::new(),
            data_ends_at,
            next_official_price: vec![0; securities],
            with_first_price_known: vec![0; securities],
            known_whole: vec![0; securities],
            late_of_each_security: vec![Vec::new(); securities],
            next_to_come: BinaryHeap::with_capacity(2 * securities),
            late_to_come: BinaryHeap::new(),
            now: i64::MIN,
            known_now: Vec::new(),
            valued_now: Vec::new(),
            late_now: Vec::new(),
            first_prices_made_now: Vec::new(),
            finer,
            closing_auctions,
        };
        clock.list_the_late_prices();
        for security in 0..securities {
            clock.move_its_line_on(security);
            clock.put_its_next_official_price_in_line(security);
        }
        Ok(clock)
    }

    fn deadline_of(&self, slot: (i64, i64)) -> i64 {
        match (&self.deadline, &self.slots.days) {
            (Deadline::AfterItsEnd(step), _) => slot.1 + step,
            (Deadline::AtTheEndOfItsDaysHours, Some(days)) => match days.day_of(slot.0) {
                Some(day) => days.hours_end[day],
                None => slot.1,
            },
            (Deadline::AtTheEndOfItsDaysHours, None) => unreachable!("refused as the clock is made"),
        }
    }

    // When everything of the security made before `moment` is settled, as its line stands in `line`: what was put in
    // line before, and the last slot that started before `moment`, which waits for its deadline where no bar of the
    // security starts in it.
    fn settled_before(&self, security: usize, line: &Line, moment: i64) -> i64 {
        let mut settled = if line.first_price_out { line.settled.max(line.first_price_takes_effect) } else { line.settled };
        if let Some(slot) = self.slots.last_started_before(moment)
            && !self.bars[security].one_starts_in(slot)
        {
            settled = settled.max(self.deadline_of(slot));
        }
        settled
    }

    // Every price published after its deadline is late: listed as it is published, whatever comes before it, and never
    // handed out.
    fn list_the_late_prices(&mut self) {
        for security in 0..self.bars.len() {
            let bars = &self.bars[security];
            for bar_number in 0..bars.number_of_bars() {
                let (start, end) = (bars.starts[bar_number], bars.end_of(bar_number));
                let deadline = match self.slots.slot_of(start) {
                    Some(slot) => self.deadline_of(slot),
                    None => unreachable!("refused as the clock is made"),
                };
                for (part, made_at, published) in [(PartOfABar::FirstPrice, start, bars.first_price_published_at(bar_number)), (PartOfABar::OtherPrices, end, bars.other_prices_published_at(bar_number))] {
                    if published > deadline {
                        self.late_of_each_security[security].push((bar_number, part));
                        self.late_to_come.push(Reverse((published, made_at, coming(part), security, bar_number)));
                    }
                }
            }
            let (Some(auctions), Some(days)) = (&self.closing_auctions, &self.slots.days) else {
                continue;
            };
            let of_one = &auctions.of_each_security[security];
            for number in 0..of_one.made_at.len() {
                let made_at = of_one.made_at[number];
                let day = match days.day_of(made_at - 1) {
                    Some(day) => day,
                    None => unreachable!("refused as the clock is made"),
                };
                if of_one.known_at(number) > self.deadline_of_its_official_close(day) {
                    self.late_to_come.push(Reverse((of_one.known_at(number), made_at, Coming::OfficialClose, security, number)));
                }
            }
        }
    }

    // Puts the next price of the security's line in line, settling on the way what hands out nothing, and the places
    // waited on that come before it.
    fn move_its_line_on(&mut self, security: usize) {
        let mut line = self.lines[security];
        loop {
            let next = self.next_in_its_line(security, &line);
            self.places_reached_before(security, &line, next);
            let Some(next) = next else {
                line.in_line = None;
                break;
            };
            if let Step::Put(entry) = self.step_of_its_line(security, &mut line, next) {
                self.next_to_come.push(entry);
                line.in_line = Some(next);
                break;
            }
        }
        self.lines[security] = line;
    }

    // Each place waited on that comes before `next`, the next price of the line, has everything before it put in line:
    // it is put in line for the moment it is reached, no sooner than its own.
    fn places_reached_before(&mut self, security: usize, line: &Line, next: Option<(i64, Coming)>) {
        while let Some(&(place, tag)) = self.places_waited_on[security].first()
            && it_comes_before(place, next)
        {
            self.places_waited_on[security].remove(0);
            let reached_at = self.settled_before(security, line, place.moment).max(place.moment);
            let (moment, coming) = place.in_line();
            self.next_to_come.push(Reverse((reached_at, moment, coming, security, tag)));
        }
    }

    // A place in the line of `security` to wait on, told apart by `tag`. Returned: whether it is reached now already;
    // otherwise it is handed out once it is, and never where it lies past the end of the data.
    pub fn wait_for(&mut self, security: usize, place: Place, tag: usize) -> bool {
        if place.moment > self.data_ends_at {
            return false;
        }
        if let Some(in_line) = self.lines[security].in_line
            && in_line < place.in_line()
        {
            let waited_on = &mut self.places_waited_on[security];
            let mut at = waited_on.len();
            while at > 0 && waited_on[at - 1].0.in_line() > place.in_line() {
                at -= 1;
            }
            waited_on.insert(at, (place, tag));
            return false;
        }
        // Every price before it is taken out of line, or settles with none: the line is followed again from where it
        // stood as its last price was taken out, up to the place.
        let mut line = self.as_last_taken_out[security];
        while let Some(next) = self.next_in_its_line(security, &line)
            && next < place.in_line()
        {
            self.step_of_its_line(security, &mut line, next);
        }
        let reached_at = self.settled_before(security, &line, place.moment).max(place.moment);
        if reached_at <= self.now {
            return true;
        }
        let (moment, coming) = place.in_line();
        self.next_to_come.push(Reverse((reached_at, moment, coming, security, tag)));
        false
    }

    // The place in the line of `security` after the bars that start before `moment`, and the official closes made by
    // then: after the bar under way at `moment`, which keeps what it does, where there is one.
    pub fn place_after_the_bars_starting_before(&self, security: usize, moment: i64) -> Place {
        let bars = &self.bars[security];
        let started_before = rows_known_by(&bars.starts, moment - 1);
        if started_before > 0 && bars.end_of(started_before - 1) > moment {
            return Place { moment: bars.end_of(started_before - 1), upto: Upto::OtherPrices };
        }
        Place { moment, upto: Upto::OfficialClose }
    }

    // (moment made, what it is) of what comes next in the line: the next part of its bars, or the official close of
    // the next session, whichever is made first.
    fn next_in_its_line(&self, security: usize, line: &Line) -> Option<(i64, Coming)> {
        match (self.next_official_close_ends_its_session_at(security, line), self.next_part_of_its_bars(security, line)) {
            (Some(session_end), Some(part)) => Some(part.min((session_end, Coming::OfficialClose))),
            (Some(session_end), None) => Some((session_end, Coming::OfficialClose)),
            (None, part) => part,
        }
    }

    fn step_of_its_line(&self, security: usize, line: &mut Line, next: (i64, Coming)) -> Step {
        if next.1 == Coming::OfficialClose { self.official_close_step(security, line) } else { self.part_of_a_bar_step(security, line) }
    }

    fn next_part_of_its_bars(&self, security: usize, line: &Line) -> Option<(i64, Coming)> {
        let bars = &self.bars[security];
        if line.bar_number >= bars.number_of_bars() {
            return None;
        }
        if line.first_price_out { Some((bars.end_of(line.bar_number), Coming::OtherPrices)) } else { Some((bars.starts[line.bar_number], Coming::FirstPrice)) }
    }

    // The end of the next session whose official close is to be put in line, while a bar or a closing auction of the
    // security is still to come.
    fn next_official_close_ends_its_session_at(&self, security: usize, line: &Line) -> Option<i64> {
        let (auctions, days) = (self.closing_auctions.as_ref()?, self.slots.days.as_ref()?);
        let nothing_left = line.bar_number >= self.bars[security].number_of_bars() && line.next_auction >= auctions.of_each_security[security].made_at.len();
        if nothing_left || line.next_day >= days.session_end.len() {
            return None;
        }
        Some(days.session_end[line.next_day])
    }

    fn deadline_of_its_official_close(&self, day: usize) -> i64 {
        let (Some(auctions), Some(days)) = (&self.closing_auctions, &self.slots.days) else {
            unreachable!("an official close is put in line only where closing auctions are stated, with days");
        };
        match auctions.known_by {
            Deadline::AfterItsEnd(step) => days.session_end[day] + step,
            Deadline::AtTheEndOfItsDaysHours => days.hours_end[day],
        }
    }

    // A session with no closing auction, and a close that comes after its deadline, settle at the deadline.
    fn official_close_step(&self, security: usize, line: &mut Line) -> Step {
        let day = line.next_day;
        line.next_day += 1;
        let (Some(auctions), Some(days)) = (&self.closing_auctions, &self.slots.days) else {
            unreachable!("an official close is put in line only where closing auctions are stated, with days");
        };
        let (session_end, deadline, number) = (days.session_end[day], self.deadline_of_its_official_close(day), line.next_auction);
        let of_one = &auctions.of_each_security[security];
        if number >= of_one.made_at.len() || of_one.made_at[number] != session_end {
            line.settled = line.settled.max(deadline);
            return Step::Settled;
        }
        let published = of_one.known_at(number);
        line.next_auction += 1;
        if published > deadline {
            line.settled = line.settled.max(deadline);
            return Step::Settled;
        }
        let takes_effect = published.max(self.settled_before(security, line, session_end));
        line.settled = takes_effect;
        Step::Put(Reverse((takes_effect, session_end, Coming::OfficialClose, security, number)))
    }

    // A part that comes after its deadline settles its slot at the deadline.
    fn part_of_a_bar_step(&self, security: usize, line: &mut Line) -> Step {
        let bar_number = line.bar_number;
        let bars = &self.bars[security];
        let (start, end) = (bars.starts[bar_number], bars.end_of(bar_number));
        let deadline = match self.slots.slot_of(start) {
            Some(slot) => self.deadline_of(slot),
            None => unreachable!("refused as the clock is made"),
        };
        let (first_published, other_published) = (bars.first_price_published_at(bar_number), bars.other_prices_published_at(bar_number));
        if !line.first_price_out {
            if first_published > deadline {
                line.bar_number = bar_number + 1;
                line.settled = deadline.max(line.settled);
                if other_published > deadline {
                    return Step::Settled;
                }
                return Step::Put(Reverse((line.settled, end, Coming::OtherPrices, security, bar_number)));
            }
            let takes_effect = first_published.max(self.settled_before(security, line, start));
            (line.first_price_out, line.first_price_takes_effect) = (true, takes_effect);
            return Step::Put(Reverse((takes_effect, start, Coming::FirstPrice, security, bar_number)));
        }
        (line.first_price_out, line.bar_number) = (false, bar_number + 1);
        if other_published > deadline {
            line.settled = deadline.max(line.settled);
            return Step::Settled;
        }
        let takes_effect = other_published.max(line.first_price_takes_effect).max(line.settled);
        line.settled = takes_effect;
        Step::Put(Reverse((takes_effect, end, Coming::OtherPrices, security, bar_number)))
    }

    fn put_its_next_official_price_in_line(&mut self, security: usize) {
        let (official, number) = (&self.official[security], self.next_official_price[security]);
        if number >= official.made_at.len() {
            return;
        }
        self.next_official_price[security] += 1;
        self.next_to_come.push(Reverse((official.known_at(number), official.made_at[number], Coming::OfficialPrice, security, number)));
    }

    pub fn now(&self) -> i64 {
        self.now
    }

    pub fn securities(&self) -> usize {
        self.bars.len()
    }

    // What reaches the broker now came before every trade of the bars of `security` from this number on.
    pub fn bars_started_before_now(&self, security: usize) -> usize {
        rows_known_by(&self.bars[security].starts, self.now.saturating_sub(1))
    }

    // What reaches the broker now came before the closing auctions of `security` from this number on were held.
    pub fn closing_auctions_held_by_now(&self, security: usize) -> usize {
        match &self.closing_auctions {
            Some(auctions) => rows_known_by(&auctions.of_each_security[security].made_at, self.now),
            None => 0,
        }
    }

    pub fn next_instant(&self) -> Option<i64> {
        let mut next = None;
        for heap in [&self.next_to_come, &self.late_to_come] {
            if let Some(Reverse((at, ..))) = heap.peek() {
                next = match next {
                    Some(earlier) if earlier <= *at => Some(earlier),
                    _ => Some(*at),
                };
            }
        }
        next
    }

    pub fn forward_to(&mut self, instant: i64) -> Result<(), &'static str> {
        if instant <= self.now {
            return Err("the clock moves only forward");
        }
        if !self.first_prices_made_now.is_empty() {
            return Err("the instant before was left unfinished: a first price made at it was never handed out");
        }
        if let Some(next) = self.next_instant()
            && next < instant
        {
            return Err("the clock was moved past a moment at which a price becomes known");
        }
        self.now = instant;
        self.known_now.clear();
        self.valued_now.clear();
        self.late_now.clear();
        self.places_reached_now.clear();
        while let Some(Reverse((at, made_at, what, security, number))) = self.late_to_come.peek().copied() {
            if at > instant {
                break;
            }
            self.late_to_come.pop();
            let known = match what {
                Coming::FirstPrice => Known::PartOfABar(number, PartOfABar::FirstPrice),
                Coming::OtherPrices => Known::PartOfABar(number, PartOfABar::OtherPrices),
                _ => Known::OfficialClose { number, next_bar: rows_known_by(&self.bars[security].starts, made_at - 1) },
            };
            self.late_now.push(PricePoint { made_at, known, security });
        }
        while let Some(Reverse((takes_effect, made_at, what, security, number))) = self.next_to_come.peek().copied() {
            if takes_effect > instant {
                break;
            }
            self.next_to_come.pop();
            match what {
                Coming::OfficialPrice => {
                    self.valued_now.push(OfficialPrice { made_at, security, number, price: self.official[security].prices[number] });
                    self.put_its_next_official_price_in_line(security);
                }
                Coming::PlaceAfterOtherPrices | Coming::PlaceAfterOfficialClose => self.places_reached_now.push((self.known_now.len(), number)),
                Coming::OfficialClose => {
                    self.as_last_taken_out[security] = self.lines[security];
                    self.move_its_line_on(security);
                    let next_bar = rows_known_by(&self.bars[security].starts, made_at - 1);
                    self.known_now.push(PricePoint { made_at, known: Known::OfficialClose { number, next_bar }, security });
                }
                Coming::OtherPrices => {
                    self.as_last_taken_out[security] = self.lines[security];
                    self.move_its_line_on(security);
                    self.known_whole[security] = number + 1;
                    self.known_now.push(PricePoint { made_at, known: Known::PartOfABar(number, PartOfABar::OtherPrices), security });
                }
                Coming::FirstPrice => {
                    self.as_last_taken_out[security] = self.lines[security];
                    self.move_its_line_on(security);
                    let point = PricePoint { made_at, known: Known::PartOfABar(number, PartOfABar::FirstPrice), security };
                    if made_at == instant {
                        self.first_prices_made_now.push(point);
                    } else {
                        self.with_first_price_known[security] = number + 1;
                        self.known_now.push(point);
                    }
                }
            }
        }
        Ok(())
    }

    pub fn known_now(&self) -> &[PricePoint] {
        &self.known_now
    }

    // Each (place among the prices known now before which it comes, its tag).
    pub fn places_reached_now(&self) -> &[(usize, usize)] {
        &self.places_reached_now
    }

    pub fn valued_now(&self) -> &[OfficialPrice] {
        &self.valued_now
    }

    pub fn late_now(&self) -> &[PricePoint] {
        &self.late_now
    }

    pub fn first_prices_made_now(&mut self) -> Vec<PricePoint> {
        for point in &self.first_prices_made_now {
            if let Known::PartOfABar(bar_number, _) = point.known {
                self.with_first_price_known[point.security] = bar_number + 1;
            }
        }
        std::mem::take(&mut self.first_prices_made_now)
    }

    // An official close handed out: the session it ends as one bar, known by its last price alone, and the moment its
    // table states it known.
    pub fn official_close(&self, security: usize, number: usize) -> Option<(Bar, i64)> {
        let (auctions, days) = (self.closing_auctions.as_ref()?.of_each_security.get(security)?, self.slots.days.as_ref()?);
        let made_at = *auctions.made_at.get(number)?;
        let day = days.day_of(made_at - 1)?;
        let prices = BarPrices { open: f64::NAN, high: f64::NAN, low: f64::NAN, close: auctions.prices[number] };
        Some((Bar { start: days.session_start[day], end: made_at, prices, finer: false }, auctions.known_at(number)))
    }

    // The moment its table states that part of the bar known. The clock hands the part out then or later, never sooner.
    pub fn stated_as_known_at(&self, security: usize, bar_number: usize, part: PartOfABar) -> i64 {
        match part {
            PartOfABar::FirstPrice => self.bars[security].first_price_published_at(bar_number),
            PartOfABar::OtherPrices => self.bars[security].other_prices_published_at(bar_number),
        }
    }

    // A bar whose first price is late has no high or low: nothing says which came first.
    pub fn bar(&self, security: usize, bar_number: usize) -> Option<Bar> {
        if security >= self.bars.len() {
            return None;
        }
        let late = &self.late_of_each_security[security];
        let other_prices_known = bar_number < self.known_whole[security] && !late.contains(&(bar_number, PartOfABar::OtherPrices));
        let whole = self.bars[security].whole(bar_number);
        if late.contains(&(bar_number, PartOfABar::FirstPrice)) {
            return if other_prices_known { Some(whole.at_its_close()) } else { None };
        }
        if bar_number >= self.with_first_price_known[security] {
            return None;
        }
        if other_prices_known { Some(whole) } else { Some(whole.at_its_open()) }
    }
}

impl HoldsFinerBars for Clock {
    fn finer_bars(&mut self, security: usize, start: i64, end: i64) -> Option<FinerBars> {
        let finer = self.finer.get(security)?;
        if end > self.now {
            return None;
        }
        let (first, after_last) = (rows_known_by(&finer.starts, start - 1), rows_known_by(&finer.starts, end - 1));
        if first == after_last {
            return None;
        }
        Some(FinerBars {
            starts: finer.starts[first..after_last].to_vec(),
            length: finer.length,
            opens: finer.opens[first..after_last].to_vec(),
            highs: finer.highs[first..after_last].to_vec(),
            lows: finer.lows[first..after_last].to_vec(),
            closes: finer.closes[first..after_last].to_vec(),
        })
    }
}

#[cfg(test)]
#[path = "../../tests/dokimos/engine/clock.rs"]
mod tests;

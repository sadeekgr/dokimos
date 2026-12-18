use crate::broker::models::questions::{Level, LimitInBar, Bar, OrderDetails};
use crate::broker::models::BrokerModels;
use crate::engine::clock::Days;
use crate::information::point_in_time_index::rows_known_by;

// Above nought buys, below sells.
#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Size {
    Money(f64),
    Units(f64),
    EveryUnit,
}

impl Size {
    pub fn buys(&self) -> bool {
        match self {
            Size::Money(sum) => *sum > 0.0,
            Size::Units(units) => *units > 0.0,
            Size::EveryUnit => false,
        }
    }
}

// `finer`: the finer bars of one bar that could not tell.
pub struct Bars<'a> {
    pub starts: &'a [i64],
    pub ends: Option<&'a [i64]>,
    pub length: i64,
    pub opens: &'a [f64],
    pub highs: Option<&'a [f64]>,
    pub lows: Option<&'a [f64]>,
    pub closes: &'a [f64],
    pub finer: bool,
}

#[derive(Clone, Copy, Debug)]
pub struct BarPrices {
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub close: f64,
}

impl Bars<'_> {
    pub fn end_of(&self, bar_number: usize) -> i64 {
        match self.ends {
            Some(ends) => ends[bar_number],
            None => self.starts[bar_number] + self.length,
        }
    }

    // A high or low not stated is no number, so no level inside the bar is reached.
    pub fn prices_of(&self, bar_number: usize) -> BarPrices {
        let high = match self.highs {
            Some(highs) => highs[bar_number],
            None => f64::NAN,
        };
        let low = match self.lows {
            Some(lows) => lows[bar_number],
            None => f64::NAN,
        };
        BarPrices { open: self.opens[bar_number], high, low, close: self.closes[bar_number] }
    }

    pub fn bar(&self, bar_number: usize) -> Bar {
        Bar { start: self.starts[bar_number], end: self.end_of(bar_number), prices: self.prices_of(bar_number), finer: self.finer }
    }
}

pub enum Sessions {
    OnDays(Days),
    AlwaysOpen,
}

pub const PRE_MARKET: usize = 0;
pub const REGULAR: usize = 1;
pub const AFTER_HOURS: usize = 2;
pub const ALWAYS_OPEN: usize = 3;

// Of each session type, in the order of the constants above, whether an order type fills there.
pub type FillsIn = [bool; 4];

impl Sessions {
    // None where the market is closed.
    pub fn type_of(&self, moment: i64) -> Option<usize> {
        let days = match self {
            Sessions::OnDays(days) => days,
            Sessions::AlwaysOpen => return Some(ALWAYS_OPEN),
        };
        let days_begun = rows_known_by(&days.hours_start, moment);
        if days_begun == 0 {
            return None;
        }
        let day = days_begun - 1;
        if moment < days.session_start[day] {
            Some(PRE_MARKET)
        } else if moment < days.session_end[day] {
            Some(REGULAR)
        } else if moment < days.hours_end[day] {
            Some(AFTER_HOURS)
        } else {
            None
        }
    }

    pub fn days(&self) -> Option<&Days> {
        match self {
            Sessions::OnDays(days) => Some(days),
            Sessions::AlwaysOpen => None,
        }
    }
}

// `AfterBars` counts only the bars the order can fill in. `AtTheEndOfTheDay` becomes `BarsStartingBefore` that day's
// end as the order is placed.
#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Expiry {
    WhenCancelled,
    BarsStartingBefore(i64),
    AfterBars(usize),
    AtTheEndOfTheDay,
}

// In this order: of two parts made at one moment, a bar's other prices come before the next bar's first price.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Debug)]
pub enum PartOfABar {
    OtherPrices,
    FirstPrice,
}

// What became known of a security: a part of one of its bars, by the bar's number, or the official close a closing
// auction ended a session with. `number`: its place among the security's closing auctions. `next_bar`: the first bar
// that starts as it is made, or after.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Known {
    PartOfABar(usize, PartOfABar),
    OfficialClose { number: usize, next_bar: usize },
}

impl Known {
    // The part of a bar it is; none for an official close.
    pub fn part(&self) -> Option<PartOfABar> {
        match self {
            Known::PartOfABar(_, part) => Some(*part),
            Known::OfficialClose { .. } => None,
        }
    }
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Anchor {
    Open,
    Level(f64),
    Close,
}

pub struct WhereItFills {
    pub bar_number: usize,
    pub anchor: Anchor,
}

// A bar is of the session type of its start.
#[derive(Clone, Copy, PartialEq, Debug)]
pub enum SessionOfABar {
    OfType(usize),
    Closed,
}

pub fn session_of_the_bar_from(sessions: &Sessions, start: i64) -> SessionOfABar {
    match sessions.type_of(start) {
        Some(session_type) => SessionOfABar::OfType(session_type),
        None => SessionOfABar::Closed,
    }
}

pub fn it_fills_in(fills_in: &FillsIn, session: SessionOfABar) -> bool {
    match session {
        SessionOfABar::OfType(session_type) => fills_in[session_type],
        SessionOfABar::Closed => false,
    }
}

pub fn it_can_fill_at(sessions: &Sessions, fills_in: &FillsIn, start: i64) -> bool {
    it_fills_in(fills_in, session_of_the_bar_from(sessions, start))
}

pub fn it_can_fill_in(bars: &Bars, sessions: &Sessions, fills_in: &FillsIn, bar_number: usize) -> bool {
    it_can_fill_at(sessions, fills_in, bars.starts[bar_number])
}

// So that a level with a floating-point remainder, 94.82000000000001, still meets its price, 94.82.
const BILLIONTH: f64 = 1e-9;

pub fn at_or_below(price: f64, level: f64) -> bool {
    price <= level + level.abs() * BILLIONTH
}

pub fn at_or_above(price: f64, level: f64) -> bool {
    price >= level - level.abs() * BILLIONTH
}

pub fn at_or_beyond(price: f64, level: f64, waits_for_it_to_come_down: bool) -> bool {
    if waits_for_it_to_come_down { at_or_below(price, level) } else { at_or_above(price, level) }
}

// `at`: the level the price must reach; `price`: what the order fills at.
#[derive(Clone, Copy, Debug)]
pub struct Trigger {
    pub at: f64,
    pub comes_down: bool,
    pub price: f64,
    pub fills_at_its_open: bool,
}

fn gone_through_by(level: Level, penetration: f64) -> f64 {
    if !level.behind_others {
        level.price
    } else if level.comes_down {
        level.price - penetration
    } else {
        level.price + penetration
    }
}

pub fn trigger_from(level: Level, penetration: f64, fills_at_its_open: bool) -> Trigger {
    Trigger { at: gone_through_by(level, penetration), comes_down: level.comes_down, price: level.price, fills_at_its_open }
}

impl Trigger {
    pub fn fills_at(&self, price: f64) -> bool {
        at_or_beyond(price, self.at, self.comes_down)
    }
}

pub fn penetration_for(level: Level, order: &OrderDetails, bar: Bar, models: &BrokerModels) -> f64 {
    if !level.behind_others {
        return 0.0;
    }
    models.penetration.penetration(&LimitInBar { order: *order, limit: level.price, bar, tick: models.tick_at(level.price) })
}

pub fn trigger_in(level: Level, order: &OrderDetails, bar: Bar, models: &BrokerModels) -> Trigger {
    trigger_from(level, penetration_for(level, order, bar, models), it_fills_at_its_open(level, order, bar, models))
}

// At or beyond the order's level gone through by the penetration, which is asked of that price alone, and only of a
// price that reaches the order's own price.
fn it_fills_at_a_price_made_alone(price: f64, alone: Bar, level: Level, order: &OrderDetails, models: &BrokerModels) -> bool {
    at_or_beyond(price, level.price, level.comes_down) && at_or_beyond(price, gone_through_by(level, penetration_for(level, order, alone, models)), level.comes_down)
}

fn it_fills_at_its_open(level: Level, order: &OrderDetails, bar: Bar, models: &BrokerModels) -> bool {
    it_fills_at_a_price_made_alone(bar.prices.open, bar.at_its_open(), level, order, models)
}

// An auction fills the orders that wait at the market and those in the book at their limit. A stop is in no book: it
// is set off by the trades of a bar.
pub fn it_takes_part_in_an_auction(level: Option<Level>) -> bool {
    match level {
        None => true,
        Some(level) => level.behind_others,
    }
}

// An order meets only prices made after the broker had it.

// The price an order gets at a price made alone, or none: the first price of `bar` where `at_the_open`, otherwise the
// official close that `bar`, a session, ends with. The bars' price, before costs.
pub fn price_made_alone(bar: Bar, at_the_open: bool, order: &OrderDetails, level: Option<Level>, models: &BrokerModels) -> Option<(f64, Anchor)> {
    let (price, alone, anchor) = if at_the_open { (bar.prices.open, bar.at_its_open(), Anchor::Open) } else { (bar.prices.close, bar.at_its_close(), Anchor::Close) };
    match level {
        None => Some((price, anchor)),
        Some(level) if it_fills_at_a_price_made_alone(price, alone, level, order, models) => Some((price, anchor)),
        Some(_) => None,
    }
}

// The price an order gets at a bar's other prices, or none.
pub fn price_at_its_other_prices(bar: Bar, order: &OrderDetails, level: Option<Level>, models: &BrokerModels) -> Option<(f64, Anchor)> {
    let prices = bar.prices;
    let Some(level) = level else {
        return Some((prices.close, Anchor::Close));
    };
    let at = gone_through_by(level, penetration_for(level, order, bar, models));
    let furthest = if level.comes_down { prices.low } else { prices.high };
    if !at_or_beyond(furthest, at, level.comes_down) {
        return None;
    }
    if level.behind_others && !models.fill_probability.fills(&LimitInBar { order: *order, limit: level.price, bar, tick: models.tick_at(level.price) }) {
        return None;
    }
    Some((level.price, Anchor::Level(at)))
}

pub fn fill_in_bar(bars: &Bars, bar_number: usize, order: &OrderDetails, level: Option<Level>, models: &BrokerModels) -> Option<WhereItFills> {
    let bar = bars.bar(bar_number);
    if let Some((_, anchor)) = price_made_alone(bar, true, order, level, models) {
        return Some(WhereItFills { bar_number, anchor });
    }
    let (_, anchor) = price_at_its_other_prices(bar, order, level, models)?;
    Some(WhereItFills { bar_number, anchor })
}

#[cfg(test)]
#[path = "../../tests/dokimos/broker/fills.rs"]
mod tests;

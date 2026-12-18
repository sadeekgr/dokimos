use crate::broker::ways::questions::{Level, LimitInBar, Bar, OrderDetails};
use crate::broker::ways::BrokerWays;
use crate::information::point_in_time_index::rows_known_by;

// How much an order trades: a sum of money, a number of units, or every unit held. A sum or a number above nought
// buys, below nought sells.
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

// The bars of one security a broker fills on, by their start. A bar ends at the moment its own column holds, or a
// length after its start. Its open counts at its start, and its close before its end. Its high and its low are stated
// where the dataset states them: a limit or a stop order needs them. Finer bars are those of one bar that could not
// tell.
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

// The prices of one bar.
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

    // Where the dataset states no high or low, they are no number, and no level inside the bar is reached.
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

    // A bar as the broker's ways are told of it.
    pub fn bar(&self, bar_number: usize) -> Bar {
        Bar { start: self.starts[bar_number], end: self.end_of(bar_number), prices: self.prices_of(bar_number), finer: self.finer }
    }

    // The first bar that ends after a moment: the bars before it are those that end at or before the moment, counted
    // by halving, since the ends rise from one bar to the next.
    pub fn first_that_ends_after(&self, moment: i64) -> usize {
        match self.ends {
            Some(ends) => rows_known_by(ends, moment),
            None => rows_known_by(self.starts, moment - self.length),
        }
    }
}

// The sessions a dataset states, one row for each day, in the order of their days. A moment's type is pre-market,
// regular or after-hours, in that order; outside every session's hours it has none.
pub struct Sessions<'a> {
    pub pre_market_starts: &'a [i64],
    pub session_starts: &'a [i64],
    pub session_ends: &'a [i64],
    pub after_hours_ends: &'a [i64],
}

pub const PRE_MARKET: usize = 0;
pub const REGULAR: usize = 1;
pub const AFTER_HOURS: usize = 2;

impl Sessions<'_> {
    pub fn type_of(&self, moment: i64) -> Option<usize> {
        let days_begun = rows_known_by(self.pre_market_starts, moment);
        if days_begun == 0 {
            return None;
        }
        let day = days_begun - 1;
        if moment < self.session_starts[day] {
            Some(PRE_MARKET)
        } else if moment < self.session_ends[day] {
            Some(REGULAR)
        } else if moment < self.after_hours_ends[day] {
            Some(AFTER_HOURS)
        } else {
            None
        }
    }
}

// How long an order waits: until it is cancelled, for the bars that start before a moment, for a number of the bars it
// can fill in, or until the end of the day the broker has it in, which is found as it is placed (engine/run.rs).
#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Expiry {
    WhenCancelled,
    BarsStartingBefore(i64),
    AfterBars(usize),
    AtTheEndOfTheDay,
}

// Where in its bar a fill was made: at the open, as the price reached a level inside the bar, or at the close.
#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Anchor {
    Open,
    Level(f64),
    Close,
}

pub struct Fill {
    pub moment: i64,
    pub at_the_open: bool,
    pub price: f64,
    pub bar_number: usize,
    pub anchor: Anchor,
}

// Whether a bar lets an order of a type fill: a bar is of the session type of its start. With no sessions stated, every
// bar does.
pub fn it_can_fill_in(bars: &Bars, sessions: Option<&Sessions>, types_that_fill: &[bool; 3], bar_number: usize) -> bool {
    match sessions {
        Some(sessions) => match sessions.type_of(bars.starts[bar_number]) {
            Some(session_type) => types_that_fill[session_type],
            None => false,
        },
        None => true,
    }
}

// A price and a level are compared allowing a billionth of the level, so that a level worked out with a floating-point
// remainder still meets the price it stands for: 94.82000000000001 meets 94.82 (§13, lessons; §26.2, rule 7). No tick
// of any market is near so small.
const BILLIONTH: f64 = 1e-9;

pub fn at_or_below(price: f64, level: f64) -> bool {
    price <= level + level.abs() * BILLIONTH
}

pub fn at_or_above(price: f64, level: f64) -> bool {
    price >= level - level.abs() * BILLIONTH
}

// Whether a price is at a level or beyond it, on the side an order waits for: a buy limit and a sell stop wait for the
// price to come down to their level, a sell limit and a buy stop for it to rise to it.
pub fn at_or_beyond(price: f64, level: f64, waits_for_it_to_come_down: bool) -> bool {
    if waits_for_it_to_come_down { at_or_below(price, level) } else { at_or_above(price, level) }
}

// Where an order reacts in one bar, from the level its type says it waits for: the level the price must reach inside
// the bar, the side it waits on, the price it fills at there, and whether the bar's open fills it. An order that waits
// behind the orders already at its price must be gone through by the penetration, at the open as inside the bar: a bare
// touch may not fill, since those orders fill first (§7.6, D74).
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
    // Whether a price the bars show inside or at the end of a bar fills the order: at or beyond the level the penetration
    // sets.
    pub fn fills_at(&self, price: f64) -> bool {
        at_or_beyond(price, self.at, self.comes_down)
    }
}

// The penetration of an order that waits behind others, asked of the broker's ways for the bar; nought for one that
// does not.
pub fn penetration_for(level: Level, order: &OrderDetails, bar: Bar, ways: &BrokerWays) -> f64 {
    if !level.behind_others {
        return 0.0;
    }
    ways.penetration.penetration(&LimitInBar { order: *order, limit: level.price, bar, tick: ways.tick_at(level.price) })
}

// Where an order reacts in a bar, its penetration asked of the broker's ways: for the inside of the bar with the whole
// bar, and for its open with the bar told that open alone, since the rest comes after it (§26.2, rule 2). A penetration
// is nought or more, so an open that does not reach the order's own price fills nothing whatever it is: only an open
// that does is asked about.
pub fn trigger_in(level: Level, order: &OrderDetails, bar: Bar, ways: &BrokerWays) -> Trigger {
    let open = bar.prices.open;
    let fills_at_its_open = at_or_beyond(open, level.price, level.comes_down)
        && at_or_beyond(open, gone_through_by(level, penetration_for(level, order, bar.at_its_open(), ways)), level.comes_down);
    trigger_from(level, penetration_for(level, order, bar, ways), fills_at_its_open)
}

fn at_the_open(bar_number: usize, start: i64, open: f64) -> Fill {
    Fill { moment: start, at_the_open: true, price: open, bar_number, anchor: Anchor::Open }
}

fn at_the_close(bar_number: usize, end: i64, close: f64) -> Fill {
    Fill { moment: end, at_the_open: false, price: close, bar_number, anchor: Anchor::Close }
}

// Where an order fills in one bar it is active in, given the level its type says it waits for, asked once as it is
// placed. One that waits for none, at the market, fills at the open where it is active from the bar's start, at the
// close where the broker had it inside the bar. One that waits for a level fills at the open where the bar opens at it
// or beyond it, otherwise at its own price where the bar's range reaches the level, recorded at the bar's close;
// received inside the bar, only the close counts. The price is the one the bars show: costs are the broker's, at the
// fill.
pub fn fill_in_bar(bars: &Bars, bar_number: usize, order: &OrderDetails, level: Option<Level>, from_its_start: bool, ways: &BrokerWays) -> Option<Fill> {
    let bar = bars.bar(bar_number);
    let (prices, start, end) = (bar.prices, bar.start, bar.end);
    let Some(level) = level else {
        return Some(if from_its_start { at_the_open(bar_number, start, prices.open) } else { at_the_close(bar_number, end, prices.close) });
    };
    let trigger = trigger_in(level, order, bar, ways);
    if !from_its_start {
        return if trigger.fills_at(prices.close) { Some(at_the_close(bar_number, end, prices.close)) } else { None };
    }
    if trigger.fills_at_its_open {
        return Some(at_the_open(bar_number, start, prices.open));
    }
    let extreme = if trigger.comes_down { prices.low } else { prices.high };
    if at_or_beyond(extreme, trigger.at, trigger.comes_down) {
        return Some(Fill { moment: end, at_the_open: false, price: trigger.price, bar_number, anchor: Anchor::Level(trigger.at) });
    }
    None
}

// Whether an order fills where a bar reaches it: at the open or the close it does, and so does one that waits behind no
// other at its level; one that waits behind others, whose level the bar reaches inside it, fills there where the
// broker's ways say so (fill probability).
fn it_fills_there(bars: &Bars, bar_number: usize, order: &OrderDetails, level: Option<Level>, fill: &Fill, ways: &BrokerWays) -> bool {
    match (fill.anchor, level) {
        (Anchor::Level(_), Some(level)) if level.behind_others => {
            ways.fill_probability.fills(&LimitInBar { order: *order, limit: level.price, bar: bars.bar(bar_number), tick: ways.tick_at(level.price) })
        }
        _ => true,
    }
}

// Whether an order the broker has from a bar's start fills at the bar's first price, given the bar as it is known at
// its start: one at the market does, and one that waits for a level does where the bar opens at it or beyond it.
pub fn fill_at_the_open_of(bar_number: usize, at_its_open: &Bar, order: &OrderDetails, level: Option<Level>, ways: &BrokerWays) -> Option<Fill> {
    if order.received_at > at_its_open.start {
        return None;
    }
    let Some(level) = level else {
        return Some(at_the_open(bar_number, at_its_open.start, at_its_open.prices.open));
    };
    // A penetration is nought or more, so an open that does not reach the order's own price fills nothing.
    if !at_or_beyond(at_its_open.prices.open, level.price, level.comes_down) {
        return None;
    }
    if trigger_in(level, order, *at_its_open, ways).fills_at_its_open { Some(at_the_open(bar_number, at_its_open.start, at_its_open.prices.open)) } else { None }
}

// What a look at the bars handed over so far tells of an order: where it fills; the moment it lapses; or that it still
// waits, with the bar to look at next and the bars it has been active in so far.
pub enum Looked {
    Fills(Fill),
    Lapses(i64),
    Waits { next_bar: usize, active_in: usize },
}

// Where an order fills among the bars handed over so far, looked at from where the look before stopped: in the first
// bar it is active in that lets it fill and reaches it, among the bars of a session type its type fills in, before it
// expires or is cancelled. Where a bar it is handed starts at or after its expiry or its cancelling, it lapses then;
// where it has waited for the bars it waits for, at the end of the last. Where the bars handed over run out, it waits:
// nothing here can say whether more will come. An order until the end of its day comes here with that end found.
#[allow(clippy::too_many_arguments)]
pub fn where_an_order_fills(
    bars: &Bars,
    sessions: Option<&Sessions>,
    types_that_fill: &[bool; 3],
    order: &OrderDetails,
    level: Option<Level>,
    expiry: Expiry,
    cancelled_at: i64,
    ways: &BrokerWays,
    next_bar: usize,
    active_in: usize,
) -> Looked {
    let received = order.received_at;
    let ends_before = match expiry {
        Expiry::BarsStartingBefore(moment) => moment.min(cancelled_at),
        _ => cancelled_at,
    };
    let mut bars_it_was_active_in = active_in;
    // Once the look before went past a bar that ends after the broker had the order, every bar from `next_bar` on does.
    let first = if next_bar > 0 && bars.end_of(next_bar - 1) > received { next_bar } else { next_bar.max(bars.first_that_ends_after(received)) };
    for bar_number in first..bars.starts.len() {
        if bars.starts[bar_number] >= ends_before {
            return Looked::Lapses(ends_before);
        }
        if !it_can_fill_in(bars, sessions, types_that_fill, bar_number) {
            continue;
        }
        if let Some(fill) = fill_in_bar(bars, bar_number, order, level, received <= bars.starts[bar_number], ways)
            && it_fills_there(bars, bar_number, order, level, &fill, ways)
        {
            return Looked::Fills(fill);
        }
        bars_it_was_active_in += 1;
        if let Expiry::AfterBars(bars_it_waits) = expiry
            && bars_it_was_active_in == bars_it_waits
        {
            return Looked::Lapses(bars.end_of(bar_number));
        }
    }
    Looked::Waits { next_bar: bars.starts.len(), active_in: bars_it_was_active_in }
}

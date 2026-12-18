use crate::broker::fills::{Anchor, BarPrices, at_or_above, at_or_below};

// `known_at`: the moment its table states the price it was made at known. `start` and `end` are its bar's; for a fill
// at an official close, those of the session that close ends.
pub struct TimedFill {
    pub moment: i64,
    pub decided_at: i64,
    pub received_at: i64,
    pub at_the_open: bool,
    pub at_the_official_close: bool,
    pub anchor: Anchor,
    pub start: i64,
    pub end: i64,
    pub known_at: i64,
    pub a_closing_order: bool,
    pub price_shown: f64,
    pub prices: BarPrices,
    pub comes_down: bool,
}

// A fill counts from the moment its table states its price known, or later where its bar waited for an earlier one,
// never sooner. Every price of a bar goes to an order the broker had by the bar's start; an official close, to one it
// had before that close was made. A closing order reaches the broker as its entry fills, and may fill at the very close its
// entry filled at.
pub fn how_it_breaks_the_time_rule(fill: &TimedFill) -> Option<&'static str> {
    if fill.received_at < fill.decided_at {
        return Some("the order reached the broker before it was decided");
    }
    if fill.moment < fill.known_at {
        return Some("a fill written before its table says its price was known");
    }
    if fill.at_the_official_close {
        if fill.a_closing_order && fill.received_at > fill.end {
            return Some("a closing order filled before its entry");
        }
        if !fill.a_closing_order && fill.received_at >= fill.end {
            return Some("a fill at an official close made as or before the order reached the broker");
        }
        return if fill.price_shown != fill.prices.close { Some("a fill at an official close at a price other than that close") } else { None };
    }
    if fill.at_the_open {
        if fill.received_at > fill.start {
            return Some("a fill at an open the order reached the broker after");
        }
        return if fill.price_shown != fill.prices.open { Some("a fill at an open at a price other than the open") } else { None };
    }
    if fill.a_closing_order {
        if fill.received_at > fill.moment {
            return Some("a closing order filled before its entry");
        }
    } else {
        if fill.received_at > fill.start {
            return Some("a fill in a bar that started before the order reached the broker");
        }
        if fill.anchor == Anchor::Close {
            return if fill.price_shown != fill.prices.close { Some("a fill at a close at a price other than the close") } else { None };
        }
    }
    let reached = if fill.comes_down { at_or_below(fill.prices.low, fill.price_shown) } else { at_or_above(fill.prices.high, fill.price_shown) };
    if !reached {
        return Some("a fill at a level its bar never reached");
    }
    None
}

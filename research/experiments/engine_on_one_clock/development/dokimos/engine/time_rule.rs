use crate::broker::fills::{Anchor, BarPrices, at_or_above, at_or_below};

// A fill as the time rule sees it: when it was recorded, when its order was decided and reached the broker, where in
// its bar it came, that bar's start, end and prices, the price the bars show for the fill, whether it is an exit, which
// reaches the broker as its entry fills, and, for a fill at a level, whether its order waited for the price to come
// down to it.
pub struct TimedFill {
    pub moment: i64,
    pub decided_at: i64,
    pub received_at: i64,
    pub at_the_open: bool,
    pub anchor: Anchor,
    pub start: i64,
    pub end: i64,
    pub an_exit: bool,
    pub price_shown: f64,
    pub prices: BarPrices,
    pub comes_down: bool,
}

// How a fill breaks the time rule (D107), or none: checked on every fill, apart from the code that finds it. An order
// reaches the broker no sooner than it is decided, and fills at the first price the broker's data shows at or after
// that moment: the open or the close of its bar, or a level its bar reached, on the side its order waits on. Which
// price an order gets is said by its bar: a bar's open counts at its start; its close, and a level reached inside it,
// before its end. The fill is recorded at the moment its price is known, never before. So an order that reached the
// broker as a bar ended never fills in that bar, one that reached it inside a bar fills there only at its close, and a
// fill at a level comes from an order the broker had as the bar began. An exit reaches the broker as its entry fills:
// it fills no sooner than that, and rules A to C order the two inside one bar (§7.6).
pub fn how_it_breaks_the_time_rule(fill: &TimedFill) -> Option<&'static str> {
    if fill.received_at < fill.decided_at {
        return Some("the order reached the broker before it was decided");
    }
    // An exit reaches the broker as its entry is recorded, and that may be after the start of the bar it fills in: which
    // bars it can fill in is said by its entry's bar (§7.6, rules A to C), not by that moment.
    if fill.an_exit && fill.received_at > fill.moment {
        return Some("an exit filled before its entry");
    }
    if fill.at_the_open {
        if fill.moment < fill.start {
            return Some("a fill at an open recorded before its bar starts");
        }
        if !fill.an_exit && fill.received_at > fill.start {
            return Some("a fill at an open the order reached the broker after");
        }
        return if fill.price_shown != fill.prices.open { Some("a fill at an open at a price other than the open") } else { None };
    }
    if fill.moment < fill.end {
        return Some("a fill inside a bar recorded before its bar ends");
    }
    if fill.an_exit {
        if fill.received_at > fill.moment {
            return Some("an exit filled before its entry");
        }
    } else {
        if fill.received_at >= fill.end {
            return Some("a fill in a bar that ended as or before the order reached the broker");
        }
        if matches!(fill.anchor, Anchor::Level(_)) && fill.received_at > fill.start {
            return Some("a fill at a level inside a bar the order reached the broker during");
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

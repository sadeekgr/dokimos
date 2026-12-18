use crate::broker::ways::questions::{Level, Side};
use crate::broker::ways::Way;

// Order type: the level an order waits for, and whether its fill trades at the market (§7.6; §26.2, rule 8). Each order
// chooses its own type, and the way's parameters are the order's own: a limit's price, a stop's. Where it fills is the
// core's, the same for every type: at the open where the bar opens at its level or beyond it, otherwise at its price
// where the bar reaches its level, recorded at the bar's close; and the core's rules A to C order it against its exits.
pub trait OrderType {
    // The level it waits for, buying or selling; none for an order that takes the first price there is.
    fn level(&self, side: &Side) -> Option<Level>;

    // Whether its fill trades at the market, paying half the spread and the slippage.
    fn trades_at_the_market(&self) -> bool;
}

// An order that names no type is at the market.
pub const DEFAULT: &str = market::Market::NAME;

// Every way of order type, each a file of its own in this folder, as build.rs finds them.
include!(concat!(env!("OUT_DIR"), "/ways_of_order_type.rs"));

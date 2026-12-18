use crate::broker::ways::questions::AtTheMarket;
use crate::broker::ways::Way;

// Slippage: what the market costs beyond the spread, as a share of the price, for an order that trades at the market:
// a market order, or a stop once it fires. A limit pays none, and it is not asked for one.
pub trait Slippage {
    fn slippage(&self, trade: &AtTheMarket) -> f64;
}

// A profile that leaves slippage out takes it by the kind of order, each at nought.
pub const DEFAULT: &str = by_order_kind::ByOrderKind::NAME;

// Every way of slippage, each a file of its own in this folder, as build.rs finds them.
include!(concat!(env!("OUT_DIR"), "/ways_of_slippage.rs"));

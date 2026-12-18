use crate::broker::ways::questions::AtTheMarket;
use crate::broker::ways::Way;

// Spread: half the spread, as a share of the price, for an order that trades at the market. A limit pays none, and it
// is not asked for one.
pub trait Spread {
    fn half_spread(&self, trade: &AtTheMarket) -> f64;
}

// A profile that leaves the spread out takes a fixed one.
pub const DEFAULT: &str = fixed::Fixed::NAME;

// Every way of the spread, each a file of its own in this folder, as build.rs finds them.
include!(concat!(env!("OUT_DIR"), "/ways_of_spread.rs"));

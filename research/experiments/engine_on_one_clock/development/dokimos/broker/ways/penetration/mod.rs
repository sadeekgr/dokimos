use crate::broker::ways::questions::LimitInBar;
use crate::broker::ways::Way;

// Penetration: how far, in price, the price must go through a limit for it to fill in a bar. Asked for each bar a limit
// is checked against: an order's own limit, or the take-profit of a position.
pub trait Penetration {
    fn penetration(&self, limit: &LimitInBar) -> f64;
}

// A profile that leaves penetration out takes one tick (D74).
pub const DEFAULT: &str = ticks::Ticks::NAME;

// Every way of penetration, each a file of its own in this folder, as build.rs finds them.
include!(concat!(env!("OUT_DIR"), "/ways_of_penetration.rs"));

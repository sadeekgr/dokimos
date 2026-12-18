use crate::broker::ways::Way;
use crate::broker::ways::questions::LimitInBar;

// Fill probability: whether a limit whose level a bar reaches inside it, not at its open, fills there, since the orders
// waiting at its price may fill first (§7.6, D74). Asked for limits only, an order's own and the target of a position
// alike.
pub trait FillProbability {
    fn fills(&self, limit: &LimitInBar) -> bool;
}

// A profile that leaves fill probability out lets every such limit fill (D74: off).
pub const DEFAULT: &str = always::Always::NAME;

// Every way of fill probability, each a file of its own in this folder, as build.rs finds them.
include!(concat!(env!("OUT_DIR"), "/ways_of_fill_probability.rs"));

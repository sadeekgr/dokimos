use crate::broker::ways::Way;
use crate::broker::ways::questions::ShortOfCash;

// Not enough cash: what an order trades whose cash cannot pay all it wants. Asked only then; the answer is in the
// order's own terms, a sum or a number of units, from nought to what the cash pays.
pub trait NotEnoughCash {
    fn trades(&self, question: &ShortOfCash) -> f64;
}

// A profile that leaves it out buys what the cash pays for.
pub const DEFAULT: &str = trimmed::Trimmed::NAME;

// Every way of this concept, each a file of its own in this folder, as build.rs finds them.
include!(concat!(env!("OUT_DIR"), "/ways_of_not_enough_cash.rs"));

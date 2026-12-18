use crate::broker::ways::Way;
use crate::broker::ways::questions::Sale;

// Settlement: from what moment the cash of a sale can buy (§26.1). Asked of each sale as it fills.
pub trait Settlement {
    fn settles_at(&self, question: &Sale) -> i64;
}

// A profile that leaves settlement out lets the cash of a sale buy at once.
pub const DEFAULT: &str = at_once::AtOnce::NAME;

// Every way of this concept, each a file of its own in this folder, as build.rs finds them.
include!(concat!(env!("OUT_DIR"), "/ways_of_settlement.rs"));

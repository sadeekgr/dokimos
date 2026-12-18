use crate::registry::{Concept, Way};

// Fees: what a trade of some units at a price is charged. The broker's concept, its question made small.
pub trait Fees {
    fn fee(&self, units: f64, price: f64) -> f64;
}

pub const DEFAULT: &str = by_parts::ByParts::NAME;

// The concept as values are checked against it: what a way of another concept names to hold a way of this one.
pub fn concept() -> Concept {
    Concept::of("fees", DEFAULT, WAYS)
}

include!(concat!(env!("OUT_DIR"), "/ways_of_fees.rs"));

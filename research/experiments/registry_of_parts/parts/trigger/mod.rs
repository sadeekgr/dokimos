use crate::registry::{Concept, Way};

// A trigger, as a strategy part: whether it fires, given the value of each input now.
pub trait Trigger {
    fn fires(&self, inputs: &[(&str, f64)]) -> bool;
}

// The value of an input by its name, no number where there is none.
pub fn value_of(inputs: &[(&str, f64)], name: &str) -> f64 {
    for (input, value) in inputs {
        if *input == name {
            return *value;
        }
    }
    f64::NAN
}

pub const DEFAULT: &str = threshold::Threshold::NAME;

pub fn concept() -> Concept {
    Concept::of("trigger", DEFAULT, WAYS)
}

include!(concat!(env!("OUT_DIR"), "/ways_of_trigger.rs"));

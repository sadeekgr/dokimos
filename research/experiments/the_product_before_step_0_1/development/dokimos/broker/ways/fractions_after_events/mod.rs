use crate::broker::ways::Way;
use crate::broker::ways::questions::FractionLeft;

// Fractions after events: whether a fraction of a unit that an event leaves in an account is kept. Asked of each such
// fraction. Paying it out is no part of the engine yet: a fraction not kept stops the run, saying so.
pub trait FractionsAfterEvents {
    fn kept(&self, question: &FractionLeft) -> bool;
}

// A profile that leaves it out keeps the fraction.
pub const DEFAULT: &str = kept::Kept::NAME;

// Every way of this concept, each a file of its own in this folder, as build.rs finds them.
include!(concat!(env!("OUT_DIR"), "/ways_of_fractions_after_events.rs"));

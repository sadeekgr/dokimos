use crate::broker::models::Model;
use crate::broker::models::questions::FractionLeft;

// Only keeping is built: a fraction not kept stops the run, saying so.
pub trait FractionsAfterEvents {
    fn kept(&self, question: &FractionLeft) -> bool;
}

pub const DEFAULT: &str = kept::Kept::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_fractions_after_events.rs"));

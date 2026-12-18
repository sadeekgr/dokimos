use crate::broker::models::Model;
use crate::broker::models::questions::BothSides;

pub trait HeldAndShortTogether {
    fn it_is_allowed(&self, of: &BothSides) -> bool;
}

pub const DEFAULT: &str = never::Never::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_held_and_short_together.rs"));

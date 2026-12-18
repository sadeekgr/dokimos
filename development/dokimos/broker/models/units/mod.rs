use crate::broker::thousandths::Thousandths;
use crate::broker::models::questions::{UnitsTraded, UnitsWanted};
use crate::broker::models::Model;

pub trait Units {
    fn units_traded(&self, wanted: &UnitsWanted) -> UnitsTraded;

    // The finest step an order may trade in, and a lot an event leaves with a part of a step: a thousandth at the least.
    fn finest_step(&self) -> Thousandths;
}

pub const DEFAULT: &str = whole::Whole::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_units.rs"));

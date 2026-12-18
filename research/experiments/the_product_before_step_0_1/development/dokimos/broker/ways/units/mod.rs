use crate::broker::ways::questions::{UnitsTraded, UnitsWanted};
use crate::broker::ways::Way;

// Units: how many units trade of those wanted, at a fill.
pub trait Units {
    fn units_traded(&self, wanted: &UnitsWanted) -> UnitsTraded;
}

// A profile that leaves units out trades whole ones.
pub const DEFAULT: &str = whole::Whole::NAME;

// Every way of units, each a file of its own in this folder, as build.rs finds them.
include!(concat!(env!("OUT_DIR"), "/ways_of_units.rs"));

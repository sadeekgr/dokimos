use super::Units;
use crate::broker::ways::questions::{UnitsTraded, UnitsWanted};
use crate::broker::ways::{Parameter, Values, Way};

// A whole number of units, rounded down.
pub struct Whole;

impl Way for Whole {
    const NAME: &'static str = "whole";
    const PARAMETERS: &'static [Parameter] = &[];

    fn built(_values: &Values) -> Whole {
        Whole
    }
}

impl Units for Whole {
    fn units_traded(&self, wanted: &UnitsWanted) -> UnitsTraded {
        UnitsTraded { units: wanted.wanted.floor(), as_wanted: false }
    }
}

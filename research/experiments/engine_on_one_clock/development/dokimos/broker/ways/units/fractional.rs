use super::Units;
use crate::broker::ways::questions::{UnitsTraded, UnitsWanted};
use crate::broker::ways::{Parameter, Values, Way};

// The units wanted, as they are.
pub struct Fractional;

impl Way for Fractional {
    const NAME: &'static str = "fractional";
    const PARAMETERS: &'static [Parameter] = &[];

    fn built(_values: &Values) -> Fractional {
        Fractional
    }
}

impl Units for Fractional {
    fn units_traded(&self, wanted: &UnitsWanted) -> UnitsTraded {
        UnitsTraded { units: wanted.wanted, as_wanted: true }
    }
}

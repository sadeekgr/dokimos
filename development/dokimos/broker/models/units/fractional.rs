use super::Units;
use crate::broker::thousandths::{ONE_THOUSANDTH, Thousandths};
use crate::broker::models::questions::{UnitsTraded, UnitsWanted};
use crate::broker::models::{Setting, Values, Model};

pub struct Fractional;

impl Model for Fractional {
    const NAME: &'static str = "fractional";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> Fractional {
        Fractional
    }
}

impl Units for Fractional {
    fn units_traded(&self, wanted: &UnitsWanted) -> UnitsTraded {
        UnitsTraded { units: wanted.wanted, as_wanted: true }
    }

    fn finest_step(&self) -> Thousandths {
        ONE_THOUSANDTH
    }
}

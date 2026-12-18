use super::Units;
use crate::broker::thousandths::{ONE_UNIT, Thousandths};
use crate::broker::models::questions::{UnitsTraded, UnitsWanted};
use crate::broker::models::{Setting, Values, Model};

pub struct Whole;

impl Model for Whole {
    const NAME: &'static str = "whole";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> Whole {
        Whole
    }
}

impl Units for Whole {
    fn units_traded(&self, wanted: &UnitsWanted) -> UnitsTraded {
        UnitsTraded { units: wanted.wanted.floor(), as_wanted: false }
    }

    fn finest_step(&self) -> Thousandths {
        ONE_UNIT
    }
}

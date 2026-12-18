use super::CashInterest;
use crate::broker::models::questions::CashEarning;
use crate::broker::models::{Setting, Values, Model};

pub struct Nothing;

impl Model for Nothing {
    const NAME: &'static str = "nothing";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> Nothing {
        Nothing
    }
}

impl CashInterest for Nothing {
    fn rate_paid(&self, _earning: &CashEarning) -> f64 {
        0.0
    }
}

use super::LoanInterest;
use crate::broker::models::questions::LoanCosting;
use crate::broker::models::{Setting, Values, Model};

pub struct Nothing;

impl Model for Nothing {
    const NAME: &'static str = "nothing";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> Nothing {
        Nothing
    }
}

impl LoanInterest for Nothing {
    fn rate_charged(&self, _costing: &LoanCosting) -> f64 {
        0.0
    }

    fn counts_from_the_run_s_rate(&self) -> bool {
        false
    }
}

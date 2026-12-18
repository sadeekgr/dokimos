use super::LoanInterest;
use crate::broker::models::questions::LoanCosting;
use crate::broker::models::{Setting, Values, Model};

pub struct AtTheRate {
    added_percentage_a_year: f64,
}

impl Model for AtTheRate {
    const NAME: &'static str = "at_the_rate";
    const SETTINGS: &'static [Setting] = &[Setting::percentage("added_percentage_a_year", 0.0, "% a year added by the broker")];

    fn built(values: &Values) -> AtTheRate {
        AtTheRate { added_percentage_a_year: values.number("added_percentage_a_year") }
    }
}

impl LoanInterest for AtTheRate {
    fn rate_charged(&self, costing: &LoanCosting) -> f64 {
        (costing.rate + self.added_percentage_a_year / 100.0).max(0.0)
    }

    fn counts_from_the_run_s_rate(&self) -> bool {
        true
    }
}

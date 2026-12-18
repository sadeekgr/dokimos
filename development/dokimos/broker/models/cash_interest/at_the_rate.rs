use super::CashInterest;
use crate::broker::models::questions::CashEarning;
use crate::broker::models::{Setting, Values, Model};

pub struct AtTheRate {
    kept_percentage_a_year: f64,
}

impl Model for AtTheRate {
    const NAME: &'static str = "at_the_rate";
    const SETTINGS: &'static [Setting] = &[Setting::percentage("kept_percentage_a_year", 0.0, "% a year kept by the broker")];

    fn built(values: &Values) -> AtTheRate {
        AtTheRate { kept_percentage_a_year: values.number("kept_percentage_a_year") }
    }
}

impl CashInterest for AtTheRate {
    fn rate_paid(&self, earning: &CashEarning) -> f64 {
        (earning.rate - self.kept_percentage_a_year / 100.0).max(0.0)
    }
}

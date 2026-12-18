use super::BorrowFee;
use crate::broker::models::questions::ShortHeld;
use crate::broker::models::{Setting, Values, Model};

pub struct Fixed {
    percentage_a_year: f64,
}

impl Model for Fixed {
    const NAME: &'static str = "fixed";
    const SETTINGS: &'static [Setting] = &[Setting::percentage("percentage_a_year", 0.0, "% a year of the worth of what is short")];

    fn built(values: &Values) -> Fixed {
        Fixed { percentage_a_year: values.number("percentage_a_year") }
    }
}

impl BorrowFee for Fixed {
    fn rate_charged(&self, _short: &ShortHeld) -> f64 {
        self.percentage_a_year / 100.0
    }

    fn it_ever_charges(&self) -> bool {
        self.percentage_a_year > 0.0
    }
}

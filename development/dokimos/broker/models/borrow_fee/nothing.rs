use super::BorrowFee;
use crate::broker::models::questions::ShortHeld;
use crate::broker::models::{Setting, Values, Model};

pub struct Nothing;

impl Model for Nothing {
    const NAME: &'static str = "nothing";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> Nothing {
        Nothing
    }
}

impl BorrowFee for Nothing {
    fn rate_charged(&self, _short: &ShortHeld) -> f64 {
        0.0
    }

    fn it_ever_charges(&self) -> bool {
        false
    }
}

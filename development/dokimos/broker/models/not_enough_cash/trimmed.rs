use super::NotEnoughCash;
use crate::broker::models::questions::ShortOfCash;
use crate::broker::models::{Setting, Values, Model};

pub struct Trimmed;

impl Model for Trimmed {
    const NAME: &'static str = "trimmed";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> Trimmed {
        Trimmed
    }
}

impl NotEnoughCash for Trimmed {
    fn trades(&self, short: &ShortOfCash) -> f64 {
        short.can_carry
    }
}

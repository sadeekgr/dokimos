use super::NotEnoughCash;
use crate::broker::models::questions::ShortOfCash;
use crate::broker::models::{Setting, Values, Model};

pub struct Refused;

impl Model for Refused {
    const NAME: &'static str = "refused";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> Refused {
        Refused
    }
}

impl NotEnoughCash for Refused {
    fn trades(&self, _short: &ShortOfCash) -> f64 {
        0.0
    }
}

use super::EventCash;
use crate::broker::models::questions::CashFromEvent;
use crate::broker::models::{Setting, Values, Model};

pub struct AsTheDayStarts;

impl Model for AsTheDayStarts {
    const NAME: &'static str = "as_the_day_starts";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> AsTheDayStarts {
        AsTheDayStarts
    }
}

impl EventCash for AsTheDayStarts {
    fn paid_at(&self, cash: &CashFromEvent) -> i64 {
        cash.takes_effect.max(cash.known_from)
    }
}

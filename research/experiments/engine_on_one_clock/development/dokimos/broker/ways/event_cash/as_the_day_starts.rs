use super::EventCash;
use crate::broker::ways::questions::CashFromEvent;
use crate::broker::ways::{Parameter, Values, Way};

// As the event's day starts, once it is known: as a total-return index counts a dividend, put back in on its ex-date.
pub struct AsTheDayStarts;

impl Way for AsTheDayStarts {
    const NAME: &'static str = "as_the_day_starts";
    const PARAMETERS: &'static [Parameter] = &[];

    fn built(_values: &Values) -> AsTheDayStarts {
        AsTheDayStarts
    }
}

impl EventCash for AsTheDayStarts {
    fn paid_at(&self, cash: &CashFromEvent) -> i64 {
        cash.takes_effect.max(cash.known_from)
    }
}

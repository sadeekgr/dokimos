use super::OrderType;
use crate::broker::models::questions::{Level, Side};
use crate::broker::models::{Setting, Values, Model};

pub struct Market;

impl Model for Market {
    const NAME: &'static str = "market";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> Market {
        Market
    }
}

impl OrderType for Market {
    fn level(&self, _side: &Side) -> Option<Level> {
        None
    }

    fn trades_at_the_market(&self) -> bool {
        true
    }
}

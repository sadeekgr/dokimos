use super::OrdersWhenUnitsChange;
use crate::broker::models::questions::WaitingOrder;
use crate::broker::models::{Setting, Values, Model};

pub struct Cancelled;

impl Model for Cancelled {
    const NAME: &'static str = "cancelled";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> Cancelled {
        Cancelled
    }
}

impl OrdersWhenUnitsChange for Cancelled {
    fn kept(&self, _question: &WaitingOrder) -> bool {
        false
    }
}

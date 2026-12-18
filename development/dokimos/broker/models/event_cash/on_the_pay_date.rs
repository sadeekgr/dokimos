use super::EventCash;
use crate::broker::models::questions::CashFromEvent;
use crate::broker::models::{Setting, Values, Model};

pub struct OnThePayDate;

impl Model for OnThePayDate {
    const NAME: &'static str = "on_the_pay_date";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> OnThePayDate {
        OnThePayDate
    }
}

impl EventCash for OnThePayDate {
    fn paid_at(&self, cash: &CashFromEvent) -> i64 {
        match cash.pay_date {
            Some(pay_date) => pay_date.max(cash.takes_effect).max(cash.known_from),
            None => cash.takes_effect.max(cash.known_from),
        }
    }
}

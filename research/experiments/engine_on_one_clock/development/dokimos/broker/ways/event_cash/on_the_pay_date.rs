use super::EventCash;
use crate::broker::ways::questions::CashFromEvent;
use crate::broker::ways::{Parameter, Values, Way};

// As its pay date starts, as brokers pay it, and not before the event is known. Where the record states no pay date,
// as the event's day starts, once it is known: the engine lists each such payment.
pub struct OnThePayDate;

impl Way for OnThePayDate {
    const NAME: &'static str = "on_the_pay_date";
    const PARAMETERS: &'static [Parameter] = &[];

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

use crate::broker::models::Model;
use crate::broker::models::questions::CashFromEvent;

// Never before the event takes effect, nor before it is known.
pub trait EventCash {
    fn paid_at(&self, question: &CashFromEvent) -> i64;
}

// As brokers pay.
pub const DEFAULT: &str = on_the_pay_date::OnThePayDate::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_event_cash.rs"));

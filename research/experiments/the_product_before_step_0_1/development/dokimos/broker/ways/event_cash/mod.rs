use crate::broker::ways::Way;
use crate::broker::ways::questions::CashFromEvent;

// Event cash: the moment the cash an event pays reaches the account: a dividend, an exit's cash, a spin-off paid in cash
// (§26.2, rule 11). Owed from the moment the event takes effect, it counts in the account's worth until then. The
// answer is never before the event takes effect, nor before it is known.
pub trait EventCash {
    fn paid_at(&self, question: &CashFromEvent) -> i64;
}

// A profile that leaves it out pays on the pay date, as brokers pay.
pub const DEFAULT: &str = on_the_pay_date::OnThePayDate::NAME;

// Every way of this concept, each a file of its own in this folder, as build.rs finds them.
include!(concat!(env!("OUT_DIR"), "/ways_of_event_cash.rs"));

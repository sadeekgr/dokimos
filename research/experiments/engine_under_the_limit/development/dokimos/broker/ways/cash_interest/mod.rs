use crate::broker::ways::Way;
use crate::broker::ways::questions::CashEarning;

// Cash interest: the rate, a share a year, the broker pays on the account's cash over a stretch of time, given the rate
// the run states as in effect then (§7.6: cash interest at the T-bill rate). The engine pays it as each session's day
// starts, on the cash then, for the time since it last paid, a year's rate spread over 360 days (actual/360, as
// interest on dollars is counted). The answer is a number, nought or more.
pub trait CashInterest {
    fn rate_paid(&self, question: &CashEarning) -> f64;
}

// A profile that leaves it out is paid the rate in effect.
pub const DEFAULT: &str = at_the_rate::AtTheRate::NAME;

// Every way of this concept, each a file of its own in this folder, as build.rs finds them.
include!(concat!(env!("OUT_DIR"), "/ways_of_cash_interest.rs"));

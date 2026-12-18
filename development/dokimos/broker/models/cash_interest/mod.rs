use crate::broker::models::Model;
use crate::broker::models::questions::CashEarning;

// A part a year, nought or more: 0.05 for 5%.
pub trait CashInterest {
    fn rate_paid(&self, question: &CashEarning) -> f64;
}

pub const DEFAULT: &str = at_the_rate::AtTheRate::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_cash_interest.rs"));

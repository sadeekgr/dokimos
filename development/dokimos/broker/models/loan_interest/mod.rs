use crate::broker::models::Model;
use crate::broker::models::questions::LoanCosting;

// A part a year, nought or more: 0.06 for 6%.
pub trait LoanInterest {
    fn rate_charged(&self, question: &LoanCosting) -> f64;

    fn counts_from_the_run_s_rate(&self) -> bool;
}

pub const DEFAULT: &str = at_the_rate::AtTheRate::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_loan_interest.rs"));

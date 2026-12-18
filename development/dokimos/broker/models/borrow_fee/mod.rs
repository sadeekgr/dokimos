use crate::broker::models::Model;
use crate::broker::models::questions::ShortHeld;

// A part a year of the worth of what is short, nought or more: 0.03 for 3%.
pub trait BorrowFee {
    fn rate_charged(&self, short: &ShortHeld) -> f64;

    fn it_ever_charges(&self) -> bool;
}

pub const DEFAULT: &str = nothing::Nothing::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_borrow_fee.rs"));

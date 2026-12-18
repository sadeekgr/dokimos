use crate::broker::models::Model;
use crate::broker::models::questions::ShortOfCash;

// In units, from nought to `can_carry`.
pub trait NotEnoughCash {
    fn trades(&self, question: &ShortOfCash) -> f64;
}

pub const DEFAULT: &str = refused::Refused::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_not_enough_cash.rs"));

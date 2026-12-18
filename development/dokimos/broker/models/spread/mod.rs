use crate::broker::models::questions::AtTheMarket;
use crate::broker::models::Model;

// A part of the price: 0.0001 for a hundredth of a percent.
pub trait Spread {
    fn half_spread(&self, trade: &AtTheMarket) -> f64;
}

pub const DEFAULT: &str = fixed::Fixed::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_spread.rs"));

use crate::broker::models::questions::AtTheMarket;
use crate::broker::models::Model;

// A part of the price, beyond the spread: 0.0002 for two hundredths of a percent.
pub trait Slippage {
    fn slippage(&self, trade: &AtTheMarket) -> f64;
}

pub const DEFAULT: &str = by_order_kind::ByOrderKind::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_slippage.rs"));

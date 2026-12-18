use crate::broker::models::questions::{Level, Side};
use crate::broker::models::Model;

pub trait OrderType {
    fn level(&self, side: &Side) -> Option<Level>;

    fn trades_at_the_market(&self) -> bool;
}

pub const DEFAULT: &str = market::Market::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_order_type.rs"));

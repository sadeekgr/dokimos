use crate::broker::models::questions::SentOrder;
use crate::broker::models::Model;

// Not asked of closing orders: they are placed as their order fills.
pub trait Latency {
    fn received_at(&self, sent: &SentOrder) -> i64;
}

pub const DEFAULT: &str = fixed::Fixed::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_latency.rs"));

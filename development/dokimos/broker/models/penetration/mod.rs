use crate::broker::models::questions::LimitInBar;
use crate::broker::models::Model;

// In price.
pub trait Penetration {
    fn penetration(&self, limit: &LimitInBar) -> f64;
}

pub const DEFAULT: &str = ticks::Ticks::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_penetration.rs"));

#[cfg(test)]
#[path = "../../../../tests/dokimos/broker/models/penetration/mod.rs"]
mod tests;

use crate::broker::models::Model;
use crate::broker::models::questions::LimitInBar;

// Asked only where a bar reaches the limit after its open: the orders waiting at its price may fill first.
pub trait FillProbability {
    fn fills(&self, limit: &LimitInBar) -> bool;
}

pub const DEFAULT: &str = always::Always::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_fill_probability.rs"));

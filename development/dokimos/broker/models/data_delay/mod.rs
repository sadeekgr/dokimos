use crate::broker::models::Model;
use crate::broker::models::questions::DatasetRead;

// In nanoseconds, nought or more.
pub trait DataDelay {
    fn delay_of(&self, dataset: &DatasetRead) -> i64;
}

pub const DEFAULT: &str = fixed::Fixed::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_data_delay.rs"));

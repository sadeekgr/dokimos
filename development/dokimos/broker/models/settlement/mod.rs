use crate::broker::models::Model;
use crate::broker::models::questions::Sale;

pub trait Settlement {
    fn settles_at(&self, question: &Sale) -> i64;
}

pub const DEFAULT: &str = at_once::AtOnce::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_settlement.rs"));

use crate::broker::models::Model;
use crate::broker::models::questions::ExitWithoutPayout;

// Only stopping is built: a model that does not stop the run stops it anyway, saying so.
pub trait ExitsWithNoPayout {
    fn stops_the_run(&self, question: &ExitWithoutPayout) -> bool;
}

pub const DEFAULT: &str = stop_the_run::StopTheRun::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_exits_with_no_payout.rs"));

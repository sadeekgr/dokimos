use crate::broker::ways::Way;
use crate::broker::ways::questions::ExitWithoutPayout;

// Exits with no payout: whether a holding whose share leaves the market, its dataset stating no payout, stops the run.
// Valuing it otherwise is no part of the engine yet: a holding not stopped on stops the run, saying so.
pub trait ExitsWithNoPayout {
    fn stops_the_run(&self, question: &ExitWithoutPayout) -> bool;
}

// A profile that leaves it out stops the run, naming the share and the moment (§22.3, rule 8).
pub const DEFAULT: &str = stop_the_run::StopTheRun::NAME;

// Every way of this concept, each a file of its own in this folder, as build.rs finds them.
include!(concat!(env!("OUT_DIR"), "/ways_of_exits_with_no_payout.rs"));

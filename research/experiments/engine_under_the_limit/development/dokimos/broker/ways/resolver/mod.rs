use crate::broker::orders::{Exit, OUTCOMES};
use crate::broker::ways::questions::CaseToResolve;
use crate::broker::ways::Way;

// The resolver: the outcome taken, among those a bar that cannot tell allows, once the finer bars have not settled it.
pub trait Resolver {
    fn outcome_taken(&self, case: &CaseToResolve) -> Exit;
}

// Among the outcomes a bar allows, the one worth the least at the bar's close, costs paid, or the one worth the most.
// Each worth is compared with the best so far, in the order nothing, the stop, the target, and only a worth less (or
// more) replaces it: at a tie, the first stays.
pub fn by_its_worth(case: &CaseToResolve, least: bool) -> Exit {
    let mut picked: Option<(Exit, f64)> = None;
    for (place, outcome) in OUTCOMES.iter().enumerate() {
        if !case.possible[place] {
            continue;
        }
        let worth = case.worth[place];
        let better = match picked {
            None => true,
            Some((_, so_far)) if least => worth < so_far,
            Some((_, so_far)) => worth > so_far,
        };
        if better {
            picked = Some((*outcome, worth));
        }
    }
    match picked {
        Some((outcome, _)) => outcome,
        None => Exit::Nothing,
    }
}

// A profile that leaves the resolver out takes the cautious one.
pub const DEFAULT: &str = cautious::Cautious::NAME;

// Every way of the resolver, each a file of its own in this folder, as build.rs finds them.
include!(concat!(env!("OUT_DIR"), "/ways_of_resolver.rs"));

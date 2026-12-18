use crate::broker::orders::{Outcome, OUTCOMES};
use crate::broker::models::questions::CaseToResolve;
use crate::broker::models::Model;

pub trait Resolver {
    fn outcome_taken(&self, case: &CaseToResolve) -> Outcome;
}

pub fn by_its_worth(case: &CaseToResolve, least: bool) -> Outcome {
    let mut picked: Option<(Outcome, f64)> = None;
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
        None => Outcome::Nothing,
    }
}

pub const DEFAULT: &str = cautious::Cautious::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_resolver.rs"));

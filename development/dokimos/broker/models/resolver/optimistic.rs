use super::{Resolver, by_its_worth};
use crate::broker::orders::Outcome;
use crate::broker::models::questions::CaseToResolve;
use crate::broker::models::{Setting, Values, Model};

pub struct Optimistic;

impl Model for Optimistic {
    const NAME: &'static str = "optimistic";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> Optimistic {
        Optimistic
    }
}

impl Resolver for Optimistic {
    fn outcome_taken(&self, case: &CaseToResolve) -> Outcome {
        by_its_worth(case, false)
    }
}

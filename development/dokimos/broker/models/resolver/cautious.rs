use super::{Resolver, by_its_worth};
use crate::broker::orders::Outcome;
use crate::broker::models::questions::CaseToResolve;
use crate::broker::models::{Setting, Values, Model};

pub struct Cautious;

impl Model for Cautious {
    const NAME: &'static str = "cautious";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> Cautious {
        Cautious
    }
}

impl Resolver for Cautious {
    fn outcome_taken(&self, case: &CaseToResolve) -> Outcome {
        by_its_worth(case, true)
    }
}

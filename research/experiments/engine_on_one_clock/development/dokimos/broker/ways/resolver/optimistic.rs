use super::{Resolver, by_its_worth};
use crate::broker::orders::Exit;
use crate::broker::ways::questions::CaseToResolve;
use crate::broker::ways::{Parameter, Values, Way};

// The outcome worth more at the bar's close, costs paid; at a tie, the first of nothing, the stop, the target.
pub struct Optimistic;

impl Way for Optimistic {
    const NAME: &'static str = "optimistic";
    const PARAMETERS: &'static [Parameter] = &[];

    fn built(_values: &Values) -> Optimistic {
        Optimistic
    }
}

impl Resolver for Optimistic {
    fn outcome_taken(&self, case: &CaseToResolve) -> Exit {
        by_its_worth(case, false)
    }
}

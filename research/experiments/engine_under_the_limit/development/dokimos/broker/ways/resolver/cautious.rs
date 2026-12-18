use super::{Resolver, by_its_worth};
use crate::broker::orders::Exit;
use crate::broker::ways::questions::CaseToResolve;
use crate::broker::ways::{Parameter, Values, Way};

// The outcome worth less at the bar's close, costs paid; at a tie, the first of nothing, the stop, the target.
pub struct Cautious;

impl Way for Cautious {
    const NAME: &'static str = "cautious";
    const PARAMETERS: &'static [Parameter] = &[];

    fn built(_values: &Values) -> Cautious {
        Cautious
    }
}

impl Resolver for Cautious {
    fn outcome_taken(&self, case: &CaseToResolve) -> Exit {
        by_its_worth(case, true)
    }
}

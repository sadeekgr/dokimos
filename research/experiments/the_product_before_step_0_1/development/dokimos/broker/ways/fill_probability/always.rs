use super::FillProbability;
use crate::broker::ways::questions::LimitInBar;
use crate::broker::ways::{Parameter, Values, Way};

// Every limit the bar reaches fills.
pub struct Always;

impl Way for Always {
    const NAME: &'static str = "always";
    const PARAMETERS: &'static [Parameter] = &[];

    fn built(_values: &Values) -> Always {
        Always
    }
}

impl FillProbability for Always {
    fn fills(&self, _limit: &LimitInBar) -> bool {
        true
    }
}

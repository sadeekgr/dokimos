use super::FillProbability;
use crate::broker::models::questions::LimitInBar;
use crate::broker::models::{Setting, Values, Model};

pub struct Always;

impl Model for Always {
    const NAME: &'static str = "always";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> Always {
        Always
    }
}

impl FillProbability for Always {
    fn fills(&self, _limit: &LimitInBar) -> bool {
        true
    }
}

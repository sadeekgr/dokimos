use super::HeldAndShortTogether;
use crate::broker::models::questions::BothSides;
use crate::broker::models::{Setting, Values, Model};

pub struct Always;

impl Model for Always {
    const NAME: &'static str = "always";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> Always {
        Always
    }
}

impl HeldAndShortTogether for Always {
    fn it_is_allowed(&self, _of: &BothSides) -> bool {
        true
    }
}

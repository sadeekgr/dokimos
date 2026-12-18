use super::HeldAndShortTogether;
use crate::broker::models::questions::BothSides;
use crate::broker::models::{Setting, Values, Model};

pub struct Never;

impl Model for Never {
    const NAME: &'static str = "never";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> Never {
        Never
    }
}

impl HeldAndShortTogether for Never {
    fn it_is_allowed(&self, _of: &BothSides) -> bool {
        false
    }
}

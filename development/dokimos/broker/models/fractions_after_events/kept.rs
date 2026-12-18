use super::FractionsAfterEvents;
use crate::broker::models::questions::FractionLeft;
use crate::broker::models::{Setting, Values, Model};

pub struct Kept;

impl Model for Kept {
    const NAME: &'static str = "kept";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> Kept {
        Kept
    }
}

impl FractionsAfterEvents for Kept {
    fn kept(&self, _question: &FractionLeft) -> bool {
        true
    }
}

use super::FractionsAfterEvents;
use crate::broker::ways::questions::FractionLeft;
use crate::broker::ways::{Parameter, Values, Way};

// The fraction is held as it is: 7 IBM shares give 1.4 Kyndryl shares from 2021-11-04.
pub struct Kept;

impl Way for Kept {
    const NAME: &'static str = "kept";
    const PARAMETERS: &'static [Parameter] = &[];

    fn built(_values: &Values) -> Kept {
        Kept
    }
}

impl FractionsAfterEvents for Kept {
    fn kept(&self, _question: &FractionLeft) -> bool {
        true
    }
}

use super::NotEnoughCash;
use crate::broker::ways::questions::ShortOfCash;
use crate::broker::ways::{Parameter, Values, Way};

// It buys what the cash pays for (§22.3, rule 5).
pub struct Trimmed;

impl Way for Trimmed {
    const NAME: &'static str = "trimmed";
    const PARAMETERS: &'static [Parameter] = &[];

    fn built(_values: &Values) -> Trimmed {
        Trimmed
    }
}

impl NotEnoughCash for Trimmed {
    fn trades(&self, short: &ShortOfCash) -> f64 {
        short.cash_pays
    }
}

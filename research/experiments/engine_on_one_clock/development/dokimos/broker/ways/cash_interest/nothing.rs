use super::CashInterest;
use crate::broker::ways::questions::CashEarning;
use crate::broker::ways::{Parameter, Values, Way};

// Nothing on cash, as a broker that pays no interest pays.
pub struct Nothing;

impl Way for Nothing {
    const NAME: &'static str = "nothing";
    const PARAMETERS: &'static [Parameter] = &[];

    fn built(_values: &Values) -> Nothing {
        Nothing
    }
}

impl CashInterest for Nothing {
    fn rate_paid(&self, _earning: &CashEarning) -> f64 {
        0.0
    }
}

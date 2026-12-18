use super::CashInterest;
use crate::broker::ways::questions::CashEarning;
use crate::broker::ways::{Parameter, Values, Way};

// The rate in effect, less what the broker keeps (`less`, a share a year), and never below nought.
pub struct AtTheRate {
    less: f64,
}

impl Way for AtTheRate {
    const NAME: &'static str = "at_the_rate";
    const PARAMETERS: &'static [Parameter] = &[Parameter::nought_or_more("less", 0.0)];

    fn built(values: &Values) -> AtTheRate {
        AtTheRate { less: values.number("less") }
    }
}

impl CashInterest for AtTheRate {
    fn rate_paid(&self, earning: &CashEarning) -> f64 {
        (earning.rate - self.less).max(0.0)
    }
}

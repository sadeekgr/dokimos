use super::Spread;
use crate::broker::ways::questions::AtTheMarket;
use crate::broker::ways::{Parameter, Values, Way};

// The same half spread for every trade.
pub struct Fixed {
    half_spread: f64,
}

impl Way for Fixed {
    const NAME: &'static str = "fixed";
    const PARAMETERS: &'static [Parameter] = &[Parameter::nought_or_more("half_spread", 0.0)];

    fn built(values: &Values) -> Fixed {
        Fixed { half_spread: values.number("half_spread") }
    }
}

impl Spread for Fixed {
    fn half_spread(&self, _trade: &AtTheMarket) -> f64 {
        self.half_spread
    }
}

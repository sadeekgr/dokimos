use super::Penetration;
use crate::broker::ways::questions::LimitInBar;
use crate::broker::ways::{Parameter, Values, Way};

// The same distance in price for every limit, in every bar.
pub struct Distance {
    price: f64,
}

impl Way for Distance {
    const NAME: &'static str = "distance";
    const PARAMETERS: &'static [Parameter] = &[Parameter::nought_or_more("price", 0.0)];

    fn built(values: &Values) -> Distance {
        Distance { price: values.number("price") }
    }
}

impl Penetration for Distance {
    fn penetration(&self, _limit: &LimitInBar) -> f64 {
        self.price
    }
}

use super::Spread;
use crate::broker::models::questions::AtTheMarket;
use crate::broker::models::{Setting, Values, Model};

pub struct Fixed {
    half_spread_percentage_of_price: f64,
}

impl Model for Fixed {
    const NAME: &'static str = "fixed";
    const SETTINGS: &'static [Setting] = &[Setting::percentage("half_spread_percentage_of_price", 0.0, "% of the price as half the spread")];

    fn built(values: &Values) -> Fixed {
        Fixed { half_spread_percentage_of_price: values.number("half_spread_percentage_of_price") }
    }
}

impl Spread for Fixed {
    fn half_spread(&self, _trade: &AtTheMarket) -> f64 {
        self.half_spread_percentage_of_price / 100.0
    }
}

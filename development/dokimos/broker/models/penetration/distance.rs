use super::Penetration;
use crate::broker::models::questions::LimitInBar;
use crate::broker::models::{Setting, Values, Model};

pub struct Distance {
    price: f64,
}

impl Model for Distance {
    const NAME: &'static str = "distance";
    const SETTINGS: &'static [Setting] = &[Setting::nought_or_more("price", 0.0, "in price")];

    fn built(values: &Values) -> Distance {
        Distance { price: values.number("price") }
    }
}

impl Penetration for Distance {
    fn penetration(&self, _limit: &LimitInBar) -> f64 {
        self.price
    }
}

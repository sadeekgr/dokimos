use super::OrderType;
use crate::broker::models::questions::{Level, Side};
use crate::broker::models::{Setting, Values, Model};

pub struct Limit {
    price: f64,
}

impl Model for Limit {
    const NAME: &'static str = "limit";
    const SETTINGS: &'static [Setting] = &[Setting::given("price", 100.0, 0.0, f64::INFINITY, "a unit")];

    fn built(values: &Values) -> Limit {
        Limit { price: values.number("price") }
    }
}

impl OrderType for Limit {
    fn level(&self, side: &Side) -> Option<Level> {
        Some(Level { price: self.price, comes_down: side.buying, behind_others: true })
    }

    fn trades_at_the_market(&self) -> bool {
        false
    }
}

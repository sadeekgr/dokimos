use super::OrderType;
use crate::broker::models::questions::{Level, Side};
use crate::broker::models::{Setting, Values, Model};

pub struct Stop {
    price: f64,
}

impl Model for Stop {
    const NAME: &'static str = "stop";
    const SETTINGS: &'static [Setting] = &[Setting::given("price", 100.0, 0.0, f64::INFINITY, "a unit")];

    fn built(values: &Values) -> Stop {
        Stop { price: values.number("price") }
    }
}

impl OrderType for Stop {
    fn level(&self, side: &Side) -> Option<Level> {
        Some(Level { price: self.price, comes_down: !side.buying, behind_others: false })
    }

    fn trades_at_the_market(&self) -> bool {
        true
    }
}

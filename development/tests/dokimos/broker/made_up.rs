use crate::broker::fills::BarPrices;
use crate::broker::orders::{FinerBars, HoldsFinerBars};
use crate::broker::models::questions::Bar;
use crate::broker::models::{BrokerModels, ModelStated, NamedOrderType, Stated, build_order_type};

pub const HOUR: i64 = 3_600_000_000_000;
pub const NO_PENETRATION: (&str, &str, &[(&str, f64)]) = ("penetration", "distance", &[("price", 0.0)]);

pub struct NoFinerBars;

impl HoldsFinerBars for NoFinerBars {
    fn finer_bars(&mut self, _security: usize, _start: i64, _end: i64) -> Option<FinerBars> {
        None
    }
}

pub fn at(hour: i64, minute: i64) -> i64 {
    hour * HOUR + minute * HOUR / 60
}

pub fn hour_from(hour: i64, open: f64, high: f64, low: f64, close: f64) -> Bar {
    Bar { start: at(hour, 0), end: at(hour + 1, 0), prices: BarPrices { open, high, low, close }, finer: false }
}

pub fn numbers_stated(numbers: &[(&str, f64)]) -> Vec<(String, Stated)> {
    let mut stated = Vec::with_capacity(numbers.len());
    for (name, number) in numbers {
        stated.push((name.to_string(), Stated::Number(*number)));
    }
    stated
}

pub fn order_type_with(named: &str, numbers: &[(&str, f64)]) -> NamedOrderType {
    build_order_type(named, &numbers_stated(numbers)).unwrap()
}

// Every question it does not name takes its default model.
pub fn profile(named: &[(&str, &str, &[(&str, f64)])]) -> BrokerModels {
    let mut stated = Vec::new();
    for (question, model, numbers) in named {
        stated.push((question.to_string(), ModelStated { model: model.to_string(), settings: numbers_stated(numbers) }));
    }
    BrokerModels::from_profile(&stated, vec![]).unwrap()
}

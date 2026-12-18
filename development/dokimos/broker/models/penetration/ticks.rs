use super::Penetration;
use crate::broker::models::questions::LimitInBar;
use crate::broker::models::{Setting, Values, Model};

pub struct Ticks {
    count: f64,
}

impl Model for Ticks {
    const NAME: &'static str = "ticks";
    const SETTINGS: &'static [Setting] = &[Setting::whole_number("count", 1.0, 0.0, f64::INFINITY, "times the tick")];
    const NEEDS_TICKS: bool = true;

    fn built(values: &Values) -> Ticks {
        Ticks { count: values.number("count") }
    }
}

impl Penetration for Ticks {
    fn penetration(&self, limit: &LimitInBar) -> f64 {
        self.count * limit.tick
    }
}

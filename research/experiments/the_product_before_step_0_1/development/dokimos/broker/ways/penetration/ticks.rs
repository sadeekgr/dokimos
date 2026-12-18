use super::Penetration;
use crate::broker::ways::questions::LimitInBar;
use crate::broker::ways::{Parameter, Values, Way};

// A number of the dataset's ticks at the limit's price (D74: one). A buy limit at $100 then fills only where the price
// reaches $99.99, on a dataset whose tick is a cent at that price.
pub struct Ticks {
    count: f64,
}

impl Way for Ticks {
    const NAME: &'static str = "ticks";
    const PARAMETERS: &'static [Parameter] = &[Parameter::whole_number("count", 1.0, 0.0, f64::INFINITY)];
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

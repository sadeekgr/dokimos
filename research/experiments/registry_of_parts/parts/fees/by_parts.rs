use super::Fees;
use crate::registry::{Parameter, Values, Way};

// The broker's own way of fees. Its declaration and its building are the product's lines, not one changed.
pub struct ByParts {
    per_order: f64,
    per_unit: f64,
    least: f64,
    share_of_the_trade: f64,
}

impl Way for ByParts {
    const NAME: &'static str = "by_parts";
    const PARAMETERS: &'static [Parameter] = &[
        Parameter::nought_or_more("per_order", 0.0),
        Parameter::nought_or_more("per_unit", 0.0),
        Parameter::nought_or_more("least", 0.0),
        Parameter::nought_or_more("share_of_the_trade", 0.0),
    ];

    fn built(values: &Values) -> ByParts {
        ByParts {
            per_order: values.number("per_order"),
            per_unit: values.number("per_unit"),
            least: values.number("least"),
            share_of_the_trade: values.number("share_of_the_trade"),
        }
    }
}

impl Fees for ByParts {
    fn fee(&self, units: f64, price: f64) -> f64 {
        (self.per_order + self.per_unit * units + self.share_of_the_trade * units * price).max(self.least)
    }
}

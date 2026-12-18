use super::Fees;
use crate::broker::ways::questions::{TradedUnits, SumToSpend};
use crate::broker::ways::{Parameter, Values, Way};

// A fee for each order, a sum for each unit and a share of what is traded, never less than the least (§7.6, D25).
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
    fn fee(&self, fee: &TradedUnits) -> f64 {
        (self.per_order + self.per_unit * fee.units + self.share_of_the_trade * fee.units * fee.trade.price).max(self.least)
    }

    // In a closed form: the units above the least fee, where their fee comes to the least or more; otherwise those the
    // sum buys with the least fee paid.
    fn units_a_sum_buys(&self, sum: &SumToSpend) -> f64 {
        let price = sum.trade.price;
        let above_the_least_fee = (sum.sum - self.per_order) / (price + self.per_unit + self.share_of_the_trade * price);
        let its_fee = self.per_order + self.per_unit * above_the_least_fee + self.share_of_the_trade * above_the_least_fee * price;
        let units = if its_fee >= self.least { above_the_least_fee } else { (sum.sum - self.least) / price };
        units.max(0.0)
    }
}

// Its tests are a file of their own among the tests (D86), compiled as a part of this one by `cargo test` alone.
#[cfg(test)]
#[path = "../../../../tests/dokimos/broker/ways/fees/by_parts.rs"]
mod tests;

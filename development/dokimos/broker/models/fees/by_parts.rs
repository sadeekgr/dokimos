use super::Fees;
use crate::broker::models::questions::{TradedUnits, SumToSpend};
use crate::broker::models::{Setting, Values, Model};

pub struct ByParts {
    per_order: f64,
    per_unit: f64,
    least: f64,
    percentage_of_value_traded: f64,
}

impl ByParts {
    fn part_of_value_traded(&self) -> f64 {
        self.percentage_of_value_traded / 100.0
    }
}

impl Model for ByParts {
    const NAME: &'static str = "by_parts";
    const SETTINGS: &'static [Setting] = &[
        Setting::nought_or_more("per_order", 0.0, "for each order"),
        Setting::nought_or_more("per_unit", 0.0, "for each unit"),
        Setting::nought_or_more("least", 0.0, "at the least"),
        Setting::percentage("percentage_of_value_traded", 0.0, "% of the value traded"),
    ];

    fn built(values: &Values) -> ByParts {
        ByParts {
            per_order: values.number("per_order"),
            per_unit: values.number("per_unit"),
            least: values.number("least"),
            percentage_of_value_traded: values.number("percentage_of_value_traded"),
        }
    }
}

impl Fees for ByParts {
    fn fee(&self, fee: &TradedUnits) -> f64 {
        (self.per_order + self.per_unit * fee.units + self.part_of_value_traded() * fee.units * fee.trade.price).max(self.least)
    }

    fn units_a_sum_buys(&self, sum: &SumToSpend) -> f64 {
        let price = sum.trade.price;
        let above_the_least_fee = (sum.sum - self.per_order) / (price + self.per_unit + self.part_of_value_traded() * price);
        let its_fee = self.per_order + self.per_unit * above_the_least_fee + self.part_of_value_traded() * above_the_least_fee * price;
        let units = if its_fee >= self.least { above_the_least_fee } else { (sum.sum - self.least) / price };
        units.max(0.0)
    }
}

#[cfg(test)]
#[path = "../../../../tests/dokimos/broker/models/fees/by_parts.rs"]
mod tests;

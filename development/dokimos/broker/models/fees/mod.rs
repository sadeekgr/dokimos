use crate::broker::models::questions::{TradedUnits, SumToSpend};
use crate::broker::models::Model;

pub trait Fees {
    fn fee(&self, fee: &TradedUnits) -> f64;

    fn units_a_sum_buys(&self, sum: &SumToSpend) -> f64 {
        units_a_sum_buys_by_halving(self, sum)
    }

    // Told once of each real fill; never of a quote.
    fn fee_charged(&mut self, _fee: &TradedUnits, _charged: f64) {}
}

// Assumes a larger trade never costs less in all, price and fee together.
pub fn units_a_sum_buys_by_halving<Each: Fees + ?Sized>(fees: &Each, sum: &SumToSpend) -> f64 {
    let price = sum.trade.price;
    let mut high = sum.sum / price;
    if !(high > 0.0) || !high.is_finite() {
        return 0.0;
    }
    if sum_pays_for(fees, sum, high) {
        return high;
    }
    let mut low = 0.0;
    for _ in 0..2_000 {
        let middle = low + (high - low) / 2.0;
        if middle <= low || middle >= high {
            break;
        }
        if sum_pays_for(fees, sum, middle) {
            low = middle;
        } else {
            high = middle;
        }
    }
    low
}

fn sum_pays_for<Each: Fees + ?Sized>(fees: &Each, sum: &SumToSpend, units: f64) -> bool {
    units * sum.trade.price + fees.fee(&TradedUnits { trade: sum.trade, units }) <= sum.sum
}

pub const DEFAULT: &str = by_parts::ByParts::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_fees.rs"));

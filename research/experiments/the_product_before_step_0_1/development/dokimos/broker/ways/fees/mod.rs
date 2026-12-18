use crate::broker::ways::questions::{TradedUnits, SumToSpend};
use crate::broker::ways::Way;

// Fees: what a fill is charged, given its units and its price. A fee is asked at a fill, and as a quote where a
// purchase is sized or the outcomes of a bar that cannot tell are weighed: asking changes nothing. Only fee_charged
// may change a way, so a way that keeps a state, such as this month's volume, keeps it in its fields and changes it
// there alone.
pub trait Fees {
    fn fee(&self, fee: &TradedUnits) -> f64;

    // The most units a sum buys at the trade's price, their fee paid from it: by halving, unless the way knows better.
    fn units_a_sum_buys(&self, sum: &SumToSpend) -> f64 {
        units_a_sum_buys_by_halving(self, sum)
    }

    // Told once of each real fill and the fee it was charged; never of a quote. Most ways keep nothing.
    fn fee_charged(&mut self, _fee: &TradedUnits, _charged: f64) {}
}

// The most units whose price and fee the sum pays, found by halving the stretch from nought units to those the sum
// buys with no fee, until its ends are next to each other. It holds while a larger trade never costs less in all, its
// price and its fee together. Each fee asked is a quote.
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

// A profile that leaves fees out takes them by parts, each at nought.
pub const DEFAULT: &str = by_parts::ByParts::NAME;

// Every way of fees, each a file of its own in this folder, as build.rs finds them.
include!(concat!(env!("OUT_DIR"), "/ways_of_fees.rs"));

// The tests of broker/ways/fees/by_parts.rs. That file names this one as its tests, so `cargo test` compiles it as a part
// of it, and the tests see what the file keeps to itself.
use super::*;
use crate::broker::ways::questions::{Trade, OrderDetails};
use crate::broker::ways::fees::units_a_sum_buys_by_halving;
use crate::broker::fills::Size;

fn sum_of(sum: f64, price: f64) -> SumToSpend {
    let order = OrderDetails { security: 0, number: 1, what: "market", order_type: "market", price: f64::NAN, buying: true, size: Size::Money(sum), decided_at: 0, received_at: 0 };
    SumToSpend { trade: Trade { order, moment: 0, price, price_shown: price }, sum }
}

// Halving finds what the closed form gives, to the last few digits, for each part of the fees and their least.
#[test]
fn halving_finds_the_units_the_closed_form_gives() {
    let each = [
        ByParts { per_order: 0.0, per_unit: 0.0, least: 0.0, share_of_the_trade: 0.0 },
        ByParts { per_order: 0.0, per_unit: 0.005, least: 1.0, share_of_the_trade: 0.0 },
        ByParts { per_order: 2.0, per_unit: 0.0, least: 0.0, share_of_the_trade: 0.001 },
        ByParts { per_order: 1.0, per_unit: 0.01, least: 5.0, share_of_the_trade: 0.0005 },
        ByParts { per_order: 0.0, per_unit: 0.0, least: 25.0, share_of_the_trade: 0.0 },
    ];
    for (number, fees) in each.iter().enumerate() {
        for (sum, price) in [(1000.0, 100.0), (10_000.0, 368.79), (999.0, 100.2), (30.0, 7.5), (100_000.0, 100.01), (1.0, 50.0)] {
            let asked = sum_of(sum, price);
            let (closed, halved) = (fees.units_a_sum_buys(&asked), units_a_sum_buys_by_halving(fees, &asked));
            assert!((closed - halved).abs() <= 1e-9 * closed.max(1.0), "fees {number}, {sum} at {price}: {closed} in the closed form, {halved} by halving");
        }
    }
}

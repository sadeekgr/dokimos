use super::*;
use crate::broker::fills::{Anchor, BarPrices, Size, price_at_its_other_prices, price_made_alone};
use crate::broker::models::BrokerModels;
use crate::broker::models::questions::{Bar, Level, OrderDetails};

struct ReadsTheBar;

impl Penetration for ReadsTheBar {
    fn penetration(&self, limit: &LimitInBar) -> f64 {
        let prices = limit.bar.prices;
        if prices.high.is_nan() && prices.low.is_nan() && prices.close.is_nan() { 0.0 } else { 1.0 }
    }
}

// A purchase with a limit at 100, in an hour that opens at 99.50 and goes down to 97. The hour is handed whole both times.
#[test]
fn a_penetration_asked_at_a_bar_s_first_price_is_handed_that_price_alone() {
    let mut models = BrokerModels::from_profile(&[], vec![(0.0, 0.01)]).unwrap();
    models.penetration = Box::new(ReadsTheBar);
    let hour = Bar { start: 0, end: 3_600_000_000_000, prices: BarPrices { open: 99.5, high: 101.0, low: 97.0, close: 100.0 }, finer: false };
    let order = OrderDetails { security: 0, number: 1, what: "limit", order_type: "limit", price: 100.0, buying: true, size: Size::Units(1.0), decided_at: 0, received_at: 0 };
    let level = Some(Level { price: 100.0, comes_down: true, behind_others: true });
    assert_eq!(price_made_alone(hour, true, &order, level, &models), Some((99.5, Anchor::Open)));
    assert_eq!(price_at_its_other_prices(hour, &order, level, &models), Some((100.0, Anchor::Level(99.0))));
}

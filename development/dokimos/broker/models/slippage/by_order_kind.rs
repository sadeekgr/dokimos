use super::Slippage;
use crate::broker::models::questions::AtTheMarket;
use crate::broker::models::{Setting, Values, Model};

// A stop fires into a fast move, so it may slip more than a market order.
pub struct ByOrderKind {
    market_percentage_of_price: f64,
    stop_percentage_of_price: f64,
}

impl Model for ByOrderKind {
    const NAME: &'static str = "by_order_kind";
    const SETTINGS: &'static [Setting] = &[Setting::percentage("market_percentage_of_price", 0.0, "% of the price at the market"), Setting::percentage("stop_percentage_of_price", 0.0, "% of the price after a level")];

    fn built(values: &Values) -> ByOrderKind {
        ByOrderKind { market_percentage_of_price: values.number("market_percentage_of_price"), stop_percentage_of_price: values.number("stop_percentage_of_price") }
    }
}

impl Slippage for ByOrderKind {
    fn slippage(&self, trade: &AtTheMarket) -> f64 {
        let percentage_of_price = if trade.order.waited_for_a_level() { self.stop_percentage_of_price } else { self.market_percentage_of_price };
        percentage_of_price / 100.0
    }
}

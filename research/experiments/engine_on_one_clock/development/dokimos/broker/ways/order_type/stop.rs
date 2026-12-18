use super::OrderType;
use crate::broker::ways::questions::{Level, Side};
use crate::broker::ways::{Parameter, Values, Way};

// A stop at a price: a buy fires where the price rises to it, a sale where the price comes down to it. Once it fires it
// trades at the market, paying half the spread and the slippage, which is larger for stops: they fire into fast moves
// (§7.6). Nothing waits ahead of it, so it fires where the price touches its level.
pub struct Stop {
    price: f64,
}

impl Way for Stop {
    const NAME: &'static str = "stop";
    const PARAMETERS: &'static [Parameter] = &[Parameter::given("price", 100.0, 0.0, f64::INFINITY)];

    fn built(values: &Values) -> Stop {
        Stop { price: values.number("price") }
    }
}

impl OrderType for Stop {
    fn level(&self, side: &Side) -> Option<Level> {
        Some(Level { price: self.price, comes_down: !side.buying, behind_others: false })
    }

    fn trades_at_the_market(&self) -> bool {
        true
    }
}

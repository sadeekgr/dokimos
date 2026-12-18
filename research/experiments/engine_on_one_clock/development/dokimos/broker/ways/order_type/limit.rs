use super::OrderType;
use crate::broker::ways::questions::{Level, Side};
use crate::broker::ways::{Parameter, Values, Way};

// A limit at a price: a buy waits for the price to come down to it, a sale for the price to rise to it. It waits behind
// the orders already at that price, so the price must go through it by the penetration, and where a bar reaches it
// inside, it fills there only where the fill probability says. It pays neither the spread nor the slippage: it risks
// not filling instead (§7.6).
pub struct Limit {
    price: f64,
}

impl Way for Limit {
    const NAME: &'static str = "limit";
    const PARAMETERS: &'static [Parameter] = &[Parameter::given("price", 100.0, 0.0, f64::INFINITY)];

    fn built(values: &Values) -> Limit {
        Limit { price: values.number("price") }
    }
}

impl OrderType for Limit {
    fn level(&self, side: &Side) -> Option<Level> {
        Some(Level { price: self.price, comes_down: side.buying, behind_others: true })
    }

    fn trades_at_the_market(&self) -> bool {
        false
    }
}

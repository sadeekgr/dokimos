use super::OrderType;
use crate::broker::ways::questions::{Level, Side};
use crate::broker::ways::{Parameter, Values, Way};

// An order at the market: it waits for no level, and takes the first price there is once the broker has it (§7.6). It
// pays half the spread and the slippage.
pub struct Market;

impl Way for Market {
    const NAME: &'static str = "market";
    const PARAMETERS: &'static [Parameter] = &[];

    fn built(_values: &Values) -> Market {
        Market
    }
}

impl OrderType for Market {
    fn level(&self, _side: &Side) -> Option<Level> {
        None
    }

    fn trades_at_the_market(&self) -> bool {
        true
    }
}

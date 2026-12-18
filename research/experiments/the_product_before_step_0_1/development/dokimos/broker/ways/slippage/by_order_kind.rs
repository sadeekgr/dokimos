use super::Slippage;
use crate::broker::ways::questions::AtTheMarket;
use crate::broker::ways::{Parameter, Values, Way};

// One share of the price for an order that takes the first price there is, at the market; another, larger, for one that
// fires at a level and then trades at the market, a stop or a stop-loss: it fires into a fast move (§7.6). Slippage is
// asked only of an order whose type trades at the market, so a limit is never asked; a type added later pays one or the
// other by what it does, not by its name.
pub struct ByOrderKind {
    market: f64,
    stop: f64,
}

impl Way for ByOrderKind {
    const NAME: &'static str = "by_order_kind";
    const PARAMETERS: &'static [Parameter] = &[Parameter::nought_or_more("market", 0.0), Parameter::nought_or_more("stop", 0.0)];

    fn built(values: &Values) -> ByOrderKind {
        ByOrderKind { market: values.number("market"), stop: values.number("stop") }
    }
}

impl Slippage for ByOrderKind {
    fn slippage(&self, trade: &AtTheMarket) -> f64 {
        if trade.order.waited_for_a_level() { self.stop } else { self.market }
    }
}

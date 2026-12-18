use super::OrdersWhenUnitsChange;
use crate::broker::ways::questions::WaitingOrder;
use crate::broker::ways::{Parameter, Values, Way};

// Cancelled as the units change, and so are the exits of a position held then (§25.2, rule 10).
pub struct Cancelled;

impl Way for Cancelled {
    const NAME: &'static str = "cancelled";
    const PARAMETERS: &'static [Parameter] = &[];

    fn built(_values: &Values) -> Cancelled {
        Cancelled
    }
}

impl OrdersWhenUnitsChange for Cancelled {
    fn kept(&self, _question: &WaitingOrder) -> bool {
        false
    }
}

use super::Settlement;
use crate::broker::ways::questions::Sale;
use crate::broker::ways::{Parameter, Values, Way};

// At the sale's own instant: at one instant sales fill before purchases, and pay for them (§22.3, rule 4).
pub struct AtOnce;

impl Way for AtOnce {
    const NAME: &'static str = "at_once";
    const PARAMETERS: &'static [Parameter] = &[];

    fn built(_values: &Values) -> AtOnce {
        AtOnce
    }
}

impl Settlement for AtOnce {
    fn settles_at(&self, sale: &Sale) -> i64 {
        sale.trade.moment
    }
}

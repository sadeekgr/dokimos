use super::Settlement;
use crate::broker::models::questions::Sale;
use crate::broker::models::{Setting, Values, Model};

pub struct AtOnce;

impl Model for AtOnce {
    const NAME: &'static str = "at_once";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> AtOnce {
        AtOnce
    }
}

impl Settlement for AtOnce {
    fn settles_at(&self, sale: &Sale) -> i64 {
        sale.trade.moment
    }
}

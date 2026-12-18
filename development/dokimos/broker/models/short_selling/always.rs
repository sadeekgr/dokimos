use super::ShortSelling;
use crate::broker::models::questions::ShortSale;
use crate::broker::models::{Setting, Values, Model};

pub struct Always;

impl Model for Always {
    const NAME: &'static str = "always";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> Always {
        Always
    }
}

impl ShortSelling for Always {
    fn it_may_be_sold_short(&self, _sale: &ShortSale) -> bool {
        true
    }

    fn it_ever_sells_short(&self) -> bool {
        true
    }
}

use super::ShortSelling;
use crate::broker::models::questions::ShortSale;
use crate::broker::models::{Setting, Values, Model};

pub struct Never;

impl Model for Never {
    const NAME: &'static str = "never";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> Never {
        Never
    }
}

impl ShortSelling for Never {
    fn it_may_be_sold_short(&self, _sale: &ShortSale) -> bool {
        false
    }

    fn it_ever_sells_short(&self) -> bool {
        false
    }
}

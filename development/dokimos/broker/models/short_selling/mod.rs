use crate::broker::models::Model;
use crate::broker::models::questions::ShortSale;

pub trait ShortSelling {
    fn it_may_be_sold_short(&self, sale: &ShortSale) -> bool;

    fn it_ever_sells_short(&self) -> bool;
}

pub const DEFAULT: &str = never::Never::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_short_selling.rs"));

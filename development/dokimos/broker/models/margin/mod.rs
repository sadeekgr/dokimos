use crate::broker::models::Model;
use crate::broker::models::questions::OwnMoney;

// Each part is of the worth held, or sold short, and must be the account's own money: one for all of it.
pub trait Margin {
    fn part_for_a_purchase(&self, account: &OwnMoney) -> f64;

    fn part_while_held(&self, account: &OwnMoney) -> f64;

    fn part_for_a_short_sale(&self, account: &OwnMoney) -> f64;

    fn part_while_short(&self, account: &OwnMoney) -> f64;

    fn it_may_sell_short(&self, account: &OwnMoney) -> bool;

    fn lends(&self) -> bool;
}

pub const DEFAULT: &str = by_percentage::ByPercentage::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_margin.rs"));

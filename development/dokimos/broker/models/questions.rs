// A question holds only what is known when its answer counts. A price or a level that does not apply is no number.

// Today's models read few of these fields; the others are there for the models to come.
#![allow(dead_code)]

use crate::broker::fills::{BarPrices, Anchor, Expiry};
use crate::broker::orders::ClosingOrderPrices;
use crate::broker::fills::Size;

// A closing order has the number of the order it closes. `what` is the type's name, or "stop loss" or "take profit"
// for a closing order.
#[derive(Clone, Copy, Debug)]
pub struct OrderDetails {
    pub security: usize,
    pub number: u64,
    pub what: &'static str,
    pub order_type: &'static str,
    pub price: f64,
    pub buying: bool,
    pub size: Size,
    pub decided_at: i64,
    pub received_at: i64,
}

impl OrderDetails {
    pub fn waited_for_a_level(&self) -> bool {
        !self.price.is_nan()
    }
}

// `finer`: one of the finer bars of a bar that could not tell.
#[derive(Clone, Copy, Debug)]
pub struct Bar {
    pub start: i64,
    pub end: i64,
    pub prices: BarPrices,
    pub finer: bool,
}

impl Bar {
    pub fn at_its_open(&self) -> Bar {
        Bar { prices: BarPrices { open: self.prices.open, high: f64::NAN, low: f64::NAN, close: f64::NAN }, ..*self }
    }

    pub fn at_its_close(&self) -> Bar {
        Bar { prices: BarPrices { open: f64::NAN, high: f64::NAN, low: f64::NAN, close: self.prices.close }, ..*self }
    }
}

// `price` is paid or received for a unit; `price_shown` is the bars'.
#[derive(Clone, Copy, Debug)]
pub struct Trade {
    pub order: OrderDetails,
    pub moment: i64,
    pub price: f64,
    pub price_shown: f64,
}

#[derive(Clone, Copy, Debug)]
pub struct SentOrder {
    pub security: usize,
    pub number: u64,
    pub what: &'static str,
    pub order_type: &'static str,
    pub price: f64,
    pub buying: bool,
    pub size: Size,
    pub expiry: Expiry,
    pub closing_orders: Option<ClosingOrderPrices>,
    pub decided_at: i64,
}

#[derive(Clone, Copy, Debug)]
pub struct Side {
    pub buying: bool,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Level {
    pub price: f64,
    pub comes_down: bool,
    pub behind_others: bool,
}

// `wanted` is before any rounding. A sale of every unit held is not asked.
#[derive(Clone, Copy, Debug)]
pub struct UnitsWanted {
    pub trade: Trade,
    pub wanted: f64,
    pub held: f64,
    pub cash: f64,
}

// Where `as_wanted`, a purchase for a sum spends that sum to the cent; otherwise it spends the units' price and fee.
#[derive(Clone, Copy, Debug)]
pub struct UnitsTraded {
    pub units: f64,
    pub as_wanted: bool,
}

#[derive(Clone, Copy, Debug)]
pub struct TradedUnits {
    pub trade: Trade,
    pub units: f64,
}

#[derive(Clone, Copy, Debug)]
pub struct SumToSpend {
    pub trade: Trade,
    pub sum: f64,
}

#[derive(Clone, Copy, Debug)]
pub struct DatasetRead<'a> {
    pub name: &'a str,
}

#[derive(Clone, Copy, Debug)]
pub struct AtTheMarket {
    pub order: OrderDetails,
    pub moment: i64,
    pub at_the_open: bool,
    pub price_shown: f64,
    pub bar: Bar,
}

impl AtTheMarket {
    pub fn of(order: OrderDetails, moment: i64, at_the_open: bool, price_shown: f64, bar: Bar) -> AtTheMarket {
        let bar = if at_the_open { bar.at_its_open() } else { bar };
        AtTheMarket { order, moment, at_the_open, price_shown, bar }
    }
}

#[derive(Clone, Copy, Debug)]
pub struct LimitInBar {
    pub order: OrderDetails,
    pub limit: f64,
    pub bar: Bar,
    pub tick: f64,
}

// `target_level` is the target's price moved by the penetration. `possible` and `worth` hold the outcomes by their
// place in OUTCOMES; `worth` is at the bar's close, costs paid.
#[derive(Clone, Copy, Debug)]
pub struct CaseToResolve {
    pub entry: OrderDetails,
    pub units: f64,
    pub bar: Bar,
    pub taken_at: Anchor,
    pub stop: f64,
    pub target: f64,
    pub target_level: f64,
    pub possible: [bool; 3],
    pub worth: [f64; 3],
}

// `cash` is after the fee.
#[derive(Clone, Copy, Debug)]
pub struct Sale {
    pub trade: Trade,
    pub units: f64,
    pub cash: f64,
}

// `wanted` and `can_carry` are in units, at the trade's price; `can_carry` is what the account pays for with its fee,
// from its cash and, where it may borrow, by a loan.
#[derive(Clone, Copy, Debug)]
pub struct ShortOfCash {
    pub trade: Trade,
    pub wanted: f64,
    pub can_carry: f64,
}

// Its cash and what it holds, less what it is short of, at the prices its holdings are valued at.
#[derive(Clone, Copy, Debug)]
pub struct OwnMoney {
    pub own_money: f64,
}

#[derive(Clone, Copy, Debug)]
pub struct ShortSale {
    pub security: usize,
    pub moment: i64,
}

#[derive(Clone, Copy, Debug)]
pub struct BothSides {
    pub security: usize,
    pub moment: i64,
}

// `worth` is above nought.
#[derive(Clone, Copy, Debug)]
pub struct ShortHeld {
    pub security: usize,
    pub moment: i64,
    pub worth: f64,
}

#[derive(Clone, Copy, Debug)]
pub struct WaitingOrder {
    pub order: OrderDetails,
    pub change_at: i64,
}

// `takes_effect` is the start of the event's day; `pay_date` the start of the day it is paid on, where stated.
#[derive(Clone, Copy, Debug)]
pub struct CashFromEvent {
    pub security: usize,
    pub takes_effect: i64,
    pub known_from: i64,
    pub pay_date: Option<i64>,
    pub cash: f64,
}

// `rate` is a part a year: 0.05 for 5%.
#[derive(Clone, Copy, Debug)]
pub struct CashEarning {
    pub moment: i64,
    pub cash: f64,
    pub rate: f64,
}

// `loan` is above nought. `rate` is a part a year.
#[derive(Clone, Copy, Debug)]
pub struct LoanCosting {
    pub moment: i64,
    pub loan: f64,
    pub rate: f64,
}

#[derive(Clone, Copy, Debug)]
pub struct FractionLeft {
    pub security: usize,
    pub moment: i64,
    pub units: f64,
    pub fraction: f64,
}

#[derive(Clone, Copy, Debug)]
pub struct ExitWithoutPayout {
    pub security: usize,
    pub moment: i64,
    pub units: f64,
}

// What the engine knows when it asks the broker's ways a question: one request for each question (broker/ways/).
// Each holds more than today's ways read, so that a later way finds what it needs: the security by its place in the
// run, the moment, the order with its number, kind, side and size, the prices, and the bar with its open, high, low
// and close. A price or a level that does not apply is no number. A question holds only what is known when its
// answer counts (§26.2, rule 2): a fill is seen by the decisions after the moment it is recorded at, so what sets it
// comes from that moment and before.

// Today's ways read few of these fields; the others are there for the ways to come.
#![allow(dead_code)]

use crate::broker::fills::{BarPrices, Anchor, Expiry};
use crate::broker::orders::ExitPrices;
use crate::broker::fills::Size;

// An order, as the ways are told of it: its security by its place in the run; its number, nought for an order a
// share made, and an exit has the number of the order it closes; what it is, as the record says it: its type's name, or
// "stop loss" or "take profit" for an exit; the name of its type, a way of order type, and the price it states, no
// number for an order at the market; whether it buys; its size; the moment it was decided; and the moment the broker
// had it.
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
    // Whether it waited for a level, as a limit or a stop does; one at the market takes the first price there is.
    pub fn waited_for_a_level(&self) -> bool {
        !self.price.is_nan()
    }
}

// A bar of the broker's data: its start, its end, its prices, and whether it is one of the finer bars of a bar that
// could not tell.
#[derive(Clone, Copy, Debug)]
pub struct Bar {
    pub start: i64,
    pub end: i64,
    pub prices: BarPrices,
    pub finer: bool,
}

impl Bar {
    // The bar as it is known at its start: its open alone, the high, the low and the close no number, since they come
    // after it.
    pub fn at_its_open(&self) -> Bar {
        Bar { prices: BarPrices { open: self.prices.open, high: f64::NAN, low: f64::NAN, close: f64::NAN }, ..*self }
    }
}

// A trade as it is made: the order, the moment, the price paid or received for a unit, and the price the bars show.
#[derive(Clone, Copy, Debug)]
pub struct Trade {
    pub order: OrderDetails,
    pub moment: i64,
    pub price: f64,
    pub price_shown: f64,
}

// Latency: when the broker has an order. Asked once for each order a decision places, as it is placed. An exit is
// placed as its order fills, and is not asked.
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
    pub exits: Option<ExitPrices>,
    pub decided_at: i64,
}

// Order type: the side of an order of the type.
#[derive(Clone, Copy, Debug)]
pub struct Side {
    pub buying: bool,
}

// The answer: the level an order waits for. Its price; whether it waits for the price to come down to it (a buy limit, a
// sale's stop) or to rise to it; and whether it waits behind the orders already at that price, so that the price must go
// through it by the penetration, and where a bar reaches it inside, it fills there only where the fill probability says.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Level {
    pub price: f64,
    pub comes_down: bool,
    pub behind_others: bool,
}

// Units: how many units trade of those wanted, at a fill. `wanted` is the number before any rounding: what a sum buys,
// what a number asks for within what the cash buys or what is held, or what a sum sells. `held` and `cash` are the
// account's as the fill is made. Every unit held, sold, is not asked.
#[derive(Clone, Copy, Debug)]
pub struct UnitsWanted {
    pub trade: Trade,
    pub wanted: f64,
    pub held: f64,
    pub cash: f64,
}

// The answer: the units that trade, and whether they are those wanted as they are. Where they are, a purchase for a
// sum spends that sum to the cent; where they were rounded, it spends their price and their fee.
#[derive(Clone, Copy, Debug)]
pub struct UnitsTraded {
    pub units: f64,
    pub as_wanted: bool,
}

// Fees: what a trade of a number of units is charged. Asked at a fill, and as a quote where the outcomes of a bar that
// cannot tell are weighed. The same request tells the fees, once for each real fill, the fee it was charged.
#[derive(Clone, Copy, Debug)]
pub struct TradedUnits {
    pub trade: Trade,
    pub units: f64,
}

// Fees: the most units a sum buys at the trade's price, their fee paid from it. Asked as a purchase is sized: for a
// sum, and for a number of units within the cash.
#[derive(Clone, Copy, Debug)]
pub struct SumToSpend {
    pub trade: Trade,
    pub sum: f64,
}

// The data delay: a dataset the strategy reads, by its name.
#[derive(Clone, Copy, Debug)]
pub struct DatasetRead<'a> {
    pub name: &'a str,
}

// Spread and slippage: an order that trades at the market, a market order or a stop once it fires, at a moment, in a
// bar, at the price the bars show. A limit pays neither (§7.6), and they are not asked for it.
#[derive(Clone, Copy, Debug)]
pub struct AtTheMarket {
    pub order: OrderDetails,
    pub moment: i64,
    pub at_the_open: bool,
    pub price_shown: f64,
    pub bar: Bar,
}

impl AtTheMarket {
    // The question as the engine asks it. A fill at an open is told that open alone: the bar's high, low and close come
    // after the moment the fill is recorded at, and no number stands in for them. A fill at a close, or at a stop's
    // level recorded at the close, is told the whole bar, all of it known by then.
    pub fn of(order: OrderDetails, moment: i64, at_the_open: bool, price_shown: f64, bar: Bar) -> AtTheMarket {
        let bar = if at_the_open { bar.at_its_open() } else { bar };
        AtTheMarket { order, moment, at_the_open, price_shown, bar }
    }
}

// Penetration: how far, in price, the price must go through the level of an order that waits behind others, a limit,
// for it to fill. Asked for each bar such an order is checked against: an order's own, or the take-profit of a
// position. Fill probability is asked the same question.
#[derive(Clone, Copy, Debug)]
pub struct LimitInBar {
    pub order: OrderDetails,
    pub limit: f64,
    pub bar: Bar,
    pub tick: f64,
}

// The resolver: a bar where more than one outcome fits (nothing, the stop, the target), once the finer bars have not
// settled it. The order whose exits these are; the units they sell; the bar; where in it the position was taken (at
// its open, at a level inside it, or at its close); the stop's level, the target's price and the level the target waits
// for (its price and the penetration), no number where it cannot fill in this bar; the outcomes the bar allows, by
// their place; and what the units are worth at the bar's close after each of them, costs paid, no number where it is
// not allowed.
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

// Settlement: a sale as it fills: the trade, the units sold and the cash it brings, its fee paid.
#[derive(Clone, Copy, Debug)]
pub struct Sale {
    pub trade: Trade,
    pub units: f64,
    pub cash: f64,
}

// Not enough cash: an order whose cash cannot pay what it wants, in the order's own terms: what it wants, and what the
// cash pays for, the fee paid, as a sum or a number of units.
#[derive(Clone, Copy, Debug)]
pub struct ShortOfCash {
    pub trade: Trade,
    pub wanted: f64,
    pub cash_pays: f64,
}

// Orders when units change: an order, and the moment its security's units next change while it may still wait.
#[derive(Clone, Copy, Debug)]
pub struct WaitingOrder {
    pub order: OrderDetails,
    pub change_at: i64,
}

// Event cash: the cash an event pays a holding: its security; the moment the event takes effect, as its day starts; the
// moment the event is known; the start of the day it is paid on, where its record states one; and the cash.
#[derive(Clone, Copy, Debug)]
pub struct CashFromEvent {
    pub security: usize,
    pub takes_effect: i64,
    pub known_from: i64,
    pub pay_date: Option<i64>,
    pub cash: f64,
}

// Cash interest: the account's cash as a day starts, the moment a stretch of time at one rate begins, and the rate the
// run states as in effect then, a share a year.
#[derive(Clone, Copy, Debug)]
pub struct CashEarning {
    pub moment: i64,
    pub cash: f64,
    pub rate: f64,
}

// Fractions after events: a holding an event leaves with a fraction of a unit: its security, the moment, the units then
// held and the fraction among them.
#[derive(Clone, Copy, Debug)]
pub struct FractionLeft {
    pub security: usize,
    pub moment: i64,
    pub units: f64,
    pub fraction: f64,
}

// Exits with no payout: a holding whose share leaves the market at a moment, its dataset stating no payout.
#[derive(Clone, Copy, Debug)]
pub struct ExitWithoutPayout {
    pub security: usize,
    pub moment: i64,
    pub units: f64,
}

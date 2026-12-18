// The contract of each concept, asked of every way the build finds (§26.2, rule 4; §7.9). Each way is built at its
// parameters' defaults, and with each parameter in turn at its lowest and at a high value, then asked made-up questions
// of its concept: an order of each kind, buying and selling, in bars of prices from half a dollar to a thousand. Its
// answers must be numbers within the concept's limits, and the same answer each time the same question is asked. A way
// that keeps a state is told of no fill here, so every question is a quote. A question about a fill at an open must
// hold that open alone (rule 2). Each problem names the concept, the way, its values and the question. Each concept's
// contract is the function named after it, which ways/mod.rs asks of every way of the concept.

use super::questions::{
    CaseToResolve, CashEarning, DatasetRead, TradedUnits, FractionLeft, LimitInBar, Sale, SumToSpend, Trade, WaitingOrder, CashFromEvent, ExitWithoutPayout, SentOrder, AtTheMarket, ShortOfCash, Bar, OrderDetails,
    Side, UnitsWanted,
};
use super::registry::{ListedWay, built_with, value_sets};
use super::{
    cash_interest::CashInterest, data_delay::DataDelay, event_cash::EventCash, exits_with_no_payout::ExitsWithNoPayout, fees::Fees, fill_probability::FillProbability,
    fractions_after_events::FractionsAfterEvents, latency::Latency, not_enough_cash::NotEnoughCash, order_type::OrderType, orders_when_units_change::OrdersWhenUnitsChange,
    penetration::Penetration, resolver::Resolver, settlement::Settlement, slippage::Slippage, spread::Spread, units::Units,
};
use crate::broker::fills::{BarPrices, Anchor, Expiry, Size};
use crate::broker::orders::OUTCOMES;

const PRICES: [f64; 5] = [0.5, 1.0, 37.25, 100.0, 1012.5];
const HOUR: i64 = 3_600_000_000_000;

// What one way of one concept was asked, and what it answered wrong.
pub struct WhatAWayWasAsked {
    pub concept: &'static str,
    pub way: &'static str,
    pub asked: usize,
    pub problems: Vec<String>,
}

fn bar_around(price: f64) -> Bar {
    Bar { start: 0, end: HOUR, prices: BarPrices { open: price, high: price * 1.02, low: price * 0.97, close: price * 1.005 }, finer: false }
}

// An order of each of the first three types, buying and selling, for units, for money and, selling, every unit held,
// around a price.
fn orders_around(price: f64) -> Vec<OrderDetails> {
    let mut orders = Vec::new();
    for (order_type, its_price) in [("market", f64::NAN), ("limit", price * 0.99), ("stop", price * 1.01)] {
        for buying in [true, false] {
            let sign = if buying { 1.0 } else { -1.0 };
            let mut sizes = vec![Size::Units(sign * 10.0), Size::Money(sign * 1_000.0)];
            if !buying {
                sizes.push(Size::EveryUnit);
            }
            for size in sizes {
                orders.push(OrderDetails { security: 0, number: 1, what: order_type, order_type, price: its_price, buying, size, decided_at: 1_000, received_at: 2_000 });
            }
        }
    }
    orders
}

// Every order of every price, with its bar.
fn orders_in_bars() -> Vec<(OrderDetails, Bar)> {
    let mut every = Vec::new();
    for price in PRICES {
        for order in orders_around(price) {
            every.push((order, bar_around(price)));
        }
    }
    every
}

fn trade_at_open(order: OrderDetails, bar: &Bar) -> Trade {
    Trade { order, moment: bar.start, price: bar.prices.open, price_shown: bar.prices.open }
}

// A number the concept allows: finite, and nought or more.
fn nought_or_more(value: f64) -> bool {
    value.is_finite() && value >= 0.0
}

// Each way of a concept, at each set of values, with what it was asked and its problems.
pub struct Asking<'a> {
    concept: &'static str,
    way: &'static str,
    values: &'a [(&'static str, f64)],
    asked: usize,
    problems: Vec<String>,
}

impl Asking<'_> {
    fn check(&mut self, holds: bool, what: &str, question: &dyn std::fmt::Debug) {
        self.asked += 1;
        if !holds && self.problems.len() < 20 {
            self.problems.push(format!("{} {} {:?}: {what}, asked {question:?}", self.concept, self.way, self.values));
        }
    }
}

fn same(first: f64, second: f64) -> bool {
    first.to_bits() == second.to_bits()
}

pub fn latency(way: &dyn Latency, asking: &mut Asking) {
    for (order, _) in orders_in_bars() {
        let sent = SentOrder {
            security: order.security, number: order.number, what: order.what, order_type: order.order_type, price: order.price, buying: order.buying, size: order.size,
            expiry: Expiry::WhenCancelled, exits: None,
            decided_at: order.decided_at,
        };
        let received = way.received_at(&sent);
        asking.check(received >= sent.decided_at, "the broker has the order before it was decided", &sent);
        asking.check(received == way.received_at(&sent), "two answers to one question", &sent);
    }
}

pub fn units(way: &dyn Units, asking: &mut Asking) {
    for (order, bar) in orders_in_bars() {
        for wanted in [0.0, 0.4, 7.9, 1_000.0] {
            for (held, cash) in [(0.0, 10_000.0), (50.0, 0.0)] {
                let question = UnitsWanted { trade: trade_at_open(order, &bar), wanted, held, cash };
                let traded = way.units_traded(&question);
                asking.check(traded.units.is_finite() && traded.units >= 0.0 && traded.units <= wanted, "units outside nought to those wanted", &question);
                asking.check(same(traded.units, way.units_traded(&question).units), "two answers to one question", &question);
            }
        }
    }
}

pub fn fees(way: &dyn Fees, asking: &mut Asking) {
    for (order, bar) in orders_in_bars() {
        let trade = trade_at_open(order, &bar);
        for units in [0.0, 1.0, 10.0, 1_000.0] {
            let question = TradedUnits { trade, units };
            let fee = way.fee(&question);
            asking.check(nought_or_more(fee), "a fee below nought or no number", &question);
            asking.check(same(fee, way.fee(&question)), "two answers to one question", &question);
        }
        for sum in [0.0, 1.0, 1_000.0, 1_000_000.0] {
            let question = SumToSpend { trade, sum };
            let units = way.units_a_sum_buys(&question);
            asking.check(nought_or_more(units), "units a sum buys below nought or no number", &question);
            let paid = units * trade.price + way.fee(&TradedUnits { trade, units });
            asking.check(units == 0.0 || paid <= sum * (1.0 + 1e-9) + 1e-9, "units whose price and fee the sum does not pay", &question);
            asking.check(same(units, way.units_a_sum_buys(&question)), "two answers to one question", &question);
        }
    }
}

// The questions spread and slippage are asked: each order at the open of its bar and at its close.
fn at_the_market() -> Vec<AtTheMarket> {
    let mut questions = Vec::new();
    for (order, bar) in orders_in_bars() {
        questions.push(AtTheMarket::of(order, bar.start, true, bar.prices.open, bar));
        questions.push(AtTheMarket::of(order, bar.end, false, bar.prices.close, bar));
    }
    questions
}

fn told_only_what_is_known(question: &AtTheMarket, asking: &mut Asking) {
    let prices = question.bar.prices;
    let only_the_open = prices.open.is_finite() && prices.high.is_nan() && prices.low.is_nan() && prices.close.is_nan();
    asking.check(!question.at_the_open || only_the_open, "a fill at an open is told more of its bar than the open", question);
}

pub fn spread(way: &dyn Spread, asking: &mut Asking) {
    for question in at_the_market() {
        told_only_what_is_known(&question, asking);
        let half = way.half_spread(&question);
        asking.check(nought_or_more(half), "half a spread below nought or no number", &question);
        asking.check(same(half, way.half_spread(&question)), "two answers to one question", &question);
    }
}

pub fn slippage(way: &dyn Slippage, asking: &mut Asking) {
    for question in at_the_market() {
        told_only_what_is_known(&question, asking);
        let slipped = way.slippage(&question);
        asking.check(nought_or_more(slipped), "a slippage below nought or no number", &question);
        asking.check(same(slipped, way.slippage(&question)), "two answers to one question", &question);
    }
}

fn limits_in_bars() -> Vec<LimitInBar> {
    let mut questions = Vec::new();
    for (order, bar) in orders_in_bars() {
        if order.order_type == "limit" {
            let limit = order.price;
            questions.push(LimitInBar { order, limit, bar, tick: if limit >= 1.0 { 0.01 } else { 0.0001 } });
        }
    }
    questions
}

pub fn penetration(way: &dyn Penetration, asking: &mut Asking) {
    for question in limits_in_bars() {
        let distance = way.penetration(&question);
        asking.check(nought_or_more(distance), "a penetration below nought or no number", &question);
        asking.check(same(distance, way.penetration(&question)), "two answers to one question", &question);
        let at_the_open = LimitInBar { bar: question.bar.at_its_open(), ..question };
        asking.check(nought_or_more(way.penetration(&at_the_open)), "a penetration at an open, told the open alone, below nought or no number", &at_the_open);
    }
}

pub fn fill_probability(way: &dyn FillProbability, asking: &mut Asking) {
    for question in limits_in_bars() {
        asking.check(way.fills(&question) == way.fills(&question), "two answers to one question", &question);
    }
}

// A bar that cannot tell, for each set of outcomes it may allow, with what the units are worth after each.
fn cases() -> Vec<CaseToResolve> {
    let mut questions = Vec::new();
    for price in PRICES {
        let entry = OrderDetails { security: 0, number: 1, what: "market", order_type: "market", price: f64::NAN, buying: true, size: Size::Units(10.0), decided_at: 1_000, received_at: 2_000 };
        for possible in [[false, true, true], [true, true, false], [true, false, true], [true, true, true]] {
            let each = [10.0 * price * 1.005, 10.0 * price * 0.98, 10.0 * price * 1.01];
            let mut worth = [f64::NAN; 3];
            for place in 0..3 {
                if possible[place] {
                    worth[place] = each[place];
                }
            }
            questions.push(CaseToResolve { entry, units: 10.0, bar: bar_around(price), taken_at: Anchor::Open, stop: price * 0.98, target: price * 1.01, target_level: price * 1.01, possible, worth });
        }
    }
    questions
}

pub fn resolver(way: &dyn Resolver, asking: &mut Asking) {
    for question in cases() {
        let taken = way.outcome_taken(&question);
        let mut allowed = false;
        for (place, outcome) in OUTCOMES.iter().enumerate() {
            if *outcome == taken {
                allowed = question.possible[place];
            }
        }
        asking.check(allowed, "an outcome the bar does not allow", &question);
        asking.check(taken == way.outcome_taken(&question), "two answers to one question", &question);
    }
}

pub fn data_delay(way: &dyn DataDelay, asking: &mut Asking) {
    for name in ["sp500", "macro", ""] {
        let question = DatasetRead { name };
        let delay = way.delay_of(&question);
        asking.check(delay >= 0, "a delay below nought", &question);
        asking.check(delay == way.delay_of(&question), "two answers to one question", &question);
    }
}

fn trade_at(price: f64, buying: bool) -> Trade {
    let order = OrderDetails {
        security: 0, number: 1, what: "market", order_type: "market", price: f64::NAN, buying, size: Size::Units(if buying { 10.0 } else { -10.0 }), decided_at: 1_000, received_at: 2_000,
    };
    Trade { order, moment: HOUR, price, price_shown: price }
}

pub fn settlement(way: &dyn Settlement, asking: &mut Asking) {
    for price in PRICES {
        let question = Sale { trade: trade_at(price, false), units: 10.0, cash: 10.0 * price };
        let settles = way.settles_at(&question);
        asking.check(settles >= question.trade.moment, "a sale's cash that buys before the sale", &question);
        asking.check(settles == way.settles_at(&question), "two answers to one question", &question);
    }
}

pub fn not_enough_cash(way: &dyn NotEnoughCash, asking: &mut Asking) {
    for price in PRICES {
        for (wanted, cash_pays) in [(1_000.0, 0.0), (1_000.0, 999.99), (10.0, 3.5)] {
            let question = ShortOfCash { trade: trade_at(price, true), wanted, cash_pays };
            let traded = way.trades(&question);
            asking.check(traded.is_finite() && traded >= 0.0 && traded <= cash_pays, "more than the cash pays for, below nought or no number", &question);
            asking.check(same(traded, way.trades(&question)), "two answers to one question", &question);
        }
    }
}

pub fn orders_when_units_change(way: &dyn OrdersWhenUnitsChange, asking: &mut Asking) {
    for (order, _) in orders_in_bars() {
        let question = WaitingOrder { order, change_at: HOUR * 24 };
        asking.check(way.kept(&question) == way.kept(&question), "two answers to one question", &question);
    }
}

pub fn event_cash(way: &dyn EventCash, asking: &mut Asking) {
    for (known_from, pay_date) in [(0, Some(HOUR * 400)), (HOUR * 500, Some(HOUR * 400)), (-HOUR, None), (HOUR * 2, None)] {
        let question = CashFromEvent { security: 0, takes_effect: HOUR, known_from, pay_date, cash: 125.0 };
        let paid = way.paid_at(&question);
        asking.check(paid >= question.takes_effect && paid >= question.known_from, "cash paid before the event takes effect or is known", &question);
        asking.check(paid == way.paid_at(&question), "two answers to one question", &question);
    }
}

pub fn cash_interest(way: &dyn CashInterest, asking: &mut Asking) {
    for (cash, rate) in [(1_000.0, 0.05), (0.0, 0.05), (250.0, 0.0), (1_000_000.0, 0.2)] {
        let question = CashEarning { moment: HOUR, cash, rate };
        let paid = way.rate_paid(&question);
        asking.check(paid >= 0.0 && paid.is_finite(), "a rate paid below nought or no number", &question);
        asking.check(paid == way.rate_paid(&question), "two answers to one question", &question);
    }
}

pub fn fractions_after_events(way: &dyn FractionsAfterEvents, asking: &mut Asking) {
    for (units, fraction) in [(1.4, 0.4), (4.5, 0.5), (0.2, 0.2)] {
        let question = FractionLeft { security: 0, moment: HOUR, units, fraction };
        asking.check(way.kept(&question) == way.kept(&question), "two answers to one question", &question);
    }
}

pub fn exits_with_no_payout(way: &dyn ExitsWithNoPayout, asking: &mut Asking) {
    for units in [1.0, 27.5] {
        let question = ExitWithoutPayout { security: 0, moment: HOUR, units };
        asking.check(way.stops_the_run(&question) == way.stops_the_run(&question), "two answers to one question", &question);
    }
}

// Order type: the level an order of the type waits for, buying and selling, is a price of nought or more, or none; a buy
// and a sale wait on opposite sides of it; and the same question has the same answer.
pub fn order_type(way: &dyn OrderType, asking: &mut Asking) {
    let (buying, selling) = (Side { buying: true }, Side { buying: false });
    for side in [buying, selling] {
        let level = way.level(&side);
        if let Some(level) = level {
            asking.check(nought_or_more(level.price), "a level below nought or no number", &side);
        }
        asking.check(level == way.level(&side), "two answers to one question", &side);
        asking.check(way.trades_at_the_market() == way.trades_at_the_market(), "two answers to one question", &side);
    }
    if let (Some(to_buy), Some(to_sell)) = (way.level(&buying), way.level(&selling)) {
        asking.check(to_buy.comes_down != to_sell.comes_down, "a buy and a sale that wait on one side", &buying);
    }
}

// Every way of one concept, at every set of values, asked by `keeps`.
pub fn every_way_of<Trait: ?Sized>(concept: &'static str, ways: &[ListedWay<Trait>], keeps: fn(&Trait, &mut Asking), told: &mut Vec<WhatAWayWasAsked>) {
    for way in ways {
        let mut asked = 0;
        let mut problems = Vec::new();
        for values in value_sets(way.parameters) {
            let built = built_with(way, &values);
            let mut asking = Asking { concept, way: way.name, values: &values, asked: 0, problems: Vec::new() };
            keeps(&*built, &mut asking);
            asked += asking.asked;
            problems.extend(asking.problems);
        }
        told.push(WhatAWayWasAsked { concept, way: way.name, asked, problems });
    }
}

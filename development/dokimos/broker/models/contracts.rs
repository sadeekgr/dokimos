// No model is told of a fill here, so a model that keeps a state must answer the same each time.

use super::questions::{
    CaseToResolve, CashEarning, DatasetRead, TradedUnits, FractionLeft, LimitInBar, Sale, SumToSpend, Trade, WaitingOrder, CashFromEvent, ExitWithoutPayout, SentOrder, AtTheMarket, ShortOfCash, Bar, OrderDetails,
    BothSides, LoanCosting, OwnMoney, ShortHeld, ShortSale, Side, UnitsWanted,
};
use super::registry::{ListedModel, Value, built_with, value_sets};
use super::{
    borrow_fee::BorrowFee, cash_interest::CashInterest, data_delay::DataDelay, event_cash::EventCash, exits_with_no_payout::ExitsWithNoPayout, fees::Fees,
    fill_probability::FillProbability, fractions_after_events::FractionsAfterEvents, held_and_short_together::HeldAndShortTogether, latency::Latency, loan_interest::LoanInterest,
    margin::Margin, not_enough_cash::NotEnoughCash, order_type::OrderType, orders_when_units_change::OrdersWhenUnitsChange, penetration::Penetration, resolver::Resolver,
    settlement::Settlement, short_selling::ShortSelling, slippage::Slippage, spread::Spread, units::Units,
};
use crate::broker::fills::{BarPrices, Anchor, Expiry, Size};
use crate::broker::orders::OUTCOMES;

const PRICES: [f64; 5] = [0.5, 1.0, 37.25, 100.0, 1012.5];
const HOUR: i64 = 3_600_000_000_000;

pub struct WhatAModelWasAsked {
    pub question: &'static str,
    pub model: &'static str,
    pub asked: usize,
    pub problems: Vec<String>,
}

fn bar_around(price: f64) -> Bar {
    Bar { start: 0, end: HOUR, prices: BarPrices { open: price, high: price * 1.02, low: price * 0.97, close: price * 1.005 }, finer: false }
}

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

fn nought_or_more(value: f64) -> bool {
    value.is_finite() && value >= 0.0
}

pub struct Asking<'a> {
    question: &'static str,
    model: &'static str,
    values: &'a [(&'static str, Value)],
    asked: usize,
    problems: Vec<String>,
}

impl Asking<'_> {
    fn check(&mut self, holds: bool, what: &str, question: &dyn std::fmt::Debug) {
        self.asked += 1;
        if !holds && self.problems.len() < 20 {
            self.problems.push(format!("{} {} {:?}: {what}, asked {question:?}", self.question, self.model, self.values));
        }
    }
}

fn same(first: f64, second: f64) -> bool {
    first.to_bits() == second.to_bits()
}

pub fn latency(model: &dyn Latency, asking: &mut Asking) {
    for (order, _) in orders_in_bars() {
        let sent = SentOrder {
            security: order.security, number: order.number, what: order.what, order_type: order.order_type, price: order.price, buying: order.buying, size: order.size,
            expiry: Expiry::WhenCancelled, closing_orders: None,
            decided_at: order.decided_at,
        };
        let received = model.received_at(&sent);
        asking.check(received >= sent.decided_at, "the broker has the order before it was decided", &sent);
        asking.check(received == model.received_at(&sent), "two answers to one question", &sent);
    }
}

pub fn units(model: &dyn Units, asking: &mut Asking) {
    for (order, bar) in orders_in_bars() {
        for wanted in [0.0, 0.4, 7.9, 1_000.0] {
            for (held, cash) in [(0.0, 10_000.0), (50.0, 0.0)] {
                let question = UnitsWanted { trade: trade_at_open(order, &bar), wanted, held, cash };
                let traded = model.units_traded(&question);
                asking.check(traded.units.is_finite() && traded.units >= 0.0 && traded.units <= wanted, "units outside nought to those wanted", &question);
                asking.check(same(traded.units, model.units_traded(&question).units), "two answers to one question", &question);
            }
        }
    }
    asking.check(model.finest_step().0 >= 1, "a step below a thousandth of a unit", &"the finest step");
}

pub fn fees(model: &dyn Fees, asking: &mut Asking) {
    for (order, bar) in orders_in_bars() {
        let trade = trade_at_open(order, &bar);
        for units in [0.0, 1.0, 10.0, 1_000.0] {
            let question = TradedUnits { trade, units };
            let fee = model.fee(&question);
            asking.check(nought_or_more(fee), "a fee below nought or no number", &question);
            asking.check(same(fee, model.fee(&question)), "two answers to one question", &question);
        }
        for sum in [0.0, 1.0, 1_000.0, 1_000_000.0] {
            let question = SumToSpend { trade, sum };
            let units = model.units_a_sum_buys(&question);
            asking.check(nought_or_more(units), "units a sum buys below nought or no number", &question);
            let paid = units * trade.price + model.fee(&TradedUnits { trade, units });
            asking.check(units == 0.0 || paid <= sum * (1.0 + 1e-9) + 1e-9, "units whose price and fee the sum does not pay", &question);
            asking.check(same(units, model.units_a_sum_buys(&question)), "two answers to one question", &question);
        }
    }
}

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

pub fn spread(model: &dyn Spread, asking: &mut Asking) {
    for question in at_the_market() {
        told_only_what_is_known(&question, asking);
        let half = model.half_spread(&question);
        asking.check(nought_or_more(half), "half a spread below nought or no number", &question);
        asking.check(same(half, model.half_spread(&question)), "two answers to one question", &question);
    }
}

pub fn slippage(model: &dyn Slippage, asking: &mut Asking) {
    for question in at_the_market() {
        told_only_what_is_known(&question, asking);
        let slipped = model.slippage(&question);
        asking.check(nought_or_more(slipped), "a slippage below nought or no number", &question);
        asking.check(same(slipped, model.slippage(&question)), "two answers to one question", &question);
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

pub fn penetration(model: &dyn Penetration, asking: &mut Asking) {
    for question in limits_in_bars() {
        let distance = model.penetration(&question);
        asking.check(nought_or_more(distance), "a penetration below nought or no number", &question);
        asking.check(same(distance, model.penetration(&question)), "two answers to one question", &question);
        let at_the_open = LimitInBar { bar: question.bar.at_its_open(), ..question };
        asking.check(nought_or_more(model.penetration(&at_the_open)), "a penetration at an open, told the open alone, below nought or no number", &at_the_open);
    }
}

pub fn fill_probability(model: &dyn FillProbability, asking: &mut Asking) {
    for question in limits_in_bars() {
        asking.check(model.fills(&question) == model.fills(&question), "two answers to one question", &question);
    }
}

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

pub fn resolver(model: &dyn Resolver, asking: &mut Asking) {
    for question in cases() {
        let taken = model.outcome_taken(&question);
        let mut allowed = false;
        for (place, outcome) in OUTCOMES.iter().enumerate() {
            if *outcome == taken {
                allowed = question.possible[place];
            }
        }
        asking.check(allowed, "an outcome the bar does not allow", &question);
        asking.check(taken == model.outcome_taken(&question), "two answers to one question", &question);
    }
}

pub fn data_delay(model: &dyn DataDelay, asking: &mut Asking) {
    for name in ["sp500", "macro", ""] {
        let question = DatasetRead { name };
        let delay = model.delay_of(&question);
        asking.check(delay >= 0, "a delay below nought", &question);
        asking.check(delay == model.delay_of(&question), "two answers to one question", &question);
    }
}

fn trade_at(price: f64, buying: bool) -> Trade {
    let order = OrderDetails {
        security: 0, number: 1, what: "market", order_type: "market", price: f64::NAN, buying, size: Size::Units(if buying { 10.0 } else { -10.0 }), decided_at: 1_000, received_at: 2_000,
    };
    Trade { order, moment: HOUR, price, price_shown: price }
}

pub fn settlement(model: &dyn Settlement, asking: &mut Asking) {
    for price in PRICES {
        let question = Sale { trade: trade_at(price, false), units: 10.0, cash: 10.0 * price };
        let settles = model.settles_at(&question);
        asking.check(settles >= question.trade.moment, "a sale's cash that buys before the sale", &question);
        asking.check(settles == model.settles_at(&question), "two answers to one question", &question);
    }
}

pub fn not_enough_cash(model: &dyn NotEnoughCash, asking: &mut Asking) {
    for price in PRICES {
        for (wanted, can_carry) in [(1_000.0, 0.0), (1_000.0, 999.99), (10.0, 3.5)] {
            let question = ShortOfCash { trade: trade_at(price, true), wanted, can_carry };
            let traded = model.trades(&question);
            asking.check(traded.is_finite() && traded >= 0.0 && traded <= can_carry, "more than the account can carry, below nought or no number", &question);
            asking.check(same(traded, model.trades(&question)), "two answers to one question", &question);
        }
    }
}

pub fn orders_when_units_change(model: &dyn OrdersWhenUnitsChange, asking: &mut Asking) {
    for (order, _) in orders_in_bars() {
        let question = WaitingOrder { order, change_at: HOUR * 24 };
        asking.check(model.kept(&question) == model.kept(&question), "two answers to one question", &question);
    }
}

pub fn event_cash(model: &dyn EventCash, asking: &mut Asking) {
    for (known_from, pay_date) in [(0, Some(HOUR * 400)), (HOUR * 500, Some(HOUR * 400)), (-HOUR, None), (HOUR * 2, None)] {
        let question = CashFromEvent { security: 0, takes_effect: HOUR, known_from, pay_date, cash: 125.0 };
        let paid = model.paid_at(&question);
        asking.check(paid >= question.takes_effect && paid >= question.known_from, "cash paid before the event takes effect or is known", &question);
        asking.check(paid == model.paid_at(&question), "two answers to one question", &question);
    }
}

pub fn cash_interest(model: &dyn CashInterest, asking: &mut Asking) {
    for (cash, rate) in [(1_000.0, 0.05), (0.0, 0.05), (250.0, 0.0), (1_000_000.0, 0.2)] {
        let question = CashEarning { moment: HOUR, cash, rate };
        let paid = model.rate_paid(&question);
        asking.check(paid >= 0.0 && paid.is_finite(), "a rate paid below nought or no number", &question);
        asking.check(paid == model.rate_paid(&question), "two answers to one question", &question);
    }
}

pub fn margin(model: &dyn Margin, asking: &mut Asking) {
    for own_money in [-500.0, 0.0, 1_500.0, 10_000.0, 1_000_000.0] {
        let question = OwnMoney { own_money };
        let (for_a_purchase, while_held) = (model.part_for_a_purchase(&question), model.part_while_held(&question));
        asking.check((0.0..=1.0).contains(&for_a_purchase) && (0.0..=1.0).contains(&while_held), "a part of what is held below nought, above one or no number", &question);
        asking.check(same(for_a_purchase, model.part_for_a_purchase(&question)) && same(while_held, model.part_while_held(&question)), "two answers to one question", &question);
        asking.check(model.lends() || (for_a_purchase == 1.0 && while_held == 1.0), "a loan allowed by a model that says it lends nothing", &question);
        let (for_a_short_sale, while_short) = (model.part_for_a_short_sale(&question), model.part_while_short(&question));
        asking.check(for_a_short_sale >= 0.0 && for_a_short_sale.is_finite() && while_short >= 0.0 && while_short.is_finite(), "a part of what is short below nought or no number", &question);
        asking.check(same(for_a_short_sale, model.part_for_a_short_sale(&question)) && same(while_short, model.part_while_short(&question)), "two answers to one question", &question);
        asking.check(model.it_may_sell_short(&question) == model.it_may_sell_short(&question), "two answers to one question", &question);
    }
}

pub fn short_selling(model: &dyn ShortSelling, asking: &mut Asking) {
    for security in [0, 7] {
        let question = ShortSale { security, moment: HOUR };
        let it_may = model.it_may_be_sold_short(&question);
        asking.check(it_may == model.it_may_be_sold_short(&question), "two answers to one question", &question);
        asking.check(model.it_ever_sells_short() || !it_may, "a short sale allowed by a model that says it sells nothing short", &question);
    }
}

pub fn held_and_short_together(model: &dyn HeldAndShortTogether, asking: &mut Asking) {
    for security in [0, 7] {
        let question = BothSides { security, moment: HOUR };
        asking.check(model.it_is_allowed(&question) == model.it_is_allowed(&question), "two answers to one question", &question);
    }
}

pub fn borrow_fee(model: &dyn BorrowFee, asking: &mut Asking) {
    for worth in [1.0, 2_500.0, 1_000_000.0] {
        let question = ShortHeld { security: 0, moment: HOUR, worth };
        let charged = model.rate_charged(&question);
        asking.check(charged >= 0.0 && charged.is_finite(), "a rate charged below nought or no number", &question);
        asking.check(charged == model.rate_charged(&question), "two answers to one question", &question);
        asking.check(model.it_ever_charges() || charged == 0.0, "a fee charged by a model that says it never charges", &question);
    }
}

pub fn loan_interest(model: &dyn LoanInterest, asking: &mut Asking) {
    for (loan, rate) in [(1_000.0, 0.05), (250.0, 0.0), (1_000_000.0, 0.2)] {
        let question = LoanCosting { moment: HOUR, loan, rate };
        let charged = model.rate_charged(&question);
        asking.check(charged >= 0.0 && charged.is_finite(), "a rate charged below nought or no number", &question);
        asking.check(charged == model.rate_charged(&question), "two answers to one question", &question);
    }
}

pub fn fractions_after_events(model: &dyn FractionsAfterEvents, asking: &mut Asking) {
    for (units, fraction) in [(1.4, 0.4), (4.5, 0.5), (0.2, 0.2)] {
        let question = FractionLeft { security: 0, moment: HOUR, units, fraction };
        asking.check(model.kept(&question) == model.kept(&question), "two answers to one question", &question);
    }
}

pub fn exits_with_no_payout(model: &dyn ExitsWithNoPayout, asking: &mut Asking) {
    for units in [1.0, 27.5] {
        let question = ExitWithoutPayout { security: 0, moment: HOUR, units };
        asking.check(model.stops_the_run(&question) == model.stops_the_run(&question), "two answers to one question", &question);
    }
}

pub fn order_type(model: &dyn OrderType, asking: &mut Asking) {
    let (buying, selling) = (Side { buying: true }, Side { buying: false });
    for side in [buying, selling] {
        let level = model.level(&side);
        if let Some(level) = level {
            asking.check(nought_or_more(level.price), "a level below nought or no number", &side);
        }
        asking.check(level == model.level(&side), "two answers to one question", &side);
        asking.check(model.trades_at_the_market() == model.trades_at_the_market(), "two answers to one question", &side);
    }
    if let (Some(to_buy), Some(to_sell)) = (model.level(&buying), model.level(&selling)) {
        asking.check(to_buy.comes_down != to_sell.comes_down, "a buy and a sale that wait on one side", &buying);
    }
}

pub fn every_model_of<Trait: ?Sized>(question: &'static str, models: &[ListedModel<Trait>], keeps: fn(&Trait, &mut Asking), told: &mut Vec<WhatAModelWasAsked>) {
    for model in models {
        let mut asked = 0;
        let mut problems = Vec::new();
        for values in value_sets(question, model.name, model.settings) {
            let built = built_with(model, &values);
            let mut asking = Asking { question, model: model.name, values: &values, asked: 0, problems: Vec::new() };
            keeps(&*built, &mut asking);
            asked += asking.asked;
            problems.extend(asking.problems);
        }
        told.push(WhatAModelWasAsked { question, model: model.name, asked, problems });
    }
}

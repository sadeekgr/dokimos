use super::*;
use crate::broker::made_up::{NO_PENETRATION, NoFinerBars, at, hour_from, profile};
use crate::broker::made_up::order_type_with;
use crate::broker::models::questions::Side;
use crate::chance::Chance;

const BOTH_CAN_FILL: CanFill = CanFill { stop: true, target: true };
const AT_ITS_FIRST_PRICE: bool = true;
const AT_ITS_OTHER_PRICES: bool = false;

fn bought(units: f64, limit: f64, anchor: Anchor) -> Entry {
    let order = OrderDetails { security: 0, number: 1, what: "limit", order_type: "limit", price: limit, buying: true, size: Size::Units(units), decided_at: 0, received_at: 0 };
    Entry { id: 1, where_taken: WhereTaken { order, level: Some(Level { price: limit, comes_down: true, behind_others: true }), bar_number: 0, anchor, at: at(11, 0) }, units }
}

fn closing_order(its_type: &NamedOrderType, price: f64) -> ClosingOrder<'_> {
    ClosingOrder { its_type, price, level: its_type.model.level(&Side { buying: false }), fills_in: [true; 4] }
}

fn as_seen(filled: Option<ClosingOrderFilled>) -> Option<(Outcome, f64, bool)> {
    match filled {
        Some(filled) => Some((filled.outcome, filled.price, filled.at_the_open)),
        None => None,
    }
}

fn cases_as_seen(cases: &[CaseThatCannotBeTold]) -> Vec<([bool; 3], Outcome, u8)> {
    let mut seen = Vec::new();
    for case in cases {
        seen.push((case.possible, case.taken, case.settled_by));
    }
    seen
}

// 10 units bought at 98 inside an hour that opens at 100, with a stop-loss at 96 and a take-profit at 102. Each row
// (high, low, close): what fills as the hour's other prices are known, and the case listed where the hour cannot tell.
#[test]
fn closing_orders_placed_inside_a_bar_meet_what_comes_after_the_purchase() {
    let models = profile(&[NO_PENETRATION]);
    let (stop, target) = (order_type_with("stop", &[("price", 96.0)]), order_type_with("limit", &[("price", 102.0)]));
    let closing_orders = StopLossAndTakeProfit { stop_loss: Some(closing_order(&stop, 96.0)), take_profit: Some(closing_order(&target, 102.0)) };
    let end = AT_ITS_OTHER_PRICES;
    let rows = [
        ((101.0, 97.0, 99.0), None, vec![]),
        ((101.0, 95.0, 97.0), Some((Outcome::Stop, 96.0, end)), vec![]),
        ((104.0, 97.0, 103.0), Some((Outcome::Target, 102.0, end)), vec![]),
        ((103.0, 97.0, 100.0), None, vec![([true, false, true], Outcome::Nothing, BY_THE_RULE)]),
        ((103.0, 95.0, 100.0), Some((Outcome::Stop, 96.0, end)), vec![([false, true, true], Outcome::Stop, BY_THE_RULE)]),
    ];
    for ((high, low, close), expected, expected_cases) in rows {
        let mut cases = Vec::new();
        let hour = hour_from(10, 100.0, high, low, close);
        let filled = closing_order_at_the_other_prices(&hour, 0, Anchor::Level(98.0), &bought(10.0, 98.0, Anchor::Level(98.0)), &closing_orders, BOTH_CAN_FILL, &Sessions::AlwaysOpen, &models, &mut NoFinerBars, &mut cases);
        assert_eq!(as_seen(filled), expected, "high {high}, low {low}, close {close}");
        assert_eq!(cases_as_seen(&cases), expected_cases, "high {high}, low {low}, close {close}");
    }
}

// Buy 6 with a limit at 105.39 and a stop-loss at 105.38; the minute opens at 105.55 and goes down to 105.30. Coming down,
// the price was at 105.39 before 105.38.
#[test]
fn a_stop_loss_just_below_the_purchase_in_its_minute_closes_it_there() {
    let models = profile(&[NO_PENETRATION]);
    let stop = order_type_with("stop", &[("price", 105.38)]);
    let closing_orders = StopLossAndTakeProfit { stop_loss: Some(closing_order(&stop, 105.38)), take_profit: None };
    let minute = hour_from(10, 105.55, 105.60, 105.30, 105.40);
    let filled = closing_order_at_the_other_prices(&minute, 0, Anchor::Level(105.39), &bought(6.0, 105.39, Anchor::Level(105.39)), &closing_orders, BOTH_CAN_FILL, &Sessions::AlwaysOpen, &models, &mut NoFinerBars, &mut Vec::new());
    assert_eq!(as_seen(filled), Some((Outcome::Stop, 105.38, AT_ITS_OTHER_PRICES)));
}

// The same lot, held from before the hour: each row (open, high, low, close), what its first price fills, and what its
// other prices fill.
#[test]
fn closing_orders_of_a_lot_held_from_before_the_bar_meet_its_first_price_then_its_range() {
    let models = profile(&[NO_PENETRATION]);
    let (stop, target) = (order_type_with("stop", &[("price", 96.0)]), order_type_with("limit", &[("price", 102.0)]));
    let closing_orders = StopLossAndTakeProfit { stop_loss: Some(closing_order(&stop, 96.0)), take_profit: Some(closing_order(&target, 102.0)) };
    let lot = bought(10.0, 98.0, Anchor::Level(98.0));
    let (start, end) = (AT_ITS_FIRST_PRICE, AT_ITS_OTHER_PRICES);
    let rows = [
        ((95.0, 97.0, 94.0, 96.0), Some((Outcome::Stop, 95.0, start)), None),
        ((103.0, 104.0, 102.5, 103.5), Some((Outcome::Target, 103.0, start)), None),
        ((100.0, 101.0, 99.0, 100.0), None, None),
        ((100.0, 101.0, 95.0, 97.0), None, Some((Outcome::Stop, 96.0, end))),
    ];
    for ((open, high, low, close), at_the_first_price, at_the_other_prices) in rows {
        let hour = hour_from(10, open, high, low, close);
        assert_eq!(as_seen(closing_order_at_a_price_made_alone(hour.at_its_open(), true, &lot, &closing_orders, &models, BOTH_CAN_FILL)), at_the_first_price, "open {open}");
        if at_the_first_price.is_none() {
            let filled = closing_order_at_the_other_prices(&hour, 0, Anchor::Open, &lot, &closing_orders, BOTH_CAN_FILL, &Sessions::AlwaysOpen, &models, &mut NoFinerBars, &mut Vec::new());
            assert_eq!(as_seen(filled), at_the_other_prices, "open {open}");
        }
    }
}

#[test]
fn closing_orders_of_a_lot_taken_at_the_official_close_meet_nothing_of_its_bar() {
    let models = profile(&[NO_PENETRATION]);
    let (stop, target) = (order_type_with("stop", &[("price", 96.0)]), order_type_with("limit", &[("price", 102.0)]));
    let closing_orders = StopLossAndTakeProfit { stop_loss: Some(closing_order(&stop, 96.0)), take_profit: Some(closing_order(&target, 102.0)) };
    let mut cases = Vec::new();
    let hour = hour_from(10, 100.0, 103.0, 95.0, 100.0);
    let filled = closing_order_at_the_other_prices(&hour, 0, Anchor::Close, &bought(10.0, 98.0, Anchor::Close), &closing_orders, BOTH_CAN_FILL, &Sessions::AlwaysOpen, &models, &mut NoFinerBars, &mut cases);
    assert!(filled.is_none() && cases.is_empty());
}

// The hour that may reach the stop-loss at 96 or the take-profit at 102, with a fee of 1 an order, half a spread of a
// tenth of a percent and a stop's slippage of a fifth of a percent. Sold at the stop: 10 units at 96 less three tenths
// of a percent, less the fee. Sold at the take-profit, a limit: 10 at 102, less the fee.
#[test]
fn each_outcome_of_a_bar_that_cannot_tell_is_worth_what_it_brings_in_after_its_own_costs() {
    let models = profile(&[NO_PENETRATION, ("fees", "by_parts", &[("per_order", 1.0)]), ("spread", "fixed", &[("half_spread_percentage_of_price", 0.1)]), ("slippage", "by_order_kind", &[("stop_percentage_of_price", 0.2)])]);
    let (stop, target) = (order_type_with("stop", &[("price", 96.0)]), order_type_with("limit", &[("price", 102.0)]));
    let closing_orders = StopLossAndTakeProfit { stop_loss: Some(closing_order(&stop, 96.0)), take_profit: Some(closing_order(&target, 102.0)) };
    let (hour, lot) = (hour_from(10, 100.0, 103.0, 95.0, 100.0), bought(10.0, 98.0, Anchor::Level(98.0)));
    let in_a_bar = closing_orders_in(&hour, Anchor::Level(98.0), &lot, &closing_orders, &models, true, true);
    let worth = worth_of_each_outcome(&in_a_bar, &hour, &lot, &closing_orders, &models);
    assert_eq!(in_a_bar.possible, [false, true, true]);
    assert!(worth[0].is_nan());
    assert!((worth[1] - 956.12).abs() < 1e-9, "the stop-loss is worth {}", worth[1]);
    assert!((worth[2] - 1_019.0).abs() < 1e-9, "the take-profit is worth {}", worth[2]);
}

// Lot 7 was split off a lot that order 1 opened: its closing orders are known by 7.
#[test]
fn a_closing_order_is_known_by_its_lot_s_id_and_sells_the_lot_s_units() {
    let stop = order_type_with("stop", &[("price", 96.0)]);
    let split_off = Entry { id: 7, units: 4.0, ..bought(10.0, 98.0, Anchor::Open) };
    let details = closing_order_details(&split_off, &closing_order(&stop, 96.0), STOP_LOSS);
    assert_eq!((details.number, details.size, details.received_at, details.what), (7, Size::Units(-4.0), at(11, 0), STOP_LOSS));
}

// Handed whole, so the rule itself must leave the rest of the hour unread. Of a lot held, and of a lot sold short with
// the same two prices the other way round.
#[test]
fn two_hours_alike_in_their_first_price_fill_the_same_closing_order_at_it() {
    let models = profile(&[NO_PENETRATION]);
    let (mut filled_of_a_lot_held, mut filled_of_a_lot_sold_short) = (0, 0);
    for seed in 0..1_000 {
        let mut chance = Chance::seeded(seed);
        let open = 95.0 + chance.cents_below(1_000);
        let (stop_price, target_price) = (open - 2.0 + chance.cents_below(300), open - 1.0 + chance.cents_below(300));
        let (stop, target) = (order_type_with("stop", &[("price", stop_price)]), order_type_with("limit", &[("price", target_price)]));
        let closing_orders = StopLossAndTakeProfit { stop_loss: Some(closing_order(&stop, stop_price)), take_profit: Some(closing_order(&target, target_price)) };
        let mut hours = Vec::new();
        for _ in 0..2 {
            let (low, high) = (open - chance.cents_below(400), open + chance.cents_below(400));
            hours.push(hour_from(10, open, high, low, low + chance.cents_below(((high - low) * 100.0) as u64 + 1)));
        }
        let lot = bought(10.0, 98.0, Anchor::Open);
        let one = as_seen(closing_order_at_a_price_made_alone(hours[0], true, &lot, &closing_orders, &models, BOTH_CAN_FILL));
        assert_eq!(one, as_seen(closing_order_at_a_price_made_alone(hours[1], true, &lot, &closing_orders, &models, BOTH_CAN_FILL)), "seed {seed}");
        filled_of_a_lot_held += one.is_some() as usize;
        let (stop_above, target_below) = (order_type_with("stop", &[("price", target_price)]), order_type_with("limit", &[("price", stop_price)]));
        let of_a_short = StopLossAndTakeProfit { stop_loss: Some(closing_order_of_a_short(&stop_above, target_price)), take_profit: Some(closing_order_of_a_short(&target_below, stop_price)) };
        let lot = sold_short(10.0, 102.0, Anchor::Open);
        let one = as_seen(closing_order_at_a_price_made_alone(hours[0], true, &lot, &of_a_short, &models, BOTH_CAN_FILL));
        assert_eq!(one, as_seen(closing_order_at_a_price_made_alone(hours[1], true, &lot, &of_a_short, &models, BOTH_CAN_FILL)), "seed {seed}, sold short");
        filled_of_a_lot_sold_short += one.is_some() as usize;
    }
    assert!(filled_of_a_lot_held > 200 && filled_of_a_lot_sold_short > 200, "{filled_of_a_lot_held} of a lot held, {filled_of_a_lot_sold_short} of a lot sold short");
}

fn sold_short(units: f64, limit: f64, anchor: Anchor) -> Entry {
    let order = OrderDetails { security: 0, number: 1, what: "limit", order_type: "limit", price: limit, buying: false, size: Size::Units(-units), decided_at: 0, received_at: 0 };
    Entry { id: 1, where_taken: WhereTaken { order, level: Some(Level { price: limit, comes_down: false, behind_others: true }), bar_number: 0, anchor, at: at(11, 0) }, units: -units }
}

fn closing_order_of_a_short(its_type: &NamedOrderType, price: f64) -> ClosingOrder<'_> {
    ClosingOrder { its_type, price, level: its_type.model.level(&Side { buying: true }), fills_in: [true; 4] }
}

// 10 units sold short at 102 inside an hour that opens at 100, with a stop-loss at 104 and a take-profit at 98. Each
// row (high, low, close): what fills as the hour's other prices are known, and the case listed where the hour cannot
// tell. 102 and 104 are both above the first price, so 102 came first; from 102 the price still travels to the close.
#[test]
fn the_closing_orders_of_a_lot_sold_short_inside_a_bar_meet_what_comes_after_the_sale() {
    let models = profile(&[NO_PENETRATION]);
    let (stop, target) = (order_type_with("stop", &[("price", 104.0)]), order_type_with("limit", &[("price", 98.0)]));
    let closing_orders = StopLossAndTakeProfit { stop_loss: Some(closing_order_of_a_short(&stop, 104.0)), take_profit: Some(closing_order_of_a_short(&target, 98.0)) };
    let end = AT_ITS_OTHER_PRICES;
    let rows = [
        ((103.0, 99.0, 101.0), None, vec![]),
        ((105.0, 99.0, 103.0), Some((Outcome::Stop, 104.0, end)), vec![]),
        ((103.0, 96.0, 97.0), Some((Outcome::Target, 98.0, end)), vec![]),
        ((103.0, 97.0, 100.0), None, vec![([true, false, true], Outcome::Nothing, BY_THE_RULE)]),
        ((105.0, 97.0, 100.0), Some((Outcome::Stop, 104.0, end)), vec![([false, true, true], Outcome::Stop, BY_THE_RULE)]),
    ];
    for ((high, low, close), expected, expected_cases) in rows {
        let mut cases = Vec::new();
        let hour = hour_from(10, 100.0, high, low, close);
        let filled = closing_order_at_the_other_prices(&hour, 0, Anchor::Level(102.0), &sold_short(10.0, 102.0, Anchor::Level(102.0)), &closing_orders, BOTH_CAN_FILL, &Sessions::AlwaysOpen, &models, &mut NoFinerBars, &mut cases);
        assert_eq!(as_seen(filled), expected, "high {high}, low {low}, close {close}");
        assert_eq!(cases_as_seen(&cases), expected_cases, "high {high}, low {low}, close {close}");
    }
}

// Sell 6 short with a limit at 105.39 and a stop-loss at 105.40; the minute opens at 105.20 and goes up to 105.45.
// Going up, the price was at 105.39 before 105.40.
#[test]
fn a_stop_loss_just_above_the_short_sale_in_its_minute_closes_it_there() {
    let models = profile(&[NO_PENETRATION]);
    let stop = order_type_with("stop", &[("price", 105.4)]);
    let closing_orders = StopLossAndTakeProfit { stop_loss: Some(closing_order_of_a_short(&stop, 105.4)), take_profit: None };
    let minute = hour_from(10, 105.2, 105.45, 105.15, 105.3);
    let filled = closing_order_at_the_other_prices(&minute, 0, Anchor::Level(105.39), &sold_short(6.0, 105.39, Anchor::Level(105.39)), &closing_orders, BOTH_CAN_FILL, &Sessions::AlwaysOpen, &models, &mut NoFinerBars, &mut Vec::new());
    assert_eq!(as_seen(filled), Some((Outcome::Stop, 105.4, AT_ITS_OTHER_PRICES)));
}

// The same lot sold short, from before the hour: each row (open, high, low, close), what its first price fills, and
// what its other prices fill. A first price above the stop-loss buys back at it, and so does one below the
// take-profit.
#[test]
fn the_closing_orders_of_a_lot_sold_short_before_the_bar_meet_its_first_price_then_its_range() {
    let models = profile(&[NO_PENETRATION]);
    let (stop, target) = (order_type_with("stop", &[("price", 104.0)]), order_type_with("limit", &[("price", 98.0)]));
    let closing_orders = StopLossAndTakeProfit { stop_loss: Some(closing_order_of_a_short(&stop, 104.0)), take_profit: Some(closing_order_of_a_short(&target, 98.0)) };
    let lot = sold_short(10.0, 102.0, Anchor::Level(102.0));
    let (start, end) = (AT_ITS_FIRST_PRICE, AT_ITS_OTHER_PRICES);
    let rows = [
        ((105.0, 106.0, 103.0, 104.0), Some((Outcome::Stop, 105.0, start)), None),
        ((97.0, 97.5, 96.0, 96.5), Some((Outcome::Target, 97.0, start)), None),
        ((100.0, 101.0, 99.0, 100.0), None, None),
        ((100.0, 105.0, 99.0, 103.0), None, Some((Outcome::Stop, 104.0, end))),
        ((100.0, 101.0, 97.0, 99.0), None, Some((Outcome::Target, 98.0, end))),
    ];
    for ((open, high, low, close), at_the_first_price, at_the_other_prices) in rows {
        let hour = hour_from(10, open, high, low, close);
        assert_eq!(as_seen(closing_order_at_a_price_made_alone(hour.at_its_open(), true, &lot, &closing_orders, &models, BOTH_CAN_FILL)), at_the_first_price, "open {open}");
        if at_the_first_price.is_none() {
            let filled = closing_order_at_the_other_prices(&hour, 0, Anchor::Open, &lot, &closing_orders, BOTH_CAN_FILL, &Sessions::AlwaysOpen, &models, &mut NoFinerBars, &mut Vec::new());
            assert_eq!(as_seen(filled), at_the_other_prices, "open {open}");
        }
    }
}

// The hour that may reach the stop-loss at 104 or the take-profit at 98 of 10 units sold short, with a fee of 1 an
// order, half a spread of a tenth of a percent and a stop's slippage of a fifth of a percent. Bought back at the stop:
// 10 units at 104 and three tenths of a percent, 1,043.12, and the fee. Bought back at the take-profit, a limit: 10 at
// 98, and the fee. Each is what it costs, below nought, so the stop-loss is worth the least.
#[test]
fn each_outcome_of_a_bar_that_cannot_tell_a_short_is_worth_what_buying_it_back_costs_with_its_own_costs() {
    let models = profile(&[NO_PENETRATION, ("fees", "by_parts", &[("per_order", 1.0)]), ("spread", "fixed", &[("half_spread_percentage_of_price", 0.1)]), ("slippage", "by_order_kind", &[("stop_percentage_of_price", 0.2)])]);
    let (stop, target) = (order_type_with("stop", &[("price", 104.0)]), order_type_with("limit", &[("price", 98.0)]));
    let closing_orders = StopLossAndTakeProfit { stop_loss: Some(closing_order_of_a_short(&stop, 104.0)), take_profit: Some(closing_order_of_a_short(&target, 98.0)) };
    let (hour, lot) = (hour_from(10, 100.0, 105.0, 97.0, 100.0), sold_short(10.0, 102.0, Anchor::Level(102.0)));
    let in_a_bar = closing_orders_in(&hour, Anchor::Level(102.0), &lot, &closing_orders, &models, true, true);
    let worth = worth_of_each_outcome(&in_a_bar, &hour, &lot, &closing_orders, &models);
    assert_eq!(in_a_bar.possible, [false, true, true]);
    assert!(worth[0].is_nan());
    assert!((worth[1] + 1_044.12).abs() < 1e-9, "the stop-loss is worth {}", worth[1]);
    assert!((worth[2] + 981.0).abs() < 1e-9, "the take-profit is worth {}", worth[2]);
    let no_higher_than_103 = hour_from(10, 100.0, 103.0, 97.0, 100.0);
    let still_short_or_the_take_profit = closing_orders_in(&no_higher_than_103, Anchor::Level(102.0), &lot, &closing_orders, &models, true, true);
    let worth = worth_of_each_outcome(&still_short_or_the_take_profit, &no_higher_than_103, &lot, &closing_orders, &models);
    assert_eq!((still_short_or_the_take_profit.possible, worth[0]), ([true, false, true], -1_000.0));
}

// Lot 7 was split off a lot sold short that order 1 opened: its closing orders are known by 7, and buy its 4 units.
#[test]
fn a_closing_order_of_a_lot_sold_short_is_known_by_its_lot_s_id_and_buys_the_lot_s_units_back() {
    let stop = order_type_with("stop", &[("price", 104.0)]);
    let split_off = Entry { id: 7, units: -4.0, ..sold_short(10.0, 102.0, Anchor::Open) };
    let details = closing_order_details(&split_off, &closing_order_of_a_short(&stop, 104.0), STOP_LOSS);
    assert_eq!((details.number, details.size, details.buying, details.received_at, details.what), (7, Size::Units(4.0), true, at(11, 0), STOP_LOSS));
    let held = closing_order_details(&bought(10.0, 98.0, Anchor::Open), &closing_order(&stop, 96.0), STOP_LOSS);
    assert!(!held.buying);
}

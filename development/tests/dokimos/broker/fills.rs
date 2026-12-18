use super::*;
use crate::broker::made_up::{at, hour_from};
use crate::broker::made_up::order_type_with;
use crate::broker::models::questions::Side;
use crate::chance::Chance;
use crate::engine::clock::Days;

const CENT: f64 = 0.01;

// The first profile's models, with ticks of a cent: a limit must be gone through by one cent.
fn first_profile() -> BrokerModels {
    BrokerModels::from_profile(&[], vec![(0.0, CENT)]).unwrap()
}

fn one_unit(named: &str, price: f64, buying: bool) -> (OrderDetails, Option<Level>) {
    let given: &[(&str, f64)] = if named == "market" { &[] } else { &[("price", price)] };
    let order_type = order_type_with(named, given);
    let size = Size::Units(if buying { 1.0 } else { -1.0 });
    let details = OrderDetails { security: 0, number: 1, what: order_type.name, order_type: order_type.name, price, buying, size, decided_at: 0, received_at: 0 };
    (details, order_type.model.level(&Side { buying }))
}

// Each row: the price at the first price, and at the other prices, of the hour from ten, which opens at 100, goes down
// to 97 and up to 103, and ends at 102; then at an official close of 102. A limit must be gone through by a cent, so at
// the close a sale with a limit at 101.50 fills, at 102, and a purchase with a limit at 101 does not.
#[test]
fn an_order_gets_the_first_price_or_its_own_where_the_hour_reaches_it_and_an_official_close_at_its_level_or_beyond() {
    let (models, hour) = (first_profile(), hour_from(10, 100.0, 103.0, 97.0, 102.0));
    let cases = [
        ("buy at the market", "market", f64::NAN, true, Some((100.0, Anchor::Open)), Some((102.0, Anchor::Close)), Some((102.0, Anchor::Close))),
        ("buy with a limit at 98", "limit", 98.0, true, None, Some((98.0, Anchor::Level(98.0 - CENT))), None),
        ("buy with a limit at 101, opened below", "limit", 101.0, true, Some((100.0, Anchor::Open)), Some((101.0, Anchor::Level(101.0 - CENT))), None),
        ("buy with a limit at 100, only touched at the open", "limit", 100.0, true, None, Some((100.0, Anchor::Level(100.0 - CENT))), None),
        ("buy with a stop at 102.50", "stop", 102.5, true, None, Some((102.5, Anchor::Level(102.5))), None),
        ("sell with a limit at 101.50", "limit", 101.5, false, None, Some((101.5, Anchor::Level(101.5 + CENT))), Some((102.0, Anchor::Close))),
        ("sell with a stop at 98", "stop", 98.0, false, None, Some((98.0, Anchor::Level(98.0))), None),
    ];
    for (case, named, price, buying, first_price, other_prices, official_close) in cases {
        let (order, level) = one_unit(named, price, buying);
        assert_eq!(price_made_alone(hour, true, &order, level, &models), first_price, "{case}, at the first price");
        assert_eq!(price_at_its_other_prices(hour, &order, level, &models), other_prices, "{case}, at the other prices");
        assert_eq!(price_made_alone(hour, false, &order, level, &models), official_close, "{case}, at an official close of 102");
    }
}

// One day: the pre-market from 7:00, the regular session from 9:00 to 16:00, after-hours until 18:00. A limit fills in
// all three, an order at the market in the regular session only. A market always open is of one type at every moment,
// where only the order types the profile names for it fill: neither of those two, and a stop that fills there alone.
#[test]
fn a_bar_is_of_the_session_type_of_its_start_and_fills_the_order_types_that_fill_in_it() {
    let sessions = Sessions::OnDays(Days { hours_start: vec![at(7, 0)], session_start: vec![at(9, 0)], session_end: vec![at(16, 0)], hours_end: vec![at(18, 0)] });
    let (in_all_three, in_the_regular_session, only_where_always_open) = ([true, true, true, false], [false, true, false, false], [false, false, false, true]);
    let cases = [
        (at(6, 59), SessionOfABar::Closed, false, false),
        (at(7, 0), SessionOfABar::OfType(PRE_MARKET), true, false),
        (at(8, 59), SessionOfABar::OfType(PRE_MARKET), true, false),
        (at(9, 0), SessionOfABar::OfType(REGULAR), true, true),
        (at(15, 59), SessionOfABar::OfType(REGULAR), true, true),
        (at(16, 0), SessionOfABar::OfType(AFTER_HOURS), true, false),
        (at(18, 0), SessionOfABar::Closed, false, false),
    ];
    for (start, session, a_limit_fills, the_market_fills) in cases {
        assert_eq!(session_of_the_bar_from(&sessions, start), session, "a bar from {start}");
        assert_eq!((it_fills_in(&in_all_three, session), it_fills_in(&in_the_regular_session, session)), (a_limit_fills, the_market_fills), "a bar from {start}");
        assert_eq!(it_can_fill_at(&sessions, &in_the_regular_session, start), the_market_fills, "a bar from {start}");
        assert!(!it_can_fill_at(&sessions, &only_where_always_open, start), "a bar from {start}");
    }
    let always_open = Sessions::AlwaysOpen;
    for start in [at(3, 0), at(12, 0), at(23, 59)] {
        assert_eq!(session_of_the_bar_from(&always_open, start), SessionOfABar::OfType(ALWAYS_OPEN), "a bar from {start}");
        let fills = (it_can_fill_at(&always_open, &in_all_three, start), it_can_fill_at(&always_open, &in_the_regular_session, start), it_can_fill_at(&always_open, &only_where_always_open, start));
        assert_eq!(fills, (false, false, true), "a bar from {start}");
    }
    assert!(always_open.days().is_none() && sessions.days().is_some());
}

fn hour_drawn_from(open: f64, chance: &mut Chance) -> Bar {
    let (high, low) = (open + chance.cents_below(500), open - chance.cents_below(500));
    hour_from(10, open, high, low, low + chance.cents_below(((high - low) / CENT) as u64 + 1))
}

// Handed whole, so the rule itself must leave the rest of the hour unread.
#[test]
fn two_hours_alike_in_their_first_price_give_every_order_the_same_at_it() {
    let models = first_profile();
    for seed in 0..1_000 {
        let mut chance = Chance::seeded(seed);
        let open = 90.0 + chance.cents_below(2_000);
        let (one, other) = (hour_drawn_from(open, &mut chance), hour_drawn_from(open, &mut chance));
        let named = ["market", "limit", "stop"][chance.below(3) as usize];
        let (order, level) = one_unit(named, open - 2.0 + chance.cents_below(400), chance.below(2) == 0);
        assert_eq!(price_made_alone(one, true, &order, level, &models), price_made_alone(other, true, &order, level, &models), "seed {seed}");
    }
}

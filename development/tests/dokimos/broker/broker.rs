use super::*;
use crate::broker::made_up::{NO_PENETRATION, NoFinerBars, at, hour_from, profile};
use crate::broker::orders::{BY_THE_RULE, ClosingOrderPrices};
use crate::broker::made_up::order_type_with;
use crate::engine::clock::Days;

const SPY: usize = 0;
const AAPL: usize = 1;
const EVERY_TYPE_FILLS_ALWAYS: [(&str, FillsIn); 3] = [("market", [true; 4]), ("limit", [true; 4]), ("stop", [true; 4])];

fn models_with(named: &[(&str, &str, &[(&str, f64)])]) -> BrokerModels {
    let mut with_no_penetration = vec![NO_PENETRATION];
    with_no_penetration.extend_from_slice(named);
    profile(&with_no_penetration)
}

// Decided as it reaches the broker, from its first bar's start.
fn order(id: u64, security: usize, named: &str, price: f64, size: Size, received_at: i64, first_bar: usize) -> OrderHeld {
    let given: &[(&str, f64)] = if named == "market" { &[] } else { &[("price", price)] };
    let its_type = order_type_with(named, given);
    let details = OrderDetails { security, number: id, what: its_type.name, order_type: its_type.name, price, buying: size.buys(), size, decided_at: received_at, received_at };
    OrderHeld { details, its_type, lot: None, lot_is_sold_short: false, in_fractions: false, closing_orders: None, expiry: Expiry::WhenCancelled, first_bar, first_official_close: 0 }
}

fn closing_orders(stop: f64, target: f64) -> Option<Box<ClosingOrdersWanted>> {
    let stop_loss = if stop.is_nan() { None } else { Some(order_type_with("stop", &[("price", stop)])) };
    let take_profit = if target.is_nan() { None } else { Some(order_type_with("limit", &[("price", target)])) };
    Some(Box::new(ClosingOrdersWanted { prices: ClosingOrderPrices { stop, target }, stop_loss, take_profit }))
}

// Each (security, bar number, bar): their first prices at the hour's start, then their other prices at its end.
fn the_hour(broker: &mut Broker, bars: &[(usize, usize, Bar)], account: &mut AccountWithClosingOrders, models: &mut BrokerModels) {
    let (mut first, mut other) = (Vec::new(), Vec::new());
    for (security, bar_number, bar) in bars {
        first.push(PriceKnown { security: *security, known: Known::PartOfABar(*bar_number, PartOfABar::FirstPrice), bar: bar.at_its_open(), known_at: bar.start });
        other.push(PriceKnown { security: *security, known: Known::PartOfABar(*bar_number, PartOfABar::OtherPrices), bar: *bar, known_at: bar.end });
    }
    assert!(broker.check(&first, bars[0].2.start, account, models, &mut NoFinerBars).is_ok());
    assert!(broker.check(&other, bars[0].2.end, account, models, &mut NoFinerBars).is_ok());
}

fn fills_seen(broker: &Broker) -> Vec<(i64, usize, f64, f64, &'static str, u64, &'static str)> {
    let mut seen = Vec::new();
    for fill in &broker.fills {
        let recorded = &fill.recorded;
        seen.push((recorded.moment, recorded.security, recorded.units, recorded.price, recorded.what, recorded.number, recorded.in_its_bar));
    }
    seen
}

fn endings_seen<'a>(broker: &'a Broker) -> Vec<(u64, &'a str, bool)> {
    let mut seen = Vec::new();
    for ending in &broker.endings {
        seen.push((ending.id, ending.ending.as_str(), ending.traded));
    }
    seen
}

fn units_of(account: &AccountWithClosingOrders, security: usize) -> f64 {
    account.units_of(security).as_units()
}

// The hour from ten opens at 100, goes down to 95 and up to 103, and ends at 100. Ten units bought at its first price,
// with a stop-loss at 96 and a take-profit at 102: the hour reaches both after the purchase, and the cautious rule takes
// the stop-loss.
#[test]
fn a_purchase_gets_the_first_price_and_its_closing_orders_meet_the_rest_of_the_hour() {
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(10_000.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    broker.order_reaches_it(OrderHeld { closing_orders: closing_orders(96.0, 102.0), ..order(1, SPY, "market", f64::NAN, Size::Units(10.0), at(9, 59), 0) }, &models).unwrap();
    the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 103.0, 95.0, 100.0))], &mut account, &mut models);
    assert_eq!(fills_seen(&broker), vec![(at(10, 0), SPY, 10.0, 100.0, "market", 1, "open"), (at(11, 0), SPY, -10.0, 96.0, STOP_LOSS, 1, "level")]);
    assert_eq!(endings_seen(&broker), vec![(1, FILLED, true), (1, THE_STOP_LOSS_FILLED, true)]);
    assert_eq!((account.cash, units_of(&account, SPY), account.lots.every().len()), (9_960.0, 0.0, 0));
    let case = &broker.cases_that_cannot_be_told[0];
    assert_eq!((broker.cases_that_cannot_be_told.len(), case.possible, case.taken, case.settled_by), (1, [false, true, true], Outcome::Stop, BY_THE_RULE));
}

// A limit at 98 with a stop-loss at 96, in an hour that opens at 100, goes down to 95 and ends at 97: 98 and 96 are both
// below the first price, so 98 came first, and the stop-loss is met later in the same hour.
#[test]
fn a_lot_taken_at_a_level_inside_a_bar_meets_its_closing_orders_in_the_rest_of_that_bar() {
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(10_000.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    broker.order_reaches_it(OrderHeld { closing_orders: closing_orders(96.0, 102.0), ..order(1, SPY, "limit", 98.0, Size::Units(10.0), at(9, 59), 0) }, &models).unwrap();
    the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 101.0, 95.0, 97.0))], &mut account, &mut models);
    assert_eq!(fills_seen(&broker), vec![(at(11, 0), SPY, 10.0, 98.0, "limit", 1, "level"), (at(11, 0), SPY, -10.0, 96.0, STOP_LOSS, 1, "level")]);
    assert!(broker.cases_that_cannot_be_told.is_empty());
}

const SELLS_SHORT: (&str, &str, &[(&str, f64)]) = ("short_selling", "always", &[]);

// The hour from ten opens at 100, goes up to 105 and down to 97, and ends at 100. Ten units sold short at its first
// price, with a stop-loss at 104 and a take-profit at 98: the hour reaches both after the sale. The cautious rule takes
// the stop-loss, which buys the ten back at 104 and leaves 9,960 of the 10,000; the optimistic one the take-profit,
// at 98, which leaves 10,020.
#[test]
fn a_short_sale_gets_the_first_price_and_its_closing_orders_buy_it_back_in_the_rest_of_the_hour() {
    for (resolver, bought_back_at, what, ending, taken, cash) in
        [("cautious", 104.0, STOP_LOSS, THE_STOP_LOSS_FILLED, Outcome::Stop, 9_960.0), ("optimistic", 98.0, TAKE_PROFIT, THE_TAKE_PROFIT_FILLED, Outcome::Target, 10_020.0)]
    {
        let (mut models, mut account) = (models_with(&[SELLS_SHORT, ("resolver", resolver, &[])]), AccountWithClosingOrders::new(10_000.0));
        let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
        broker.order_reaches_it(OrderHeld { closing_orders: closing_orders(104.0, 98.0), ..order(1, SPY, "market", f64::NAN, Size::Units(-10.0), at(9, 59), 0) }, &models).unwrap();
        the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 105.0, 97.0, 100.0))], &mut account, &mut models);
        assert_eq!(fills_seen(&broker), vec![(at(10, 0), SPY, -10.0, 100.0, "market", 1, "open"), (at(11, 0), SPY, 10.0, bought_back_at, what, 1, "level")]);
        assert_eq!(endings_seen(&broker), vec![(1, FILLED, true), (1, ending, true)]);
        assert_eq!((account.cash, units_of(&account, SPY), account.lots.every().len()), (cash, 0.0, 0));
        let case = &broker.cases_that_cannot_be_told[0];
        assert_eq!((broker.cases_that_cannot_be_told.len(), case.possible, case.taken, case.settled_by), (1, [false, true, true], taken, BY_THE_RULE));
        let waits_for_the_price_to_come_down = broker.fills[1].comes_down;
        assert_eq!(waits_for_the_price_to_come_down, what == TAKE_PROFIT);
    }
}

// A limit to sell short at 102 with a stop-loss at 104, in an hour that opens at 100, goes up to 105 and ends at 103:
// 102 and 104 are both above the first price, so 102 came first, and the stop-loss is met later in the same hour.
#[test]
fn a_lot_sold_short_at_a_level_inside_a_bar_meets_its_closing_orders_in_the_rest_of_that_bar() {
    let (mut models, mut account) = (models_with(&[SELLS_SHORT]), AccountWithClosingOrders::new(10_000.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    broker.order_reaches_it(OrderHeld { closing_orders: closing_orders(104.0, 98.0), ..order(1, SPY, "limit", 102.0, Size::Units(-10.0), at(9, 59), 0) }, &models).unwrap();
    the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 105.0, 99.0, 103.0))], &mut account, &mut models);
    assert_eq!(fills_seen(&broker), vec![(at(11, 0), SPY, -10.0, 102.0, "limit", 1, "level"), (at(11, 0), SPY, 10.0, 104.0, STOP_LOSS, 1, "level")]);
    assert!(broker.cases_that_cannot_be_told.is_empty());
    assert_eq!((account.cash, account.lots.every().len()), (9_980.0, 0));
}

// 1,000 of cash buys lot 1, 10 SPY at 100. At eleven SPY and AAPL both open at their first price: order 2 sells lot 1,
// order 3 buys 20 AAPL at 50 with the money, and order 4 sells lot 3, which order 3 opens at that very price.
#[test]
fn at_one_price_sales_come_first_and_a_close_of_a_lot_its_purchase_opens_there_waits_for_it() {
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(1_000.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    broker.order_reaches_it(order(1, SPY, "market", f64::NAN, Size::Units(10.0), at(9, 59), 0), &models).unwrap();
    the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 101.0, 99.0, 100.0))], &mut account, &mut models);
    broker.order_reaches_it(OrderHeld { lot: Some(1), ..order(2, SPY, "market", f64::NAN, Size::EveryUnit, at(10, 59), 1) }, &models).unwrap();
    broker.order_reaches_it(order(3, AAPL, "market", f64::NAN, Size::Units(20.0), at(10, 59), 0), &models).unwrap();
    broker.order_reaches_it(OrderHeld { lot: Some(3), ..order(4, AAPL, "market", f64::NAN, Size::Units(-20.0), at(10, 59), 0) }, &models).unwrap();
    the_hour(&mut broker, &[(SPY, 1, hour_from(11, 100.0, 101.0, 99.0, 100.0)), (AAPL, 0, hour_from(11, 50.0, 51.0, 49.0, 50.0))], &mut account, &mut models);
    let eleven = at(11, 0);
    assert_eq!(
        fills_seen(&broker)[1..],
        [(eleven, SPY, -10.0, 100.0, "market", 2, "open"), (eleven, AAPL, 20.0, 50.0, "market", 3, "open"), (eleven, AAPL, -20.0, 50.0, "market", 4, "open")]
    );
    assert_eq!((account.cash, units_of(&account, SPY), units_of(&account, AAPL), account.lots.every().len()), (1_000.0, 0.0, 0.0, 0));
}

// Order 1 buys 10 units at ten with a stop-loss at 95; order 2 closes lot 1 at eleven; order 3 buys 10 units at twelve;
// at one the price falls to 94. The stop-loss went with lot 1, so order 3's units stay.
#[test]
fn a_closing_order_sells_its_own_lot_and_no_other() {
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(10_000.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    let calm = [100.0, 101.0, 99.0, 100.0];
    broker.order_reaches_it(OrderHeld { closing_orders: closing_orders(95.0, f64::NAN), ..order(1, SPY, "market", f64::NAN, Size::Units(10.0), at(9, 59), 0) }, &models).unwrap();
    the_hour(&mut broker, &[(SPY, 0, hour_from(10, calm[0], calm[1], calm[2], calm[3]))], &mut account, &mut models);
    broker.order_reaches_it(OrderHeld { lot: Some(1), ..order(2, SPY, "market", f64::NAN, Size::Units(-10.0), at(10, 59), 1) }, &models).unwrap();
    the_hour(&mut broker, &[(SPY, 1, hour_from(11, calm[0], calm[1], calm[2], calm[3]))], &mut account, &mut models);
    broker.order_reaches_it(order(3, SPY, "market", f64::NAN, Size::Units(10.0), at(11, 59), 2), &models).unwrap();
    the_hour(&mut broker, &[(SPY, 2, hour_from(12, calm[0], calm[1], calm[2], calm[3]))], &mut account, &mut models);
    the_hour(&mut broker, &[(SPY, 3, hour_from(13, 100.0, 100.0, 94.0, 99.0))], &mut account, &mut models);
    assert_eq!(fills_seen(&broker), vec![(at(10, 0), SPY, 10.0, 100.0, "market", 1, "open"), (at(11, 0), SPY, -10.0, 100.0, "market", 2, "open"), (at(12, 0), SPY, 10.0, 100.0, "market", 3, "open")]);
    assert_eq!(endings_seen(&broker), vec![(1, FILLED, true), (2, FILLED, true), (1, ITS_LOT_WAS_CLOSED, false), (3, FILLED, true)]);
    assert_eq!((account.lots.every().next().unwrap().id, account.lots.every().len(), units_of(&account, SPY)), (3, 1, 10.0));
}

// At a broker that trades fractions, an order in fractions buys 2.5 units at 100 with 250, and 1.25 of them are sold at
// eleven; an order in whole units buys 2 with the same 250. Its lot is sold in whole units: a sale of 1.5 is refused.
#[test]
fn a_lot_is_closed_in_the_steps_of_the_order_that_opened_it() {
    let mut fractions = models_with(&[("units", "fractional", &[])]);
    let (mut account, mut broker) = (AccountWithClosingOrders::new(250.0), Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec()));
    broker.order_reaches_it(OrderHeld { in_fractions: true, ..order(1, SPY, "market", f64::NAN, Size::Money(250.0), at(9, 59), 0) }, &fractions).unwrap();
    the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 101.0, 99.0, 100.0))], &mut account, &mut fractions);
    broker.order_reaches_it(OrderHeld { lot: Some(1), ..order(2, SPY, "market", f64::NAN, Size::Units(-1.25), at(10, 59), 1) }, &fractions).unwrap();
    the_hour(&mut broker, &[(SPY, 1, hour_from(11, 100.0, 101.0, 99.0, 100.0))], &mut account, &mut fractions);
    assert_eq!((units_of(&account, SPY), account.cash), (1.25, 125.0));
    let (mut account, mut broker) = (AccountWithClosingOrders::new(250.0), Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec()));
    broker.order_reaches_it(order(1, SPY, "market", f64::NAN, Size::Money(250.0), at(9, 59), 0), &fractions).unwrap();
    the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 101.0, 99.0, 100.0))], &mut account, &mut fractions);
    broker.order_reaches_it(OrderHeld { lot: Some(1), ..order(2, SPY, "market", f64::NAN, Size::Units(-1.5), at(10, 59), 1) }, &fractions).unwrap();
    the_hour(&mut broker, &[(SPY, 1, hour_from(11, 100.0, 101.0, 99.0, 100.0))], &mut account, &mut fractions);
    assert_eq!(endings_seen(&broker)[1], (2, "refused: lot 1 holds 2 units in steps of 1, so 1.5 of them cannot be closed", false));
    assert_eq!((units_of(&account, SPY), account.cash), (2.0, 50.0));
}

// 3 whole units bought at 100, then three for two: 4.5 units at 60. At a broker that trades fractions the lot trades in
// thousandths from then, and 1.25 of it is sold. At one that trades whole units only, it trades in whole units with or
// without the half: 1.25 is refused, 1.5 is sold, then all that is left.
#[test]
fn a_lot_an_event_leaves_with_a_fraction_trades_in_the_finest_step_its_broker_allows() {
    for (fractions_traded, sales, left) in [(true, vec![(2, -1.25)], 3.25), (false, vec![(2, -1.25), (3, -1.5), (4, 0.0)], 0.0)] {
        let mut models = if fractions_traded { models_with(&[("units", "fractional", &[])]) } else { models_with(&[]) };
        let (mut account, mut broker) = (AccountWithClosingOrders::new(300.0), Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec()));
        broker.order_reaches_it(order(1, SPY, "market", f64::NAN, Size::Units(3.0), at(9, 59), 0), &models).unwrap();
        the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 101.0, 99.0, 100.0))], &mut account, &mut models);
        assert!(broker.units_change(SPY, 1.5, at(24, 0), &mut account, &models).is_ok());
        for (bar_number, (id, units)) in sales.into_iter().enumerate() {
            let size = if units == 0.0 { Size::EveryUnit } else { Size::Units(units) };
            let hour = 33 + bar_number as i64;
            broker.order_reaches_it(OrderHeld { lot: Some(1), ..order(id, SPY, "market", f64::NAN, size, at(hour - 1, 59), bar_number + 1) }, &models).unwrap();
            the_hour(&mut broker, &[(SPY, bar_number + 1, hour_from(hour, 60.0, 61.0, 59.0, 60.0))], &mut account, &mut models);
        }
        assert_eq!(units_of(&account, SPY), left, "fractions traded: {fractions_traded}");
        if !fractions_traded {
            let refused = (2, "refused: lot 1 holds 4.5 units in steps of 1 and 0.5 over them, so 1.25 of them cannot be closed", false);
            assert_eq!(endings_seen(&broker), vec![(1, FILLED, true), refused, (3, FILLED, true), (4, FILLED, true)]);
        }
    }
}

// The hour from ten opens at 100, goes down to 97 and up to 103, and ends at 102; the hour from eleven opens at 101 and
// stays between 100.50 and 101.80. One unit each: at the market, with a limit at 98, with a stop at 102.50. Orders 1 to
// 3, which the broker has before ten, get the hour from ten: 100, 98 and 102.50. Orders 4 to 6 come at 10:30 and get
// nothing of it, since none of its prices can be shown to come after them: the one at the market gets 101, the first
// price of the hour from eleven, and that hour reaches neither level.
#[test]
fn an_order_that_comes_inside_a_bar_gets_nothing_of_it_and_meets_the_next_bar_from_its_start() {
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(10_000.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    for (first_id, received_at, first_bar) in [(1, at(9, 59), 0), (4, at(10, 30), 1)] {
        broker.order_reaches_it(order(first_id, SPY, "market", f64::NAN, Size::Units(1.0), received_at, first_bar), &models).unwrap();
        broker.order_reaches_it(order(first_id + 1, SPY, "limit", 98.0, Size::Units(1.0), received_at, first_bar), &models).unwrap();
        broker.order_reaches_it(order(first_id + 2, SPY, "stop", 102.5, Size::Units(1.0), received_at, first_bar), &models).unwrap();
    }
    the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 103.0, 97.0, 102.0))], &mut account, &mut models);
    let from_ten = vec![(at(10, 0), SPY, 1.0, 100.0, "market", 1, "open"), (at(11, 0), SPY, 1.0, 98.0, "limit", 2, "level"), (at(11, 0), SPY, 1.0, 102.5, "stop", 3, "level")];
    assert_eq!(fills_seen(&broker), from_ten);
    the_hour(&mut broker, &[(SPY, 1, hour_from(11, 101.0, 101.8, 100.5, 101.0))], &mut account, &mut models);
    assert_eq!(fills_seen(&broker)[3..], [(at(11, 0), SPY, 1.0, 101.0, "market", 4, "open")]);
    assert_eq!((broker.waiting().len(), broker.waiting()[0].details.number, broker.waiting()[1].details.number), (2, 5, 6));
}

// A session from ten to noon whose last hour opens at 105; it ends with a closing auction at `close`, known a minute
// after noon.
fn the_session_s_last_hour_and_its_close(broker: &mut Broker, last_hour: Bar, close: f64, account: &mut AccountWithClosingOrders, models: &mut BrokerModels) {
    the_hour(broker, &[(SPY, 1, last_hour)], account, models);
    let session = Bar { end: at(12, 0), ..hour_from(10, f64::NAN, f64::NAN, f64::NAN, close) };
    let official_close = PriceKnown { security: SPY, known: Known::OfficialClose { number: 0, next_bar: 2 }, bar: session, known_at: at(12, 1) };
    assert!(broker.check(&[official_close], at(12, 1), account, models, &mut NoFinerBars).is_ok());
}

// The session's last hour opens at 105 and stays between 104.80 and 105.20; the closing auction trades at 104.40; the
// next session's first hour opens at 103. One unit each:
// - order 6, at the market before eleven, buys at 105, with a stop-loss at 104.60 and a take-profit at 106;
// - order 1, a limit at 104.50 the broker has before eleven, is not reached in the hour from eleven. It waits in the
//   book, so it takes part in the closing auction, and buys at 104.40;
// - orders 2 to 4 come at 11:30 and get nothing of the hour from eleven. Order 2, at the market, gets the official close,
//   with a stop-loss at 103.20; so does order 3, a limit at 104.50. Order 4, a limit at 104, is not reached;
// - order 5, at the market, comes at noon, as the auction is held and not before it, and does not take part.
// The close is beyond the stop-loss of lot 6, but a stop is in no book, and the auction does not set it off. At the next
// session's first price, 103, lots 2 and 6 are sold by their stop-losses, then orders 4 and 5 buy.
#[test]
fn every_order_in_the_book_or_at_the_market_takes_part_in_the_closing_auction_and_a_stop_does_not() {
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(10_000.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    let (before_eleven, half_past_eleven, noon, next_session) = (at(10, 59), at(11, 30), at(12, 0), 34);
    broker.order_reaches_it(order(1, SPY, "limit", 104.5, Size::Units(1.0), before_eleven, 1), &models).unwrap();
    broker.order_reaches_it(OrderHeld { closing_orders: closing_orders(103.2, f64::NAN), ..order(2, SPY, "market", f64::NAN, Size::Units(1.0), half_past_eleven, 2) }, &models).unwrap();
    broker.order_reaches_it(order(3, SPY, "limit", 104.5, Size::Units(1.0), half_past_eleven, 2), &models).unwrap();
    broker.order_reaches_it(order(4, SPY, "limit", 104.0, Size::Units(1.0), half_past_eleven, 2), &models).unwrap();
    broker.order_reaches_it(OrderHeld { first_official_close: 1, ..order(5, SPY, "market", f64::NAN, Size::Units(1.0), noon, 2) }, &models).unwrap();
    broker.order_reaches_it(OrderHeld { closing_orders: closing_orders(104.6, 106.0), ..order(6, SPY, "market", f64::NAN, Size::Units(1.0), before_eleven, 1) }, &models).unwrap();
    the_session_s_last_hour_and_its_close(&mut broker, hour_from(11, 105.0, 105.2, 104.8, 105.0), 104.4, &mut account, &mut models);
    let in_the_session = vec![
        (at(11, 0), SPY, 1.0, 105.0, "market", 6, "open"),
        (at(12, 1), SPY, 1.0, 104.4, "limit", 1, "official close"),
        (at(12, 1), SPY, 1.0, 104.4, "market", 2, "official close"),
        (at(12, 1), SPY, 1.0, 104.4, "limit", 3, "official close"),
    ];
    assert_eq!(fills_seen(&broker), in_the_session);
    assert!(broker.fills[1].at_the_official_close && !broker.fills[1].at_the_open && broker.fills[1].bar.end == noon);
    the_hour(&mut broker, &[(SPY, 2, hour_from(next_session, 103.0, 103.5, 102.5, 103.0))], &mut account, &mut models);
    let at_the_next_open = [
        (at(next_session, 0), SPY, -1.0, 103.0, STOP_LOSS, 2, "open"),
        (at(next_session, 0), SPY, -1.0, 103.0, STOP_LOSS, 6, "open"),
        (at(next_session, 0), SPY, 1.0, 103.0, "limit", 4, "open"),
        (at(next_session, 0), SPY, 1.0, 103.0, "market", 5, "open"),
    ];
    assert_eq!(fills_seen(&broker)[4..], at_the_next_open);
    assert!(broker.waiting().is_empty());
}

// The session's last hour opens at 105 and stays between 104.80 and 105.20; the closing auction trades at 105.60, above
// it. Lot 1, one unit bought at 105, has a take-profit at 105.50: a limit, in the book, which the auction fills at
// 105.60. Order 2, a stop to buy at 105.40, is in no book: the auction does not set it off, and the next session, which
// goes no higher than 103.50, does not either.
#[test]
fn a_take_profit_takes_part_in_the_closing_auction_and_a_stop_is_not_set_off_by_it() {
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(10_000.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    broker.order_reaches_it(OrderHeld { closing_orders: closing_orders(f64::NAN, 105.5), ..order(1, SPY, "market", f64::NAN, Size::Units(1.0), at(10, 59), 1) }, &models).unwrap();
    broker.order_reaches_it(order(2, SPY, "stop", 105.4, Size::Units(1.0), at(10, 59), 1), &models).unwrap();
    the_session_s_last_hour_and_its_close(&mut broker, hour_from(11, 105.0, 105.2, 104.8, 105.0), 105.6, &mut account, &mut models);
    the_hour(&mut broker, &[(SPY, 2, hour_from(34, 103.0, 103.5, 102.5, 103.0))], &mut account, &mut models);
    assert_eq!(fills_seen(&broker), vec![(at(11, 0), SPY, 1.0, 105.0, "market", 1, "open"), (at(12, 1), SPY, -1.0, 105.6, TAKE_PROFIT, 1, "official close")]);
    assert_eq!(endings_seen(&broker), vec![(1, FILLED, true), (1, THE_TAKE_PROFIT_FILLED, true)]);
    assert_eq!((broker.waiting().len(), broker.waiting()[0].details.number), (1, 2));
}

// The session's last hour opens at 105 and stays between 104.80 and 105.20. One unit is sold short at 105.
// - With a take-profit at 104.50, and a closing auction at 104.40: a limit to buy, in the book, which the auction fills
//   at 104.40.
// - With a stop-loss at 105.40, and a closing auction at 105.60, beyond it: a stop is in no book, and the auction does
//   not set it off. The next session opens at 106, beyond it too, and the unit is bought back there.
#[test]
fn the_take_profit_of_a_lot_sold_short_takes_part_in_the_closing_auction_and_its_stop_loss_does_not() {
    let in_the_auction = (at(12, 1), SPY, 1.0, 104.4, TAKE_PROFIT, 1, "official close");
    let at_the_next_open = (at(34, 0), SPY, 1.0, 106.0, STOP_LOSS, 1, "open");
    for (stop, target, close, fills_by_the_close, bought_back) in [(f64::NAN, 104.5, 104.4, 2, in_the_auction), (105.4, f64::NAN, 105.6, 1, at_the_next_open)] {
        let (mut models, mut account) = (models_with(&[SELLS_SHORT]), AccountWithClosingOrders::new(10_000.0));
        let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
        broker.order_reaches_it(OrderHeld { closing_orders: closing_orders(stop, target), ..order(1, SPY, "market", f64::NAN, Size::Units(-1.0), at(10, 59), 1) }, &models).unwrap();
        the_session_s_last_hour_and_its_close(&mut broker, hour_from(11, 105.0, 105.2, 104.8, 105.0), close, &mut account, &mut models);
        assert_eq!(fills_seen(&broker).len(), fills_by_the_close, "a close of {close}");
        the_hour(&mut broker, &[(SPY, 2, hour_from(34, 106.0, 106.5, 105.8, 106.2))], &mut account, &mut models);
        assert_eq!(fills_seen(&broker), vec![(at(11, 0), SPY, -1.0, 105.0, "market", 1, "open"), bought_back], "a close of {close}");
        assert_eq!(account.lots.every().len(), 0);
    }
}

// Before ten the broker has order 1, 10 units at a limit of 97 with a stop-loss at 85, and order 2, a limit at 90; the
// hour from ten goes down to 96, and order 1 buys at 97. Cancels of both act once that hour is over: the one of order 1
// finds it filled and is void, and its lot keeps its stop-loss; order 2, which met the hour, ends. Order 3, a limit at
// 90, comes at 10:30, while its market is open, and its cancel acts at once: it would have traded as it reached the
// market, so it meets its first price, 94, the first price of the hour from eleven, which is not at its limit, and ends
// then, before that hour goes down to 89.
#[test]
fn a_cancel_ends_an_order_but_one_filled_and_one_still_waiting_for_its_first_price_meets_that_price_first() {
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(10_000.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    broker.order_reaches_it(OrderHeld { closing_orders: closing_orders(85.0, f64::NAN), ..order(1, SPY, "limit", 97.0, Size::Units(10.0), at(9, 59), 0) }, &models).unwrap();
    broker.order_reaches_it(order(2, SPY, "limit", 90.0, Size::Units(10.0), at(9, 59), 0), &models).unwrap();
    assert!(broker.cancel_reaches_it(1) && broker.cancel_reaches_it(2));
    the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 101.0, 96.0, 99.0))], &mut account, &mut models);
    broker.the_cancel_acts(1);
    broker.the_cancel_acts(2);
    broker.order_reaches_it(order(3, SPY, "limit", 90.0, Size::Units(10.0), at(10, 30), 1), &models).unwrap();
    assert!(broker.cancel_reaches_it(3));
    broker.the_cancel_acts(3);
    assert_eq!((broker.waiting().len(), broker.waiting()[0].details.number), (1, 3));
    the_hour(&mut broker, &[(SPY, 1, hour_from(11, 94.0, 95.0, 89.0, 92.0))], &mut account, &mut models);
    assert_eq!(fills_seen(&broker), vec![(at(11, 0), SPY, 10.0, 97.0, "limit", 1, "level")]);
    assert_eq!(endings_seen(&broker), vec![(1, FILLED, true), (2, CANCELLED, false), (3, CANCELLED, false)]);
    assert!(account.lots.lot(1).unwrap().closing_orders.is_some() && !broker.cancel_reaches_it(1));
}

// The regular session from nine. Order 1, a limit at 90 the broker has at 8:00, waits in the pre-market, where its type
// does not fill: its market is closed, so it would not have traded, and its cancel ends it at once.
#[test]
fn a_cancel_ends_at_once_an_order_waiting_for_its_market_to_open() {
    let sessions = Sessions::OnDays(Days { hours_start: vec![at(7, 0)], session_start: vec![at(9, 0)], session_end: vec![at(16, 0)], hours_end: vec![at(18, 0)] });
    let mut broker = Broker::new(sessions, vec![("limit", [false, true, false, false])]);
    let models = models_with(&[]);
    broker.order_reaches_it(order(1, SPY, "limit", 90.0, Size::Units(1.0), at(8, 0), 1), &models).unwrap();
    assert!(broker.cancel_reaches_it(1));
    broker.the_cancel_acts(1);
    assert_eq!((endings_seen(&broker), broker.waiting().len()), (vec![(1, CANCELLED, false)], 0));
}

// SPY splits two for one with lot 1, 10 units with a stop-loss at 90, and a limit to buy SPY at 50 waiting; a limit to
// buy AAPL waits too. Then SPY's unit is given up.
#[test]
fn a_change_of_units_cancels_the_orders_and_closing_orders_of_its_security_and_keeps_the_lots_ids() {
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(10_000.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    broker.order_reaches_it(OrderHeld { closing_orders: closing_orders(90.0, f64::NAN), ..order(1, SPY, "market", f64::NAN, Size::Units(10.0), at(9, 59), 0) }, &models).unwrap();
    the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 101.0, 99.0, 100.0))], &mut account, &mut models);
    broker.order_reaches_it(order(2, SPY, "limit", 50.0, Size::Units(10.0), at(11, 0), 1), &models).unwrap();
    broker.order_reaches_it(order(3, AAPL, "limit", 50.0, Size::Units(10.0), at(11, 0), 0), &models).unwrap();
    assert!(broker.units_change(SPY, 2.0, at(24, 0), &mut account, &models).is_ok());
    assert_eq!(endings_seen(&broker)[1..], [(2, CANCELLED_AS_ITS_UNITS_CHANGED, false), (1, CANCELLED_AS_ITS_UNITS_CHANGED, false)]);
    let lot = account.lots.lot(1).unwrap();
    assert_eq!((lot.units.as_units(), lot.closing_orders.is_none(), broker.waiting().len()), (20.0, true, 1));
    assert!(broker.units_change(SPY, 0.0, at(48, 0), &mut account, &models).is_ok());
    assert_eq!((account.lots.every().len(), units_of(&account, SPY)), (0, 0.0));
}

// SPY splits two for one with lot 1, 10 units sold short with a stop-loss at 110: the stop-loss is cancelled, and the
// account is short of 20.
#[test]
fn a_change_of_units_cancels_the_closing_orders_of_a_lot_sold_short() {
    let (mut models, mut account) = (models_with(&[SELLS_SHORT]), AccountWithClosingOrders::new(10_000.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    broker.order_reaches_it(OrderHeld { closing_orders: closing_orders(110.0, f64::NAN), ..order(1, SPY, "market", f64::NAN, Size::Units(-10.0), at(9, 59), 0) }, &models).unwrap();
    the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 101.0, 99.0, 100.0))], &mut account, &mut models);
    assert!(account.lots.lot(1).unwrap().closing_orders.is_some());
    assert!(broker.units_change(SPY, 2.0, at(24, 0), &mut account, &models).is_ok());
    assert_eq!(endings_seen(&broker)[1..], [(1, CANCELLED_AS_ITS_UNITS_CHANGED, false)]);
    let lot = account.lots.lot(1).unwrap();
    assert_eq!((lot.units.as_units(), lot.closing_orders.is_none()), (-20.0, true));
}

// 450 of cash, SPY at 100. One order for 10 units is refused whole: the cash pays 4 of them. Ten orders for one unit
// each are bought in the order they were placed, the first four, and the other six are refused.
#[test]
fn an_order_the_cash_does_not_pay_in_full_is_refused_whole() {
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(450.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    broker.order_reaches_it(order(1, SPY, "market", f64::NAN, Size::Units(10.0), at(9, 59), 0), &models).unwrap();
    the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 101.0, 99.0, 100.0))], &mut account, &mut models);
    assert_eq!((endings_seen(&broker), broker.fills.len(), broker.waiting().len(), account.cash), (vec![(1, REFUSED_FOR_CASH, false)], 0, 0, 450.0));

    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(450.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    let (mut bought_at_ten, mut ended) = (Vec::new(), Vec::new());
    for id in 1..=10 {
        broker.order_reaches_it(order(id, SPY, "market", f64::NAN, Size::Units(1.0), at(9, 59), 0), &models).unwrap();
        if id <= 4 {
            bought_at_ten.push((at(10, 0), SPY, 1.0, 100.0, "market", id, "open"));
        }
        ended.push(if id <= 4 { (id, FILLED, true) } else { (id, REFUSED_FOR_CASH, false) });
    }
    the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 101.0, 99.0, 100.0))], &mut account, &mut models);
    assert_eq!((fills_seen(&broker), endings_seen(&broker)), (bought_at_ten, ended));
    assert_eq!((account.cash, units_of(&account, SPY), account.lots.every().len(), broker.waiting().len()), (50.0, 4.0, 4, 0));
}

// 1,000 of cash buys lot 1, 10 SPY at 100. At eleven SPY opens at 100 and AAPL at 50, and four orders meet those prices:
// order 2 buys 20 AAPL, order 3 sells lot 1, order 4 sells 10 units of lot 2, which order 2 opens there, and order 5
// buys 5 SPY. In the first round the sale of SPY brings in 1,000, which pays for the 20 AAPL, and nothing is left for
// order 5. In the second the sale of 10 AAPL brings in 500, which pays for it. So an order the cash does not pay is
// not refused while a later round can still pay for it.
#[test]
fn a_purchase_the_cash_does_not_pay_is_tried_again_each_round_and_bought_once_a_sale_pays_for_it() {
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(1_000.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    broker.order_reaches_it(order(1, SPY, "market", f64::NAN, Size::Units(10.0), at(9, 59), 0), &models).unwrap();
    the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 101.0, 99.0, 100.0))], &mut account, &mut models);
    broker.order_reaches_it(order(2, AAPL, "market", f64::NAN, Size::Units(20.0), at(10, 59), 0), &models).unwrap();
    broker.order_reaches_it(OrderHeld { lot: Some(1), ..order(3, SPY, "market", f64::NAN, Size::EveryUnit, at(10, 59), 1) }, &models).unwrap();
    broker.order_reaches_it(OrderHeld { lot: Some(2), ..order(4, AAPL, "market", f64::NAN, Size::Units(-10.0), at(10, 59), 0) }, &models).unwrap();
    broker.order_reaches_it(order(5, SPY, "market", f64::NAN, Size::Units(5.0), at(10, 59), 1), &models).unwrap();
    the_hour(&mut broker, &[(SPY, 1, hour_from(11, 100.0, 101.0, 99.0, 100.0)), (AAPL, 0, hour_from(11, 50.0, 51.0, 49.0, 50.0))], &mut account, &mut models);
    let eleven = at(11, 0);
    assert_eq!(
        fills_seen(&broker)[1..],
        [
            (eleven, SPY, -10.0, 100.0, "market", 3, "open"),
            (eleven, AAPL, 20.0, 50.0, "market", 2, "open"),
            (eleven, AAPL, -10.0, 50.0, "market", 4, "open"),
            (eleven, SPY, 5.0, 100.0, "market", 5, "open"),
        ]
    );
    assert_eq!(endings_seen(&broker), vec![(1, FILLED, true), (3, FILLED, true), (2, FILLED, true), (4, FILLED, true), (5, FILLED, true)]);
    assert_eq!((account.cash, units_of(&account, SPY), units_of(&account, AAPL)), (0.0, 5.0, 10.0));
}

// 550 of cash, SPY at 100: order 1 asks for 10 units and order 2, placed after it, for 4. The cash pays order 2 in full,
// and it is bought. Order 1 is settled only then: refused whole by the model that refuses, with 150 left; by the model
// that trims, it buys the one unit the 150 pays for, and the rest is dropped.
#[test]
fn the_purchases_the_cash_pays_in_full_are_bought_before_one_it_does_not_pay_is_settled() {
    for (named, bought_of_order_1, ending_of_order_1, cash_left) in [("refused", 0.0, REFUSED_FOR_CASH, 150.0), ("trimmed", 1.0, THE_REST_DROPPED, 50.0)] {
        let (mut models, mut account) = (models_with(&[("not_enough_cash", named, &[])]), AccountWithClosingOrders::new(550.0));
        let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
        broker.order_reaches_it(order(1, SPY, "market", f64::NAN, Size::Units(10.0), at(9, 59), 0), &models).unwrap();
        broker.order_reaches_it(order(2, SPY, "market", f64::NAN, Size::Units(4.0), at(9, 59), 0), &models).unwrap();
        the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 101.0, 99.0, 100.0))], &mut account, &mut models);
        let mut fills = vec![(at(10, 0), SPY, 4.0, 100.0, "market", 2, "open")];
        if bought_of_order_1 > 0.0 {
            fills.push((at(10, 0), SPY, bought_of_order_1, 100.0, "market", 1, "open"));
        }
        assert_eq!(fills_seen(&broker), fills, "{named}");
        assert_eq!(endings_seen(&broker), vec![(2, FILLED, true), (1, ending_of_order_1, bought_of_order_1 > 0.0)], "{named}");
        assert_eq!(account.cash, cash_left, "{named}");
    }
}

// 450 of cash and a limit to buy 10 units at 98, which costs 980. The hour from ten goes no lower than 99: the limit
// waits, and nothing asks whether the cash pays for it. The hour from eleven goes down to 97: its price has come, the
// cash does not pay, and it is refused.
#[test]
fn a_limit_waits_for_its_price_whatever_the_cash_and_is_refused_there_where_the_cash_does_not_pay() {
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(450.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    broker.order_reaches_it(order(1, SPY, "limit", 98.0, Size::Units(10.0), at(9, 59), 0), &models).unwrap();
    the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 101.0, 99.0, 100.0))], &mut account, &mut models);
    assert_eq!((broker.endings.len(), broker.waiting().len()), (0, 1));
    the_hour(&mut broker, &[(SPY, 1, hour_from(11, 100.0, 101.0, 97.0, 99.0))], &mut account, &mut models);
    assert_eq!((endings_seen(&broker), broker.fills.len(), broker.waiting().len(), account.cash), (vec![(1, REFUSED_FOR_CASH, false)], 0, 0, 450.0));
}

// 450 of cash. Order 1 asks for 10 SPY at 100, and order 2, placed with it, closes the lot order 1 would open. While
// order 1 waits to be settled, the close waits for its lot; once order 1 is refused, the rounds go on, and the close
// ends too: its lot is not held.
#[test]
fn once_a_purchase_is_refused_a_close_of_the_lot_it_would_have_opened_ends_at_that_price() {
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(450.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    broker.order_reaches_it(order(1, SPY, "market", f64::NAN, Size::Units(10.0), at(9, 59), 0), &models).unwrap();
    broker.order_reaches_it(OrderHeld { lot: Some(1), ..order(2, SPY, "market", f64::NAN, Size::EveryUnit, at(9, 59), 0) }, &models).unwrap();
    let first_price = PriceKnown { security: SPY, known: Known::PartOfABar(0, PartOfABar::FirstPrice), bar: hour_from(10, 100.0, 101.0, 99.0, 100.0).at_its_open(), known_at: at(10, 0) };
    assert!(broker.check(&[first_price], at(10, 0), &mut account, &mut models, &mut NoFinerBars).is_ok());
    assert_eq!((endings_seen(&broker), broker.waiting().len()), (vec![(1, REFUSED_FOR_CASH, false), (2, ITS_LOT_IS_NOT_HELD, false)], 0));
}

// 10,000 of cash. Order 1 is a limit to buy 10 SPY at 95, and order 2, at the market, closes the lot it would open. The
// hour from ten goes no lower than 99: the limit is not reached, the cash pays for it, and it waits for its price. The
// close waits with it, and is no purchase to settle.
#[test]
fn a_close_of_a_lot_whose_order_still_waits_for_its_price_waits_with_it() {
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(10_000.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    broker.order_reaches_it(order(1, SPY, "limit", 95.0, Size::Units(10.0), at(9, 59), 0), &models).unwrap();
    broker.order_reaches_it(OrderHeld { lot: Some(1), ..order(2, SPY, "market", f64::NAN, Size::EveryUnit, at(9, 59), 0) }, &models).unwrap();
    the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 101.0, 99.0, 100.0))], &mut account, &mut models);
    assert_eq!((broker.endings.len(), broker.fills.len(), broker.waiting().len(), account.cash), (0, 0, 2, 10_000.0));
}

// 1,000 of cash, SPY at 100. A sum of 50 pays no unit: the order traded nothing, whatever the cash. Under either model,
// an order for 20 units with 99 of cash is refused: the cash pays none of it.
#[test]
fn a_sum_that_pays_no_unit_traded_nothing_and_an_order_the_cash_pays_none_of_is_refused_under_either_model() {
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(1_000.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    broker.order_reaches_it(order(1, SPY, "market", f64::NAN, Size::Money(50.0), at(9, 59), 0), &models).unwrap();
    the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 101.0, 99.0, 100.0))], &mut account, &mut models);
    assert_eq!((endings_seen(&broker), account.cash), (vec![(1, TRADED_NOTHING, false)], 1_000.0));
    for named in ["refused", "trimmed"] {
        let (mut models, mut account) = (models_with(&[("not_enough_cash", named, &[])]), AccountWithClosingOrders::new(99.0));
        let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
        broker.order_reaches_it(order(1, SPY, "market", f64::NAN, Size::Units(20.0), at(9, 59), 0), &models).unwrap();
        the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 101.0, 99.0, 100.0))], &mut account, &mut models);
        assert_eq!((endings_seen(&broker), broker.fills.len(), account.cash), (vec![(1, REFUSED_FOR_CASH, false)], 0, 99.0), "{named}");
    }
}

// A fee of 25 an order: 35 of cash buys one unit at 10, with a stop-loss at 9. The next hour opens at 8, beyond the
// stop-loss: selling at 8 brings in 8, less 25, with no cash left.
#[test]
fn a_closing_order_whose_sale_cannot_pay_its_fee_is_not_made_and_the_lot_stays() {
    let (mut models, mut account) = (models_with(&[("fees", "by_parts", &[("per_order", 25.0)])]), AccountWithClosingOrders::new(35.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    broker.order_reaches_it(OrderHeld { closing_orders: closing_orders(9.0, f64::NAN), ..order(1, SPY, "market", f64::NAN, Size::Units(1.0), at(9, 59), 0) }, &models).unwrap();
    the_hour(&mut broker, &[(SPY, 0, hour_from(10, 10.0, 10.0, 10.0, 10.0))], &mut account, &mut models);
    the_hour(&mut broker, &[(SPY, 1, hour_from(11, 8.0, 8.0, 8.0, 8.0))], &mut account, &mut models);
    assert_eq!(endings_seen(&broker), vec![(1, FILLED, true), (1, NOT_MADE, false)]);
    assert_eq!((account.cash, units_of(&account, SPY), broker.fills.len()), (0.0, 1.0, 1));
    assert!(account.lots.lot(1).unwrap().closing_orders.is_none());
}

// Half a unit of AAPL handed out as lot 5, sold whole in a run in whole units. Lot 1 keeps its stop-loss at 90, and
// order 3, a cancel of which has reached the broker, ends as cancelled as the data ends.
#[test]
fn every_unit_of_a_lot_handed_out_in_a_fraction_is_sold_and_as_the_data_ends_everything_still_standing_ends_once() {
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(10_000.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    broker.handed_out(5, AAPL, 0.5, &mut account, &models).unwrap();
    broker.order_reaches_it(OrderHeld { lot: Some(5), ..order(2, AAPL, "market", f64::NAN, Size::EveryUnit, at(9, 59), 0) }, &models).unwrap();
    broker.order_reaches_it(OrderHeld { closing_orders: closing_orders(90.0, f64::NAN), ..order(1, SPY, "market", f64::NAN, Size::Units(10.0), at(9, 59), 0) }, &models).unwrap();
    the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 101.0, 99.0, 100.0)), (AAPL, 0, hour_from(10, 50.0, 51.0, 49.0, 50.0))], &mut account, &mut models);
    broker.order_reaches_it(order(3, SPY, "limit", 80.0, Size::Units(1.0), at(11, 30), 1), &models).unwrap();
    assert!(broker.cancel_reaches_it(3));
    broker.the_data_ends(&mut account);
    assert_eq!(fills_seen(&broker)[0], (at(10, 0), AAPL, -0.5, 50.0, "market", 2, "open"));
    assert_eq!((units_of(&account, AAPL), account.cash), (0.0, 10_000.0 + 25.0 - 1_000.0));
    assert_eq!(endings_seen(&broker), vec![(2, FILLED, true), (1, FILLED, true), (3, CANCELLED, false), (1, STILL_WAITING_AS_THE_DATA_ENDS, false)]);
}

// Half a unit handed out trades in thousandths where the broker trades fractions, and in whole units where it does
// not, so there it goes only as a whole; 2 units handed out trade whole either way, and 0.0004 of a unit is lost.
#[test]
fn units_handed_out_in_a_fraction_trade_in_the_finest_step_the_broker_allows() {
    for (models, half_a_unit_trades_in) in [(models_with(&[("units", "fractional", &[])]), ONE_THOUSANDTH), (models_with(&[]), ONE_UNIT)] {
        let (mut account, mut broker) = (AccountWithClosingOrders::new(0.0), Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec()));
        broker.handed_out(5, AAPL, 0.5, &mut account, &models).unwrap();
        broker.handed_out(6, AAPL, 2.0, &mut account, &models).unwrap();
        broker.handed_out(7, AAPL, 0.0004, &mut account, &models).unwrap();
        assert_eq!((account.lots.lot(5).unwrap().step, account.lots.lot(6).unwrap().step), (half_a_unit_trades_in, ONE_UNIT));
        assert_eq!((account.lots.lot(7).is_none(), units_of(&account, AAPL)), (true, 2.5));
    }
}

// One day: the pre-market from 7:00, the regular session from 9:00, after-hours from 16:00 to 18:00. A limit fills in
// all three; an order at the market and a stop in the regular session only. Before eight the broker has:
//   order 1, 10 SPY at the market, with a stop-loss at 95;
//   order 2, 10 AAPL with a limit at 50, with a stop-loss at 48;
//   order 3, SPY with a limit at 90, and order 4, SPY with a stop at 110, each lapsing after one bar it can fill in.
// The hour from eight, in the pre-market: AAPL opens at 51 and goes down to 47. The limit buys at 50, and the price goes
// on through 48, where the stop-loss cannot fill; order 3 has had its bar, order 4 has not. The hour from nine, in the
// regular session: AAPL opens at 47, beyond the stop-loss, which fills there; order 1 buys at SPY's first price; order 4
// has had its bar.
#[test]
fn an_order_and_a_closing_order_fill_only_in_the_sessions_their_types_fill_in() {
    let sessions = Sessions::OnDays(Days { hours_start: vec![at(7, 0)], session_start: vec![at(9, 0)], session_end: vec![at(16, 0)], hours_end: vec![at(18, 0)] });
    let (in_the_regular_session, in_all_three) = ([false, true, false, false], [true, true, true, false]);
    let mut broker = Broker::new(sessions, vec![("market", in_the_regular_session), ("limit", in_all_three), ("stop", in_the_regular_session)]);
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(10_000.0));
    let before_eight = at(7, 59);
    broker.order_reaches_it(OrderHeld { closing_orders: closing_orders(95.0, f64::NAN), ..order(1, SPY, "market", f64::NAN, Size::Units(10.0), before_eight, 0) }, &models).unwrap();
    broker.order_reaches_it(OrderHeld { closing_orders: closing_orders(48.0, f64::NAN), ..order(2, AAPL, "limit", 50.0, Size::Units(10.0), before_eight, 0) }, &models).unwrap();
    broker.order_reaches_it(OrderHeld { expiry: Expiry::AfterBars(1), ..order(3, SPY, "limit", 90.0, Size::Units(10.0), before_eight, 0) }, &models).unwrap();
    broker.order_reaches_it(OrderHeld { expiry: Expiry::AfterBars(1), ..order(4, SPY, "stop", 110.0, Size::Units(10.0), before_eight, 0) }, &models).unwrap();
    the_hour(&mut broker, &[(SPY, 0, hour_from(8, 100.0, 101.0, 94.0, 100.0)), (AAPL, 0, hour_from(8, 51.0, 52.0, 47.0, 49.0))], &mut account, &mut models);
    assert_eq!(fills_seen(&broker), vec![(at(9, 0), AAPL, 10.0, 50.0, "limit", 2, "level")]);
    assert_eq!(endings_seen(&broker), vec![(2, FILLED, true), (3, LAPSED, false)]);
    the_hour(&mut broker, &[(SPY, 1, hour_from(9, 100.0, 101.0, 99.0, 100.0)), (AAPL, 1, hour_from(9, 47.0, 48.0, 46.0, 47.0))], &mut account, &mut models);
    assert_eq!(fills_seen(&broker)[1..], [(at(9, 0), AAPL, -10.0, 47.0, STOP_LOSS, 2, "open"), (at(9, 0), SPY, 10.0, 100.0, "market", 1, "open")]);
    assert_eq!(endings_seen(&broker)[2..], [(2, THE_STOP_LOSS_FILLED, true), (1, FILLED, true), (4, LAPSED, false)]);
    assert_eq!((account.cash, units_of(&account, SPY), units_of(&account, AAPL)), (10_000.0 - 500.0 + 470.0 - 1_000.0, 10.0, 0.0));
}

// SPY and AAPL both have the hour from ten. AAPL has no bar in the hour from eleven. Before eleven the broker gets
// order 5, AAPL at the market; order 6, AAPL with a limit at 40, which lapses after one bar it could fill in; and order
// 7, SPY at the market. The hour from eleven fills order 7 and leaves AAPL's orders as they are: with no price of AAPL,
// nothing is said of them. AAPL's next bar, from twelve, fills order 5 and is the bar order 6 lapses after.
#[test]
fn an_order_meets_only_the_prices_of_its_own_security() {
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(10_000.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    the_hour(&mut broker, &[(AAPL, 0, hour_from(10, 50.0, 51.0, 49.0, 50.0)), (SPY, 0, hour_from(10, 100.0, 101.0, 99.0, 100.0))], &mut account, &mut models);
    let before_eleven = at(10, 59);
    broker.order_reaches_it(order(5, AAPL, "market", f64::NAN, Size::Units(10.0), before_eleven, 1), &models).unwrap();
    broker.order_reaches_it(OrderHeld { expiry: Expiry::AfterBars(1), ..order(6, AAPL, "limit", 40.0, Size::Units(10.0), before_eleven, 1) }, &models).unwrap();
    broker.order_reaches_it(order(7, SPY, "market", f64::NAN, Size::Units(10.0), before_eleven, 1), &models).unwrap();
    the_hour(&mut broker, &[(SPY, 1, hour_from(11, 100.0, 101.0, 99.0, 100.0))], &mut account, &mut models);
    assert_eq!(fills_seen(&broker), vec![(at(11, 0), SPY, 10.0, 100.0, "market", 7, "open")]);
    assert_eq!((endings_seen(&broker), broker.waiting().len()), (vec![(7, FILLED, true)], 2));
    the_hour(&mut broker, &[(AAPL, 1, hour_from(12, 50.0, 51.0, 49.0, 50.0))], &mut account, &mut models);
    assert_eq!(fills_seen(&broker)[1..], [(at(12, 0), AAPL, 10.0, 50.0, "market", 5, "open")]);
    assert_eq!(endings_seen(&broker)[1..], [(5, FILLED, true), (6, LAPSED, false)]);
}

// Before eleven the broker has three orders with limits no hour reaches, each lapsing after one bar: 1 and 3, of SPY,
// and 2, of AAPL. The hour from eleven is handed over with AAPL before SPY.
#[test]
fn what_ends_at_one_instant_ends_point_by_point_and_at_one_point_in_the_order_the_orders_were_placed() {
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(10_000.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    let before_eleven = at(10, 59);
    for (id, security) in [(1, SPY), (2, AAPL), (3, SPY)] {
        broker.order_reaches_it(OrderHeld { expiry: Expiry::AfterBars(1), ..order(id, security, "limit", 10.0, Size::Units(1.0), before_eleven, 1) }, &models).unwrap();
    }
    the_hour(&mut broker, &[(AAPL, 1, hour_from(11, 50.0, 51.0, 49.0, 50.0)), (SPY, 1, hour_from(11, 100.0, 101.0, 99.0, 100.0))], &mut account, &mut models);
    assert_eq!(endings_seen(&broker), vec![(2, LAPSED, false), (1, LAPSED, false), (3, LAPSED, false)]);
    assert!(broker.fills.is_empty() && broker.waiting().is_empty());
}

// The hour from ten opens at 100, and its table states that first price as known a minute after ten. 10 units bought at
// it, with a stop-loss at 101: already beyond its level as the lot is taken, it sells there and then, at 100. Both fills
// count from 10:01. The lot was taken as its trade was made, at ten, and that is when the broker had its closing orders.
#[test]
fn a_lot_is_taken_as_its_trade_is_made_which_is_before_that_trade_s_price_is_known() {
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(10_000.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    broker.order_reaches_it(OrderHeld { closing_orders: closing_orders(101.0, f64::NAN), ..order(1, SPY, "market", f64::NAN, Size::Units(10.0), at(9, 59), 0) }, &models).unwrap();
    let hour = hour_from(10, 100.0, 100.5, 99.5, 100.0);
    let (first_price, known_a_minute_after_ten) = (PriceKnown { security: SPY, known: Known::PartOfABar(0, PartOfABar::FirstPrice), bar: hour.at_its_open(), known_at: at(10, 1) }, at(10, 1));
    assert!(broker.check(&[first_price], known_a_minute_after_ten, &mut account, &mut models, &mut NoFinerBars).is_ok());
    assert_eq!(fills_seen(&broker), vec![(at(10, 1), SPY, 10.0, 100.0, "market", 1, "open"), (at(10, 1), SPY, -10.0, 100.0, STOP_LOSS, 1, "open")]);
    let stop_loss = &broker.fills[1];
    assert_eq!((stop_loss.recorded.received_at, stop_loss.known_at, stop_loss.bar.start), (at(10, 0), at(10, 1), at(10, 0)));
}

// 1,000 of cash. Before ten the broker has order 3, 10 SPY at the market; order 4, which closes the lot order 3 opens;
// and order 5, 10 AAPL with a limit at 98. Both open at 100, and AAPL goes no lower than 99. In the first round order
// 4 has no lot to sell yet and waits, and order 3 buys; in the second order 4 sells; the third trades nothing. Order 5
// is not reached: it trades in no round, and waits on.
#[test]
fn an_order_its_bar_does_not_reach_trades_in_no_round_and_waits_on() {
    let (mut models, mut account) = (models_with(&[]), AccountWithClosingOrders::new(1_000.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    let before_ten = at(9, 59);
    broker.order_reaches_it(order(3, SPY, "market", f64::NAN, Size::Units(10.0), before_ten, 0), &models).unwrap();
    broker.order_reaches_it(OrderHeld { lot: Some(3), ..order(4, SPY, "market", f64::NAN, Size::EveryUnit, before_ten, 0) }, &models).unwrap();
    broker.order_reaches_it(order(5, AAPL, "limit", 98.0, Size::Units(10.0), before_ten, 0), &models).unwrap();
    the_hour(&mut broker, &[(SPY, 0, hour_from(10, 100.0, 101.0, 99.5, 100.0)), (AAPL, 0, hour_from(10, 100.0, 101.0, 99.0, 100.0))], &mut account, &mut models);
    assert_eq!(fills_seen(&broker), vec![(at(10, 0), SPY, 10.0, 100.0, "market", 3, "open"), (at(10, 0), SPY, -10.0, 100.0, "market", 4, "open")]);
    assert_eq!(endings_seen(&broker), vec![(3, FILLED, true), (4, FILLED, true)]);
    assert_eq!((account.cash, broker.waiting().len(), broker.waiting()[0].details.number), (1_000.0, 1, 5));
}

#[test]
fn orders_the_broker_cannot_take_are_refused_as_they_reach_it() {
    let (models, fractions, mut account) = (models_with(&[]), models_with(&[("units", "fractional", &[])]), AccountWithClosingOrders::new(0.0));
    let mut broker = Broker::new(Sessions::AlwaysOpen, EVERY_TYPE_FILLS_ALWAYS.to_vec());
    let refused = [
        (order(1, SPY, "market", f64::NAN, Size::Units(-5.0), 0, 0), &models, "order 1 sells and names no lot: this broker does not sell its security short"),
        (order(11, SPY, "market", f64::NAN, Size::Money(-500.0), 0, 0), &models, "order 11 sells and names no lot: this broker does not sell its security short"),
        (order(12, SPY, "market", f64::NAN, Size::EveryUnit, 0, 0), &models, "order 12 states every unit and names no lot"),
        (OrderHeld { lot: Some(7), ..order(2, SPY, "market", f64::NAN, Size::Units(5.0), 0, 0) }, &models, "order 2 buys and names a lot held: a purchase opens a lot of its own"),
        (OrderHeld { lot: Some(7), lot_is_sold_short: true, ..order(13, SPY, "market", f64::NAN, Size::Units(-5.0), 0, 0) }, &models, "order 13 sells and names a lot sold short: a lot sold short is closed by buying"),
        (OrderHeld { lot: Some(7), closing_orders: closing_orders(90.0, f64::NAN), ..order(3, SPY, "market", f64::NAN, Size::Units(-5.0), 0, 0) }, &models, "order 3 closes a lot and states closing orders: only an order that opens a lot states them"),
        (order(4, SPY, "market", f64::NAN, Size::Units(2.5), 0, 0), &fractions, "order 4 asks for 2.5 units and trades in steps of 1"),
        (OrderHeld { in_fractions: true, ..order(5, SPY, "market", f64::NAN, Size::Units(2.0004), 0, 0) }, &fractions, "order 5 asks for 2.0004 units: units are counted to a thousandth"),
        (OrderHeld { in_fractions: true, ..order(7, SPY, "market", f64::NAN, Size::Units(2.5), 0, 0) }, &models, "order 7 trades in fractions, and this broker trades whole units only"),
        (order(8, SPY, "market", f64::NAN, Size::Money(0.0), 0, 0), &models, "order 8 asks for nothing"),
        (OrderHeld { lot: Some(7), in_fractions: true, ..order(9, SPY, "market", f64::NAN, Size::Units(-1.5), 0, 0) }, &fractions, "order 9 closes a lot and trades in fractions: a close trades in what its lot trades in"),
        (OrderHeld { lot: Some(7), ..order(10, SPY, "market", f64::NAN, Size::Money(-100.0), 0, 0) }, &models, "order 10 closes a lot for a sum of money: a close states a number of units"),
    ];
    for (held, its_models, why) in refused {
        assert_eq!(broker.order_reaches_it(held, its_models), Err(why.to_string()));
    }
    broker.order_reaches_it(OrderHeld { in_fractions: true, ..order(6, SPY, "limit", 90.0, Size::Units(2.5), 0, 0) }, &fractions).unwrap();
    broker.the_data_ends(&mut account);
    assert_eq!(endings_seen(&broker), vec![(6, STILL_WAITING_AS_THE_DATA_ENDS, false)]);
}

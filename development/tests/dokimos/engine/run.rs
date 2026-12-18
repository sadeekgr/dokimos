use std::collections::VecDeque;

use arrow::buffer::ScalarBuffer;

use super::*;
use crate::broker::broker::{
    CANCELLED, CANCELLED_AS_ITS_UNITS_CHANGED, CLOSING_ORDERS_STATED, FILLED, ITS_LOT_IS_NOT_HELD, LAPSED, REFUSED_FOR_CASH, REMOVED, STATED_AGAIN, STILL_WAITING_AS_THE_DATA_ENDS, THE_REST_DROPPED,
    THE_STOP_LOSS_FILLED, THE_TAKE_PROFIT_FILLED,
};
use crate::broker::made_up::{HOUR, NO_PENETRATION, at, profile};
use crate::broker::orders::{BY_FINER_BARS, Outcome, ClosingOrderPrices};
use crate::broker::made_up::order_type_with;
use crate::engine::clock::{BarsOfOneSecurity, ClosingAuctions, Days, Deadline, FinerBarsOfOneSecurity, KnownAt, OfficialPricesOfOneSecurity, Slots};

const SPY: usize = 0;
const AAPL: usize = 1;
const SECOND: i64 = 1_000_000_000;
const MINUTE: i64 = 60 * SECOND;
const DAY: i64 = 24 * HOUR;
const EVERY_TYPE_FILLS_ALWAYS: [(&str, FillsIn); 3] = [("market", [true; 4]), ("limit", [true; 4]), ("stop", [true; 4])];

// Each (moment it starts, open, high, low, close), an hour long: its first price known as it starts, its other prices
// as it ends, as the product states every table now.
fn hours(bars: &[(i64, f64, f64, f64, f64)]) -> BarsOfOneSecurity {
    let (mut starts, mut opens, mut highs, mut lows, mut closes) = (Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new());
    for (start, open, high, low, close) in bars {
        starts.push(*start);
        opens.push(*open);
        highs.push(*high);
        lows.push(*low);
        closes.push(*close);
    }
    BarsOfOneSecurity {
        starts: ScalarBuffer::from(starts),
        ends: None,
        length: HOUR,
        opens: ScalarBuffer::from(opens),
        highs: Some(ScalarBuffer::from(highs)),
        lows: Some(ScalarBuffer::from(lows)),
        closes: ScalarBuffer::from(closes),
        first_price_known: KnownAt::AfterItsStart(0),
        other_prices_known: KnownAt::AfterItsEnd(0),
    }
}

// Each (moment it is made, price), known as it is made.
fn official(prices: &[(i64, f64)]) -> OfficialPricesOfOneSecurity {
    let (mut made_at, mut each) = (Vec::new(), Vec::new());
    for (made, price) in prices {
        made_at.push(*made);
        each.push(*price);
    }
    OfficialPricesOfOneSecurity { made_at: ScalarBuffer::from(made_at), known: KnownAt::AfterItsEnd(0), prices: ScalarBuffer::from(each) }
}

fn clock_of(bars: Vec<BarsOfOneSecurity>, official: Vec<OfficialPricesOfOneSecurity>) -> Clock {
    Clock::new(bars, official, Vec::new(), Slots { length: HOUR, days: None }, Deadline::AfterItsEnd(0), None).unwrap()
}

fn settings(cash: f64) -> Settings {
    Settings { starting_cash: cash, sessions: Sessions::AlwaysOpen, types_that_fill: EVERY_TYPE_FILLS_ALWAYS.to_vec(), cash_rate: Vec::new() }
}

fn models_with(named: &[(&str, &str, &[(&str, f64)])]) -> BrokerModels {
    let mut with_no_penetration = vec![NO_PENETRATION];
    with_no_penetration.extend_from_slice(named);
    profile(&with_no_penetration)
}

fn order(security: usize, named: &str, price: f64, size: Size) -> Order {
    let given: &[(&str, f64)] = if named == "market" { &[] } else { &[("price", price)] };
    Order { trades: Trades::Security(security), order_type: order_type_with(named, given), size, in_fractions: false, expiry: Expiry::WhenCancelled, closing_orders: None }
}

fn close_of(lot: u64, units: f64) -> Order {
    Order { trades: Trades::Lot(lot), ..order(SPY, "market", f64::NAN, Size::Units(units)) }
}

fn decision(orders: Vec<Order>, cancelled: Vec<u64>) -> Decided {
    Decided { orders, cancelled, closing_orders: Vec::new() }
}

fn number_or_none(value: f64) -> Option<f64> {
    if value.is_nan() { None } else { Some(value) }
}

#[derive(Clone, Debug, PartialEq)]
struct Seen {
    moment: i64,
    cash: f64,
    receivable: f64,
    lots: Vec<(u64, usize, f64)>,
    prices: Vec<Option<f64>>,
    fills: Vec<u64>,
    at_the_broker: Vec<u64>,
    on_their_way: Vec<u64>,
    ids_given: Vec<u64>,
}

// The account as the run says it stands; of its fills, those made since `fills_seen_before` of them.
fn seen(run: &Run, fills_seen_before: usize) -> Seen {
    let mut lots = Vec::new();
    for lot in run.lots().every() {
        lots.push((lot.id, lot.security, lot.units.as_units()));
    }
    let mut prices = Vec::new();
    for security in 0..run.securities() {
        prices.push(number_or_none(run.price_shown_of(security)));
    }
    let mut fills = Vec::new();
    for fill in &run.fills()[fills_seen_before..] {
        fills.push(fill.recorded.number);
    }
    let (mut at_the_broker, mut on_their_way) = (Vec::new(), Vec::new());
    for held in run.orders_at_the_broker() {
        at_the_broker.push(held.details.number);
    }
    for held in run.orders_on_their_way() {
        on_their_way.push(held.details.number);
    }
    Seen { moment: run.now(), cash: run.cash(), receivable: run.receivable(), lots, prices, fills, at_the_broker, on_their_way, ids_given: Vec::new() }
}

// The decisions in the order of their moments; at a moment none of them is for, nothing is decided. Each decision is
// shown the account as it stands, with the fills made since the decision before.
fn decided_in_turn(run: &mut Run, decisions: Vec<(i64, Decided)>) -> Vec<Seen> {
    let mut decisions = VecDeque::from(decisions);
    let (mut each, mut fills_seen) = (Vec::new(), 0);
    loop {
        let moment = match run.forward_to_the_next_decision() {
            Ok(Some(moment)) => moment,
            Ok(None) => return each,
            Err(_) => panic!("the run stopped"),
        };
        let mut this = seen(run, fills_seen);
        fills_seen = run.fills().len();
        let decided = match decisions.front() {
            Some((at, _)) if *at == moment => decisions.pop_front().unwrap().1,
            _ => decision(Vec::new(), Vec::new()),
        };
        this.ids_given = run.decided(decided).unwrap();
        each.push(this);
    }
}

fn fills_of(run: &Run) -> Vec<(i64, usize, f64, f64, u64, &'static str)> {
    let mut seen = Vec::new();
    for fill in run.fills() {
        let recorded = &fill.recorded;
        seen.push((recorded.moment, recorded.security, recorded.units, recorded.price, recorded.number, recorded.in_its_bar));
    }
    seen
}

fn endings_of(run: &Run) -> Vec<(u64, &str, bool)> {
    let mut seen = Vec::new();
    for ending in run.endings() {
        seen.push((ending.id, ending.ending.as_str(), ending.traded));
    }
    seen
}

// SPY's hour from ten opens at 100 and ends at 100.50, its hour from eleven ends at 102; its official prices are those
// ends, made and known at 11:00 and 12:00, after one of 99 made at 9:00. 10,000 of cash: 10 units bought at 9:59 fill
// at 10:00 at 100. The price of 9:00 is shown at 9:59 and values nothing, since valuings start with the first decision.
// The account is worth 9,000 + 1,005 at 11:00 and 9,000 + 1,020 at 12:00. Asked at 11:30, the strategy is shown lot 1
// and the price of 11:00; at 13:00, after the last bar, it is still asked.
#[test]
fn a_purchase_fills_at_the_first_price_after_it_and_the_account_is_valued_as_each_official_price_becomes_known() {
    let bars = hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5), (at(11, 0), 101.0, 103.0, 100.0, 102.0)]);
    let clock = clock_of(vec![bars], vec![official(&[(at(9, 0), 99.0), (at(11, 0), 100.5), (at(12, 0), 102.0)])]);
    let mut run = Run::new(clock, settings(10_000.0), Vec::new(), vec![at(9, 59), at(11, 30), at(13, 0)], models_with(&[])).unwrap();
    let seen = decided_in_turn(&mut run, vec![(at(9, 59), decision(vec![order(SPY, "market", f64::NAN, Size::Units(10.0))], Vec::new()))]);
    assert_eq!(fills_of(&run), vec![(at(10, 0), SPY, 10.0, 100.0, 1, "open")]);
    assert_eq!((run.replayed().valued_at.clone(), run.replayed().cash.clone(), run.replayed().worth.clone()), (vec![at(11, 0), at(12, 0)], vec![9_000.0; 2], vec![10_005.0, 10_020.0]));
    let first = Seen { moment: at(9, 59), cash: 10_000.0, receivable: 0.0, lots: vec![], prices: vec![Some(99.0)], fills: vec![], at_the_broker: vec![], on_their_way: vec![], ids_given: vec![1] };
    let at_half_past_eleven = Seen { moment: at(11, 30), cash: 9_000.0, lots: vec![(1, SPY, 10.0)], prices: vec![Some(100.5)], fills: vec![1], ids_given: vec![], ..first.clone() };
    let after_the_last_bar = Seen { moment: at(13, 0), prices: vec![Some(102.0)], fills: vec![], ..at_half_past_eleven.clone() };
    assert_eq!(seen, vec![first, at_half_past_eleven, after_the_last_bar]);
    assert_eq!(endings_of(&run), vec![(1, FILLED, true)]);
    assert!(matches!(run.forward_to_the_next_decision(), Ok(None)));
}

// A reader of the account can tell whether what it read still stands: the run counts each time it moves on or takes a
// decision. Asking again for the decision that is due moves nothing, and neither does a decision the run refuses: a
// sale that names no lot.
#[test]
fn the_run_counts_each_time_it_moves_on_or_takes_a_decision() {
    let clock = clock_of(vec![hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5)])], vec![official(&[])]);
    let mut run = Run::new(clock, settings(10_000.0), Vec::new(), vec![at(9, 59)], models_with(&[])).unwrap();
    let mut counted = vec![run.times_moved_on()];
    assert!(matches!(run.forward_to_the_next_decision(), Ok(Some(_))));
    counted.push(run.times_moved_on());
    assert!(matches!(run.forward_to_the_next_decision(), Ok(Some(_))));
    counted.push(run.times_moved_on());
    assert!(run.decided(decision(vec![order(SPY, "market", f64::NAN, Size::Units(-5.0))], Vec::new())).is_err());
    counted.push(run.times_moved_on());
    assert!(run.decided(decision(vec![order(SPY, "market", f64::NAN, Size::Units(10.0))], Vec::new())).is_ok());
    counted.push(run.times_moved_on());
    assert!(matches!(run.forward_to_the_next_decision(), Ok(None)));
    counted.push(run.times_moved_on());
    assert_eq!(counted, vec![0, 1, 1, 1, 2, 3]);
}

// A second of latency. Sent at 9:59:58, an order reaches the broker at 9:59:59, before the hour from ten: its first
// price, 100. Sent half a second before ten, it reaches the broker half a second into that hour and gets nothing of
// it: the first price made after it is that of the hour from eleven, 101.
#[test]
fn an_order_that_reaches_the_broker_inside_a_bar_gets_the_next_bar_s_first_price() {
    let clock = clock_of(vec![hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5), (at(11, 0), 101.0, 103.0, 100.0, 102.0)])], vec![official(&[])]);
    let (before, just_before) = (at(10, 0) - 2 * SECOND, at(10, 0) - SECOND / 2);
    let mut run = Run::new(clock, settings(10_000.0), Vec::new(), vec![before, just_before], models_with(&[("latency", "fixed", &[("seconds", 1.0)])])).unwrap();
    let buy = Size::Units(10.0);
    decided_in_turn(&mut run, vec![(before, decision(vec![order(SPY, "market", f64::NAN, buy)], Vec::new())), (just_before, decision(vec![order(SPY, "market", f64::NAN, buy)], Vec::new()))]);
    assert_eq!(fills_of(&run), vec![(at(10, 0), SPY, 10.0, 100.0, 1, "open"), (at(11, 0), SPY, 10.0, 101.0, 2, "open")]);
    assert_eq!((run.fills()[0].recorded.received_at, run.fills()[1].recorded.received_at), (before + SECOND, just_before + SECOND));
    assert!(run.replayed().time_rule_broken.is_empty());
}

// Decided at ten, with no latency, an order reaches the broker as the hour starts: it gets the hour's first price,
// which is checked once the strategy has decided.
#[test]
fn an_order_sent_as_a_bar_starts_gets_its_first_price() {
    let clock = clock_of(vec![hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5)])], vec![official(&[])]);
    let mut run = Run::new(clock, settings(10_000.0), Vec::new(), vec![at(10, 0)], models_with(&[])).unwrap();
    decided_in_turn(&mut run, vec![(at(10, 0), decision(vec![order(SPY, "market", f64::NAN, Size::Units(10.0))], Vec::new()))]);
    assert_eq!(fills_of(&run), vec![(at(10, 0), SPY, 10.0, 100.0, 1, "open")]);
}

// Limits to buy at 99 and at 95 wait from 9:59; at 10:30 both are cancelled. The hour from ten goes down to 99, and the
// hour from eleven opens at 94. The cancels act as the hour from ten ends: the limit at 99 filled at 99 first, so its
// cancel is void; the limit at 95 never meets 94.
#[test]
fn a_cancel_that_reaches_the_broker_inside_a_bar_acts_as_the_bar_ends() {
    let bars = hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5), (at(11, 0), 94.0, 95.0, 93.0, 94.5)]);
    let clock = clock_of(vec![bars], vec![official(&[])]);
    let mut run = Run::new(clock, settings(10_000.0), Vec::new(), vec![at(9, 59), at(10, 30)], models_with(&[])).unwrap();
    let limits = vec![order(SPY, "limit", 99.0, Size::Units(10.0)), order(SPY, "limit", 95.0, Size::Units(10.0))];
    decided_in_turn(&mut run, vec![(at(9, 59), decision(limits, Vec::new())), (at(10, 30), decision(Vec::new(), vec![1, 2]))]);
    assert_eq!(fills_of(&run), vec![(at(11, 0), SPY, 10.0, 99.0, 1, "level")]);
    assert_eq!(endings_of(&run), vec![(1, FILLED, true), (2, CANCELLED, false)]);
}

// A limit to buy at 98.50 waits from 9:59. The hour from ten goes no lower than 99, and SPY has no bar from eleven; the
// hour from twelve opens at 98. A cancel decided at 11:30 acts once every price made before it is known: until the hour
// from eleven is past its deadline, noon, a bar of it could still come. So at 11:45 the order still waits, and at noon
// it ends before the hour from twelve's first price, which would have filled it.
#[test]
fn a_cancel_in_an_hour_with_no_bar_acts_once_that_hour_is_past_its_deadline() {
    let bars = hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5), (at(12, 0), 98.0, 99.0, 97.0, 98.0)]);
    let mut run = Run::new(clock_of(vec![bars], vec![official(&[])]), settings(10_000.0), Vec::new(), vec![at(9, 59), at(11, 30), at(11, 45), at(12, 30)], models_with(&[])).unwrap();
    let decisions = vec![(at(9, 59), decision(vec![order(SPY, "limit", 98.5, Size::Units(10.0))], Vec::new())), (at(11, 30), decision(Vec::new(), vec![1]))];
    let seen = decided_in_turn(&mut run, decisions);
    assert_eq!((seen[2].at_the_broker.clone(), seen[3].at_the_broker.clone()), (vec![1], vec![]));
    assert_eq!((fills_of(&run), endings_of(&run)), (vec![], vec![(1, CANCELLED, false)]));
}

// Hours whose prices are all published at noon, each due two hours after it ends. A limit to buy at 98.50 waits from 9:59;
// a cancel of it is decided at 10:30, inside the hour from ten, which goes no lower than 99. At noon both hours become
// known: the hour from ten, then the cancel, which acts as that hour is over, then the hour from eleven, which opens at
// 98 and would have filled the limit.
#[test]
fn a_cancel_acts_among_prices_published_together_in_the_order_they_were_made() {
    let mut bars = hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5), (at(11, 0), 98.0, 99.0, 97.0, 98.0)]);
    let at_noon = KnownAt::AtEach(ScalarBuffer::from(vec![at(12, 0), at(12, 0)]));
    (bars.first_price_known, bars.other_prices_known) = (at_noon.clone(), at_noon);
    let clock = Clock::new(vec![bars], vec![official(&[])], Vec::new(), Slots { length: HOUR, days: None }, Deadline::AfterItsEnd(2 * HOUR), None).unwrap();
    let mut run = Run::new(clock, settings(10_000.0), Vec::new(), vec![at(9, 59), at(10, 30)], models_with(&[])).unwrap();
    decided_in_turn(&mut run, vec![(at(9, 59), decision(vec![order(SPY, "limit", 98.5, Size::Units(10.0))], Vec::new())), (at(10, 30), decision(Vec::new(), vec![1]))]);
    assert_eq!((fills_of(&run), endings_of(&run)), (vec![], vec![(1, CANCELLED, false)]));
}

// Hours from ten and eleven; the hour from eleven opens at 101 and goes down to 100. At 10:30, inside the hour from
// ten, order 1 at the market and order 2, a limit at 100, reach the broker, in a market open for them; both are
// cancelled at 10:45. The cancels act as the hour from ten ends, before either has met a price: each would have traded as
// it reached the market, so each meets its first price, the hour from eleven's. Order 1 buys at 101, and its cancel is
// void; order 2 is not at its limit there, and ends, before the hour goes down to 100.
#[test]
fn a_cancel_of_an_order_still_waiting_for_its_first_price_lets_it_meet_that_price() {
    let bars = hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5), (at(11, 0), 101.0, 102.0, 100.0, 101.5)]);
    let mut run = Run::new(clock_of(vec![bars], vec![official(&[])]), settings(10_000.0), Vec::new(), vec![at(10, 30), at(10, 45)], models_with(&[])).unwrap();
    let both = vec![order(SPY, "market", f64::NAN, Size::Units(10.0)), order(SPY, "limit", 100.0, Size::Units(10.0))];
    decided_in_turn(&mut run, vec![(at(10, 30), decision(both, Vec::new())), (at(10, 45), decision(Vec::new(), vec![1, 2]))]);
    assert_eq!(fills_of(&run), vec![(at(11, 0), SPY, 10.0, 101.0, 1, "open")]);
    assert_eq!(endings_of(&run), vec![(1, FILLED, true), (2, CANCELLED, false)]);
}

// A limit to buy at 104 waits from 10:59 until noon, the end of the day's session. The hour from eleven goes no lower
// than 104.50, and the closing auction trades at 104.40, known at 12:01: none reaches it. It lapses at 12:01, once every
// price made before noon is known, and not at the next day's first price: at 12:30 it no longer waits.
#[test]
fn an_order_lapses_once_every_price_before_its_expiry_is_known() {
    let mut run = Run::new(clock_with_the_first_day_s_closing_auction(), settings(10_000.0), Vec::new(), vec![at(10, 59), at(12, 30)], models_with(&[])).unwrap();
    let until_noon = Order { expiry: Expiry::BarsStartingBefore(at(12, 0)), ..order(SPY, "limit", 104.0, Size::Units(10.0)) };
    let seen = decided_in_turn(&mut run, vec![(at(10, 59), decision(vec![until_noon], Vec::new()))]);
    assert_eq!((fills_of(&run), endings_of(&run)), (vec![], vec![(1, LAPSED, false)]));
    assert!(seen[1].at_the_broker.is_empty());
}

// Two limits at 104, which no price reaches, that wait until 23:00, after the day's hours, which end at noon: order 1
// from 10:59, order 2 from 22:30. Every price made before 23:00 is known at 12:01, with the closing auction, yet neither
// lapses before its moment: at 22:45 both wait, and at 23:30 neither does.
#[test]
fn an_order_lapses_no_sooner_than_its_expiry() {
    let decided_at = vec![at(10, 59), at(22, 30), at(22, 45), at(23, 30)];
    let mut run = Run::new(clock_with_the_first_day_s_closing_auction(), settings(10_000.0), Vec::new(), decided_at, models_with(&[])).unwrap();
    let until_23 = Order { expiry: Expiry::BarsStartingBefore(at(23, 0)), ..order(SPY, "limit", 104.0, Size::Units(10.0)) };
    let decisions = vec![(at(10, 59), decision(vec![until_23], Vec::new())), (at(22, 30), decision(vec![Order { expiry: Expiry::BarsStartingBefore(at(23, 0)), ..order(SPY, "limit", 104.0, Size::Units(10.0)) }], Vec::new()))];
    let seen = decided_in_turn(&mut run, decisions);
    assert_eq!((seen[2].at_the_broker.clone(), seen[3].at_the_broker.clone()), (vec![1, 2], vec![]));
    assert_eq!(endings_of(&run), vec![(1, LAPSED, false), (2, LAPSED, false)]);
}

// A minute of latency. A limit to buy at 99, decided at 9:58, waits from 9:59; the hour from ten goes down to 99. A
// cancel of it decided at 10:59 reaches the broker at 11:00, as the hour from ten becomes known: that hour was made
// before the cancel, and the limit buys in it.
#[test]
fn a_cancel_that_reaches_the_broker_as_an_hour_becomes_known_leaves_the_order_that_hour() {
    let bars = hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5), (at(11, 0), 94.0, 95.0, 93.0, 94.5)]);
    let latency = models_with(&[("latency", "fixed", &[("seconds", 60.0)])]);
    let mut run = Run::new(clock_of(vec![bars], vec![official(&[])]), settings(10_000.0), Vec::new(), vec![at(9, 58), at(10, 59)], latency).unwrap();
    decided_in_turn(&mut run, vec![(at(9, 58), decision(vec![order(SPY, "limit", 99.0, Size::Units(10.0))], Vec::new())), (at(10, 59), decision(Vec::new(), vec![1]))]);
    assert_eq!((fills_of(&run), endings_of(&run)), (vec![(at(11, 0), SPY, 10.0, 99.0, 1, "level")], vec![(1, FILLED, true)]));
}

// A limit to buy at 104.45 waits from 10:59; a cancel of it is decided at 12:00:30, after the session, before its closing
// auction is known. The auction was held at noon, before the cancel, and trades at 104.40: the limit buys in it, and the
// cancel is void. An order that would lapse long after the data ends still waits as it ends.
#[test]
fn a_cancel_after_a_session_leaves_the_order_its_closing_auction() {
    let mut run = Run::new(clock_with_the_first_day_s_closing_auction(), settings(10_000.0), Vec::new(), vec![at(10, 59), at(12, 0) + 30 * SECOND], models_with(&[])).unwrap();
    let years_on = Order { expiry: Expiry::BarsStartingBefore(at(10, 0) + 1_000 * DAY), ..order(SPY, "limit", 50.0, Size::Units(1.0)) };
    let decisions = vec![(at(10, 59), decision(vec![order(SPY, "limit", 104.45, Size::Units(10.0)), years_on], Vec::new())), (at(12, 0) + 30 * SECOND, decision(Vec::new(), vec![1]))];
    decided_in_turn(&mut run, decisions);
    assert_eq!(fills_of(&run), vec![(at(12, 1), SPY, 10.0, 104.4, 1, "official close")]);
    assert_eq!(endings_of(&run), vec![(1, FILLED, true), (2, STILL_WAITING_AS_THE_DATA_ENDS, false)]);
}

// Each a minute that starts at the moment given and trades at 100 throughout, every price of it known as it ends.
fn minutes_at_100(starts: &[i64]) -> BarsOfOneSecurity {
    let at_100 = ScalarBuffer::from(vec![100.0; starts.len()]);
    BarsOfOneSecurity {
        starts: ScalarBuffer::from(starts.to_vec()),
        ends: None,
        length: MINUTE,
        opens: at_100.clone(),
        highs: Some(at_100.clone()),
        lows: Some(at_100.clone()),
        closes: at_100,
        first_price_known: KnownAt::AfterItsEnd(0),
        other_prices_known: KnownAt::AfterItsEnd(0),
    }
}

// 1,000 of cash. 9 SPY ordered at 9:58 are bought at 100, known at 9:59, and 100 is left. At 10:00 the strategy sells
// them and orders 9 AAPL. AAPL trades every minute from 10:00; nobody trades SPY until the minute from 10:04.
fn nine_sold_to_pay_for_nine(models: BrokerModels) -> (Run, Vec<Seen>) {
    let spy = minutes_at_100(&[at(9, 58), at(10, 4)]);
    let aapl = minutes_at_100(&[at(10, 0), at(10, 1), at(10, 2), at(10, 3), at(10, 4)]);
    let clock = Clock::new(vec![spy, aapl], vec![official(&[]), official(&[])], Vec::new(), Slots { length: MINUTE, days: None }, Deadline::AfterItsEnd(0), None).unwrap();
    let mut run = Run::new(clock, settings(1_000.0), Vec::new(), vec![at(9, 58), at(10, 0), at(10, 3)], models).unwrap();
    let sold_to_buy = vec![close_of(1, -9.0), order(AAPL, "market", f64::NAN, Size::Units(9.0))];
    let decisions = vec![(at(9, 58), decision(vec![order(SPY, "market", f64::NAN, Size::Units(9.0))], Vec::new())), (at(10, 0), decision(sold_to_buy, Vec::new()))];
    let seen = decided_in_turn(&mut run, decisions);
    (run, seen)
}

// AAPL's price of the minute from 10:00 is known at 10:01, and SPY's only at 10:05: the 100 of cash does not pay for 9
// AAPL, and the order is refused whole. Asked at 10:03, the strategy has its 100, lot 1, and the sale still at the
// broker. The 9 SPY are sold at 10:05, and their 900 buys nothing.
#[test]
fn a_purchase_is_refused_where_its_price_is_known_before_that_of_the_sale_meant_to_pay_for_it() {
    let (run, seen) = nine_sold_to_pay_for_nine(models_with(&[]));
    assert_eq!((seen[2].cash, seen[2].lots.clone(), seen[2].at_the_broker.clone()), (100.0, vec![(1, SPY, 9.0)], vec![2]));
    assert_eq!(fills_of(&run), vec![(at(9, 59), SPY, 9.0, 100.0, 1, "open"), (at(10, 5), SPY, -9.0, 100.0, 2, "open")]);
    assert_eq!(endings_of(&run), vec![(1, FILLED, true), (3, REFUSED_FOR_CASH, false), (2, FILLED, true)]);
    assert_eq!(run.cash(), 1_000.0);
}

// The other model buys at 10:01 the one AAPL the 100 pays for, and drops the other 8.
#[test]
fn under_the_model_that_trims_it_the_purchase_buys_what_the_cash_pays_as_its_price_is_known() {
    let (run, seen) = nine_sold_to_pay_for_nine(models_with(&[("not_enough_cash", "trimmed", &[])]));
    assert_eq!((seen[2].lots.clone(), seen[2].at_the_broker.clone()), (vec![(1, SPY, 9.0), (3, AAPL, 1.0)], vec![2]));
    assert_eq!(fills_of(&run), vec![(at(9, 59), SPY, 9.0, 100.0, 1, "open"), (at(10, 1), AAPL, 1.0, 100.0, 3, "open"), (at(10, 5), SPY, -9.0, 100.0, 2, "open")]);
    assert_eq!(endings_of(&run), vec![(1, FILLED, true), (3, THE_REST_DROPPED, true), (2, FILLED, true)]);
    assert_eq!(run.cash(), 900.0);
}

// A stop-loss and a take-profit at the prices given; no number leaves one out, and two leave out both.
fn closing_orders_at(stop: f64, target: f64) -> Option<Box<ClosingOrdersWanted>> {
    let stop_loss = if stop.is_nan() { None } else { Some(order_type_with("stop", &[("price", stop)])) };
    let take_profit = if target.is_nan() { None } else { Some(order_type_with("limit", &[("price", target)])) };
    if stop_loss.is_none() && take_profit.is_none() {
        return None;
    }
    Some(Box::new(ClosingOrdersWanted { prices: ClosingOrderPrices { stop, target }, stop_loss, take_profit }))
}

fn bought_with(stop: f64, target: f64) -> Decided {
    decision(vec![Order { closing_orders: closing_orders_at(stop, target), ..order(SPY, "market", f64::NAN, Size::Units(10.0)) }], Vec::new())
}

fn stated(closing_orders: Vec<ClosingOrdersDecided>) -> Decided {
    Decided { orders: Vec::new(), cancelled: Vec::new(), closing_orders }
}

fn of_lot_1(stop: f64, target: f64, units: Option<f64>) -> ClosingOrdersDecided {
    ClosingOrdersDecided { lot: 1, closing_orders: closing_orders_at(stop, target), units }
}

fn closing_prices_of(run: &Run, lot: u64) -> Option<(Option<f64>, Option<f64>)> {
    let prices = run.lots().lot(lot)?.closing_orders.as_ref()?.prices();
    Some((number_or_none(prices.stop), number_or_none(prices.target)))
}

fn each_unit_becomes(units: f64, moment: i64) -> GivenByAnEvent {
    GivenByAnEvent {
        moment,
        security: SPY,
        units_for_each_held: units,
        cash_for_each_held: 0.0,
        cash_known_from: i64::MIN,
        unit_is_given_up: false,
        units_of_another: 0.0,
        other: None,
        price_of_one_of_them: f64::NAN,
        price_known_from: i64::MIN,
        account_cannot_take_it: false,
        cash_paid_on: None,
    }
}

// 10 SPY bought at ten at 100, with a stop-loss at 95. At 10:30, inside the hour from ten, the strategy states lot 1's
// closing orders again: a stop-loss at 98 and a take-profit at 110. They stand once that hour is over. The hour from
// eleven opens at 100 and goes down to 97: the new stop-loss sells at 98, where the old one, at 95, was not reached.
#[test]
fn closing_orders_stated_again_stand_from_the_first_bar_after_the_one_under_way() {
    let bars = hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5), (at(11, 0), 100.0, 100.5, 97.0, 99.0)]);
    let mut run = Run::new(clock_of(vec![bars], vec![official(&[])]), settings(10_000.0), Vec::new(), vec![at(9, 59), at(10, 30), at(11, 30)], models_with(&[])).unwrap();
    let seen = decided_in_turn(&mut run, vec![(at(9, 59), bought_with(95.0, f64::NAN)), (at(10, 30), stated(vec![of_lot_1(98.0, 110.0, None)]))]);
    assert_eq!((seen[1].ids_given.clone(), seen[2].lots.clone()), (vec![2], vec![(1, SPY, 10.0)]));
    assert_eq!(fills_of(&run), vec![(at(10, 0), SPY, 10.0, 100.0, 1, "open"), (at(12, 0), SPY, -10.0, 98.0, 1, "level")]);
    assert_eq!(endings_of(&run), vec![(1, FILLED, true), (1, STATED_AGAIN, false), (2, CLOSING_ORDERS_STATED, false), (1, THE_STOP_LOSS_FILLED, true)]);
    assert_eq!(run.cash(), 9_980.0);
}

// 10 SPY bought at ten at 100, with a stop-loss at 99.50. At 10:30 the strategy states a stop-loss at 90 in its place.
// The hour from ten, under way then, goes down to 99: it keeps what it does, the old stop-loss sells at 99.50, and
// the closing orders stated find no lot.
#[test]
fn the_bar_under_way_as_closing_orders_are_stated_again_keeps_those_the_lot_had() {
    let bars = hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5), (at(11, 0), 100.0, 101.0, 99.6, 100.0)]);
    let mut run = Run::new(clock_of(vec![bars], vec![official(&[])]), settings(10_000.0), Vec::new(), vec![at(9, 59), at(10, 30)], models_with(&[])).unwrap();
    decided_in_turn(&mut run, vec![(at(9, 59), bought_with(99.5, f64::NAN)), (at(10, 30), stated(vec![of_lot_1(90.0, f64::NAN, None)]))]);
    assert_eq!(fills_of(&run), vec![(at(10, 0), SPY, 10.0, 100.0, 1, "open"), (at(11, 0), SPY, -10.0, 99.5, 1, "level")]);
    assert_eq!(endings_of(&run), vec![(1, FILLED, true), (1, THE_STOP_LOSS_FILLED, true), (2, ITS_LOT_IS_NOT_HELD, false)]);
}

// 10 SPY bought at ten at 100, with a take-profit at 110. At 10:30 a stop-loss at 98 is stated for 4 of lot 1's units:
// they are split off as lot 2, which has that stop-loss alone, and lot 1 keeps 6 units and its take-profit. Stated with
// it, a stop-loss for 2.5 of them is refused: lot 1 trades in whole units. The hour from eleven goes down to 97, and
// lot 2 is sold at 98. At 11:30 lot 1's closing orders are stated as none: the hour from twelve goes up to 111, and
// nothing sells.
#[test]
fn closing_orders_stated_for_some_of_a_lot_s_units_split_those_off_and_stated_as_none_they_are_removed() {
    let bars = hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5), (at(11, 0), 100.0, 100.5, 97.0, 99.0), (at(12, 0), 99.0, 111.0, 98.5, 110.0)]);
    let mut run = Run::new(clock_of(vec![bars], vec![official(&[])]), settings(10_000.0), Vec::new(), vec![at(9, 59), at(10, 30), at(11, 15), at(11, 30), at(12, 30)], models_with(&[])).unwrap();
    let for_some = stated(vec![of_lot_1(98.0, f64::NAN, Some(4.0)), of_lot_1(90.0, f64::NAN, Some(2.5))]);
    let seen = decided_in_turn(&mut run, vec![(at(9, 59), bought_with(f64::NAN, 110.0)), (at(10, 30), for_some), (at(11, 30), stated(vec![of_lot_1(f64::NAN, f64::NAN, None)]))]);
    assert_eq!((seen[1].ids_given.clone(), seen[2].lots.clone(), seen[4].lots.clone()), (vec![2, 3], vec![(1, SPY, 6.0), (2, SPY, 4.0)], vec![(1, SPY, 6.0)]));
    assert_eq!(fills_of(&run), vec![(at(10, 0), SPY, 10.0, 100.0, 1, "open"), (at(12, 0), SPY, -4.0, 98.0, 2, "level")]);
    let refused = "refused: lot 1 holds 6 units in steps of 1, so 2.5 of them cannot be split off";
    assert_eq!(
        endings_of(&run),
        vec![(1, FILLED, true), (2, CLOSING_ORDERS_STATED, false), (3, refused, false), (2, THE_STOP_LOSS_FILLED, true), (1, REMOVED, false), (4, CLOSING_ORDERS_STATED, false)]
    );
    assert_eq!(closing_prices_of(&run, 1), None);
}

// 10 SPY bought at 100 with a stop-loss at 95. As the second day starts each unit becomes two, which cancels the
// stop-loss. At 9:00 that day the strategy states it again in the new units, at 47.50: the hour from ten opens at 50
// and goes down to 47, and the 20 units are sold at 47.50.
#[test]
fn closing_orders_a_change_of_units_cancelled_are_stated_again_in_the_new_units() {
    let bars = hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5), (at(10, 0) + DAY, 50.0, 50.5, 47.0, 48.0)]);
    let two_for_one = each_unit_becomes(2.0, at(4, 0) + DAY);
    let mut run = Run::new(clock_of(vec![bars], vec![official(&[])]), settings(10_000.0), vec![two_for_one], vec![at(9, 59), at(9, 0) + DAY, at(9, 30) + DAY], models_with(&[])).unwrap();
    let seen = decided_in_turn(&mut run, vec![(at(9, 59), bought_with(95.0, f64::NAN)), (at(9, 0) + DAY, stated(vec![of_lot_1(47.5, f64::NAN, None)]))]);
    assert_eq!(seen[2].lots, vec![(1, SPY, 20.0)]);
    assert_eq!(fills_of(&run), vec![(at(10, 0), SPY, 10.0, 100.0, 1, "open"), (at(11, 0) + DAY, SPY, -20.0, 47.5, 1, "level")]);
    assert_eq!(endings_of(&run), vec![(1, FILLED, true), (1, CANCELLED_AS_ITS_UNITS_CHANGED, false), (2, CLOSING_ORDERS_STATED, false), (1, THE_STOP_LOSS_FILLED, true)]);
}

// 10 SPY bought at ten at 100, with a stop-loss at 95. At 10:30 a stop-loss at 98 is stated in its place, which stands
// once the hour from ten is over. At 10:45 each unit becomes two: the stop-loss the lot has is cancelled, and so are
// the closing orders stated before the change, at a price of the units as they were. Nothing sells as the hour from
// eleven goes down to 44. Closing orders for a lot not held, or for no units, are refused as they are decided, and
// the id they would have had is given to what is decided next.
#[test]
fn closing_orders_stated_before_a_change_of_units_and_not_yet_standing_are_cancelled_by_it() {
    let bars = hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5), (at(11, 0), 50.0, 50.0, 44.0, 45.0)]);
    let two_for_one = each_unit_becomes(2.0, at(10, 45));
    let mut run = Run::new(clock_of(vec![bars], vec![official(&[])]), settings(10_000.0), vec![two_for_one], vec![at(9, 59), at(10, 30), at(11, 30)], models_with(&[])).unwrap();
    decided_in_turn(&mut run, vec![(at(9, 59), bought_with(95.0, f64::NAN)), (at(10, 30), stated(vec![of_lot_1(98.0, f64::NAN, None)]))]);
    assert_eq!(fills_of(&run), vec![(at(10, 0), SPY, 10.0, 100.0, 1, "open")]);
    assert_eq!(endings_of(&run), vec![(1, FILLED, true), (1, CANCELLED_AS_ITS_UNITS_CHANGED, false), (2, CANCELLED_AS_ITS_UNITS_CHANGED, false)]);
    assert_eq!((run.lots().lot(1).unwrap().units.as_units(), closing_prices_of(&run, 1)), (20.0, None));

    let one_hour = clock_of(vec![hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5)])], vec![official(&[])]);
    let mut refusing = Run::new(one_hour, settings(10_000.0), Vec::new(), vec![at(9, 59), at(10, 30)], models_with(&[])).unwrap();
    assert!(matches!(refusing.forward_to_the_next_decision(), Ok(Some(moment)) if moment == at(9, 59)));
    let for_a_lot_not_held = stated(vec![ClosingOrdersDecided { lot: 9, closing_orders: closing_orders_at(95.0, f64::NAN), units: None }]);
    assert_eq!(refusing.decided(for_a_lot_not_held), Err("closing orders 1 are stated for lot 9, which is not held".to_string()));
    assert_eq!(refusing.decided(bought_with(95.0, f64::NAN)), Ok(vec![1]));
    assert!(matches!(refusing.forward_to_the_next_decision(), Ok(Some(moment)) if moment == at(10, 30)));
    let for_no_units = stated(vec![of_lot_1(96.0, f64::NAN, Some(0.0))]);
    assert_eq!(refusing.decided(for_no_units), Err("closing orders 2 are stated for 0 units of lot 1: units above nought, counted to a thousandth".to_string()));
    assert_eq!(refusing.decided(stated(vec![of_lot_1(96.0, f64::NAN, None)])), Ok(vec![2]));
}

// 10 SPY bought at ten at 100, with a stop-loss at 95; the hour from ten is the last the data holds. At 10:30 one
// decision places a limit that is never reached and states a stop-loss at 98 for lot 1: the order takes id 2 and the
// statement id 3, and the statement stands at 11:00. A second one, decided at 11:30, lies past the end of the data: it
// never stands, and is listed as still waiting, with the limit and the stop-loss the lot has.
#[test]
fn closing_orders_stated_take_the_ids_after_the_orders_decided_with_them_and_past_the_data_they_never_stand() {
    let bars = hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5)]);
    let mut run = Run::new(clock_of(vec![bars], vec![official(&[])]), settings(10_000.0), Vec::new(), vec![at(9, 59), at(10, 30), at(11, 30)], models_with(&[])).unwrap();
    let mut a_limit_and_a_statement = decision(vec![order(SPY, "limit", 50.0, Size::Units(1.0))], Vec::new());
    a_limit_and_a_statement.closing_orders = vec![of_lot_1(98.0, f64::NAN, None)];
    let seen = decided_in_turn(&mut run, vec![(at(9, 59), bought_with(95.0, f64::NAN)), (at(10, 30), a_limit_and_a_statement), (at(11, 30), stated(vec![of_lot_1(97.0, f64::NAN, None)]))]);
    assert_eq!((seen[1].ids_given.clone(), seen[2].ids_given.clone()), (vec![2, 3], vec![4]));
    assert_eq!(closing_prices_of(&run, 1), None);
    assert_eq!(
        endings_of(&run),
        vec![
            (1, FILLED, true),
            (1, STATED_AGAIN, false),
            (3, CLOSING_ORDERS_STATED, false),
            (2, STILL_WAITING_AS_THE_DATA_ENDS, false),
            (1, STILL_WAITING_AS_THE_DATA_ENDS, false),
            (4, STILL_WAITING_AS_THE_DATA_ENDS, false),
        ]
    );
}

// 10 SPY bought at ten at 100, in a session that ends at noon with a closing auction at 104.40. A take-profit at
// 104.20 stated at 11:30, inside the session's last hour, is in the book before the auction, and sells in it at 104.40.
// Stated at noon, as the auction is held, it is not: the next day's hour goes no higher than 103.50, and nothing sells.
#[test]
fn a_take_profit_stated_inside_a_session_s_last_bar_takes_part_in_its_closing_auction_and_one_stated_as_it_is_held_does_not() {
    for (stated_at, sold) in [(at(11, 30), true), (at(12, 0), false)] {
        let mut run = Run::new(clock_with_the_first_day_s_closing_auction(), settings(10_000.0), Vec::new(), vec![at(9, 59), stated_at], models_with(&[])).unwrap();
        decided_in_turn(&mut run, vec![(at(9, 59), bought_with(f64::NAN, f64::NAN)), (stated_at, stated(vec![of_lot_1(f64::NAN, 104.2, None)]))]);
        let mut fills = vec![(at(10, 0), SPY, 10.0, 100.0, 1, "open")];
        if sold {
            fills.push((at(12, 1), SPY, -10.0, 104.4, 1, "official close"));
        }
        let how_they_ended = if sold { THE_TAKE_PROFIT_FILLED } else { STILL_WAITING_AS_THE_DATA_ENDS };
        assert_eq!(fills_of(&run), fills, "stated at {stated_at}");
        assert_eq!(endings_of(&run), vec![(1, FILLED, true), (2, CLOSING_ORDERS_STATED, false), (1, how_they_ended, sold)], "stated at {stated_at}");
        assert!(run.replayed().time_rule_broken.is_empty());
    }
}

const SELLS_SHORT_AND_LOANS_COST_NOTHING: [(&str, &str, &[(&str, f64)]); 2] = [("short_selling", "always", &[]), ("loan_interest", "nothing", &[])];

fn sold_short_with(stop: f64, target: f64) -> Decided {
    decision(vec![Order { closing_orders: closing_orders_at(stop, target), ..order(SPY, "market", f64::NAN, Size::Units(-10.0)) }], Vec::new())
}

// 10 SPY sold short at ten at 100, with a stop-loss at 105. At 10:30, inside the hour from ten, the strategy states lot
// 1's closing orders again: a stop-loss at 102 and a take-profit at 90. They stand once that hour is over. The hour from
// eleven opens at 100 and goes up to 103: the new stop-loss buys the 10 back at 102, where the old one, at 105, was not
// reached. The account has 10,000 + 1,000 - 1,020.
#[test]
fn the_closing_orders_of_a_lot_sold_short_are_stated_again_and_buy_it_back() {
    let bars = hours(&[(at(10, 0), 100.0, 101.0, 99.0, 99.5), (at(11, 0), 100.0, 103.0, 99.5, 101.0)]);
    let mut run = Run::new(clock_of(vec![bars], vec![official(&[])]), settings(10_000.0), Vec::new(), vec![at(9, 59), at(10, 30), at(11, 30)], models_with(&SELLS_SHORT_AND_LOANS_COST_NOTHING)).unwrap();
    let seen = decided_in_turn(&mut run, vec![(at(9, 59), sold_short_with(105.0, f64::NAN)), (at(10, 30), stated(vec![of_lot_1(102.0, 90.0, None)]))]);
    assert_eq!((seen[1].ids_given.clone(), seen[2].lots.clone()), (vec![2], vec![(1, SPY, -10.0)]));
    assert_eq!(closing_prices_of(&run, 1), None);
    assert_eq!(fills_of(&run), vec![(at(10, 0), SPY, -10.0, 100.0, 1, "open"), (at(12, 0), SPY, 10.0, 102.0, 1, "level")]);
    assert_eq!(endings_of(&run), vec![(1, FILLED, true), (1, STATED_AGAIN, false), (2, CLOSING_ORDERS_STATED, false), (1, THE_STOP_LOSS_FILLED, true)]);
    assert_eq!(run.cash(), 9_980.0);
    assert!(run.replayed().time_rule_broken.is_empty());
}

// 10 SPY sold short at ten at 100, with a take-profit at 90. At 10:30 a stop-loss at 102 is stated for 4 of lot 1's
// units: they are split off as lot 2, short of 4, which has that stop-loss alone, and lot 1 stays short of 6 with its
// take-profit. Stated with it, a stop-loss for 2.5 of them is refused: lot 1 trades in whole units. The hour from eleven
// goes up to 103, and lot 2 is bought back at 102. The hour from twelve goes down to 89: lot 1 is bought back at 90.
#[test]
fn closing_orders_stated_for_some_units_of_a_lot_sold_short_split_those_off() {
    let bars = hours(&[(at(10, 0), 100.0, 101.0, 99.0, 99.5), (at(11, 0), 100.0, 103.0, 99.5, 101.0), (at(12, 0), 101.0, 101.5, 89.0, 90.5)]);
    let mut run = Run::new(clock_of(vec![bars], vec![official(&[])]), settings(10_000.0), Vec::new(), vec![at(9, 59), at(10, 30), at(11, 15)], models_with(&SELLS_SHORT_AND_LOANS_COST_NOTHING)).unwrap();
    let for_some = stated(vec![of_lot_1(102.0, f64::NAN, Some(4.0)), of_lot_1(110.0, f64::NAN, Some(2.5))]);
    let seen = decided_in_turn(&mut run, vec![(at(9, 59), sold_short_with(f64::NAN, 90.0)), (at(10, 30), for_some)]);
    assert_eq!((seen[1].ids_given.clone(), seen[2].lots.clone()), (vec![2, 3], vec![(1, SPY, -6.0), (2, SPY, -4.0)]));
    assert_eq!(fills_of(&run), vec![(at(10, 0), SPY, -10.0, 100.0, 1, "open"), (at(12, 0), SPY, 4.0, 102.0, 2, "level"), (at(13, 0), SPY, 6.0, 90.0, 1, "level")]);
    let refused = "refused: lot 1 is short of 6 units in steps of 1, so 2.5 of them cannot be split off";
    assert_eq!(
        endings_of(&run),
        vec![(1, FILLED, true), (2, CLOSING_ORDERS_STATED, false), (3, refused, false), (2, THE_STOP_LOSS_FILLED, true), (1, THE_TAKE_PROFIT_FILLED, true)]
    );
    assert_eq!(run.cash(), 10_000.0 + 1_000.0 - 408.0 - 540.0);
    assert!(run.replayed().time_rule_broken.is_empty());
}

// Closing orders stated for a lot are told to the broker's models as the order that would close it: stated for 4 units
// of a lot sold short, a purchase of 4; of a lot held, a sale of 4; stated for the whole lot, one for every unit.
#[test]
fn closing_orders_stated_are_told_as_the_order_that_would_close_their_lot() {
    for (opening, sold_short, for_4_units) in [(sold_short_with(f64::NAN, 90.0), true, Size::Units(4.0)), (bought_with(f64::NAN, 110.0), false, Size::Units(-4.0))] {
        let bars = hours(&[(at(10, 0), 100.0, 101.0, 99.5, 100.0)]);
        let mut run = Run::new(clock_of(vec![bars], vec![official(&[])]), settings(10_000.0), Vec::new(), vec![at(9, 59), at(10, 30)], models_with(&SELLS_SHORT_AND_LOANS_COST_NOTHING)).unwrap();
        assert!(matches!(run.forward_to_the_next_decision(), Ok(Some(moment)) if moment == at(9, 59)));
        assert_eq!(run.decided(opening), Ok(vec![1]));
        assert!(matches!(run.forward_to_the_next_decision(), Ok(Some(moment)) if moment == at(10, 30)));
        let for_some = run.closing_orders_sent(2, of_lot_1(102.0, f64::NAN, Some(4.0)), at(10, 30)).unwrap().details;
        let for_all = run.closing_orders_sent(2, of_lot_1(102.0, f64::NAN, None), at(10, 30)).unwrap().details;
        assert_eq!((for_some.buying, for_some.size, for_all.buying, for_all.size), (sold_short, for_4_units, sold_short, Size::EveryUnit));
    }
}

// 10 SPY bought at 100 on the first day. As the second day starts, each unit becomes two, and a dividend of 0.50 for
// each unit held, known the day before, is paid at noon: 5 owed until then. Asked at 9:00, the strategy is shown lot 1
// with 20 units, the 5 owed, and the last official price, 100.50, as a price of 50.25 in the units of now. The account
// is worth 9,000 + 1,005 on the first day; 9,000 + 20 * 51 + 5 at 11:00 on the second; 9,005 + 1,020 as the 5 is paid.
#[test]
fn units_change_and_cash_is_owed_as_the_day_starts_and_paid_on_its_pay_date() {
    let bars = hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5), (at(10, 0) + DAY, 51.0, 52.0, 50.0, 51.0)]);
    let clock = clock_of(vec![bars], vec![official(&[(at(11, 0), 100.5), (at(11, 0) + DAY, 51.0)])]);
    let split_and_dividend = GivenByAnEvent {
        moment: at(4, 0) + DAY,
        security: SPY,
        units_for_each_held: 2.0,
        cash_for_each_held: 0.5,
        cash_known_from: at(12, 0),
        unit_is_given_up: false,
        units_of_another: 0.0,
        other: None,
        price_of_one_of_them: f64::NAN,
        price_known_from: i64::MIN,
        account_cannot_take_it: false,
        cash_paid_on: Some(at(12, 0) + DAY),
    };
    let mut run = Run::new(clock, settings(10_000.0), vec![split_and_dividend], vec![at(9, 59), at(9, 0) + DAY], models_with(&[])).unwrap();
    let seen = decided_in_turn(&mut run, vec![(at(9, 59), decision(vec![order(SPY, "market", f64::NAN, Size::Units(10.0))], Vec::new()))]);
    assert_eq!((seen[1].cash, seen[1].receivable, seen[1].lots.clone(), seen[1].prices.clone()), (9_000.0, 5.0, vec![(1, SPY, 20.0)], vec![Some(50.25)]));
    assert_eq!(run.replayed().valued_at, vec![at(11, 0), at(11, 0) + DAY, at(12, 0) + DAY]);
    assert_eq!((run.replayed().cash.clone(), run.replayed().worth.clone()), (vec![9_000.0, 9_000.0, 9_005.0], vec![10_005.0, 10_025.0, 10_025.0]));
    assert_eq!(run.replayed().changes_by_events, vec![(at(4, 0) + DAY, SPY, 10.0, 0.0), (at(12, 0) + DAY, SPY, 0.0, 5.0)]);
}

// A limit to buy 10 SPY at 98 waits from 9:59, none of SPY held; the hour from ten goes down only to 99. As the second
// day starts, each unit becomes four, and that day's hour from ten opens at 25: the limit, cancelled as the units
// changed, buys nothing at a quarter of the price it was set against.
#[test]
fn an_order_waiting_as_its_security_s_units_change_is_cancelled_with_none_of_it_held() {
    let bars = hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5), (at(10, 0) + DAY, 25.0, 26.0, 24.0, 25.5)]);
    let clock = clock_of(vec![bars], vec![official(&[])]);
    let four_for_one = GivenByAnEvent {
        moment: at(4, 0) + DAY,
        security: SPY,
        units_for_each_held: 4.0,
        cash_for_each_held: 0.0,
        cash_known_from: i64::MIN,
        unit_is_given_up: false,
        units_of_another: 0.0,
        other: None,
        price_of_one_of_them: f64::NAN,
        price_known_from: i64::MIN,
        account_cannot_take_it: false,
        cash_paid_on: None,
    };
    let mut run = Run::new(clock, settings(10_000.0), vec![four_for_one], vec![at(9, 59)], models_with(&[])).unwrap();
    decided_in_turn(&mut run, vec![(at(9, 59), decision(vec![order(SPY, "limit", 98.0, Size::Units(10.0))], Vec::new()))]);
    assert_eq!(fills_of(&run), vec![]);
    assert_eq!(endings_of(&run), vec![(1, CANCELLED_AS_ITS_UNITS_CHANGED, false)]);
    assert!(run.replayed().changes_by_events.is_empty());
}

// 3 SPY bought on the first day; as the second starts, each unit of SPY hands out half a unit of AAPL, stated at 40.
// They form lot 2, 1.5 units, and the next order gets id 3. AAPL has no price yet: the strategy is shown none, and the
// account's worth takes the 40 stated: 9,700 + 3 * 51 + 1.5 * 40.
#[test]
fn units_handed_out_open_a_lot_under_the_next_id() {
    let spy = hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5), (at(10, 0) + DAY, 51.0, 52.0, 50.0, 51.0)]);
    let clock = clock_of(vec![spy, hours(&[])], vec![official(&[(at(11, 0), 100.5), (at(11, 0) + DAY, 51.0)]), official(&[])]);
    let spin_off = GivenByAnEvent {
        moment: at(4, 0) + DAY,
        security: SPY,
        units_for_each_held: 1.0,
        cash_for_each_held: 0.0,
        cash_known_from: i64::MIN,
        unit_is_given_up: false,
        units_of_another: 0.5,
        other: Some(AAPL),
        price_of_one_of_them: 40.0,
        price_known_from: at(4, 0) + DAY,
        account_cannot_take_it: false,
        cash_paid_on: None,
    };
    let mut run = Run::new(clock, settings(10_000.0), vec![spin_off], vec![at(9, 59), at(9, 0) + DAY], models_with(&[])).unwrap();
    let buys = vec![(at(9, 59), decision(vec![order(SPY, "market", f64::NAN, Size::Units(3.0))], Vec::new())), (at(9, 0) + DAY, decision(vec![order(SPY, "limit", 1.0, Size::Units(1.0))], Vec::new()))];
    let seen = decided_in_turn(&mut run, buys);
    assert_eq!((seen[1].lots.clone(), seen[1].prices.clone(), seen[1].ids_given.clone()), (vec![(1, SPY, 3.0), (2, AAPL, 1.5)], vec![Some(100.5), None], vec![3]));
    assert_eq!(run.replayed().changes_by_events, vec![(at(4, 0) + DAY, AAPL, 1.5, 0.0)]);
    assert_eq!(run.replayed().worth[1], 9_700.0 + 153.0 + 60.0);
    assert_eq!(endings_of(&run), vec![(1, FILLED, true), (3, STILL_WAITING_AS_THE_DATA_ENDS, false)]);
}

// A rate of 3.6% a year on 10,000, from the first decision at 9:00 to the second day's start at 4:00: 10,000 * 3.6% *
// 19 hours / 360 days = 0.791666. The third day's start comes after the last bar: nothing is paid then.
#[test]
fn interest_is_paid_on_the_cash_as_each_day_the_data_reaches_starts() {
    let bars = hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5), (at(10, 0) + DAY, 101.0, 102.0, 100.0, 101.5)]);
    let clock = clock_of(vec![bars], vec![official(&[])]);
    let mut stated = settings(10_000.0);
    let days = [0, DAY, 2 * DAY];
    let (mut hours_start, mut session_start, mut session_end, mut hours_end) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
    for day in days {
        hours_start.push(at(4, 0) + day);
        session_start.push(at(9, 30) + day);
        session_end.push(at(16, 0) + day);
        hours_end.push(at(20, 0) + day);
    }
    stated.sessions = Sessions::OnDays(Days { hours_start, session_start, session_end, hours_end });
    stated.cash_rate = vec![(at(4, 0), 0.036)];
    let mut run = Run::new(clock, stated, Vec::new(), vec![at(9, 0)], models_with(&[])).unwrap();
    decided_in_turn(&mut run, Vec::new());
    assert_eq!(run.replayed().interest_paid.len(), 1);
    assert_eq!(run.replayed().interest_paid[0].0, at(4, 0) + DAY);
    assert!((run.replayed().interest_paid[0].1 - 0.791_666_666_666_666_6).abs() < 1e-12);
}

// A decision with an order the broker does not take is refused whole, and its ids are not used: the decision of 9:59 is
// still due, and the run does not move on until it is made. A cancel of an order never placed is refused.
#[test]
fn a_decision_the_broker_cannot_take_is_refused_whole() {
    let clock = clock_of(vec![hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5)])], vec![official(&[])]);
    let mut run = Run::new(clock, settings(10_000.0), Vec::new(), vec![at(9, 59), at(10, 30)], models_with(&[])).unwrap();
    assert!(matches!(run.forward_to_the_next_decision(), Ok(Some(moment)) if moment == at(9, 59)));
    let in_fractions = Order { in_fractions: true, ..order(SPY, "market", f64::NAN, Size::Units(2.5)) };
    let refused = run.decided(decision(vec![order(SPY, "market", f64::NAN, Size::Units(10.0)), in_fractions], Vec::new()));
    assert_eq!(refused, Err("order 2 trades in fractions, and this broker trades whole units only".to_string()));
    assert!(matches!(run.forward_to_the_next_decision(), Ok(Some(moment)) if moment == at(9, 59)));
    assert_eq!(run.decided(decision(vec![order(SPY, "market", f64::NAN, Size::Units(10.0))], Vec::new())), Ok(vec![1]));
    assert!(matches!(run.forward_to_the_next_decision(), Ok(Some(moment)) if moment == at(10, 30)));
    assert_eq!(run.decided(decision(Vec::new(), vec![5])), Err("no order 5 was placed before this decision".to_string()));
}

// A market always open, under a profile that fills orders at the market there and no limits. The hour from ten goes
// down to 99: a limit to buy at 99.50 never fills, and an order at the market buys at its first price, 100. An order
// that waits until the end of its day is refused: such a market has no days.
#[test]
fn where_the_market_is_always_open_only_the_order_types_the_profile_names_for_it_fill() {
    let clock = clock_of(vec![hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5)])], vec![official(&[])]);
    let only_the_market = Settings { types_that_fill: vec![("market", [false, false, false, true]), ("limit", [true, true, true, false])], ..settings(10_000.0) };
    let mut run = Run::new(clock, only_the_market, Vec::new(), vec![at(9, 59)], models_with(&[])).unwrap();
    assert!(matches!(run.forward_to_the_next_decision(), Ok(Some(moment)) if moment == at(9, 59)));
    let until_the_end_of_its_day = Order { expiry: Expiry::AtTheEndOfTheDay, ..order(SPY, "market", f64::NAN, Size::Units(1.0)) };
    assert_eq!(run.decided(decision(vec![until_the_end_of_its_day], Vec::new())), Err("order 1 waits until the end of its day, and its market is always open".to_string()));
    let both = vec![order(SPY, "limit", 99.5, Size::Units(10.0)), order(SPY, "market", f64::NAN, Size::Units(10.0))];
    assert_eq!(run.decided(decision(both, Vec::new())), Ok(vec![1, 2]));
    while let Ok(Some(_)) = run.forward_to_the_next_decision() {}
    assert_eq!((fills_of(&run), endings_of(&run)), (vec![(at(10, 0), SPY, 10.0, 100.0, 2, "open")], vec![(2, FILLED, true), (1, STILL_WAITING_AS_THE_DATA_ENDS, false)]));
}

// 10 SPY bought at 9:59 open lot 1. At 10:30 a close of 4 units of lot 1 reaches the broker inside the hour from ten,
// and gets the first price of the hour from eleven, 101: the run finds the security from the lot. A close of lot 9,
// which is not held, is refused.
#[test]
fn a_close_names_its_lot_and_the_run_finds_the_security() {
    let clock = clock_of(vec![hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5), (at(11, 0), 101.0, 103.0, 100.0, 102.0)])], vec![official(&[])]);
    let mut run = Run::new(clock, settings(10_000.0), Vec::new(), vec![at(9, 59), at(10, 30)], models_with(&[])).unwrap();
    run.forward_to_the_next_decision().ok();
    assert_eq!(run.decided(decision(vec![order(SPY, "market", f64::NAN, Size::Units(10.0))], Vec::new())), Ok(vec![1]));
    run.forward_to_the_next_decision().ok();
    assert_eq!(run.decided(decision(vec![close_of(9, -4.0)], Vec::new())), Err("order 2 closes lot 9, which is not held".to_string()));
    assert_eq!(run.decided(decision(vec![close_of(1, -4.0)], Vec::new())), Ok(vec![2]));
    assert!(matches!(run.forward_to_the_next_decision(), Ok(None)));
    assert_eq!(fills_of(&run), vec![(at(10, 0), SPY, 10.0, 100.0, 1, "open"), (at(11, 0), SPY, -4.0, 101.0, 2, "open")]);
}

// Two days, each from ten to noon: no hours before or after the session.
fn days_from_ten_to_noon() -> Days {
    let (mut hours_start, mut session_start, mut session_end) = (Vec::new(), Vec::new(), Vec::new());
    for day in [0, DAY] {
        hours_start.push(at(10, 0) + day);
        session_start.push(at(10, 0) + day);
        session_end.push(at(12, 0) + day);
    }
    Days { hours_start, session_start, session_end: session_end.clone(), hours_end: session_end }
}

// The official close of the first day's session, 104.40, made at noon and known a minute after.
fn the_first_day_s_close() -> OfficialPricesOfOneSecurity {
    OfficialPricesOfOneSecurity { made_at: ScalarBuffer::from(vec![at(12, 0)]), known: KnownAt::AfterItsEnd(60 * SECOND), prices: ScalarBuffer::from(vec![104.4]) }
}

// SPY's hours on two days from ten to noon: the hour from eleven opens at 105 and stays between 104.50 and 105.50; the
// next day's hour from ten opens at 103.
fn clock_with_the_first_day_s_closing_auction() -> Clock {
    let bars = hours(&[(at(10, 0), 100.0, 106.0, 99.0, 105.0), (at(11, 0), 105.0, 105.5, 104.5, 105.2), (at(10, 0) + DAY, 103.0, 103.5, 102.5, 103.2)]);
    let auctions = ClosingAuctions { of_each_security: vec![the_first_day_s_close()], known_by: Deadline::AfterItsEnd(30 * 60 * SECOND) };
    Clock::new(vec![bars], vec![the_first_day_s_close()], Vec::new(), Slots { length: HOUR, days: Some(days_from_ten_to_noon()) }, Deadline::AfterItsEnd(0), Some(auctions)).unwrap()
}

// Ten units each, at the market:
// - order 1, decided at 11:30, comes inside the session's last hour and gets nothing of it: the first price made after
//   it is the official close, 104.40, and its fill counts from 12:01, when that close is known;
// - order 2, decided at noon, comes as the close is made, not before it: the next day's first price, 103.
#[test]
fn an_order_that_comes_inside_a_session_s_last_bar_gets_the_official_close() {
    let mut run = Run::new(clock_with_the_first_day_s_closing_auction(), settings(10_000.0), Vec::new(), vec![at(11, 30), at(12, 0)], models_with(&[])).unwrap();
    let buy = Size::Units(10.0);
    let seen = decided_in_turn(&mut run, vec![(at(11, 30), decision(vec![order(SPY, "market", f64::NAN, buy)], Vec::new())), (at(12, 0), decision(vec![order(SPY, "market", f64::NAN, buy)], Vec::new()))]);
    assert_eq!(fills_of(&run), vec![(at(12, 1), SPY, 10.0, 104.4, 1, "official close"), (at(10, 0) + DAY, SPY, 10.0, 103.0, 2, "open")]);
    assert_eq!((seen[1].moment, seen[1].at_the_broker.clone(), seen[1].lots.clone()), (at(12, 0), vec![1], vec![]));
    assert!(run.replayed().time_rule_broken.is_empty());
    assert_eq!(run.replayed().valued_at[0], at(12, 1));
    assert_eq!(run.replayed().worth[0], 10_000.0);
}

// Ten units bought at 11:30, at the market, with a take-profit at 104: a limit to sell, already beyond its level as the
// lot is taken at the official close, 104.40, so it sells there and then, in that same auction. It reached the broker
// as its purchase filled, as the close was made; the run's checks let it fill at that very close.
#[test]
fn a_closing_order_already_beyond_its_level_fills_in_the_closing_auction_its_lot_was_bought_in() {
    let mut run = Run::new(clock_with_the_first_day_s_closing_auction(), settings(10_000.0), Vec::new(), vec![at(11, 30)], models_with(&[])).unwrap();
    let take_profit = ClosingOrdersWanted { prices: ClosingOrderPrices { stop: f64::NAN, target: 104.0 }, stop_loss: None, take_profit: Some(order_type_with("limit", &[("price", 104.0)])) };
    let with_its_take_profit = Order { closing_orders: Some(Box::new(take_profit)), ..order(SPY, "market", f64::NAN, Size::Units(10.0)) };
    decided_in_turn(&mut run, vec![(at(11, 30), decision(vec![with_its_take_profit], Vec::new()))]);
    assert_eq!(fills_of(&run), vec![(at(12, 1), SPY, 10.0, 104.4, 1, "official close"), (at(12, 1), SPY, -10.0, 104.4, 1, "official close")]);
    assert_eq!((run.fills()[1].recorded.received_at, run.fills()[1].bar.end), (at(12, 0), at(12, 0)));
    assert!(run.replayed().time_rule_broken.is_empty());
}

// Ten units sold short at 11:30, at the market, at the official close of 104.40, known at 12:01.
// - With a take-profit at 105: a limit to buy, already beyond its level as the lot is taken, so it buys the ten back
//   there and then, in that same auction.
// - With a stop-loss at 103: beyond its level too, but a stop is in no book and takes no part in the auction. It waits
//   for the next session, which opens at 103, at its level, and buys back there.
#[test]
fn of_a_lot_sold_short_at_the_official_close_a_take_profit_beyond_its_level_fills_there_and_a_stop_loss_waits() {
    let (in_that_auction, at_the_next_open) = ((at(12, 1), SPY, 10.0, 104.4, 1, "official close"), (at(10, 0) + DAY, SPY, 10.0, 103.0, 1, "open"));
    for (stop, target, bought_back, the_broker_had_it_at) in [(f64::NAN, 105.0, in_that_auction, at(12, 0)), (103.0, f64::NAN, at_the_next_open, at(12, 0))] {
        let mut run = Run::new(clock_with_the_first_day_s_closing_auction(), settings(10_000.0), Vec::new(), vec![at(11, 30)], models_with(&SELLS_SHORT_AND_LOANS_COST_NOTHING)).unwrap();
        decided_in_turn(&mut run, vec![(at(11, 30), sold_short_with(stop, target))]);
        assert_eq!(fills_of(&run), vec![(at(12, 1), SPY, -10.0, 104.4, 1, "official close"), bought_back]);
        assert_eq!(run.fills()[1].recorded.received_at, the_broker_had_it_at);
        assert!(run.replayed().time_rule_broken.is_empty());
    }
}

// A limit to buy 10 at 104.45 waits from 10:59. The hour from eleven goes no lower than 104.50, and the closing auction
// trades at 104.40, through the limit. The limit takes part in the auction, as an order in the exchange's book does,
// and buys at 104.40, its fill counted from 12:01.
#[test]
fn an_order_waiting_in_the_book_takes_part_in_the_closing_auction() {
    let mut run = Run::new(clock_with_the_first_day_s_closing_auction(), settings(10_000.0), Vec::new(), vec![at(10, 59)], models_with(&[])).unwrap();
    decided_in_turn(&mut run, vec![(at(10, 59), decision(vec![order(SPY, "limit", 104.45, Size::Units(10.0))], Vec::new()))]);
    assert_eq!(fills_of(&run), vec![(at(12, 1), SPY, 10.0, 104.4, 1, "official close")]);
    assert!(run.replayed().time_rule_broken.is_empty());
}

// An hour of latency: a limit decided at 9:00 is on its way at 9:30 and at the broker from 10:00.
#[test]
fn the_strategy_is_shown_its_orders_on_their_way_and_at_the_broker() {
    let clock = clock_of(vec![hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5)])], vec![official(&[])]);
    let mut run = Run::new(clock, settings(10_000.0), Vec::new(), vec![at(9, 0), at(9, 30), at(10, 30)], models_with(&[("latency", "fixed", &[("seconds", 3_600.0)])])).unwrap();
    let seen = decided_in_turn(&mut run, vec![(at(9, 0), decision(vec![order(SPY, "limit", 90.0, Size::Units(10.0))], Vec::new()))]);
    assert_eq!((seen[1].on_their_way.clone(), seen[1].at_the_broker.clone()), (vec![1], vec![]));
    assert_eq!((seen[2].on_their_way.clone(), seen[2].at_the_broker.clone()), (vec![], vec![1]));
}

// Two worlds, the same until 11:00: in one SPY's hour from eleven goes up to 103, in the other it opens at 90. A
// purchase at 9:59 and a limit at 99.50 from 10:30, in both. Until the strategy is asked at 11:00, both runs show it
// the very same and fill the very same; after, the limit fills in the second world alone.
#[test]
fn two_worlds_alike_until_eleven_give_the_same_run_until_eleven() {
    let mut each_world = Vec::new();
    for (eleven, its_close) in [((101.0, 103.0, 100.0, 102.0), 102.0), ((90.0, 91.0, 85.0, 88.0), 88.0)] {
        let bars = hours(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5), (at(11, 0), eleven.0, eleven.1, eleven.2, eleven.3)]);
        let clock = clock_of(vec![bars], vec![official(&[(at(11, 0), 100.5), (at(12, 0), its_close)])]);
        let mut run = Run::new(clock, settings(10_000.0), Vec::new(), vec![at(9, 59), at(10, 30), at(11, 0), at(12, 30)], models_with(&[])).unwrap();
        let decisions = vec![
            (at(9, 59), decision(vec![order(SPY, "market", f64::NAN, Size::Units(10.0))], Vec::new())),
            (at(10, 30), decision(vec![order(SPY, "limit", 99.5, Size::Units(5.0))], Vec::new())),
        ];
        let seen = decided_in_turn(&mut run, decisions);
        let mut fills_before_eleven = Vec::new();
        for fill in fills_of(&run) {
            if fill.0 < at(11, 0) {
                fills_before_eleven.push(fill);
            }
        }
        each_world.push((seen, fills_before_eleven, fills_of(&run).len()));
    }
    let (first, second) = (&each_world[0], &each_world[1]);
    assert_eq!(first.0[..3], second.0[..3]);
    assert_eq!(first.1, second.1);
    assert_eq!((first.2, second.2), (1, 2));
}

// The hour from ten opens at 100, goes up to 103 and down to 95, and ends at 100. 10 units bought at its first price,
// with a stop-loss at 96 and a take-profit at 102: the hour reaches both, and cannot tell which came first. Its half
// hours can: the first goes up to 102.50 and not below 99.50, so the take-profit fills, at 102, as the hour ends.
#[test]
fn a_bar_that_cannot_tell_is_settled_on_the_finer_bars_the_clock_holds() {
    let bars = hours(&[(at(10, 0), 100.0, 103.0, 95.0, 100.0)]);
    let half_hours = FinerBarsOfOneSecurity {
        starts: ScalarBuffer::from(vec![at(10, 0), at(10, 30)]),
        length: HOUR / 2,
        opens: ScalarBuffer::from(vec![100.0, 102.0]),
        highs: ScalarBuffer::from(vec![102.5, 103.0]),
        lows: ScalarBuffer::from(vec![99.5, 95.0]),
        closes: ScalarBuffer::from(vec![102.0, 100.0]),
    };
    let clock = Clock::new(vec![bars], vec![official(&[])], vec![half_hours], Slots { length: HOUR, days: None }, Deadline::AfterItsEnd(0), None).unwrap();
    let mut run = Run::new(clock, settings(10_000.0), Vec::new(), vec![at(9, 59)], models_with(&[])).unwrap();
    let closing_orders = ClosingOrdersWanted {
        prices: ClosingOrderPrices { stop: 96.0, target: 102.0 },
        stop_loss: Some(order_type_with("stop", &[("price", 96.0)])),
        take_profit: Some(order_type_with("limit", &[("price", 102.0)])),
    };
    let bracket = Order { closing_orders: Some(Box::new(closing_orders)), ..order(SPY, "market", f64::NAN, Size::Units(10.0)) };
    decided_in_turn(&mut run, vec![(at(9, 59), decision(vec![bracket], Vec::new()))]);
    assert_eq!(fills_of(&run), vec![(at(10, 0), SPY, 10.0, 100.0, 1, "open"), (at(11, 0), SPY, -10.0, 102.0, 1, "level")]);
    let case = &run.cases_that_cannot_be_told()[0];
    assert_eq!((run.cases_that_cannot_be_told().len(), case.taken, case.settled_by), (1, Outcome::Target, BY_FINER_BARS));
}

// The hour from ten opens at 100, goes down to 97 and up to 105, and ends at 100. 10 units sold short at its first
// price, with a stop-loss at 104 and a take-profit at 98: the hour reaches both, and cannot tell which came first. Its
// half hours can: the first goes down to 97.50 and not above 100.50, so the take-profit buys the 10 back, at 98, as
// the hour ends.
#[test]
fn a_bar_that_cannot_tell_a_short_is_settled_on_the_finer_bars_the_clock_holds() {
    let bars = hours(&[(at(10, 0), 100.0, 105.0, 97.0, 100.0)]);
    let half_hours = FinerBarsOfOneSecurity {
        starts: ScalarBuffer::from(vec![at(10, 0), at(10, 30)]),
        length: HOUR / 2,
        opens: ScalarBuffer::from(vec![100.0, 98.0]),
        highs: ScalarBuffer::from(vec![100.5, 105.0]),
        lows: ScalarBuffer::from(vec![97.5, 97.0]),
        closes: ScalarBuffer::from(vec![98.0, 100.0]),
    };
    let clock = Clock::new(vec![bars], vec![official(&[])], vec![half_hours], Slots { length: HOUR, days: None }, Deadline::AfterItsEnd(0), None).unwrap();
    let mut run = Run::new(clock, settings(10_000.0), Vec::new(), vec![at(9, 59)], models_with(&SELLS_SHORT_AND_LOANS_COST_NOTHING)).unwrap();
    decided_in_turn(&mut run, vec![(at(9, 59), sold_short_with(104.0, 98.0))]);
    assert_eq!(fills_of(&run), vec![(at(10, 0), SPY, -10.0, 100.0, 1, "open"), (at(11, 0), SPY, 10.0, 98.0, 1, "level")]);
    let case = &run.cases_that_cannot_be_told()[0];
    assert_eq!((run.cases_that_cannot_be_told().len(), case.possible, case.taken, case.settled_by), (1, [false, true, true], Outcome::Target, BY_FINER_BARS));
    assert!(run.replayed().time_rule_broken.is_empty());
}

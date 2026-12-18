use super::*;
use crate::broker::orders::HoldsFinerBars;
use crate::chance::Chance;

const MINUTE: i64 = 60_000_000_000;
const SECOND: i64 = 1_000_000_000;
const DAY: i64 = 24 * 60 * MINUTE;

fn at(hour: i64, minute: i64) -> i64 {
    (hour * 60 + minute) * MINUTE
}

fn moments(values: &[i64]) -> ScalarBuffer<i64> {
    ScalarBuffer::from(values.to_vec())
}

fn prices(values: &[f64]) -> ScalarBuffer<f64> {
    ScalarBuffer::from(values.to_vec())
}

fn minutes_with_a_deadline_of(step: i64) -> (Slots, Deadline) {
    (Slots { length: MINUTE, days: None }, Deadline::AfterItsEnd(step))
}

// Hours 4:00 to 20:00, session 9:30 to 16:00, and the same a day later.
fn two_days() -> Days {
    Days { hours_start: vec![at(4, 0), at(4, 0) + DAY], session_start: vec![at(9, 30), at(9, 30) + DAY], session_end: vec![at(16, 0), at(16, 0) + DAY], hours_end: vec![at(20, 0), at(20, 0) + DAY] }
}

// Each bar (start, open, high, low, close).
fn minute_bars(bars: &[(i64, f64, f64, f64, f64)], first_price_known: KnownAt, other_prices_known: KnownAt) -> BarsOfOneSecurity {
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
        length: MINUTE,
        opens: ScalarBuffer::from(opens),
        highs: Some(ScalarBuffer::from(highs)),
        lows: Some(ScalarBuffer::from(lows)),
        closes: ScalarBuffer::from(closes),
        first_price_known,
        other_prices_known,
    }
}

fn daily_bar(first_price_known: i64, other_prices_known: i64) -> BarsOfOneSecurity {
    BarsOfOneSecurity {
        starts: moments(&[at(9, 30)]),
        ends: Some(moments(&[at(16, 0)])),
        length: 0,
        opens: prices(&[100.0]),
        highs: Some(prices(&[102.0])),
        lows: Some(prices(&[99.0])),
        closes: prices(&[101.0]),
        first_price_known: KnownAt::AtEach(moments(&[first_price_known])),
        other_prices_known: KnownAt::AtEach(moments(&[other_prices_known])),
    }
}

fn by_the_day(bars: BarsOfOneSecurity) -> Clock {
    Clock::new(vec![bars], vec![no_official_prices()], Vec::new(), Slots { length: 0, days: Some(two_days()) }, Deadline::AtTheEndOfItsDaysHours, None).unwrap()
}

fn no_official_prices() -> OfficialPricesOfOneSecurity {
    OfficialPricesOfOneSecurity { made_at: moments(&[]), known: KnownAt::AfterItsEnd(0), prices: prices(&[]) }
}

fn as_the_product_takes_them_now(bars: Vec<BarsOfOneSecurity>) -> Clock {
    let (slots, deadline) = minutes_with_a_deadline_of(0);
    let mut official = Vec::new();
    for _ in 0..bars.len() {
        official.push(no_official_prices());
    }
    Clock::new(bars, official, Vec::new(), slots, deadline, None).unwrap()
}

fn first_price(security: usize, bar_number: usize, made_at: i64) -> PricePoint {
    PricePoint { made_at, known: Known::PartOfABar(bar_number, PartOfABar::FirstPrice), security }
}

fn other_prices(security: usize, bar_number: usize, made_at: i64) -> PricePoint {
    PricePoint { made_at, known: Known::PartOfABar(bar_number, PartOfABar::OtherPrices), security }
}

fn number_or_none(value: f64) -> Option<f64> {
    if value.is_nan() { None } else { Some(value) }
}

fn prices_handed_out(clock: &Clock, security: usize, bar_number: usize) -> Option<(Option<f64>, Option<f64>, Option<f64>, Option<f64>)> {
    match clock.bar(security, bar_number) {
        Some(bar) => Some((number_or_none(bar.prices.open), number_or_none(bar.prices.high), number_or_none(bar.prices.low), number_or_none(bar.prices.close))),
        None => None,
    }
}

// One-minute bars from 10:00, 10:01 and 10:03, stated as the product takes every table now: a first price known as its
// bar starts, the other prices as it ends, and every slot settled as it ends.
//   10:00  first half: nothing. Second half, once the strategy has been asked: the first price of 10:00, made at 10:00
//          itself, so that an order sent at 10:00 can have it and its decision was not shown it.
//   10:01  first half: the other prices of 10:00. Second half: the first price of 10:01.
//   10:02  first half: the other prices of 10:01. No bar starts at 10:02.
//   10:03  second half: the first price of 10:03; the slot from 10:02 is past its deadline, 10:03, so it is empty.
//   10:04  first half: its other prices. Then nothing more.
#[test]
fn stated_as_the_product_takes_a_table_now_a_first_price_comes_once_the_strategy_is_asked() {
    let bars = minute_bars(
        &[(at(10, 0), 100.0, 101.0, 99.5, 100.5), (at(10, 1), 100.4, 100.9, 100.1, 100.8), (at(10, 3), 101.0, 101.2, 100.7, 100.9)],
        KnownAt::AfterItsStart(0),
        KnownAt::AfterItsEnd(0),
    );
    let mut clock = as_the_product_takes_them_now(vec![bars]);
    assert_eq!(clock.next_instant(), Some(at(10, 0)));

    clock.forward_to(at(10, 0)).unwrap();
    assert!(clock.known_now().is_empty());
    assert_eq!(prices_handed_out(&clock, 0, 0), None, "a decision at 10:00 is not shown the first price made at 10:00");
    assert_eq!(clock.first_prices_made_now(), &[first_price(0, 0, at(10, 0))]);
    assert_eq!(prices_handed_out(&clock, 0, 0), Some((Some(100.0), None, None, None)));

    clock.forward_to(at(10, 1)).unwrap();
    assert_eq!(clock.known_now(), &[other_prices(0, 0, at(10, 1))]);
    assert_eq!(prices_handed_out(&clock, 0, 0), Some((Some(100.0), Some(101.0), Some(99.5), Some(100.5))));
    assert_eq!(prices_handed_out(&clock, 0, 1), None);
    assert_eq!(clock.first_prices_made_now(), &[first_price(0, 1, at(10, 1))]);

    assert_eq!(clock.next_instant(), Some(at(10, 2)));
    clock.forward_to(at(10, 2)).unwrap();
    assert_eq!(clock.known_now(), &[other_prices(0, 1, at(10, 2))]);
    assert!(clock.first_prices_made_now().is_empty());

    clock.forward_to(at(10, 3)).unwrap();
    assert!(clock.known_now().is_empty());
    assert_eq!(clock.first_prices_made_now(), &[first_price(0, 2, at(10, 3))]);

    clock.forward_to(at(10, 4)).unwrap();
    assert_eq!(clock.known_now(), &[other_prices(0, 2, at(10, 4))]);
    assert!(clock.first_prices_made_now().is_empty());
    assert_eq!(clock.next_instant(), None);
}

// Each minute's bar comes within 2 minutes of its minute's end: the slot from 10:00 is due by 10:03.
// - The bar of 10:00 is published at 10:02:30, the bar of 10:01 at 10:02:01. At 10:02:01 the slot from 10:00 could
//   still get its bar, so the bar of 10:01 waits. At 10:02:30 both take effect, in the order they were made.
// - No bar of 10:00 comes. At 10:03 its slot counts as empty, and the bar of 10:01 takes effect.
// - The bar of 10:00 is published at 10:03:30, after its deadline. At 10:03 its slot counts as empty and the bar of 10:01
//   takes effect; at 10:03:30 the bar of 10:00 is listed as late, and nothing done is undone.
#[test]
fn a_bar_waits_for_each_earlier_slot_until_its_bar_comes_or_its_deadline_passes() {
    let (bar_of_ten, bar_of_ten_one) = ((at(10, 0), 101.5, 102.0, 101.0, 102.0), (at(10, 1), 102.0, 103.0, 102.0, 103.0));
    for (bars, known, expected_at, expected, expected_late) in [
        (
            vec![bar_of_ten, bar_of_ten_one],
            vec![at(10, 2) + 30 * SECOND, at(10, 2) + SECOND],
            at(10, 2) + 30 * SECOND,
            vec![first_price(0, 0, at(10, 0)), other_prices(0, 0, at(10, 1)), first_price(0, 1, at(10, 1)), other_prices(0, 1, at(10, 2))],
            vec![],
        ),
        (vec![bar_of_ten_one], vec![at(10, 2) + SECOND], at(10, 3), vec![first_price(0, 0, at(10, 1)), other_prices(0, 0, at(10, 2))], vec![]),
        (
            vec![bar_of_ten, bar_of_ten_one],
            vec![at(10, 3) + 30 * SECOND, at(10, 2) + SECOND],
            at(10, 3),
            vec![first_price(0, 1, at(10, 1)), other_prices(0, 1, at(10, 2))],
            vec![first_price(0, 0, at(10, 0)), other_prices(0, 0, at(10, 1))],
        ),
    ] {
        let (slots, deadline) = minutes_with_a_deadline_of(2 * MINUTE);
        let both_parts = KnownAt::AtEach(moments(&known));
        let mut clock = Clock::new(vec![minute_bars(&bars, both_parts.clone(), both_parts)], vec![no_official_prices()], Vec::new(), slots, deadline, None).unwrap();
        clock.forward_to(at(10, 2) + SECOND).unwrap();
        assert!(clock.known_now().is_empty(), "at 10:02:01 the bar of 10:01 waits");
        clock.first_prices_made_now();
        assert_eq!(clock.next_instant(), Some(expected_at));
        clock.forward_to(expected_at).unwrap();
        assert_eq!(clock.known_now(), expected.as_slice());
        let mut late = clock.late_now().to_vec();
        clock.first_prices_made_now();
        while let Some(instant) = clock.next_instant() {
            clock.forward_to(instant).unwrap();
            assert!(clock.known_now().is_empty(), "nothing is handed out after the bar of 10:01");
            late.extend_from_slice(clock.late_now());
            clock.first_prices_made_now();
        }
        assert_eq!(late, expected_late);
    }
}

// The bar of 10:00, due by 10:03, publishes its first price at 10:01 and its other prices at 10:04, late. Its first
// price is handed out at 10:02, once the minute before, from 9:59, is past its deadline; at 10:04 its other prices are
// listed as late. It stays known by its first price alone.
#[test]
fn a_part_published_after_its_deadline_is_listed_as_late_and_never_handed_out() {
    let bar = [(at(10, 0), 100.0, 101.0, 99.0, 100.5)];
    let (slots, deadline) = minutes_with_a_deadline_of(2 * MINUTE);
    let first_on_time = minute_bars(&bar, KnownAt::AtEach(moments(&[at(10, 1)])), KnownAt::AtEach(moments(&[at(10, 4)])));
    let mut clock = Clock::new(vec![first_on_time], vec![no_official_prices()], Vec::new(), slots, deadline, None).unwrap();
    assert_eq!(clock.next_instant(), Some(at(10, 2)));
    clock.forward_to(at(10, 2)).unwrap();
    assert_eq!(clock.known_now(), &[first_price(0, 0, at(10, 0))]);
    clock.first_prices_made_now();
    assert_eq!(clock.next_instant(), Some(at(10, 4)));
    clock.forward_to(at(10, 4)).unwrap();
    assert!(clock.known_now().is_empty());
    assert_eq!(clock.late_now(), &[other_prices(0, 0, at(10, 1))]);
    assert_eq!(prices_handed_out(&clock, 0, 0), Some((Some(100.0), None, None, None)));
}

// The bar of 10:00, due by 10:03, publishes its other prices at 10:02:30, in time, and its first price at 10:03:30,
// late.
//   10:02:30  nothing: the first price can still come, and the other prices wait for it.
//   10:03     the first price has missed its deadline. The other prices take effect, and the bar is handed out by its
//             last price alone, 100.5.
//   10:03:30  the first price is listed as late, and nothing done is undone.
#[test]
fn a_bar_whose_first_price_misses_its_deadline_is_known_by_its_last_price_alone_from_the_deadline() {
    let bar = [(at(10, 0), 100.0, 101.0, 99.0, 100.5)];
    let (slots, deadline) = minutes_with_a_deadline_of(2 * MINUTE);
    let first_late = minute_bars(&bar, KnownAt::AtEach(moments(&[at(10, 3) + 30 * SECOND])), KnownAt::AtEach(moments(&[at(10, 2) + 30 * SECOND])));
    let mut clock = Clock::new(vec![first_late], vec![no_official_prices()], Vec::new(), slots, deadline, None).unwrap();
    assert_eq!(clock.next_instant(), Some(at(10, 3)));
    clock.forward_to(at(10, 2) + 30 * SECOND).unwrap();
    assert!(clock.known_now().is_empty());
    assert_eq!(prices_handed_out(&clock, 0, 0), None);
    clock.first_prices_made_now();

    clock.forward_to(at(10, 3)).unwrap();
    assert_eq!(clock.known_now(), &[other_prices(0, 0, at(10, 1))]);
    assert!(clock.late_now().is_empty());
    assert_eq!(prices_handed_out(&clock, 0, 0), Some((None, None, None, Some(100.5))));
    clock.first_prices_made_now();

    assert_eq!(clock.next_instant(), Some(at(10, 3) + 30 * SECOND));
    clock.forward_to(at(10, 3) + 30 * SECOND).unwrap();
    assert!(clock.known_now().is_empty());
    assert_eq!(clock.late_now(), &[first_price(0, 0, at(10, 0))]);
    assert_eq!(prices_handed_out(&clock, 0, 0), Some((None, None, None, Some(100.5))));
}

// A daily bar, 9:30 to 16:00, stated as the refined set states its daily bars: its first price known at 9:31, its other
// prices at 16:05, and a day's bar due by the end of the day's hours, 20:00. It opens at 100, ranges from 99 to 102 and
// ends at 101.
//   9:30:30  nothing of it is known.
//   9:31     its first price, 100, made at 9:30, before the instant: no highest, lowest or last price.
//   16:05    its other prices; from then the whole bar.
#[test]
fn a_daily_bar_is_handed_out_part_by_part_as_its_table_states_each_known() {
    let mut clock = by_the_day(daily_bar(at(9, 31), at(16, 5)));
    assert_eq!(clock.next_instant(), Some(at(9, 31)));

    clock.forward_to(at(9, 30) + 30 * SECOND).unwrap();
    assert!(clock.known_now().is_empty());
    assert_eq!(prices_handed_out(&clock, 0, 0), None);
    assert!(clock.first_prices_made_now().is_empty());

    clock.forward_to(at(9, 31)).unwrap();
    assert_eq!(clock.known_now(), &[first_price(0, 0, at(9, 30))]);
    assert_eq!(prices_handed_out(&clock, 0, 0), Some((Some(100.0), None, None, None)));
    assert!(clock.first_prices_made_now().is_empty());

    assert_eq!(clock.next_instant(), Some(at(16, 5)));
    clock.forward_to(at(16, 5)).unwrap();
    assert_eq!(clock.known_now(), &[other_prices(0, 0, at(16, 0))]);
    assert_eq!(prices_handed_out(&clock, 0, 0), Some((Some(100.0), Some(102.0), Some(99.0), Some(101.0))));
}

// A daily bar whose other prices are published at 16:01 and its first price only at 16:03, as 11 daily bars of the
// refined set state them. At 16:01 the bar is known to exist, so its other prices wait for its first price. At 16:03
// both, in the order they were made.
#[test]
fn a_bar_s_other_prices_known_before_its_first_price_wait_for_it() {
    let mut clock = by_the_day(daily_bar(at(16, 3), at(16, 1)));
    assert_eq!(clock.next_instant(), Some(at(16, 3)));
    clock.forward_to(at(16, 1)).unwrap();
    assert!(clock.known_now().is_empty());
    assert_eq!(prices_handed_out(&clock, 0, 0), None);
    clock.first_prices_made_now();
    clock.forward_to(at(16, 3)).unwrap();
    assert_eq!(clock.known_now(), &[first_price(0, 0, at(9, 30)), other_prices(0, 0, at(16, 0))]);
}

// Security 0 has bars from 10:00 and 10:01, security 1 one from 10:00, each part published at 10:05, within the 5
// minutes the feed promises. In the order made: both first prices of 10:00; both bars' other prices of 10:00, made by
// 10:01, before security 0's first price of 10:01, made at 10:01; then its other prices, made by 10:02.
#[test]
fn the_prices_known_at_one_instant_come_in_the_order_they_were_made() {
    let (slots, deadline) = minutes_with_a_deadline_of(5 * MINUTE);
    let five_past = KnownAt::AtEach(moments(&[at(10, 5), at(10, 5)]));
    let security_0 = minute_bars(&[(at(10, 0), 50.0, 50.5, 49.5, 50.2), (at(10, 1), 50.2, 50.6, 50.0, 50.4)], five_past.clone(), five_past);
    let five_past = KnownAt::AtEach(moments(&[at(10, 5)]));
    let security_1 = minute_bars(&[(at(10, 0), 70.0, 70.5, 69.5, 70.2)], five_past.clone(), five_past);
    let mut clock = Clock::new(vec![security_0, security_1], vec![no_official_prices(), no_official_prices()], Vec::new(), slots, deadline, None).unwrap();
    assert_eq!(clock.next_instant(), Some(at(10, 5)));
    clock.forward_to(at(10, 5)).unwrap();
    let expected = [
        first_price(0, 0, at(10, 0)),
        first_price(1, 0, at(10, 0)),
        other_prices(0, 0, at(10, 1)),
        other_prices(1, 0, at(10, 1)),
        first_price(0, 1, at(10, 1)),
        other_prices(0, 1, at(10, 2)),
    ];
    assert_eq!(clock.known_now(), &expected);
}

// The slots a table states, and their deadlines. Minutes within each day's hours: the last minute that started before
// 9:30 is 9:29, and before 10:30:30 the minute from 10:30, under way; before 4:00 of the second day, and before 22:00 of
// the first, the last of the first day's hours, 19:59; before the first day's first minute there is none. Days: before
// the second day's session, the first day's session, due by the end of the first day's hours; before noon of the
// second day, its own session, under way. With no days, minutes run from moment nought.
#[test]
fn the_last_slot_before_a_moment_and_its_deadline_follow_the_days_the_table_states() {
    let minutes = Slots { length: MINUTE, days: Some(two_days()) };
    assert_eq!(minutes.last_started_before(at(9, 30)), Some((at(9, 29), at(9, 30))));
    assert_eq!(minutes.last_started_before(at(10, 30) + 30 * SECOND), Some((at(10, 30), at(10, 31))));
    assert_eq!(minutes.last_started_before(at(4, 0) + DAY), Some((at(19, 59), at(20, 0))));
    assert_eq!(minutes.last_started_before(at(22, 0)), Some((at(19, 59), at(20, 0))));
    assert_eq!(minutes.last_started_before(at(4, 0)), None);
    let days = Slots { length: 0, days: Some(two_days()) };
    assert_eq!(days.slot_of(at(9, 30) + DAY), Some((at(9, 30) + DAY, at(16, 0) + DAY)));
    assert_eq!(days.last_started_before(at(9, 30) + DAY), Some((at(9, 30), at(16, 0))));
    assert_eq!(days.last_started_before(at(12, 0) + DAY), Some((at(9, 30) + DAY, at(16, 0) + DAY)));
    let no_days = Slots { length: MINUTE, days: None };
    assert_eq!(no_days.last_started_before(at(10, 0) + 30 * SECOND), Some((at(10, 0), at(10, 1))));
    let clock = Clock::new(Vec::new(), Vec::new(), Vec::new(), days, Deadline::AtTheEndOfItsDaysHours, None).unwrap();
    assert_eq!(clock.deadline_of((at(9, 30), at(16, 0))), at(20, 0));
}

// Bars from 10:00 and 10:02, stated as the product takes them now. A refused move leaves the clock where it was.
#[test]
fn the_clock_moves_only_forward_and_never_past_a_price() {
    let bars = minute_bars(&[(at(10, 0), 100.0, 101.0, 99.0, 100.5), (at(10, 2), 100.5, 101.0, 100.0, 100.8)], KnownAt::AfterItsStart(0), KnownAt::AfterItsEnd(0));
    let mut clock = as_the_product_takes_them_now(vec![bars]);
    assert_eq!(clock.forward_to(at(10, 1)), Err("the clock was moved past a moment at which a price becomes known"));
    clock.forward_to(at(10, 0)).unwrap();
    assert_eq!(clock.forward_to(at(10, 0) + SECOND), Err("the instant before was left unfinished: a first price made at it was never handed out"));
    assert_eq!(clock.now(), at(10, 0));
    clock.first_prices_made_now();
    assert_eq!(clock.forward_to(at(10, 0)), Err("the clock moves only forward"));
    assert_eq!(clock.forward_to(at(9, 59)), Err("the clock moves only forward"));
    clock.forward_to(at(10, 0) + 30 * SECOND).unwrap();
    assert!(clock.known_now().is_empty());
    clock.first_prices_made_now();
    assert_eq!(clock.forward_to(at(10, 2)), Err("the clock was moved past a moment at which a price becomes known"));
    assert_eq!(clock.now(), at(10, 0) + 30 * SECOND);
    clock.forward_to(at(10, 1)).unwrap();
    assert_eq!(clock.known_now(), &[other_prices(0, 0, at(10, 1))]);
}

// Two official prices, made at 10:10 and 10:20, known at 10:15 and 10:21.
#[test]
fn official_prices_are_handed_out_as_they_become_known() {
    let official = OfficialPricesOfOneSecurity { made_at: moments(&[at(10, 10), at(10, 20)]), known: KnownAt::AtEach(moments(&[at(10, 15), at(10, 21)])), prices: prices(&[380.0, 381.5]) };
    let no_bars = minute_bars(&[], KnownAt::AfterItsStart(0), KnownAt::AfterItsEnd(0));
    let (slots, deadline) = minutes_with_a_deadline_of(0);
    let mut clock = Clock::new(vec![no_bars], vec![official], Vec::new(), slots, deadline, None).unwrap();
    assert_eq!(clock.next_instant(), Some(at(10, 15)));
    clock.forward_to(at(10, 15)).unwrap();
    assert_eq!(clock.valued_now(), &[OfficialPrice { made_at: at(10, 10), security: 0, number: 0, price: 380.0 }]);
    clock.forward_to(at(10, 21)).unwrap();
    assert_eq!(clock.valued_now(), &[OfficialPrice { made_at: at(10, 20), security: 0, number: 1, price: 381.5 }]);
}

// Of one security: each (moment made, moment known, price).
fn prices_made(each: &[(i64, i64, f64)]) -> OfficialPricesOfOneSecurity {
    let (mut made_at, mut known, mut price) = (Vec::new(), Vec::new(), Vec::new());
    for (made, known_at, value) in each {
        made_at.push(*made);
        known.push(*known_at);
        price.push(*value);
    }
    OfficialPricesOfOneSecurity { made_at: ScalarBuffer::from(made_at), known: KnownAt::AtEach(ScalarBuffer::from(known)), prices: ScalarBuffer::from(price) }
}

fn closing_auctions_of_one(each: &[(i64, i64, f64)], known_by: Deadline) -> Option<ClosingAuctions> {
    Some(ClosingAuctions { of_each_security: vec![prices_made(each)], known_by })
}

fn minutes_of_two_days(bars: BarsOfOneSecurity, official: &[(i64, i64, f64)], auctions: &[(i64, i64, f64)], auctions_known_by: Deadline) -> Clock {
    let slots = Slots { length: MINUTE, days: Some(two_days()) };
    Clock::new(vec![bars], vec![prices_made(official)], Vec::new(), slots, Deadline::AfterItsEnd(0), closing_auctions_of_one(auctions, auctions_known_by)).unwrap()
}

// A daily bar, 9:30 to 16:00, its other prices known at 16:05. Two official prices known then too, which value a holding:
// 100.50 made at noon, and 101 made at 16:00. The closing auction made the second, the official close, a price orders
// fill at: it comes after the bar's other prices, made by then, as its session in one bar, known by its last price
// alone. What reaches the broker at 9:30 came before every trade of bar 0; at 9:31, of bar 1 only. What reaches it at
// 15:59 came before the closing auction of 16:00; at 16:00, not. A cancel that reaches it at 9:31 or 15:59 ends an order
// after bar 0, under way; at 9:30 and at 16:00, as it comes, after the closing auction of 16:00 in the second case.
#[test]
fn an_official_close_is_handed_out_after_the_other_prices_made_by_then() {
    let official = prices_made(&[(at(12, 0), at(16, 5), 100.5), (at(16, 0), at(16, 5), 101.0)]);
    let auctions = closing_auctions_of_one(&[(at(16, 0), at(16, 5), 101.0)], Deadline::AtTheEndOfItsDaysHours);
    let mut clock = Clock::new(vec![daily_bar(at(9, 31), at(16, 5))], vec![official], Vec::new(), Slots { length: 0, days: Some(two_days()) }, Deadline::AtTheEndOfItsDaysHours, auctions).unwrap();
    let mut as_it_reaches_the_broker = Vec::new();
    for moment in [at(9, 30), at(9, 31), at(15, 59), at(16, 0)] {
        clock.forward_to(moment).unwrap();
        as_it_reaches_the_broker.push((clock.bars_started_before_now(0), clock.place_after_the_bars_starting_before(0, moment), clock.closing_auctions_held_by_now(0)));
    }
    let after_bar_0 = Place { moment: at(16, 0), upto: Upto::OtherPrices };
    let (as_it_comes_at_9_30, as_it_comes_at_16_00) = (Place { moment: at(9, 30), upto: Upto::OfficialClose }, Place { moment: at(16, 0), upto: Upto::OfficialClose });
    assert_eq!(as_it_reaches_the_broker, vec![(0, as_it_comes_at_9_30, 0), (1, after_bar_0, 0), (1, after_bar_0, 0), (1, as_it_comes_at_16_00, 1)]);
    clock.forward_to(at(16, 5)).unwrap();
    assert_eq!(clock.valued_now().len(), 2);
    let official_close = PricePoint { made_at: at(16, 0), known: Known::OfficialClose { number: 0, next_bar: 1 }, security: 0 };
    assert_eq!(clock.known_now(), &[other_prices(0, 0, at(16, 0)), official_close]);
    let (session, known_at) = clock.official_close(0, 0).unwrap();
    assert_eq!((session.start, session.end, number_or_none(session.prices.open), session.prices.close, known_at), (at(9, 30), at(16, 0), None, 101.0, at(16, 5)));
    assert!(clock.official_close(0, 1).is_none());
}

// A daily bar whose other prices are published at 16:01 and its first price only at 16:03, and the official close its
// session ends with, known at 16:01. The close waits for the bar made before it, and comes with it at 16:03, after its
// other prices: it does not wait until 20:00, the end of the day's hours, by when a day's bar is due.
#[test]
fn an_official_close_comes_as_soon_as_the_bar_it_waited_for_is_known() {
    let close = [(at(16, 0), at(16, 1), 101.0)];
    let slots = Slots { length: 0, days: Some(two_days()) };
    let auctions = closing_auctions_of_one(&close, Deadline::AtTheEndOfItsDaysHours);
    let mut clock = Clock::new(vec![daily_bar(at(16, 3), at(16, 1))], vec![prices_made(&close)], Vec::new(), slots, Deadline::AtTheEndOfItsDaysHours, auctions).unwrap();
    clock.forward_to(at(16, 1)).unwrap();
    assert_eq!((clock.valued_now().len(), clock.known_now().len()), (1, 0));
    assert_eq!(clock.next_instant(), Some(at(16, 3)));
    clock.forward_to(at(16, 3)).unwrap();
    let official_close = PricePoint { made_at: at(16, 0), known: Known::OfficialClose { number: 0, next_bar: 1 }, security: 0 };
    assert_eq!(clock.known_now(), &[first_price(0, 0, at(9, 30)), other_prices(0, 0, at(16, 0)), official_close]);
    assert_eq!(clock.next_instant(), None);
}

// Minutes within a day whose session ends at 16:00, each due five minutes after it ends. The minute from 15:58 is
// published, both parts, at 16:03; the minute from 15:59 has no bar. The official close, made at 16:00, is known at
// 16:01, and a holding is valued at it from then. As a price orders fill at, it waits: until 16:03 for the bar made
// before it, then until 16:05, the deadline of the session's last minute, since until then a bar of that minute could
// still come.
#[test]
fn an_official_close_waits_for_the_bars_made_before_it_and_for_the_deadline_of_an_empty_last_slot() {
    let published = KnownAt::AtEach(moments(&[at(16, 3)]));
    let bars = minute_bars(&[(at(15, 58), 50.0, 50.5, 49.5, 50.2)], published.clone(), published);
    let close = [(at(16, 0), at(16, 1), 50.3)];
    let slots = Slots { length: MINUTE, days: Some(two_days()) };
    let auctions = closing_auctions_of_one(&close, Deadline::AtTheEndOfItsDaysHours);
    let mut clock = Clock::new(vec![bars], vec![prices_made(&close)], Vec::new(), slots, Deadline::AfterItsEnd(5 * MINUTE), auctions).unwrap();
    assert_eq!(clock.next_instant(), Some(at(16, 1)));
    clock.forward_to(at(16, 1)).unwrap();
    assert_eq!((clock.valued_now().len(), clock.known_now().len()), (1, 0));
    assert_eq!(clock.next_instant(), Some(at(16, 3)));
    clock.forward_to(at(16, 3)).unwrap();
    assert_eq!(clock.known_now(), &[first_price(0, 0, at(15, 58)), other_prices(0, 0, at(15, 59))]);
    assert!(clock.valued_now().is_empty());
    assert_eq!(clock.next_instant(), Some(at(16, 5)));
    clock.forward_to(at(16, 5)).unwrap();
    assert_eq!(clock.known_now(), &[PricePoint { made_at: at(16, 0), known: Known::OfficialClose { number: 0, next_bar: 1 }, security: 0 }]);
    assert_eq!(clock.next_instant(), None);
}

// Minutes, each published as it ends; the session ends at 16:00. The minute from 15:59, and the minute from 16:00, after
// the session, published at 16:01. The closing auction is made at 16:00, before every trade of the minute from 16:00,
// and its price published only at 16:05: the minute from 16:00 waits for it, so an order still waiting meets the close
// first. At 16:01 the minute from 15:59 alone; at 16:05 the close, then the minute from 16:00.
#[test]
fn a_bar_after_an_official_close_waits_for_it() {
    let bars = minute_bars(&[(at(15, 59), 50.0, 50.5, 49.5, 50.2), (at(16, 0), 50.4, 50.6, 50.1, 50.5)], KnownAt::AfterItsEnd(0), KnownAt::AfterItsEnd(0));
    let close = [(at(16, 0), at(16, 5), 50.3)];
    let mut clock = minutes_of_two_days(bars, &close, &close, Deadline::AtTheEndOfItsDaysHours);
    clock.forward_to(at(16, 0)).unwrap();
    assert_eq!(clock.known_now(), &[first_price(0, 0, at(15, 59)), other_prices(0, 0, at(16, 0))]);
    assert_eq!(clock.next_instant(), Some(at(16, 5)));
    clock.forward_to(at(16, 5)).unwrap();
    let official_close = PricePoint { made_at: at(16, 0), known: Known::OfficialClose { number: 0, next_bar: 1 }, security: 0 };
    assert_eq!(clock.known_now(), &[official_close, first_price(0, 1, at(16, 0)), other_prices(0, 1, at(16, 1))]);
    assert_eq!(clock.valued_now().len(), 1);
}

// The same minutes, on a day with no closing auction: the dataset values the account at a close whose moment it does not
// state, and no order fills at it. Whether an auction comes is known only at the close's deadline, here 16:30, half an
// hour after the session; the minute from 16:00 waits until then. With a close published at 16:45, after its deadline,
// the close is listed as late then, and the minute from 16:00 takes effect at 16:30 all the same.
#[test]
fn a_bar_after_a_session_with_no_closing_auction_waits_for_the_deadline_of_its_close() {

    for (auctions, late) in [(vec![], vec![]), (vec![(at(16, 0), at(16, 45), 50.3)], vec![PricePoint { made_at: at(16, 0), known: Known::OfficialClose { number: 0, next_bar: 1 }, security: 0 }])] {
        let bars = minute_bars(&[(at(15, 59), 50.0, 50.5, 49.5, 50.2), (at(16, 0), 50.4, 50.6, 50.1, 50.5)], KnownAt::AfterItsEnd(0), KnownAt::AfterItsEnd(0));
        let mut clock = minutes_of_two_days(bars, &[(at(16, 0), at(16, 45), 50.3)], &auctions, Deadline::AfterItsEnd(30 * MINUTE));
        clock.forward_to(at(16, 0)).unwrap();
        assert_eq!(clock.next_instant(), Some(at(16, 30)));
        clock.forward_to(at(16, 30)).unwrap();
        assert_eq!(clock.known_now(), &[first_price(0, 1, at(16, 0)), other_prices(0, 1, at(16, 1))]);
        clock.forward_to(at(16, 45)).unwrap();
        assert_eq!((clock.valued_now().len(), clock.late_now()), (1, late.as_slice()));
        assert!(clock.known_now().is_empty());
    }
}

// Where closing auctions are stated, each ends a session, and the table states its days.
#[test]
fn closing_auctions_that_end_no_session_are_refused() {
    let at_four = [(at(16, 0), at(16, 1), 50.0)];
    let cases = [
        (Slots { length: MINUTE, days: None }, closing_auctions_of_one(&at_four, Deadline::AfterItsEnd(0)), "an official close ends a session, and the table states no days"),
        (Slots { length: MINUTE, days: Some(two_days()) }, closing_auctions_of_one(&[(at(15, 0), at(15, 1), 50.0)], Deadline::AfterItsEnd(0)), "closing auction 0 of security 0 is made as no session ends"),
        (Slots { length: MINUTE, days: Some(two_days()) }, Some(ClosingAuctions { of_each_security: Vec::new(), known_by: Deadline::AfterItsEnd(0) }), "1 securities have bars, and 0 have closing auctions"),
    ];
    for (slots, auctions, refused) in cases {
        let bars = minute_bars(&[], KnownAt::AfterItsEnd(0), KnownAt::AfterItsEnd(0));
        match Clock::new(vec![bars], vec![no_official_prices()], Vec::new(), slots, Deadline::AfterItsEnd(0), auctions) {
            Err(said) => assert!(said.starts_with(refused), "{said}"),
            Ok(_) => panic!("{refused}: taken"),
        }
    }
}

#[test]
fn a_table_that_states_no_highest_or_lowest_price_hands_out_none() {
    let mut bars = minute_bars(&[(at(10, 0), 100.0, 0.0, 0.0, 100.5)], KnownAt::AfterItsEnd(0), KnownAt::AfterItsEnd(0));
    (bars.highs, bars.lows) = (None, None);
    let mut clock = as_the_product_takes_them_now(vec![bars]);
    clock.forward_to(at(10, 1)).unwrap();
    assert_eq!(prices_handed_out(&clock, 0, 0), Some((Some(100.0), None, None, Some(100.5))));
}

fn refusal_of(bars: BarsOfOneSecurity, official: OfficialPricesOfOneSecurity, slots: Slots, deadline: Deadline) -> String {
    match Clock::new(vec![bars], vec![official], Vec::new(), slots, deadline, None) {
        Ok(_) => panic!("the clock took a table it was to refuse"),
        Err(refused) => refused,
    }
}

#[test]
fn bars_out_of_their_slots_and_prices_known_before_they_are_made_are_refused() {
    let as_now = (KnownAt::AfterItsStart(0), KnownAt::AfterItsEnd(0));
    let one = [(at(10, 0), 100.0, 101.0, 99.0, 100.5)];
    let two_out_of_order = [(at(10, 1), 100.5, 101.0, 100.0, 100.8), (at(10, 0), 100.0, 101.0, 99.0, 100.5)];
    let cases = [
        (minute_bars(&one, KnownAt::AtEach(moments(&[at(9, 59)])), as_now.1.clone()), "bar 0 of security 0 states its first price as known before the bar starts"),
        (minute_bars(&one, as_now.0.clone(), KnownAt::AtEach(moments(&[at(10, 0)]))), "bar 0 of security 0 states its other prices as known before the bar ends"),
        (minute_bars(&two_out_of_order, as_now.0.clone(), as_now.1.clone()), "bar 1 of security 0 starts before the bar before it ends"),
        (minute_bars(&one, KnownAt::AtEach(moments(&[at(10, 0), at(10, 1)])), as_now.1.clone()), "security 0 has 1 bars, and the moments their first prices are known at are 2"),
    ];
    for (bars, refused) in cases {
        let (slots, deadline) = minutes_with_a_deadline_of(0);
        let said = refusal_of(bars, no_official_prices(), slots, deadline);
        assert!(said.starts_with(refused), "{said}");
    }
    let outside_the_hours = minute_bars(&[(at(20, 30), 100.0, 101.0, 99.0, 100.5)], as_now.0.clone(), as_now.1.clone());
    let said = refusal_of(outside_the_hours, no_official_prices(), Slots { length: MINUTE, days: Some(two_days()) }, Deadline::AfterItsEnd(0));
    assert!(said.starts_with("bar 0 of security 0 starts outside the hours its table states"), "{said}");
    let said = refusal_of(daily_bar(at(9, 31), at(16, 5)), no_official_prices(), Slots { length: 0, days: None }, Deadline::AfterItsEnd(0));
    assert!(said.starts_with("a table whose slots are its days, or whose deadline is the end of a day's hours, states its days"), "{said}");
    let said = refusal_of(minute_bars(&one, as_now.0.clone(), as_now.1.clone()), no_official_prices(), Slots { length: MINUTE, days: None }, Deadline::AtTheEndOfItsDaysHours);
    assert!(said.starts_with("a table whose slots are its days, or whose deadline is the end of a day's hours, states its days"), "{said}");
    let no_bars = [];
    let official_cases = [
        (
            OfficialPricesOfOneSecurity { made_at: moments(&[at(16, 0)]), known: KnownAt::AtEach(moments(&[at(15, 59)])), prices: prices(&[380.0]) },
            "official price 0 of security 0 is stated as known before it was made",
        ),
        (
            OfficialPricesOfOneSecurity { made_at: moments(&[at(16, 0), at(15, 0)]), known: KnownAt::AfterItsEnd(0), prices: prices(&[380.0, 381.0]) },
            "official price 1 of security 0 is made no later than the one before it",
        ),
        (
            OfficialPricesOfOneSecurity {
                made_at: moments(&[at(10, 10), at(10, 20)]),
                known: KnownAt::AtEach(moments(&[at(10, 30), at(10, 21)])),
                prices: prices(&[380.0, 381.0]),
            },
            "official price 1 of security 0 is stated as known before the one before it",
        ),
    ];
    for (official, refused) in official_cases {
        let (slots, deadline) = minutes_with_a_deadline_of(0);
        let said = refusal_of(minute_bars(&no_bars, as_now.0.clone(), as_now.1.clone()), official, slots, deadline);
        assert!(said.starts_with(refused), "{said}");
    }
}

impl Chance {
    fn price(&mut self) -> f64 {
        95.0 + self.below(1_001) as f64 / 100.0
    }

    fn delay(&mut self, minutes: u64) -> i64 {
        let mut delay = self.below(minutes + 1) * MINUTE;
        if self.one_in(3) {
            delay += self.below(60) * SECOND;
        }
        delay
    }
}

#[derive(Clone, Copy)]
struct DrawnBar {
    start: i64,
    open: f64,
    high: f64,
    low: f64,
    close: f64,
    first_published: i64,
    other_published: i64,
}

#[derive(Clone, Copy)]
struct DrawnOfficialPrice {
    made_at: i64,
    price: f64,
    published: i64,
}

// One-minute bars from 10:00 to 11:00, each due within `deadline_step` of its minute's end, in a day whose hours run
// from 9:30 to 11:00 and whose session ends at 10:30. Each security's closing auction, if one is held, is due within
// `close_step` of the session's end.
struct World {
    deadline_step: i64,
    close_step: i64,
    bars: Vec<Vec<DrawnBar>>,
    official: Vec<Vec<DrawnOfficialPrice>>,
    closes: Vec<Option<DrawnOfficialPrice>>,
}

const SESSION_ENDS: i64 = 10 * 60 * MINUTE + 30 * MINUTE;

fn the_world_s_day() -> Days {
    Days { hours_start: vec![at(9, 30)], session_start: vec![at(9, 45)], session_end: vec![SESSION_ENDS], hours_end: vec![at(11, 0)] }
}

// Held three times in four, published up to twelve minutes and some seconds after the session ends, and not before
// `not_before`: some after the close's deadline.
fn close_drawn(chance: &mut Chance, not_before: i64) -> Option<DrawnOfficialPrice> {
    if chance.one_in(4) { None } else { Some(official_price_drawn(chance, SESSION_ENDS, not_before)) }
}

// Each part published as its bar starts or ends, up to two minutes and some seconds later, one time in ten up to six
// minutes later, and not before `not_before`: some come after their deadline.
fn bar_drawn(chance: &mut Chance, start: i64, not_before: i64) -> DrawnBar {
    let (open, close) = (chance.price(), chance.price());
    let high = open.max(close) + chance.below(50) as f64 / 100.0;
    let low = open.min(close) - chance.below(50) as f64 / 100.0;
    let most = if chance.one_in(10) { 6 } else { 2 };
    let first_published = (start + chance.delay(most)).max(not_before);
    let most = if chance.one_in(10) { 6 } else { 2 };
    let other_published = (start + MINUTE + chance.delay(most)).max(not_before);
    DrawnBar { start, open, high, low, close, first_published, other_published }
}

fn bars_drawn_from(chance: &mut Chance, first_start: i64, not_before: i64) -> Vec<DrawnBar> {
    let mut bars = Vec::new();
    let mut start = first_start;
    while start < at(11, 0) {
        if !chance.one_in(3) {
            bars.push(bar_drawn(chance, start, not_before));
        }
        start += MINUTE;
    }
    bars
}

fn official_price_drawn(chance: &mut Chance, made_at: i64, not_before: i64) -> DrawnOfficialPrice {
    DrawnOfficialPrice { made_at, price: chance.price(), published: (made_at + chance.delay(12)).max(not_before) }
}

// One to three securities, each with an official price made every ten minutes, published in order.
fn world_drawn(chance: &mut Chance) -> World {
    let deadline_step = (1 + chance.below(4)) * MINUTE;
    let close_step = (3 + chance.below(8)) * MINUTE;
    let (mut bars, mut official, mut closes) = (Vec::new(), Vec::new(), Vec::new());
    for _ in 0..1 + chance.below(3) {
        bars.push(bars_drawn_from(chance, at(10, 0), i64::MIN));
        closes.push(close_drawn(chance, i64::MIN));
        let (mut prices, mut chained) = (Vec::new(), i64::MIN);
        for tenth in 1..6 {
            let price = official_price_drawn(chance, at(10, 10 * tenth), chained);
            chained = price.published;
            prices.push(price);
        }
        official.push(prices);
    }
    World { deadline_step, close_step, bars, official, closes }
}

fn clock_of(world: &World) -> Clock {
    let (mut bars, mut official) = (Vec::new(), Vec::new());
    for of_one in &world.bars {
        let (mut rows, mut first_published, mut other_published) = (Vec::new(), Vec::new(), Vec::new());
        for bar in of_one {
            rows.push((bar.start, bar.open, bar.high, bar.low, bar.close));
            first_published.push(bar.first_published);
            other_published.push(bar.other_published);
        }
        bars.push(minute_bars(&rows, KnownAt::AtEach(ScalarBuffer::from(first_published)), KnownAt::AtEach(ScalarBuffer::from(other_published))));
    }
    for of_one in &world.official {
        let (mut made_at, mut published, mut price) = (Vec::new(), Vec::new(), Vec::new());
        for each in of_one {
            made_at.push(each.made_at);
            published.push(each.published);
            price.push(each.price);
        }
        official.push(OfficialPricesOfOneSecurity {
            made_at: ScalarBuffer::from(made_at),
            known: KnownAt::AtEach(ScalarBuffer::from(published)),
            prices: ScalarBuffer::from(price),
        });
    }
    let mut auctions = Vec::new();
    for close in &world.closes {
        let held: Vec<(i64, i64, f64)> = match close {
            Some(close) => vec![(close.made_at, close.published, close.price)],
            None => Vec::new(),
        };
        auctions.push(prices_made(&held));
    }
    let slots = Slots { length: MINUTE, days: Some(the_world_s_day()) };
    let closing_auctions = Some(ClosingAuctions { of_each_security: auctions, known_by: Deadline::AfterItsEnd(world.close_step) });
    Clock::new(bars, official, Vec::new(), slots, Deadline::AfterItsEnd(world.deadline_step), closing_auctions).unwrap()
}

// The reference, worked out apart: a walk over every minute from 9:50 to 11:00 in order, with the moment by which all
// minutes so far are settled. A minute with no bar is settled at its deadline. A bar's first price takes effect at the
// later of its publishing and that moment, and its other prices at the later of their publishing and its first price;
// the minute is then settled as they take effect. A part published after its minute's deadline is late, and settles
// the minute at the deadline; the other prices of a bar whose first price is late take effect at the deadline. As the
// session ends, before the minute from 10:30, the closing auction takes effect at the later of its publishing and that
// moment, or, where none is held or it is late, settles at its deadline. A late part or close is listed as it is
// published.
// Each written (moment, made at, 0 other prices, 1 official close, 2 first price, 3 official price, security, place).
fn every_price_by_a_plain_walk(world: &World) -> (Vec<(i64, i64, u8, usize, usize)>, Vec<(i64, i64, u8, usize, usize)>) {
    let (mut handed, mut late) = (Vec::new(), Vec::new());
    for (security, bars) in world.bars.iter().enumerate() {
        let (mut settled, mut next_bar, mut minute) = (i64::MIN, 0, at(9, 50));
        while minute < at(11, 0) {
            if minute == SESSION_ENDS {
                let close_deadline = SESSION_ENDS + world.close_step;
                match world.closes[security] {
                    Some(close) if close.published > close_deadline => {
                        late.push((close.published, SESSION_ENDS, 1, security, 0));
                        settled = settled.max(close_deadline);
                    }
                    Some(close) => {
                        settled = close.published.max(settled);
                        handed.push((settled, SESSION_ENDS, 1, security, 0));
                    }
                    None => settled = settled.max(close_deadline),
                }
            }
            let deadline = minute + MINUTE + world.deadline_step;
            if next_bar < bars.len() && bars[next_bar].start == minute {
                let bar = bars[next_bar];
                if bar.first_published > deadline {
                    late.push((bar.first_published, minute, 2, security, next_bar));
                    if bar.other_published > deadline {
                        late.push((bar.other_published, minute + MINUTE, 0, security, next_bar));
                        settled = settled.max(deadline);
                    } else {
                        settled = deadline.max(settled);
                        handed.push((settled, minute + MINUTE, 0, security, next_bar));
                    }
                } else {
                    let first = bar.first_published.max(settled);
                    handed.push((first, minute, 2, security, next_bar));
                    if bar.other_published > deadline {
                        late.push((bar.other_published, minute + MINUTE, 0, security, next_bar));
                        settled = settled.max(deadline);
                    } else {
                        settled = bar.other_published.max(first);
                        handed.push((settled, minute + MINUTE, 0, security, next_bar));
                    }
                }
                next_bar += 1;
            } else {
                settled = settled.max(deadline);
            }
            minute += MINUTE;
        }
        for (number, price) in world.official[security].iter().enumerate() {
            handed.push((price.published, price.made_at, 3, security, number));
        }
    }
    handed.sort();
    late.sort();
    (handed, late)
}

fn what_it_is(part: PartOfABar) -> u8 {
    match part {
        PartOfABar::OtherPrices => 0,
        PartOfABar::FirstPrice => 2,
    }
}

// (moment made, what it is, security, bar number): of two parts, the one made first has the lower.
fn part_as_made(point: &PricePoint) -> (i64, u8, usize, usize) {
    match point.known {
        Known::PartOfABar(bar_number, part) => (point.made_at, what_it_is(part), point.security, bar_number),
        Known::OfficialClose { number, .. } => (point.made_at, 1, point.security, number),
    }
}

fn every_price_the_clock_hands_out(mut clock: Clock) -> (Vec<(i64, i64, u8, usize, usize)>, Vec<(i64, i64, u8, usize, usize)>) {
    let (mut handed, mut late) = (Vec::new(), Vec::new());
    while let Some(instant) = clock.next_instant() {
        clock.forward_to(instant).unwrap();
        let mut of_this_instant = clock.known_now().to_vec();
        let mut official_of_this_instant = Vec::new();
        for price in clock.valued_now() {
            official_of_this_instant.push((price.made_at, price.security, price.number));
            handed.push((instant, price.made_at, 3, price.security, price.number));
        }
        for pair in official_of_this_instant.windows(2) {
            assert!(pair[0] <= pair[1], "at {instant}: the official price {:?} handed out before {:?}", pair[0], pair[1]);
        }
        for point in clock.late_now() {
            let (made_at, what, security, bar_number) = part_as_made(point);
            late.push((instant, made_at, what, security, bar_number));
        }
        of_this_instant.extend(clock.first_prices_made_now());
        for pair in of_this_instant.windows(2) {
            assert!(part_as_made(&pair[0]) <= part_as_made(&pair[1]), "at {instant}: {:?} handed out before {:?}", pair[0], pair[1]);
        }
        for point in of_this_instant {
            let (made_at, what, security, bar_number) = part_as_made(&point);
            handed.push((instant, made_at, what, security, bar_number));
        }
    }
    handed.sort();
    late.sort();
    (handed, late)
}

#[test]
fn every_price_is_handed_out_or_listed_as_late_at_the_moment_a_plain_walk_gives() {
    let mut late = 0;
    for seed in 0..2_000 {
        let world = world_drawn(&mut Chance::seeded(seed));
        let by_the_walk = every_price_by_a_plain_walk(&world);
        late += by_the_walk.1.len();
        assert_eq!(every_price_the_clock_hands_out(clock_of(&world)), by_the_walk, "seed {seed}");
    }
    println!("{late} late parts over 2,000 worlds");
    assert!(late > 0);
}

// A place to wait on in a drawn world, and the moment the clock is told of it.
#[derive(Clone, Copy)]
struct DrawnPlace {
    security: usize,
    place: Place,
    told_at: i64,
}

// After the bars of `security` that start before `moment`: after the bar under way then, where there is one.
fn place_after_the_drawn_bars_starting_before(world: &World, security: usize, moment: i64) -> Place {
    let mut place = Place { moment, upto: Upto::OfficialClose };
    for bar in &world.bars[security] {
        if bar.start < moment && bar.start + MINUTE > moment {
            place = Place { moment: bar.start + MINUTE, upto: Upto::OtherPrices };
        }
    }
    place
}

// Up to four places, each after the bars that start before a moment from 9:55 to 11:05, told of at a moment from 9:50 to
// 11:10, each to the second.
fn places_drawn(world: &World, chance: &mut Chance) -> Vec<DrawnPlace> {
    let mut places = Vec::new();
    for _ in 0..chance.below(5) {
        let security = chance.below(world.bars.len() as u64) as usize;
        let moment = at(9, 55) + chance.below(70 * 60) * SECOND;
        let told_at = at(9, 50) + chance.below(80 * 60) * SECOND;
        places.push(DrawnPlace { security, place: place_after_the_drawn_bars_starting_before(world, security, moment), told_at });
    }
    places
}

// Of what comes in a line at one moment: 0 other prices, 1 a place after them, 2 an official close, 3 a place after it,
// 4 a first price.
fn place_as_ranked(place: Place) -> (i64, u8) {
    match place.upto {
        Upto::OtherPrices => (place.moment, 1),
        Upto::OfficialClose => (place.moment, 3),
    }
}

// The reference, worked out apart: the walk over the minutes of `every_price_by_a_plain_walk`, followed up to the place
// alone. A minute with no bar settles where a first price would come. The place is reached once all before it is
// settled, no sooner than its moment and than the clock is told of it, and never where it lies past the last bar's end.
fn reached_by_a_plain_walk(world: &World, drawn: DrawnPlace) -> Option<i64> {
    let mut data_ends_at = i64::MIN;
    for (bars, close) in world.bars.iter().zip(&world.closes) {
        if let Some(last) = bars.last() {
            data_ends_at = data_ends_at.max(last.start + MINUTE);
        }
        if close.is_some() {
            data_ends_at = data_ends_at.max(SESSION_ENDS);
        }
    }
    if drawn.place.moment > data_ends_at {
        return None;
    }
    let (bars, upto) = (&world.bars[drawn.security], place_as_ranked(drawn.place));
    let (mut settled, mut next_bar, mut minute) = (i64::MIN, 0, at(9, 50));
    while minute < at(11, 0) {
        if minute == SESSION_ENDS && (minute, 2) < upto {
            let close_deadline = SESSION_ENDS + world.close_step;
            settled = match world.closes[drawn.security] {
                Some(close) if close.published <= close_deadline => close.published.max(settled),
                _ => settled.max(close_deadline),
            };
        }
        if (minute, 4) > upto {
            break;
        }
        let deadline = minute + MINUTE + world.deadline_step;
        if next_bar < bars.len() && bars[next_bar].start == minute {
            let bar = bars[next_bar];
            let first = if bar.first_published > deadline { deadline.max(settled) } else { bar.first_published.max(settled) };
            settled = if bar.other_published > deadline { first.max(deadline) } else { bar.other_published.max(first) };
            next_bar += 1;
        } else {
            settled = settled.max(deadline);
        }
        minute += MINUTE;
    }
    Some(settled.max(drawn.place.moment).max(drawn.told_at))
}

// Each place reached, (moment, its place among those drawn), as the clock hands it out; it is told of each as the run
// tells it, once the prices known at its moment are handed out and before those made then.
fn every_place_the_clock_hands_out(mut clock: Clock, places: &[DrawnPlace]) -> Vec<(i64, usize)> {
    let mut told = Vec::new();
    for (tag, drawn) in places.iter().enumerate() {
        told.push((drawn.told_at, tag));
    }
    told.sort();
    let (mut reached, mut next_told) = (Vec::new(), 0);
    loop {
        let to_tell = told.get(next_told);
        let next = match (clock.next_instant(), to_tell) {
            (Some(instant), Some((at, _))) => Some(instant.min(*at)),
            (Some(instant), None) => Some(instant),
            (None, Some((at, _))) => Some(*at),
            (None, None) => None,
        };
        let Some(next) = next else {
            break;
        };
        if next > clock.now() {
            clock.forward_to(next).unwrap();
        }
        for (_, tag) in clock.places_reached_now() {
            reached.push((next, *tag));
        }
        while next_told < told.len() && told[next_told].0 == next {
            let (_, tag) = told[next_told];
            if clock.wait_for(places[tag].security, places[tag].place, tag) {
                reached.push((next, tag));
            }
            next_told += 1;
        }
        clock.first_prices_made_now();
    }
    reached.sort();
    reached
}

#[test]
fn every_place_waited_on_is_reached_at_the_moment_a_plain_walk_gives() {
    let (mut reached, mut never) = (0, 0);
    for seed in 0..2_000 {
        let mut chance = Chance::seeded(seed);
        let world = world_drawn(&mut chance);
        let places = places_drawn(&world, &mut chance);
        let mut by_the_walk = Vec::new();
        for (tag, drawn) in places.iter().enumerate() {
            match reached_by_a_plain_walk(&world, *drawn) {
                Some(at) => by_the_walk.push((at, tag)),
                None => never += 1,
            }
        }
        by_the_walk.sort();
        reached += by_the_walk.len();
        assert_eq!(every_place_the_clock_hands_out(clock_of(&world), &places), by_the_walk, "seed {seed}");
    }
    println!("{reached} places reached and {never} past the data over 2,000 worlds");
    assert!(reached > 0 && never > 0);
}

// The second world is built from what the first has published by the parting, and from nothing else; its table states
// the same slots and deadlines. Every part published by then is the same; every part published after it is drawn again,
// published after the parting, late or not; a bar nothing of which is published by then is drawn again, or is not there
// at all; and a minute with no bar may get one, published after the parting.
fn second_world(first: &World, parting: i64, chance: &mut Chance) -> World {
    let after_the_parting = parting + 1;
    let (mut bars, mut official) = (Vec::new(), Vec::new());
    for (security, of_one) in first.bars.iter().enumerate() {
        let (mut kept, mut minute) = (Vec::new(), at(10, 0));
        for bar in of_one {
            while minute < bar.start {
                if chance.one_in(4) {
                    kept.push(bar_drawn(chance, minute, after_the_parting));
                }
                minute += MINUTE;
            }
            minute = bar.start + MINUTE;
            let (first_out, other_out) = (bar.first_published <= parting, bar.other_published <= parting);
            if !first_out && !other_out && chance.one_in(3) {
                continue;
            }
            let again = bar_drawn(chance, bar.start, after_the_parting);
            let mut second = *bar;
            if !first_out {
                (second.open, second.first_published) = (again.open, again.first_published);
            }
            if !other_out {
                (second.high, second.low, second.close, second.other_published) = (again.high.max(second.open), again.low.min(second.open), again.close, again.other_published);
            }
            kept.push(second);
        }
        kept.extend(bars_drawn_from(chance, minute, after_the_parting));
        bars.push(kept);
        let mut prices = Vec::new();
        for price in &first.official[security] {
            if price.published <= parting {
                prices.push(*price);
            } else {
                prices.push(official_price_drawn(chance, price.made_at, after_the_parting));
            }
        }
        for later in 1..prices.len() {
            prices[later].published = prices[later].published.max(prices[later - 1].published);
        }
        official.push(prices);
    }
    let mut closes = Vec::new();
    for close in &first.closes {
        closes.push(match close {
            Some(close) if close.published <= parting => Some(*close),
            _ => close_drawn(chance, after_the_parting),
        });
    }
    World { deadline_step: first.deadline_step, close_step: first.close_step, bars, official, closes }
}

// Not by its bar number: that is the clock's handle into its columns, and counts bars not known yet.
fn as_seen(points: &[PricePoint]) -> Vec<(usize, i64, Option<PartOfABar>)> {
    let mut seen = Vec::new();
    for point in points {
        seen.push((point.security, point.made_at, point.known.part()));
    }
    seen
}

fn every_bar_as_known(clock: &Clock, world: &World) -> Vec<String> {
    let mut every = Vec::new();
    for (security, bars) in world.bars.iter().enumerate() {
        let mut minute = at(10, 0);
        while minute < at(11, 0) {
            let mut handed = None;
            for (bar_number, bar) in bars.iter().enumerate() {
                if bar.start == minute {
                    handed = clock.bar(security, bar_number);
                }
            }
            every.push(format!("{security} {minute}: {handed:?}"));
            minute += MINUTE;
        }
    }
    every
}

// As text, so that a missing price, NaN, compares equal to itself.
fn handed_out_up_to(mut clock: Clock, world: &World, parting: i64) -> Vec<String> {
    let mut handed = Vec::new();
    loop {
        let instant = match clock.next_instant() {
            Some(next) if next <= parting => next,
            _ => parting,
        };
        if instant <= clock.now() {
            break;
        }
        clock.forward_to(instant).unwrap();
        handed.push(format!("{instant}: {:?} {:?} late {:?}", as_seen(clock.known_now()), clock.valued_now(), as_seen(clock.late_now())));
        if instant == parting {
            handed.extend(every_bar_as_known(&clock, world));
        }
        handed.push(format!("{instant}, once the strategy is asked: {:?}", as_seen(&clock.first_prices_made_now())));
    }
    handed.extend(every_bar_as_known(&clock, world));
    handed
}

fn parting_drawn(chance: &mut Chance) -> i64 {
    let second = at(9, 59) + chance.below(71 * 60) * SECOND;
    if chance.one_in(2) { second - second % MINUTE } else { second }
}

// The worlds do part after the parting, so a clock that used anything early would be seen.
#[test]
fn on_two_worlds_alike_in_what_is_published_by_a_moment_the_clock_hands_out_the_same_up_to_it() {
    let mut told_apart_later = 0;
    for seed in 0..1_000 {
        let mut chance = Chance::seeded(seed);
        let first = world_drawn(&mut chance);
        let parting = parting_drawn(&mut chance);
        let second = second_world(&first, parting, &mut chance);
        assert_eq!(handed_out_up_to(clock_of(&first), &first, parting), handed_out_up_to(clock_of(&second), &second, parting), "seed {seed}, parting at {parting}");
        if handed_out_up_to(clock_of(&first), &first, at(12, 0)) != handed_out_up_to(clock_of(&second), &second, at(12, 0)) {
            told_apart_later += 1;
        }
    }
    println!("the two worlds are told apart over the whole run in {told_apart_later} of 1,000 pairs");
    assert!(told_apart_later > 0);
}

// One hour from ten, and its two half hours: they are handed out once the hour is over, and not before.
#[test]
fn the_finer_bars_of_a_bar_are_handed_out_once_it_is_over() {
    let hour = BarsOfOneSecurity {
        starts: moments(&[at(10, 0)]),
        ends: None,
        length: 60 * MINUTE,
        opens: prices(&[100.0]),
        highs: Some(prices(&[103.0])),
        lows: Some(prices(&[95.0])),
        closes: prices(&[100.0]),
        first_price_known: KnownAt::AfterItsStart(0),
        other_prices_known: KnownAt::AfterItsEnd(0),
    };
    let half_hours = FinerBarsOfOneSecurity {
        starts: moments(&[at(10, 0), at(10, 30)]),
        length: 30 * MINUTE,
        opens: prices(&[100.0, 102.0]),
        highs: prices(&[102.5, 103.0]),
        lows: prices(&[99.5, 95.0]),
        closes: prices(&[102.0, 100.0]),
    };
    let mut clock = Clock::new(vec![hour], vec![no_official_prices()], vec![half_hours], Slots { length: 60 * MINUTE, days: None }, Deadline::AfterItsEnd(0), None).unwrap();
    clock.forward_to(at(10, 0)).unwrap();
    clock.first_prices_made_now();
    assert!(clock.finer_bars(0, at(10, 0), at(11, 0)).is_none());
    clock.forward_to(at(11, 0)).unwrap();
    let finer = clock.finer_bars(0, at(10, 0), at(11, 0)).unwrap();
    assert_eq!((finer.starts, finer.closes), (vec![at(10, 0), at(10, 30)], vec![102.0, 100.0]));
}

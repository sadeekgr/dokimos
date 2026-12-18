use super::*;
use crate::broker::thousandths::{ONE_THOUSANDTH, ONE_UNIT};
use crate::chance::Chance;

const SPY: usize = 0;
const AAPL: usize = 1;
const MILLROSE: usize = 2;

fn units(units: f64) -> Thousandths {
    Thousandths::exactly(units).unwrap()
}

// A lot's closing orders are told here in words.
fn no_lots() -> Lots<&'static str> {
    Lots::new()
}

// A lot with no closing orders is shown as "none".
fn every_lot(lots: &Lots<&'static str>) -> Vec<(u64, usize, f64, &'static str)> {
    let mut every = Vec::new();
    for lot in lots.every() {
        every.push((lot.id, lot.security, lot.units.as_units(), lot.closing_orders.unwrap_or("none")));
    }
    every
}

// What is kept of a security: its units, its lots, and its lots with closing orders.
fn kept_of(lots: &Lots<&'static str>, security: usize) -> (f64, Vec<u64>, Vec<u64>) {
    (lots.units_of(security).as_units(), lots.lots_of(security).to_vec(), lots.lots_with_closing_orders_of(security).to_vec())
}

// The same three things, found by going through every lot.
fn found_by_going_through_every_lot(lots: &Lots<&'static str>, security: usize) -> (f64, Vec<u64>, Vec<u64>) {
    let (mut thousandths, mut its_lots, mut with_closing_orders) = (0, Vec::new(), Vec::new());
    for lot in lots.every() {
        if lot.security != security {
            continue;
        }
        thousandths += lot.units.0;
        its_lots.push(lot.id);
        if lot.closing_orders.is_some() {
            with_closing_orders.push(lot.id);
        }
    }
    (Thousandths(thousandths).as_units(), its_lots, with_closing_orders)
}

// Purchases 1, 9 and 3 fill in that order. Then a sale that names no lot opens lot 4, sold short: 5 units of SPY are
// owed beside the 15 held, 10 in all.
#[test]
fn an_order_that_names_no_lot_opens_one_known_by_its_id() {
    let mut lots = no_lots();
    lots.open(1, SPY, units(10.0), ONE_UNIT, Some("stop-loss at 95")).unwrap();
    lots.open(9, SPY, units(5.0), ONE_UNIT, None).unwrap();
    lots.open(3, AAPL, units(2.0), ONE_UNIT, Some("take-profit at 190")).unwrap();
    assert_eq!(every_lot(&lots), vec![(1, SPY, 10.0, "stop-loss at 95"), (3, AAPL, 2.0, "take-profit at 190"), (9, SPY, 5.0, "none")]);
    assert!(!lots.anything_is_sold_short());
    lots.open(4, SPY, Thousandths(-5_000), ONE_UNIT, None).unwrap();
    assert_eq!(every_lot(&lots), vec![(1, SPY, 10.0, "stop-loss at 95"), (3, AAPL, 2.0, "take-profit at 190"), (4, SPY, -5.0, "none"), (9, SPY, 5.0, "none")]);
    assert_eq!((lots.units_of(SPY), lots.units_held_of(SPY), lots.units_sold_short_of(SPY)), (units(10.0), units(15.0), units(5.0)));
    assert!(lots.anything_is_sold_short() && lots.lot(4).unwrap().is_sold_short() && lots.lot(4).unwrap().size() == units(5.0) && lots.units_sold_short_of(AAPL).0 == 0);
    assert_eq!(lots.open(6, SPY, Thousandths(0), ONE_UNIT, None), Err("lot 6 would open with no units".to_string()));
    assert_eq!(lots.open(1, SPY, units(3.0), ONE_UNIT, None), Err("lot 1 is already held".to_string()));
}

// Lot 1 is short of 10 units of SPY, in whole units. 4 of them are bought back: 6 are owed. 2.5 cannot be: the lot
// trades in whole units. 2 are split off as lot 2, short as the lot they come from. A split of three for two makes
// lot 1's 4 units 6 and lot 2's 2 units 3. Lot 1 bought back whole ends; a split of one for ten thousand leaves lot 2
// less than a thousandth of a unit, and it ends too: nothing is sold short any more.
#[test]
fn a_lot_sold_short_is_closed_split_off_and_changed_by_an_event_as_a_lot_held_is() {
    let mut lots = no_lots();
    lots.open(1, SPY, Thousandths(-10_000), ONE_UNIT, Some("stop-loss at 105")).unwrap();
    assert!(lots.close(1, units(4.0)).unwrap().is_none());
    assert_eq!((lots.lot(1).unwrap().units, lots.units_of(SPY), lots.units_sold_short_of(SPY), lots.units_held_of(SPY)), (Thousandths(-6_000), Thousandths(-6_000), units(6.0), units(0.0)));
    assert_eq!(lots.close(1, units(2.5)).err(), Some("lot 1 is short of 6 units in steps of 1, so 2.5 of them cannot be closed".to_string()));
    lots.split_off(1, units(2.0), 2, None).unwrap();
    assert_eq!(every_lot(&lots), vec![(1, SPY, -4.0, "stop-loss at 105"), (2, SPY, -2.0, "none")]);
    assert_eq!((lots.units_of(SPY), lots.units_sold_short_of(SPY)), (Thousandths(-6_000), units(6.0)));
    assert!(lots.each_unit_becomes(SPY, 1.5, ONE_UNIT).is_empty());
    assert_eq!(every_lot(&lots), vec![(1, SPY, -6.0, "stop-loss at 105"), (2, SPY, -3.0, "none")]);
    assert_eq!((lots.units_of(SPY), lots.units_sold_short_of(SPY)), (Thousandths(-9_000), units(9.0)));
    let bought_back_whole = lots.close(1, units(6.0)).unwrap().unwrap();
    assert_eq!((bought_back_whole.id, bought_back_whole.closing_orders, lots.lots_with_closing_orders_of(SPY).len()), (1, Some("stop-loss at 105"), 0));
    assert!(lots.anything_is_sold_short());
    let ended = lots.each_unit_becomes(SPY, 0.0001, ONE_UNIT);
    assert_eq!((ended.len(), ended[0].id, lots.units_of(SPY), lots.units_sold_short_of(SPY), lots.anything_is_sold_short()), (1, 2, Thousandths(0), Thousandths(0), false));
}

// Order 1 buys 10 units with a stop-loss at 95, and order 3 buys 10 more. Order 2 closes lot 1, and its stop-loss ends
// with it: order 3's units are not touched.
#[test]
fn a_close_takes_units_of_its_own_lot_alone() {
    let mut lots = no_lots();
    lots.open(1, SPY, units(10.0), ONE_UNIT, Some("stop-loss at 95")).unwrap();
    lots.open(3, SPY, units(10.0), ONE_UNIT, None).unwrap();
    let closed = lots.close(1, units(10.0)).unwrap().unwrap();
    assert_eq!((closed.id, closed.units, closed.closing_orders), (1, units(10.0), Some("stop-loss at 95")));
    assert_eq!(every_lot(&lots), vec![(3, SPY, 10.0, "none")]);
    assert!(lots.close(3, units(4.0)).unwrap().is_none());
    assert_eq!(lots.units_of(SPY), units(6.0));
    assert_eq!(lots.close(3, units(7.0)).err(), Some("lot 3 holds 6 units in steps of 1, so 7 of them cannot be closed".to_string()));
    assert_eq!(lots.close(1, units(1.0)).err(), Some("no lot 1 is held".to_string()));
}

// Lots 1 and 3, 2 units each bought in whole units, after an event that makes each unit 1.39, at a broker that trades
// whole units only: 2.78 units each, which trade in whole units, with or without the 0.78 over them.
#[test]
fn a_lot_trades_in_whole_steps_with_or_without_what_an_event_left_over_them() {
    let mut lots = no_lots();
    lots.open(1, SPY, units(2.0), ONE_UNIT, None).unwrap();
    lots.open(3, SPY, units(2.0), ONE_UNIT, None).unwrap();
    assert_eq!(lots.close(1, units(0.5)).err(), Some("lot 1 holds 2 units in steps of 1, so 0.5 of them cannot be closed".to_string()));
    lots.each_unit_becomes(SPY, 1.39, ONE_UNIT);
    let mut traded_in = Vec::new();
    for asked in [0.5, 0.78, 1.0, 1.5, 1.78, 2.0, 2.5, 2.78] {
        if lots.lot(1).unwrap().trades_in(units(asked)) {
            traded_in.push(asked);
        }
    }
    assert_eq!(traded_in, vec![0.78, 1.0, 1.78, 2.0, 2.78]);
    assert_eq!(lots.close(1, units(1.5)).err(), Some("lot 1 holds 2.78 units in steps of 1 and 0.78 over them, so 1.5 of them cannot be closed".to_string()));
    assert!(lots.close(1, units(0.78)).unwrap().is_none());
    assert!(lots.close(3, units(1.78)).unwrap().is_none());
    assert_eq!(every_lot(&lots), vec![(1, SPY, 2.0, "none"), (3, SPY, 1.0, "none")]);
    assert_eq!(lots.close(1, units(0.78)).err(), Some("lot 1 holds 2 units in steps of 1, so 0.78 of them cannot be closed".to_string()));
    assert!(lots.close(3, units(1.0)).unwrap().is_some());
}

// The same 3 whole units, where the broker trades fractions: after three for two the lot holds 4.5 and trades in
// thousandths. Two for one leaves a whole lot whole.
#[test]
fn a_lot_an_event_leaves_with_a_part_of_its_step_trades_in_the_finest_step_the_broker_allows() {
    let mut lots = no_lots();
    lots.open(1, SPY, units(3.0), ONE_UNIT, None).unwrap();
    lots.open(2, AAPL, units(3.0), ONE_UNIT, None).unwrap();
    lots.each_unit_becomes(SPY, 1.5, ONE_THOUSANDTH);
    lots.each_unit_becomes(AAPL, 2.0, ONE_THOUSANDTH);
    assert_eq!((lots.lot(1).unwrap().step, lots.lot(2).unwrap().step), (ONE_THOUSANDTH, ONE_UNIT));
    assert!(lots.close(1, units(1.5)).unwrap().is_none());
    assert_eq!(lots.units_of(SPY), units(3.0));
}

#[test]
fn closing_orders_stated_for_some_of_a_lot_s_units_split_them_off_and_for_all_restate_them() {
    let mut lots = no_lots();
    lots.open(1, SPY, units(10.0), ONE_UNIT, Some("stop-loss at 95")).unwrap();
    lots.split_off(1, units(4.0), 7, Some("stop-loss at 97")).unwrap();
    assert_eq!(every_lot(&lots), vec![(1, SPY, 6.0, "stop-loss at 95"), (7, SPY, 4.0, "stop-loss at 97")]);
    assert_eq!(lots.split_off(1, units(6.0), 8, None), Err("lot 1 holds 6 units in steps of 1, so 6 of them cannot be split off".to_string()));
    assert_eq!(lots.split_off(1, units(0.5), 8, None), Err("lot 1 holds 6 units in steps of 1, so 0.5 of them cannot be split off".to_string()));
    assert_eq!(lots.state_closing_orders(1, None), Ok(Some("stop-loss at 95")));
    assert_eq!(every_lot(&lots), vec![(1, SPY, 6.0, "none"), (7, SPY, 4.0, "stop-loss at 97")]);
}

// SPY splits two for one; Lennar's holders are handed Millrose, a lot of its own with an id the engine gives. Then
// AAPL's 0.0004 units after a reverse split of one for ten leave nothing a thousandth can hold.
#[test]
fn a_split_changes_every_lot_of_its_security_and_keeps_their_ids_and_units_handed_out_open_a_lot() {
    let mut lots = no_lots();
    lots.open(1, SPY, units(10.0), ONE_UNIT, None).unwrap();
    lots.open(3, AAPL, units(0.004), ONE_THOUSANDTH, None).unwrap();
    lots.open(7, SPY, units(4.0), ONE_UNIT, None).unwrap();
    assert!(lots.each_unit_becomes(SPY, 2.0, ONE_UNIT).is_empty());
    lots.open(12, MILLROSE, units(0.5), ONE_UNIT, None).unwrap();
    assert_eq!(every_lot(&lots), vec![(1, SPY, 20.0, "none"), (3, AAPL, 0.004, "none"), (7, SPY, 8.0, "none"), (12, MILLROSE, 0.5, "none")]);
    let ended = lots.each_unit_becomes(AAPL, 0.1, ONE_UNIT);
    assert_eq!((ended.len(), ended[0].id, lots.units_of(AAPL)), (1, 3, Thousandths(0)));
}

#[test]
fn the_lots_of_a_security_whose_unit_is_given_up_end_with_it() {
    let mut lots = no_lots();
    lots.open(1, SPY, units(10.0), ONE_UNIT, Some("stop-loss at 95")).unwrap();
    lots.open(5, SPY, units(4.0), ONE_UNIT, None).unwrap();
    lots.open(7, AAPL, units(2.0), ONE_UNIT, None).unwrap();
    let mut ended = Vec::new();
    for lot in lots.each_unit_becomes(SPY, 0.0, ONE_UNIT) {
        ended.push(lot.id);
    }
    assert_eq!(ended, vec![1, 5]);
    assert_eq!(every_lot(&lots), vec![(7, AAPL, 2.0, "none")]);
}

// Of each security three things are kept as its lots change: its units, its lots, and its lots with closing orders.
// SPY's lots 1 and 9 and AAPL's lot 3 are opened; lot 1 has a stop-loss and lot 3 a take-profit.
#[test]
fn the_units_and_the_lots_of_each_security_are_kept_as_its_lots_change() {
    let mut lots = no_lots();
    lots.open(1, SPY, units(10.0), ONE_UNIT, Some("stop-loss at 95")).unwrap();
    lots.open(9, SPY, units(5.0), ONE_UNIT, None).unwrap();
    lots.open(3, AAPL, units(2.0), ONE_UNIT, Some("take-profit at 190")).unwrap();
    assert_eq!(kept_of(&lots, SPY), (15.0, vec![1, 9], vec![1]));
    assert_eq!(kept_of(&lots, AAPL), (2.0, vec![3], vec![3]));
    assert_eq!(kept_of(&lots, MILLROSE), (0.0, vec![], vec![]));
    // 4 of lot 1's 10 units are split off as lot 12, with a stop-loss of their own: SPY still holds 15.
    lots.split_off(1, units(4.0), 12, Some("stop-loss at 97")).unwrap();
    assert_eq!(kept_of(&lots, SPY), (15.0, vec![1, 9, 12], vec![1, 12]));
    // Lot 9 is given a take-profit, and lot 1's stop-loss is removed.
    assert_eq!(lots.state_closing_orders(9, Some("take-profit at 110")), Ok(None));
    assert_eq!(lots.state_closing_orders(1, None), Ok(Some("stop-loss at 95")));
    assert_eq!(kept_of(&lots, SPY), (15.0, vec![1, 9, 12], vec![9, 12]));
    // 2 of lot 9's 5 units are closed, then all 4 of lot 12: 6 + 3 are left.
    assert!(lots.close(9, units(2.0)).unwrap().is_none());
    assert!(lots.close(12, units(4.0)).unwrap().is_some());
    assert_eq!(kept_of(&lots, SPY), (9.0, vec![1, 9], vec![9]));
    // Three for two: 6 become 9 and 3 become 4.5. Then AAPL's unit is given up.
    lots.each_unit_becomes(SPY, 1.5, ONE_THOUSANDTH);
    lots.each_unit_becomes(AAPL, 0.0, ONE_UNIT);
    assert_eq!(kept_of(&lots, SPY), (13.5, vec![1, 9], vec![9]));
    assert_eq!(kept_of(&lots, AAPL), (0.0, vec![], vec![]));
}

// Lot 1, 10 units of SPY with a stop-loss, and lot 9, 5 units with none: nothing that is refused changes what is kept.
#[test]
fn a_change_that_is_refused_leaves_what_is_kept_of_its_security_as_it_was() {
    let mut lots = no_lots();
    lots.open(1, SPY, units(10.0), ONE_UNIT, Some("stop-loss at 95")).unwrap();
    lots.open(9, SPY, units(5.0), ONE_UNIT, None).unwrap();
    assert!(lots.open(9, SPY, units(3.0), ONE_UNIT, Some("stop-loss at 90")).is_err());
    assert!(lots.open(4, AAPL, Thousandths(0), ONE_UNIT, Some("stop-loss at 90")).is_err());
    assert!(lots.close(9, units(7.0)).is_err());
    assert!(lots.close(9, units(0.5)).is_err());
    assert_eq!(lots.split_off(1, units(4.0), 9, Some("stop-loss at 97")), Err("lot 9 is already held".to_string()));
    assert!(lots.split_off(9, units(5.0), 12, Some("stop-loss at 97")).is_err());
    assert_eq!(lots.state_closing_orders(4, Some("stop-loss at 90")), Err("no lot 4 is held".to_string()));
    assert_eq!(kept_of(&lots, SPY), (15.0, vec![1, 9], vec![1]));
    assert_eq!(kept_of(&lots, AAPL), (0.0, vec![], vec![]));
    assert_eq!(every_lot(&lots), vec![(1, SPY, 10.0, "stop-loss at 95"), (9, SPY, 5.0, "none")]);
}

// The closing orders a lot has are changed in place; a lot with none has none to change.
#[test]
fn the_closing_orders_a_lot_has_are_changed_in_place_and_removed_only_by_stating_none() {
    let mut lots = no_lots();
    lots.open(1, SPY, units(10.0), ONE_UNIT, Some("stop-loss at 95")).unwrap();
    lots.open(9, SPY, units(5.0), ONE_UNIT, None).unwrap();
    *lots.closing_orders_mut(1).unwrap() = "stop-loss at 96";
    assert!(lots.closing_orders_mut(9).is_none() && lots.closing_orders_mut(4).is_none());
    assert_eq!((lots.lot(1).unwrap().closing_orders, kept_of(&lots, SPY)), (Some("stop-loss at 96"), (15.0, vec![1, 9], vec![1])));
}

fn lot_drawn(lots: &Lots<&'static str>, chance: &mut Chance) -> Option<u64> {
    let mut ids = Vec::new();
    for lot in lots.every() {
        ids.push(lot.id);
    }
    if ids.is_empty() { None } else { Some(ids[chance.below(ids.len() as u64) as usize]) }
}

fn closing_orders_drawn(chance: &mut Chance) -> Option<&'static str> {
    if chance.one_in(2) { Some("a stop-loss") } else { None }
}

// (The units of `security` sold short, whether anything at all is sold short), found by going through every lot.
fn sold_short_found_by_going_through_every_lot(lots: &Lots<&'static str>, security: usize) -> (Thousandths, bool) {
    let (mut thousandths, mut anything) = (0, false);
    for lot in lots.every() {
        anything |= lot.units.0 < 0;
        if lot.security == security && lot.units.0 < 0 {
            thousandths -= lot.units.0;
        }
    }
    (Thousandths(thousandths), anything)
}

// 200 histories of 80 changes each, drawn by chance over three securities: lots opened under ids in any order, one in
// three sold short, closed in part and whole, split off, given closing orders and stripped of them, and changed by
// events, with changes that are refused among them.
#[test]
fn whatever_is_done_to_the_lots_what_is_kept_of_each_security_is_what_going_through_every_lot_finds() {
    let mut histories_with_a_lot_sold_short = 0;
    for seed in 0..200 {
        let (mut chance, mut lots, mut something_was_sold_short) = (Chance::seeded(seed), no_lots(), false);
        for change in 0..80 {
            let security = chance.below(3) as usize;
            let new_id = 1 + chance.below(60) as u64;
            let some_units = Thousandths(500 * (1 + chance.below(8)));
            let picked = lot_drawn(&lots, &mut chance);
            match (chance.below(6), picked) {
                (0, _) | (1, _) | (_, None) => {
                    let to_open = if chance.one_in(3) { Thousandths(-some_units.0) } else { some_units };
                    let _ = lots.open(new_id, security, to_open, ONE_UNIT, closing_orders_drawn(&mut chance));
                }
                (2, Some(id)) => {
                    let all_of_it = lots.lot(id).unwrap().size();
                    let _ = lots.close(id, if chance.one_in(3) { all_of_it } else { some_units });
                }
                (3, Some(id)) => {
                    let _ = lots.state_closing_orders(id, closing_orders_drawn(&mut chance));
                }
                (4, Some(id)) => {
                    let _ = lots.split_off(id, some_units, new_id, closing_orders_drawn(&mut chance));
                }
                (_, Some(_)) => {
                    let each_unit_becomes = [2.0, 1.5, 0.5, 0.0003, 0.0][chance.below(5) as usize];
                    lots.each_unit_becomes(security, each_unit_becomes, if chance.one_in(2) { ONE_UNIT } else { ONE_THOUSANDTH });
                }
            }
            for security in 0..3 {
                assert_eq!(kept_of(&lots, security), found_by_going_through_every_lot(&lots, security), "seed {seed}, change {change}, security {security}");
                let sold_short = (lots.units_sold_short_of(security), lots.anything_is_sold_short());
                assert_eq!(sold_short, sold_short_found_by_going_through_every_lot(&lots, security), "seed {seed}, change {change}, security {security}");
                assert_eq!(lots.units_held_of(security).0, lots.units_of(security).0 + lots.units_sold_short_of(security).0);
            }
            something_was_sold_short |= lots.anything_is_sold_short();
        }
        histories_with_a_lot_sold_short += something_was_sold_short as usize;
    }
    assert!(histories_with_a_lot_sold_short > 150, "{histories_with_a_lot_sold_short} histories with a lot sold short");
}

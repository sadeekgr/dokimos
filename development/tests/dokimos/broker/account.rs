use super::*;
use crate::broker::fills::Size;
use crate::chance::Chance;
use crate::broker::made_up::profile;
use crate::broker::thousandths::{ONE_THOUSANDTH, ONE_UNIT};
use crate::broker::models::questions::OrderDetails;

const SPY: usize = 0;

fn at(price: f64, buying: bool) -> Trade {
    let order = OrderDetails { security: SPY, number: 1, what: "market", order_type: "market", price: f64::NAN, buying, size: Size::Units(1.0), decided_at: 0, received_at: 0 };
    Trade { order, moment: 0, price, price_shown: price }
}

fn units(units: f64) -> Thousandths {
    Thousandths::exactly(units).unwrap()
}

fn bought(units: Thousandths, fee: f64, the_rest_dropped: bool) -> Opened {
    Opened::Lot(Traded { units, fee, the_rest_dropped })
}

// 1,000 of cash, SPY at 100, then at 300. A sum of 250 pays 2 whole units at 100, and 0.833 units at 300.
#[test]
fn a_purchase_buys_the_units_it_states_or_the_most_steps_its_sum_pays() {
    let (mut account, models): (Account<()>, BrokerModels) = (Account::new(1_000.0), profile(&[]));
    assert_eq!(account.open(1, &at(100.0, true), ToOpen::Units(units(3.0)), ONE_UNIT, true, &models), bought(units(3.0), 0.0, false));
    assert_eq!(account.open(2, &at(100.0, true), ToOpen::Money(250.0), ONE_UNIT, true, &models), bought(units(2.0), 0.0, false));
    assert_eq!(account.open(3, &at(300.0, true), ToOpen::Money(250.0), ONE_THOUSANDTH, true, &models), bought(units(0.833), 0.0, false));
    assert!((account.cash - (1_000.0 - 300.0 - 200.0 - 249.9)).abs() < 1e-9);
    assert_eq!((account.units_of(SPY), account.lots.lot(2).unwrap().step, account.lots.lot(3).unwrap().step), (units(5.833), ONE_UNIT, ONE_THOUSANDTH));
}

// 450 of cash, SPY at 100. The cash pays 4 units and not 10, in whole units or in thousandths, nor a sum of 1,000,
// which asks for 10. Asked in full or not now, each does nothing; settled by the model that refuses, each buys nothing.
// The cash stays. A sum of 50 asks for no unit at 100: there is nothing to buy.
#[test]
fn a_purchase_the_cash_does_not_pay_in_full_buys_nothing() {
    let (mut account, models): (Account<()>, BrokerModels) = (Account::new(450.0), profile(&[]));
    let spy_at_100 = at(100.0, true);
    for (wanted, step) in [(ToOpen::Units(units(10.0)), ONE_UNIT), (ToOpen::Units(units(4.501)), ONE_THOUSANDTH), (ToOpen::Money(1_000.0), ONE_UNIT)] {
        assert_eq!(account.open(1, &spy_at_100, wanted, step, true, &models), Opened::NotInFull);
        assert_eq!(account.open(1, &spy_at_100, wanted, step, false, &models), Opened::Nothing);
    }
    assert_eq!(account.open(1, &spy_at_100, ToOpen::Money(50.0), ONE_UNIT, true, &models), Opened::Nothing);
    assert!(account.cash == 450.0 && account.lots.every().next().is_none());
    assert_eq!(account.open(1, &spy_at_100, ToOpen::Units(units(4.5)), ONE_THOUSANDTH, true, &models), bought(units(4.5), 0.0, false));
    assert_eq!(account.cash, 0.0);
}

// A fee of 1 an order: 101 pays one unit at 100 in full, and not two; 100.50 pays the unit and not its fee. 0.3 pays 3
// units at 0.1 in full, though 3 times 0.1 is 0.30000000000000004, and not 4.
#[test]
fn whether_the_cash_pays_a_purchase_in_full_counts_its_fee_and_forgives_the_last_digit() {
    let fee_of_one = profile(&[("fees", "by_parts", &[("per_order", 1.0)])]);
    let mut with_a_fee: Account<()> = Account::new(101.0);
    assert_eq!(with_a_fee.open(1, &at(100.0, true), ToOpen::Units(units(2.0)), ONE_UNIT, true, &fee_of_one), Opened::NotInFull);
    assert_eq!(with_a_fee.open(1, &at(100.0, true), ToOpen::Units(units(1.0)), ONE_UNIT, true, &fee_of_one), bought(units(1.0), 1.0, false));
    assert_eq!(with_a_fee.cash, 0.0);
    let mut short_of_the_fee: Account<()> = Account::new(100.5);
    assert_eq!(short_of_the_fee.open(1, &at(100.0, true), ToOpen::Units(units(1.0)), ONE_UNIT, true, &fee_of_one), Opened::NotInFull);
    let (mut to_the_last_digit, models): (Account<()>, BrokerModels) = (Account::new(0.3), profile(&[]));
    assert_eq!(to_the_last_digit.open(1, &at(0.1, true), ToOpen::Units(units(4.0)), ONE_UNIT, true, &models), Opened::NotInFull);
    assert_eq!(to_the_last_digit.open(1, &at(0.1, true), ToOpen::Units(units(3.0)), ONE_UNIT, true, &models), bought(units(3.0), 0.0, false));
    assert_eq!(to_the_last_digit.cash, 0.0);
}

// The other model buys what the cash pays and drops the rest. 450 of cash and 10 units wanted at 100: whole units buy
// 4, thousandths 4.5. A fee of 1 an order: 101 buys one unit of two. 0.3 buys 3 of 5 units at 0.1. 99 buys no unit.
#[test]
fn under_the_model_that_trims_it_a_purchase_short_of_cash_buys_the_most_steps_the_cash_pays() {
    let trims = profile(&[("not_enough_cash", "trimmed", &[])]);
    let mut whole: Account<()> = Account::new(450.0);
    assert_eq!(whole.open(1, &at(100.0, true), ToOpen::Units(units(10.0)), ONE_UNIT, false, &trims), bought(units(4.0), 0.0, true));
    assert_eq!(whole.cash, 50.0);
    let mut fractional: Account<()> = Account::new(450.0);
    assert_eq!(fractional.open(1, &at(100.0, true), ToOpen::Units(units(10.0)), ONE_THOUSANDTH, false, &trims), bought(units(4.5), 0.0, true));
    assert_eq!(fractional.cash, 0.0);
    let mut with_a_fee: Account<()> = Account::new(101.0);
    let trims_with_a_fee_of_one = profile(&[("not_enough_cash", "trimmed", &[]), ("fees", "by_parts", &[("per_order", 1.0)])]);
    assert_eq!(with_a_fee.open(1, &at(100.0, true), ToOpen::Units(units(2.0)), ONE_UNIT, false, &trims_with_a_fee_of_one), bought(units(1.0), 1.0, true));
    assert_eq!(with_a_fee.cash, 0.0);
    let mut to_the_last_digit: Account<()> = Account::new(0.3);
    assert_eq!(to_the_last_digit.open(1, &at(0.1, true), ToOpen::Units(units(5.0)), ONE_UNIT, false, &trims), bought(units(3.0), 0.0, true));
    assert_eq!(to_the_last_digit.cash, 0.0);
    let mut no_cash: Account<()> = Account::new(99.0);
    assert_eq!(no_cash.open(1, &at(100.0, true), ToOpen::Units(units(1.0)), ONE_UNIT, false, &trims), Opened::Nothing);
    assert!(no_cash.lots.every().next().is_none());
}

// Lot 1, 3 units bought in whole units, and lot 2, 2.5 units bought in thousandths, both split three for two: 4.5 and
// 3.75. SPY at 100. A close of 2.5 leaves lot 1 whole; a close of 10 takes the 3 left.
#[test]
fn a_close_sells_the_units_it_states_where_its_lot_trades_in_them() {
    let (mut account, models): (Account<()>, BrokerModels) = (Account::new(0.0), profile(&[]));
    account.lots.open(1, SPY, units(3.0), ONE_UNIT, None).unwrap();
    account.lots.open(2, SPY, units(2.5), ONE_THOUSANDTH, None).unwrap();
    account.lots.each_unit_becomes(SPY, 1.5, ONE_UNIT);
    assert_eq!(account.close(1, &at(100.0, false), Close::Units(units(1.25)), &models).err(), Some("lot 1 holds 4.5 units in steps of 1 and 0.5 over them, so 1.25 of them cannot be closed".to_string()));
    let sold = account.close(1, &at(100.0, false), Close::Units(units(1.5)), &models).unwrap().unwrap();
    assert_eq!((sold.traded.units, sold.traded.the_rest_dropped, sold.whole_lot.is_none()), (units(1.5), false, true));
    assert_eq!(account.close(1, &at(100.0, false), Close::Units(units(0.5)), &models).err(), Some("lot 1 holds 3 units in steps of 1, so 0.5 of them cannot be closed".to_string()));
    let sold = account.close(1, &at(100.0, false), Close::Units(units(10.0)), &models).unwrap().unwrap();
    assert_eq!((sold.traded.units, sold.traded.the_rest_dropped, sold.whole_lot.is_some()), (units(3.0), true, true));
    let sold = account.close(2, &at(100.0, false), Close::Units(units(1.875)), &models).unwrap().unwrap();
    assert_eq!((sold.traded.units, account.units_of(SPY)), (units(1.875), units(1.875)));
    let sold = account.close(2, &at(100.0, false), Close::Every, &models).unwrap().unwrap();
    assert_eq!((sold.traded, sold.whole_lot.is_some()), (Traded { units: units(1.875), fee: 0.0, the_rest_dropped: false }, true));
    assert_eq!(account.cash, 150.0 + 300.0 + 187.5 + 187.5);
}

// A fee of 25 an order, one unit at 8 and no cash: the sale would leave the cash below nought.
#[test]
fn a_close_whose_fee_is_more_than_it_brings_in_and_the_cash_together_is_not_made() {
    let mut account: Account<()> = Account::new(0.0);
    account.lots.open(1, SPY, units(1.0), ONE_UNIT, None).unwrap();
    let fee_of_25 = profile(&[("fees", "by_parts", &[("per_order", 25.0)])]);
    assert!(account.close(1, &at(8.0, false), Close::Every, &fee_of_25).unwrap().is_none());
    assert_eq!((account.cash, account.units_of(SPY)), (0.0, units(1.0)));
}

const AAPL: usize = 1;
const US_RULES: (&str, &str, &[(&str, f64)]) = ("margin", "by_percentage", &[("percentage_for_a_purchase", 50.0), ("percentage_while_held", 25.0), ("least_own_money_to_borrow", 2_000.0)]);
const A_QUARTER_REQUIRED: (&str, &str, &[(&str, f64)]) = ("margin", "by_percentage", &[("percentage_for_a_purchase", 25.0), ("percentage_while_held", 25.0)]);

fn of_aapl_at(price: f64) -> Trade {
    let order = OrderDetails { security: AAPL, number: 1, what: "market", order_type: "market", price: f64::NAN, buying: true, size: Size::Units(1.0), decided_at: 0, received_at: 0 };
    Trade { order, moment: 0, price, price_shown: price }
}

// Half of a purchase must be the account's own money. 10,000 of cash and nothing held: 200 units at 100 cost 20,000,
// of which 10,000 is its own, and leave a loan of 10,000. 201 units need 10,050 of its own.
#[test]
fn where_the_broker_lends_a_purchase_is_carried_while_the_part_required_of_it_is_the_account_s_own_money() {
    let lends_half = profile(&[US_RULES]);
    let mut account: Account<()> = Account::new(10_000.0);
    assert_eq!(account.open(1, &at(100.0, true), ToOpen::Units(units(201.0)), ONE_UNIT, true, &lends_half), Opened::NotInFull);
    assert_eq!(account.open(1, &at(100.0, true), ToOpen::Units(units(201.0)), ONE_UNIT, false, &lends_half), Opened::NotCarried);
    assert!(account.cash == 10_000.0 && account.lots.every().next().is_none());
    assert_eq!(account.open(1, &at(100.0, true), ToOpen::Units(units(200.0)), ONE_UNIT, true, &lends_half), bought(units(200.0), 0.0, false));
    assert_eq!(account.cash, -10_000.0);
}

// The fee is the account's own money in full. A fee of 1 an order: 200 units need 10,001 of its own, 199 need 9,951,
// and cost 19,901. A tenth of a percent of the value traded: a unit at 100 needs 50.10, so 10,000 carries 199.600
// units and not 199.601, and the model that trims buys those of 300 wanted: 19,960 and a fee of 19.96.
#[test]
fn a_purchase_s_fee_is_carried_from_the_account_s_own_money_in_full() {
    let with_a_fee_of_one = profile(&[US_RULES, ("fees", "by_parts", &[("per_order", 1.0)])]);
    let mut account: Account<()> = Account::new(10_000.0);
    assert_eq!(account.open(1, &at(100.0, true), ToOpen::Units(units(200.0)), ONE_UNIT, true, &with_a_fee_of_one), Opened::NotInFull);
    assert_eq!(account.open(1, &at(100.0, true), ToOpen::Units(units(199.0)), ONE_UNIT, true, &with_a_fee_of_one), bought(units(199.0), 1.0, false));
    assert_eq!(account.cash, -9_901.0);
    let trims_with_a_tenth_of_a_percent = profile(&[US_RULES, ("fees", "by_parts", &[("percentage_of_value_traded", 0.1)]), ("not_enough_cash", "trimmed", &[])]);
    let mut in_thousandths: Account<()> = Account::new(10_000.0);
    assert_eq!(in_thousandths.open(1, &at(100.0, true), ToOpen::Units(units(300.0)), ONE_THOUSANDTH, false, &trims_with_a_tenth_of_a_percent), bought(units(199.6), 0.001 * 19_960.0, true));
    assert!((in_thousandths.cash - (10_000.0 - 19_960.0 - 19.96)).abs() < 1e-9);
    let mut in_whole_units: Account<()> = Account::new(10_000.0);
    assert_eq!(in_whole_units.open(1, &at(100.0, true), ToOpen::Units(units(300.0)), ONE_UNIT, false, &trims_with_a_tenth_of_a_percent), bought(units(199.0), 0.001 * 19_900.0, true));
}

// A quarter required. 1,000 of its own buys 30 AAPL at 100: 750 of its own, a loan of 2,000. With AAPL valued at 100
// it holds 3,000 and its own money is 1,000, so it may hold 4,000: 10 SPY at 100 more, and not 11. With no price of
// AAPL known, its holding counts for nothing and it carries nothing more. With AAPL at 90 its own money is 700, which
// carries 2,800: 1 SPY more, and not 2.
#[test]
fn what_an_account_may_still_buy_counts_what_it_holds_at_the_prices_its_holdings_are_valued_at() {
    let a_quarter = profile(&[A_QUARTER_REQUIRED]);
    let mut account: Account<()> = Account::new(1_000.0);
    assert_eq!(account.open(1, &of_aapl_at(100.0), ToOpen::Units(units(30.0)), ONE_UNIT, true, &a_quarter), bought(units(30.0), 0.0, false));
    assert_eq!(account.cash, -2_000.0);
    assert_eq!(account.open(2, &at(100.0, true), ToOpen::Units(units(1.0)), ONE_UNIT, true, &a_quarter), Opened::NotInFull);
    account.to_value(AAPL).last_fill = Some((0, 100.0));
    assert_eq!((account.held_and_short(None, true), account.price_to_value(SPY, true).is_nan()), ((3_000.0, 0.0), true));
    assert_eq!(account.open(2, &at(100.0, true), ToOpen::Units(units(11.0)), ONE_UNIT, true, &a_quarter), Opened::NotInFull);
    account.to_value(AAPL).last_official = Some((1, 90.0));
    assert_eq!(account.open(2, &at(100.0, true), ToOpen::Units(units(2.0)), ONE_UNIT, true, &a_quarter), Opened::NotInFull);
    assert_eq!(account.open(2, &at(100.0, true), ToOpen::Units(units(1.0)), ONE_UNIT, true, &a_quarter), bought(units(1.0), 0.0, false));
    assert_eq!(account.cash, -2_100.0);
    let mut at_100: Account<()> = Account::new(1_000.0);
    at_100.open(1, &of_aapl_at(100.0), ToOpen::Units(units(30.0)), ONE_UNIT, true, &a_quarter);
    at_100.to_value(AAPL).last_official = Some((1, 100.0));
    assert_eq!(at_100.open(2, &at(100.0, true), ToOpen::Units(units(10.0)), ONE_UNIT, true, &a_quarter), bought(units(10.0), 0.0, false));
    assert_eq!(at_100.cash, -3_000.0);
}

// 100 SPY bought at 100 with all the cash, and valued at 100. As SPY trades at 120 they are worth 12,000, the price of
// the trade and not the one they are valued at: half of 24,000 may be held, so 100 more are carried, and not 101.
#[test]
fn what_is_held_of_the_security_traded_counts_at_the_price_of_the_trade() {
    let lends_half = profile(&[US_RULES]);
    let mut account: Account<()> = Account::new(10_000.0);
    account.open(1, &at(100.0, true), ToOpen::Units(units(100.0)), ONE_UNIT, true, &lends_half);
    account.to_value(SPY).last_official = Some((0, 100.0));
    assert_eq!(account.cash, 0.0);
    assert_eq!(account.open(2, &at(120.0, true), ToOpen::Units(units(101.0)), ONE_UNIT, true, &lends_half), Opened::NotInFull);
    assert_eq!(account.open(2, &at(120.0, true), ToOpen::Units(units(100.0)), ONE_UNIT, true, &lends_half), bought(units(100.0), 0.0, false));
    assert_eq!(account.cash, -12_000.0);
}

// The US rules lend nothing to an account with less than 2,000 of its own: 1,500 buys 15 units at 100 and not 16, and
// what it cannot pay is refused as by any broker that lends nothing. With 2,000, the least itself, it borrows: 40 units.
#[test]
fn an_account_with_less_own_money_than_the_least_to_borrow_spends_its_cash_and_no_more() {
    let lends_half = profile(&[US_RULES]);
    let mut account: Account<()> = Account::new(1_500.0);
    assert_eq!(account.open(1, &at(100.0, true), ToOpen::Units(units(16.0)), ONE_UNIT, true, &lends_half), Opened::NotInFull);
    assert_eq!(account.open(1, &at(100.0, true), ToOpen::Units(units(16.0)), ONE_UNIT, false, &lends_half), Opened::Nothing);
    assert_eq!(account.open(1, &at(100.0, true), ToOpen::Units(units(15.0)), ONE_UNIT, true, &lends_half), bought(units(15.0), 0.0, false));
    assert_eq!(account.cash, 0.0);
    let mut with_the_least: Account<()> = Account::new(2_000.0);
    assert_eq!(with_the_least.open(1, &at(100.0, true), ToOpen::Units(units(41.0)), ONE_UNIT, true, &lends_half), Opened::NotInFull);
    assert_eq!(with_the_least.open(1, &at(100.0, true), ToOpen::Units(units(40.0)), ONE_UNIT, true, &lends_half), bought(units(40.0), 0.0, false));
    assert_eq!(with_the_least.cash, -2_000.0);
}

// A sum of money buys the units it pays, the account's own money or not: with 10,000 at a broker that lends half,
// 15,000 buys 150 units at 100 on a loan of 5,000. 25,000 would buy 250, which 10,000 does not carry: trimmed, 200.
#[test]
fn a_purchase_stated_as_a_sum_of_money_borrows_what_the_cash_does_not_pay_of_it() {
    let lends_half = profile(&[US_RULES]);
    let mut account: Account<()> = Account::new(10_000.0);
    assert_eq!(account.open(1, &at(100.0, true), ToOpen::Money(15_000.0), ONE_UNIT, true, &lends_half), bought(units(150.0), 0.0, false));
    assert_eq!(account.cash, -5_000.0);
    let mut asking_too_much: Account<()> = Account::new(10_000.0);
    assert_eq!(asking_too_much.open(1, &at(100.0, true), ToOpen::Money(25_000.0), ONE_UNIT, true, &lends_half), Opened::NotInFull);
    assert_eq!(asking_too_much.open(1, &at(100.0, true), ToOpen::Money(25_000.0), ONE_UNIT, false, &lends_half), Opened::NotCarried);
    let trims = profile(&[US_RULES, ("not_enough_cash", "trimmed", &[])]);
    assert_eq!(asking_too_much.open(1, &at(100.0, true), ToOpen::Money(25_000.0), ONE_UNIT, false, &trims), bought(units(200.0), 0.0, true));
    assert_eq!(asking_too_much.cash, -10_000.0);
}

// No cash, a fee of 25 an order, and three quarters of what is held required, so that a quarter of it may be lent. A
// sale of 0.2 units at 100 brings in 20 and costs 25: 5 would be owed. Of 0.5 units held, 0.3 are left, worth 30, of
// which 7.50 may be lent: the sale is made, on a loan of 5. Of 0.3 units held, 0.1 is left, worth 10, of which 2.50
// may be lent: it is not made, though 7.50 could be lent against the 30 held before it.
#[test]
fn what_may_be_owed_after_a_sale_is_counted_on_what_is_still_held() {
    let lends_a_quarter = profile(&[("margin", "by_percentage", &[("percentage_for_a_purchase", 75.0), ("percentage_while_held", 75.0)]), ("fees", "by_parts", &[("per_order", 25.0)])]);
    let mut holding_half_a_unit: Account<()> = Account::new(0.0);
    holding_half_a_unit.lots.open(1, SPY, units(0.5), ONE_THOUSANDTH, None).unwrap();
    assert!(holding_half_a_unit.close(1, &at(100.0, false), Close::Units(units(0.2)), &lends_a_quarter).unwrap().is_some());
    assert_eq!((holding_half_a_unit.cash, holding_half_a_unit.units_of(SPY)), (-5.0, units(0.3)));
    let mut holding_three_tenths: Account<()> = Account::new(0.0);
    holding_three_tenths.lots.open(1, SPY, units(0.3), ONE_THOUSANDTH, None).unwrap();
    assert!(holding_three_tenths.close(1, &at(100.0, false), Close::Units(units(0.2)), &lends_a_quarter).unwrap().is_none());
    assert_eq!((holding_three_tenths.cash, holding_three_tenths.units_of(SPY)), (0.0, units(0.3)));
}

// A loan of 5,000 against 100 SPY. A sale of 10 at 100 brings in 1,000 and leaves a loan of 4,000. With a fee of 25 an
// order, a hundredth of a unit brings in 1 and costs 24 more than that: the loan may grow to 4,024, since three
// quarters of the 8,999 still held may be lent. An account that holds one unit, with 20 of cash at a broker that
// lends nothing, cannot pay those 24.
#[test]
fn a_sale_lowers_a_loan_and_one_that_costs_more_than_it_brings_in_is_carried_as_far_as_the_account_may_owe() {
    let lends = profile(&[US_RULES]);
    let mut account: Account<()> = Account::new(5_000.0);
    account.open(1, &at(100.0, true), ToOpen::Units(units(100.0)), ONE_THOUSANDTH, true, &lends);
    account.to_value(SPY).last_official = Some((0, 100.0));
    assert_eq!(account.cash, -5_000.0);
    let sold = account.close(1, &at(100.0, false), Close::Units(units(10.0)), &lends).unwrap().unwrap();
    assert_eq!((sold.traded.units, account.cash), (units(10.0), -4_000.0));
    let lends_with_a_fee_of_25 = profile(&[US_RULES, ("fees", "by_parts", &[("per_order", 25.0)])]);
    let sold = account.close(1, &at(100.0, false), Close::Units(units(0.01)), &lends_with_a_fee_of_25).unwrap().unwrap();
    assert_eq!((sold.traded.fee, account.cash), (25.0, -4_024.0));
    let lends_nothing_with_a_fee_of_25 = profile(&[("fees", "by_parts", &[("per_order", 25.0)])]);
    let mut with_little_cash: Account<()> = Account::new(120.0);
    with_little_cash.open(1, &at(100.0, true), ToOpen::Units(units(1.0)), ONE_THOUSANDTH, true, &profile(&[]));
    assert!(with_little_cash.close(1, &at(100.0, false), Close::Units(units(0.01)), &lends_nothing_with_a_fee_of_25).unwrap().is_none());
    assert_eq!(with_little_cash.cash, 20.0);
}

const SELLS_SHORT: (&str, &str, &[(&str, f64)]) = ("short_selling", "always", &[]);
const US_RULES_WITH_SHORTS: (&str, &str, &[(&str, f64)]) = ("margin", "by_percentage", &[
    ("percentage_for_a_purchase", 50.0), ("percentage_while_held", 25.0), ("least_own_money_to_borrow", 2_000.0),
    ("percentage_for_a_short_sale", 50.0), ("percentage_while_short", 30.0), ("least_own_money_to_sell_short", 2_000.0),
]);

fn short_of(units: f64) -> Thousandths {
    Thousandths(-Thousandths::exactly(units).unwrap().0)
}

// Half of what is sold short must be the account's own money. With 10,000, 200 units sold short at 100 bring in
// 20,000: its cash is 30,000, it owes 200 units, and its own money is still 10,000, half of the 20,000 it is short of.
// 201 units would need 10,050. A sum of 15,000 sells short 150 units. With a fee of 1 an order, 199 units are carried
// and not 200, and the cash is 10,000 + 19,900 - 1. The model that trims sells 200 of 300 wanted.
#[test]
fn a_sale_that_names_no_lot_sells_short_as_far_as_the_account_s_own_money_carries_it() {
    let us_rules = profile(&[US_RULES_WITH_SHORTS, SELLS_SHORT]);
    let mut account: Account<()> = Account::new(10_000.0);
    assert_eq!(account.open(1, &at(100.0, false), ToOpen::Units(units(201.0)), ONE_UNIT, true, &us_rules), Opened::NotInFull);
    assert_eq!(account.open(1, &at(100.0, false), ToOpen::Units(units(201.0)), ONE_UNIT, false, &us_rules), Opened::NotCarried);
    assert!(account.cash == 10_000.0 && account.lots.every().next().is_none());
    assert_eq!(account.open(1, &at(100.0, false), ToOpen::Units(units(200.0)), ONE_UNIT, true, &us_rules), bought(units(200.0), 0.0, false));
    assert_eq!((account.cash, account.units_of(SPY), account.lots.lot(1).unwrap().units, account.held_and_short(Some((SPY, 100.0)), true)), (30_000.0, short_of(200.0), short_of(200.0), (0.0, 20_000.0)));
    let mut for_a_sum: Account<()> = Account::new(10_000.0);
    assert_eq!(for_a_sum.open(1, &at(100.0, false), ToOpen::Money(15_099.0), ONE_UNIT, true, &us_rules), bought(units(150.0), 0.0, false));
    assert_eq!((for_a_sum.cash, for_a_sum.units_of(SPY)), (25_000.0, short_of(150.0)));
    let with_a_fee_of_one = profile(&[US_RULES_WITH_SHORTS, SELLS_SHORT, ("fees", "by_parts", &[("per_order", 1.0)])]);
    let mut paying_a_fee: Account<()> = Account::new(10_000.0);
    assert_eq!(paying_a_fee.open(1, &at(100.0, false), ToOpen::Units(units(200.0)), ONE_UNIT, true, &with_a_fee_of_one), Opened::NotInFull);
    assert_eq!(paying_a_fee.open(1, &at(100.0, false), ToOpen::Units(units(199.0)), ONE_UNIT, true, &with_a_fee_of_one), bought(units(199.0), 1.0, false));
    assert_eq!(paying_a_fee.cash, 29_899.0);
    let trims = profile(&[US_RULES_WITH_SHORTS, SELLS_SHORT, ("not_enough_cash", "trimmed", &[])]);
    let mut trimmed: Account<()> = Account::new(10_000.0);
    assert_eq!(trimmed.open(1, &at(100.0, false), ToOpen::Units(units(300.0)), ONE_UNIT, false, &trims), bought(units(200.0), 0.0, true));
}

// With all of what is short required, the default, 10,000 sells short 100 units at 100 and not 101. Under the US
// rules an account with less than 2,000 of its own sells nothing short, and with 2,000 it sells 40 units.
#[test]
fn how_much_may_be_sold_short_is_the_margin_model_s_and_an_account_under_the_least_sells_nothing_short() {
    let all_required = profile(&[SELLS_SHORT]);
    let mut account: Account<()> = Account::new(10_000.0);
    assert_eq!(account.open(1, &at(100.0, false), ToOpen::Units(units(101.0)), ONE_UNIT, true, &all_required), Opened::NotInFull);
    assert_eq!(account.open(1, &at(100.0, false), ToOpen::Units(units(100.0)), ONE_UNIT, true, &all_required), bought(units(100.0), 0.0, false));
    assert_eq!(account.cash, 20_000.0);
    let us_rules = profile(&[US_RULES_WITH_SHORTS, SELLS_SHORT]);
    let mut under_the_least: Account<()> = Account::new(1_999.0);
    assert_eq!(under_the_least.open(1, &at(100.0, false), ToOpen::Units(units(1.0)), ONE_UNIT, true, &us_rules), Opened::NotInFull);
    assert_eq!(under_the_least.open(1, &at(100.0, false), ToOpen::Units(units(1.0)), ONE_UNIT, false, &us_rules), Opened::NotCarried);
    let trims = profile(&[US_RULES_WITH_SHORTS, SELLS_SHORT, ("not_enough_cash", "trimmed", &[])]);
    assert_eq!(under_the_least.open(1, &at(100.0, false), ToOpen::Units(units(1.0)), ONE_UNIT, false, &trims), Opened::NotCarried);
    let mut with_the_least: Account<()> = Account::new(2_000.0);
    assert_eq!(with_the_least.open(1, &at(100.0, false), ToOpen::Units(units(41.0)), ONE_UNIT, true, &us_rules), Opened::NotInFull);
    assert_eq!(with_the_least.open(1, &at(100.0, false), ToOpen::Units(units(40.0)), ONE_UNIT, true, &us_rules), bought(units(40.0), 0.0, false));
}

// 10,000 of its own, and 100 SPY sold short at 100: its cash is 20,000, of which 10,000 came from the sale. Half of
// what it holds and half of what it is short of must be its own, so the 10,000 it is short of ties up 5,000, and
// leaves 5,000 for a purchase: 100 AAPL at 100 and not 101, though the cash would pay 200. With SPY valued at 120 it
// is short of 12,000 and its own money is 8,000: 6,000 are tied up, and the 2,000 left carry 40 AAPL and not 41.
#[test]
fn what_it_is_short_of_ties_up_its_own_money_for_a_purchase_and_the_cash_a_short_sale_brought_in_buys_nothing() {
    let us_rules = profile(&[US_RULES_WITH_SHORTS, SELLS_SHORT]);
    let mut account: Account<()> = Account::new(10_000.0);
    account.open(1, &at(100.0, false), ToOpen::Units(units(100.0)), ONE_UNIT, true, &us_rules);
    account.to_value(SPY).last_official = Some((0, 100.0));
    assert_eq!(account.cash, 20_000.0);
    assert_eq!(account.open(2, &of_aapl_at(100.0), ToOpen::Units(units(101.0)), ONE_UNIT, true, &us_rules), Opened::NotInFull);
    assert_eq!(account.open(2, &of_aapl_at(100.0), ToOpen::Units(units(101.0)), ONE_UNIT, false, &us_rules), Opened::NotCarried);
    let mut at_120 = Account::<()>::new(10_000.0);
    at_120.open(1, &at(100.0, false), ToOpen::Units(units(100.0)), ONE_UNIT, true, &us_rules);
    at_120.to_value(SPY).last_official = Some((0, 120.0));
    assert_eq!(at_120.open(2, &of_aapl_at(100.0), ToOpen::Units(units(41.0)), ONE_UNIT, true, &us_rules), Opened::NotInFull);
    assert_eq!(at_120.open(2, &of_aapl_at(100.0), ToOpen::Units(units(40.0)), ONE_UNIT, true, &us_rules), bought(units(40.0), 0.0, false));
    assert_eq!(account.open(2, &of_aapl_at(100.0), ToOpen::Units(units(100.0)), ONE_UNIT, true, &us_rules), bought(units(100.0), 0.0, false));
    assert_eq!((account.cash, account.held_and_short(None, true)), (10_000.0, (0.0, 10_000.0)));
    account.to_value(AAPL).last_official = Some((0, 100.0));
    assert_eq!(account.held_and_short(None, true), (10_000.0, 10_000.0));
    assert_eq!(account.open(3, &at(100.0, false), ToOpen::Units(units(1.0)), ONE_UNIT, true, &us_rules), Opened::NotInFull);
}

// 100 units sold short at 100 with 10,000: the cash is 20,000. 40 are bought back at 80 for 3,200, and the 60 left at
// 120 for 7,200: 9,600 is left, 400 less than it began with, for 800 gained on the 40 and 1,200 lost on the 60. A
// whole-unit lot is not bought back by 1.25 units. With a fee of 1 an order, 10 bought back at 100 cost 1,001.
#[test]
fn a_lot_sold_short_is_closed_by_buying_its_units_back() {
    let all_required = profile(&[SELLS_SHORT]);
    let mut account: Account<()> = Account::new(10_000.0);
    account.open(1, &at(100.0, false), ToOpen::Units(units(100.0)), ONE_UNIT, true, &all_required);
    let bought_back = account.close(1, &at(80.0, true), Close::Units(units(40.0)), &all_required).unwrap().unwrap();
    assert_eq!((bought_back.traded, bought_back.whole_lot.is_none(), account.cash, account.units_of(SPY)), (Traded { units: units(40.0), fee: 0.0, the_rest_dropped: false }, true, 16_800.0, short_of(60.0)));
    assert_eq!(account.close(1, &at(80.0, true), Close::Units(units(1.25)), &all_required).err(), Some("lot 1 is short of 60 units in steps of 1, so 1.25 of them cannot be closed".to_string()));
    let the_rest = account.close(1, &at(120.0, true), Close::Units(units(75.0)), &all_required).unwrap().unwrap();
    assert_eq!((the_rest.traded, the_rest.whole_lot.is_some(), account.cash, account.units_of(SPY)), (Traded { units: units(60.0), fee: 0.0, the_rest_dropped: true }, true, 9_600.0, units(0.0)));
    assert!(!account.lots.anything_is_sold_short());
    let with_a_fee_of_one = profile(&[SELLS_SHORT, ("fees", "by_parts", &[("per_order", 1.0)])]);
    let mut paying_a_fee: Account<()> = Account::new(10_000.0);
    paying_a_fee.open(1, &at(100.0, false), ToOpen::Units(units(50.0)), ONE_UNIT, true, &with_a_fee_of_one);
    assert_eq!(paying_a_fee.cash, 14_999.0);
    paying_a_fee.close(1, &at(100.0, true), Close::Units(units(10.0)), &with_a_fee_of_one).unwrap().unwrap();
    assert_eq!(paying_a_fee.cash, 13_998.0);
}

// A tenth of what is short required. 1,000 of its own sells short 100 units at 100: the cash is 11,000. At 150,
// buying them back costs 15,000, 4,000 more than the cash: the purchase is made, and the 4,000 are a loan, at a broker
// that lends nothing for a purchase. Its own money was gone before it: 11,000 less the 15,000 it was short of.
#[test]
fn a_short_bought_back_at_a_loss_the_cash_does_not_pay_leaves_a_loan() {
    let a_tenth = profile(&[SELLS_SHORT, ("margin", "by_percentage", &[("percentage_for_a_short_sale", 10.0), ("percentage_while_short", 10.0)])]);
    let mut account: Account<()> = Account::new(1_000.0);
    assert_eq!(account.open(1, &at(100.0, false), ToOpen::Units(units(100.0)), ONE_UNIT, true, &a_tenth), bought(units(100.0), 0.0, false));
    assert_eq!(account.cash, 11_000.0);
    assert!(account.close(1, &at(150.0, true), Close::Every, &a_tenth).unwrap().is_some());
    assert_eq!((account.cash, account.units_of(SPY)), (-4_000.0, units(0.0)));
}

// 10 SPY are held. A sale that names no lot would open a short beside them: refused, unless the broker lets the two
// stand together; then 5 are owed beside the 10 held, 5 in all. The same the other way round: with AAPL sold short, a
// purchase of AAPL that names no lot is refused, and a purchase of SPY is not.
#[test]
fn a_short_beside_a_holding_of_the_same_security_is_refused_unless_the_broker_lets_the_two_stand_together() {
    let never_together = profile(&[SELLS_SHORT]);
    let mut account: Account<()> = Account::new(10_000.0);
    account.open(1, &at(100.0, true), ToOpen::Units(units(10.0)), ONE_UNIT, true, &never_together);
    assert_eq!(account.open(2, &at(100.0, false), ToOpen::Units(units(5.0)), ONE_UNIT, true, &never_together), Opened::OtherSideStands);
    assert_eq!(account.open(2, &at(100.0, false), ToOpen::Units(units(5.0)), ONE_UNIT, false, &never_together), Opened::OtherSideStands);
    let sale_of_aapl = Trade { order: OrderDetails { buying: false, ..of_aapl_at(100.0).order }, ..of_aapl_at(100.0) };
    assert_eq!(account.open(3, &sale_of_aapl, ToOpen::Units(units(5.0)), ONE_UNIT, true, &never_together), bought(units(5.0), 0.0, false));
    assert_eq!(account.open(4, &of_aapl_at(100.0), ToOpen::Units(units(1.0)), ONE_UNIT, true, &never_together), Opened::OtherSideStands);
    assert_eq!(account.open(4, &at(100.0, true), ToOpen::Units(units(1.0)), ONE_UNIT, true, &never_together), bought(units(1.0), 0.0, false));
    let together = profile(&[SELLS_SHORT, ("held_and_short_together", "always", &[])]);
    assert_eq!(account.open(5, &at(100.0, false), ToOpen::Units(units(5.0)), ONE_UNIT, true, &together), bought(units(5.0), 0.0, false));
    assert_eq!((account.units_of(SPY), account.lots.units_held_of(SPY), account.lots.units_sold_short_of(SPY)), (units(6.0), units(11.0), units(5.0)));
    assert_eq!(account.held_and_short(Some((SPY, 100.0)), true), (1_100.0, 500.0));
}

const THREE_SECURITIES: u64 = 3;

fn trade_of(security: usize, price: f64, buying: bool) -> Trade {
    let order = OrderDetails { security, number: 1, what: "market", order_type: "market", price: f64::NAN, buying, size: Size::Units(1.0), decided_at: 0, received_at: 0 };
    Trade { order, moment: 0, price, price_shown: price }
}

// (Its own money, what it holds, what it is short of): each lot at the price its security is valued at, and those of
// `traded` at the price of the trade. Sums over its lots, written apart from the account's own.
fn own_money_held_and_short(account: &Account<()>, valued_at: &[f64], traded: usize, price: f64) -> (f64, f64, f64) {
    let (mut held, mut short) = (0.0, 0.0);
    for lot in account.lots.every() {
        let worth = lot.units.as_units() * if lot.security == traded { price } else { valued_at[lot.security] };
        if worth > 0.0 {
            held += worth;
        } else {
            short -= worth;
        }
    }
    (account.cash + held - short, held, short)
}

// Whether a lot of `security` stands on the side a trade that buys, or one that sells, does not open.
fn a_lot_stands_on_the_other_side(account: &Account<()>, security: usize, buying: bool) -> bool {
    for lot in account.lots.every() {
        if lot.security == security && (lot.units.0 < 0) == buying {
            return true;
        }
    }
    false
}

fn id_of_a_lot_drawn(account: &Account<()>, chance: &mut Chance) -> Option<u64> {
    let mut ids = Vec::new();
    for lot in account.lots.every() {
        ids.push(lot.id);
    }
    if ids.is_empty() { None } else { Some(ids[chance.below(ids.len() as u64) as usize]) }
}

// 400 accounts, each with 60 changes drawn by chance over three securities: a price valued anew, a purchase, a short
// sale, a close. The broker's parts, its least own money to borrow and to sell short, its fees, and whether it sells
// short, lets both sides stand together and trims or refuses are drawn too.
//
// After each lot opened, the account's own money is lower by the fee alone and is at least what is required of what it
// then holds and is short of. What was refused whole would have left it less, and so would one step more than was
// traded where the rest was dropped. An account that may not borrow never owes after a purchase, and one under the
// least sells nothing short. A close of a lot held is made unless its fee is more than it brings in and the rest is
// not carried; a close of a lot sold short is always made.
#[test]
fn drawn_by_chance_a_lot_is_opened_when_and_only_when_the_account_s_own_money_carries_it() {
    let (mut bought_on_a_loan, mut sold_short, mut refused, mut trimmed, mut closes_not_made, mut bought_back, mut refused_for_the_other_side) = (0, 0, 0, 0, 0, 0, 0);
    for seed in 1..=400 {
        let mut chance = Chance::seeded(seed);
        let (for_a_purchase, for_a_short_sale) = ([100.0, 50.0, 25.0, 10.0][chance.below(4) as usize], [150.0, 100.0, 50.0, 30.0][chance.below(4) as usize]);
        let (least_to_borrow, least_to_sell_short) = (if chance.one_in(3) { 2_000.0 } else { 0.0 }, if chance.one_in(3) { 2_000.0 } else { 0.0 });
        let (fee_an_order, fee_percentage, trims) = ([0.0, 1.0, 25.0][chance.below(3) as usize], chance.below(2) as f64 / 10.0, chance.one_in(2));
        let (sells_short, together) = (!chance.one_in(3), chance.one_in(2));
        let models = profile(&[
            ("margin", "by_percentage", &[
                ("percentage_for_a_purchase", for_a_purchase), ("percentage_while_held", for_a_purchase / 2.0), ("least_own_money_to_borrow", least_to_borrow),
                ("percentage_for_a_short_sale", for_a_short_sale), ("percentage_while_short", for_a_short_sale * 0.6), ("least_own_money_to_sell_short", least_to_sell_short),
            ]),
            ("fees", "by_parts", &[("per_order", fee_an_order), ("percentage_of_value_traded", fee_percentage)]),
            ("not_enough_cash", if trims { "trimmed" } else { "refused" }, &[]),
            ("short_selling", if sells_short { "always" } else { "never" }, &[]),
            ("held_and_short_together", if together { "always" } else { "never" }, &[]),
        ]);
        let mut account: Account<()> = Account::new(1_000.0 + chance.cents_below(900_000));
        let mut valued_at = [20.0 + chance.cents_below(8_000), 20.0 + chance.cents_below(8_000), 20.0 + chance.cents_below(8_000)];
        for (security, price) in valued_at.iter().enumerate() {
            account.to_value(security).last_official = Some((0, *price));
        }
        for change in 1..=60 {
            let security = chance.below(THREE_SECURITIES) as usize;
            let drawn = chance.below(6);
            if drawn == 0 {
                valued_at[security] = (valued_at[security] * (0.7 + chance.cents_below(60))).max(1.0);
                account.to_value(security).last_official = Some((change, valued_at[security]));
            } else if drawn == 1 {
                let Some(lot) = id_of_a_lot_drawn(&account, &mut chance) else {
                    continue;
                };
                let (of_security, its_units, is_sold_short) = (account.lots.lot(lot).unwrap().security, account.lots.lot(lot).unwrap().size(), account.lots.lot(lot).unwrap().is_sold_short());
                let trade = trade_of(of_security, valued_at[of_security], is_sold_short);
                let (price, fee) = price_and_fee(&trade, its_units, &models);
                let (own_before, held_before, short_before) = own_money_held_and_short(&account, &valued_at, of_security, trade.price);
                let while_held = if own_before < least_to_borrow { 1.0 } else { for_a_purchase / 200.0 };
                let cash_before = account.cash;
                let the_rest_of_its_fee_is_carried = while_held < 1.0 && own_before - fee >= while_held * (held_before - price) + for_a_short_sale * 0.006 * short_before;
                let it_is_made = is_sold_short || price - fee >= 0.0 || cash_before + (price - fee) >= 0.0 || the_rest_of_its_fee_is_carried;
                let closed = account.close(lot, &trade, Close::Every, &models).unwrap();
                assert_eq!(closed.is_some(), it_is_made, "seed {seed}, change {change}");
                let cash_then = if !it_is_made {
                    cash_before
                } else if is_sold_short {
                    cash_before - (price + fee)
                } else {
                    cash_before + (price - fee)
                };
                assert_eq!(account.cash, cash_then, "seed {seed}, change {change}");
                closes_not_made += !it_is_made as usize;
                bought_back += is_sold_short as usize;
            } else {
                let buying = drawn < 4 || !sells_short;
                let step = if chance.one_in(2) { ONE_UNIT } else { ONE_THOUSANDTH };
                let most_steps = if step == ONE_UNIT { 400 } else if chance.one_in(4) { 50 } else { 400_000 };
                let wanted = Thousandths(step.0 * (1 + chance.below(most_steps)));
                let trade = trade_of(security, (valued_at[security] * (0.95 + chance.cents_below(10))).max(1.0), buying);
                let (own_before, held_before, short_before) = own_money_held_and_short(&account, &valued_at, security, trade.price);
                let (for_this_purchase, for_this_short_sale) = (if own_before < least_to_borrow { 1.0 } else { for_a_purchase / 100.0 }, for_a_short_sale / 100.0);
                let it_may_trade = buying || own_before >= least_to_sell_short;
                let (cash_before, in_full_or_not_now) = (account.cash, chance.one_in(4));
                let allowed = (own_before.abs() + held_before + short_before) * 1e-9 + 1e-7;
                let the_other_side_stands = !together && a_lot_stands_on_the_other_side(&account, security, buying);
                let made = account.open(change as u64, &trade, ToOpen::Units(wanted), step, in_full_or_not_now, &models);
                if the_other_side_stands {
                    assert_eq!((&made, account.cash), (&Opened::OtherSideStands, cash_before), "seed {seed}, change {change}");
                    refused_for_the_other_side += 1;
                    continue;
                }
                let mut units = Thousandths(0);
                if let Opened::Lot(traded) = &made {
                    units = traded.units;
                    let (own, held, short) = own_money_held_and_short(&account, &valued_at, security, trade.price);
                    assert!(own >= for_this_purchase * held + for_this_short_sale * short - allowed, "seed {seed}, change {change}: {own} of its own money for {held} held and {short} short");
                    let (bought, sold) = if buying { (units.as_units() * trade.price, 0.0) } else { (0.0, units.as_units() * trade.price) };
                    assert!((own - (own_before - traded.fee)).abs() <= allowed, "seed {seed}, change {change}");
                    assert!((held - (held_before + bought)).abs() <= allowed && (short - (short_before + sold)).abs() <= allowed, "seed {seed}, change {change}");
                    assert!(it_may_trade, "seed {seed}, change {change}: a short sale with {own_before} of its own money");
                    assert!(!buying || for_this_purchase < 1.0 || account.cash >= 0.0, "seed {seed}, change {change}: a loan of {} where nothing is lent", -account.cash);
                    assert_eq!(traded.the_rest_dropped, units < wanted);
                    assert!((trims && !in_full_or_not_now) || units == wanted, "seed {seed}, change {change}");
                    bought_on_a_loan += (buying && account.cash < 0.0) as usize;
                    sold_short += !buying as usize;
                    trimmed += traded.the_rest_dropped as usize;
                } else {
                    assert_eq!(account.cash, cash_before);
                    refused += 1;
                }
                if units < wanted && it_may_trade {
                    let not_carried = if trims && !in_full_or_not_now { Thousandths(units.0 + step.0) } else { wanted };
                    let (price, fee) = price_and_fee(&trade, not_carried, &models);
                    let (bought, sold) = if buying { (price, 0.0) } else { (0.0, price) };
                    let required_with_it = for_this_purchase * (held_before + bought) + for_this_short_sale * (short_before + sold);
                    assert!(own_before - fee < required_with_it + allowed, "seed {seed}, change {change}: {not_carried:?} would have been carried");
                }
            }
        }
    }
    let counted = format!("{bought_on_a_loan} bought on a loan, {sold_short} sold short, {refused} refused, {trimmed} trimmed, {closes_not_made} closes not made, {bought_back} bought back, {refused_for_the_other_side} refused for the other side");
    assert!(bought_on_a_loan > 1_000 && sold_short > 1_000 && refused > 1_000 && trimmed > 300 && closes_not_made > 0 && bought_back > 300 && refused_for_the_other_side > 300, "{counted}");
}

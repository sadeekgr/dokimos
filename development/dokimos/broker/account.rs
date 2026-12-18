use crate::broker::lots::{Lot, Lots};
use crate::broker::thousandths::Thousandths;
use crate::broker::models::BrokerModels;
use crate::broker::models::questions::{BothSides, OwnMoney, ShortOfCash, SumToSpend, Trade, TradedUnits};

#[derive(Clone, Copy, Debug)]
pub enum ToOpen {
    Units(Thousandths),
    Money(f64),
}

// `NotInFull`: nothing was done. `Nothing`: no step is paid, by its sum or by the cash. `NotCarried`: no step is
// carried by the account's own money.
#[derive(Debug, PartialEq)]
pub enum Opened {
    Lot(Traded),
    NotInFull,
    Nothing,
    NotCarried,
    OtherSideStands,
}

#[derive(Clone, Copy, Debug)]
pub enum Close {
    Every,
    Units(Thousandths),
}

#[derive(Debug, PartialEq)]
pub struct Traded {
    pub units: Thousandths,
    pub fee: f64,
    pub the_rest_dropped: bool,
}

pub struct Closed<ClosingOrders> {
    pub traded: Traded,
    pub whole_lot: Option<Lot<ClosingOrders>>,
}

// Each is (moment, price): an official price as it was made, a fill's price shown, the price stated for units handed
// out. `changes_of_units`: (moment, units one unit became).
#[derive(Default)]
pub struct ToValueIt {
    pub last_official: Option<(i64, f64)>,
    pub last_fill: Option<(i64, f64)>,
    pub handed_out_at: Option<(i64, f64)>,
    pub changes_of_units: Vec<(i64, f64)>,
}

// Cash below nought is a loan. A lot of units below nought is sold short.
pub struct Account<ClosingOrders> {
    pub cash: f64,
    pub lots: Lots<ClosingOrders>,
    to_value_each: Vec<ToValueIt>,
}

fn price_and_fee(trade: &Trade, units: Thousandths, models: &BrokerModels) -> (f64, f64) {
    let fee = models.fees.fee(&TradedUnits { trade: *trade, units: units.as_units() });
    (units.as_units() * trade.price, fee)
}

// A sum pays what costs no more than a billionth beyond it: 3 units at 0.1 cost 0.30000000000000004, which 0.3 pays.
fn it_pays(sum: f64, cost: f64) -> bool {
    cost <= sum + sum.abs() * 1e-9
}

fn most_steps_paid_by(sum: f64, trade: &Trade, step: Thousandths, models: &BrokerModels) -> Thousandths {
    let mut units = Thousandths::at_most(models.fees.units_a_sum_buys(&SumToSpend { trade: *trade, sum }), step);
    loop {
        let (price, fee) = price_and_fee(trade, units, models);
        if units.0 <= 0 || it_pays(sum, price + fee) {
            return units;
        }
        units = Thousandths(units.0 - step.0);
    }
}

// More units are taken to need more of what is not tied up.
fn most_steps_carried(not_tied_up: f64, part: f64, trade: &Trade, step: Thousandths, at_most: Thousandths, models: &BrokerModels) -> Thousandths {
    let (mut carried, mut not_carried) = (0, at_most.0 / step.0 + 1);
    while not_carried - carried > 1 {
        let middle = carried + (not_carried - carried) / 2;
        let (price, fee) = price_and_fee(trade, Thousandths(middle * step.0), models);
        if it_pays(not_tied_up, part * price + fee) {
            carried = middle;
        } else {
            not_carried = middle;
        }
    }
    Thousandths(carried * step.0)
}

impl<ClosingOrders> Account<ClosingOrders> {
    pub fn new(cash: f64) -> Account<ClosingOrders> {
        Account { cash, lots: Lots::new(), to_value_each: Vec::new() }
    }

    // Those held less those sold short.
    pub fn units_of(&self, security: usize) -> Thousandths {
        self.lots.units_of(security)
    }

    pub fn to_value(&mut self, security: usize) -> &mut ToValueIt {
        if security >= self.to_value_each.len() {
            self.to_value_each.resize_with(security + 1, ToValueIt::default);
        }
        &mut self.to_value_each[security]
    }

    // No number where no price of the security is known. With no official price and no fill, the account's worth takes
    // the price stated when the units were handed out; a decision does not, since that price may not be known yet.
    pub fn price_to_value(&self, security: usize, for_the_account_s_worth: bool) -> f64 {
        let Some(it) = self.to_value_each.get(security) else {
            return f64::NAN;
        };
        let made = match (it.last_official, it.last_fill, it.handed_out_at) {
            (Some(official), _, _) => official,
            (None, Some(fill), _) => fill,
            (None, None, Some(handed_out)) if for_the_account_s_worth => handed_out,
            _ => return f64::NAN,
        };
        let mut units_one_has_become = 1.0;
        for (changed_at, units_for_each_held) in &it.changes_of_units {
            if *changed_at > made.0 {
                units_one_has_become *= units_for_each_held;
            }
        }
        made.1 / units_one_has_become
    }

    // Both above nought. The lots of `traded`'s security count at its trade's price; a lot with no price known counts
    // for nothing.
    pub fn held_and_short(&self, traded: Option<(usize, f64)>, for_the_account_s_worth: bool) -> (f64, f64) {
        let (mut held, mut short) = (0.0, 0.0);
        for lot in self.lots.every() {
            let price = match traded {
                Some((security, at)) if security == lot.security => at,
                _ => self.price_to_value(lot.security, for_the_account_s_worth),
            };
            if price.is_nan() {
                continue;
            }
            if lot.is_sold_short() {
                short += lot.size().as_units() * price;
            } else {
                held += lot.units.as_units() * price;
            }
        }
        (held, short)
    }

    // A short sale where `trade` sells. Not carried in full, it does nothing where `in_full_or_not_now`, and otherwise
    // trades what the profile's model lets it.
    pub fn open(&mut self, id: u64, trade: &Trade, wanted: ToOpen, step: Thousandths, in_full_or_not_now: bool, models: &BrokerModels) -> Opened {
        let (buying, security) = (trade.order.buying, trade.order.security);
        let wanted_units = match wanted {
            ToOpen::Units(units) => units,
            ToOpen::Money(sum) if buying => most_steps_paid_by(sum, trade, step, models),
            ToOpen::Money(sum) => Thousandths::at_most(sum / trade.price, step),
        };
        if wanted_units.0 <= 0 {
            return Opened::Nothing;
        }
        let anything_is_sold_short = self.lots.anything_is_sold_short();
        let on_the_other_side = if !buying {
            self.lots.units_held_of(security)
        } else if anything_is_sold_short {
            self.lots.units_sold_short_of(security)
        } else {
            Thousandths(0)
        };
        if on_the_other_side.0 > 0 && !models.held_and_short_together.it_is_allowed(&BothSides { security, moment: trade.moment }) {
            return Opened::OtherSideStands;
        }
        let (mut units, (mut price, mut fee)) = (wanted_units, price_and_fee(trade, wanted_units, models));
        let mut it_may_borrow = false;
        // A purchase the cash pays is carried, where nothing is sold short: its cash then holds no sum a sale brought in.
        if !buying || anything_is_sold_short || !it_pays(self.cash, price + fee) {
            let (held, short) = self.held_and_short(Some((security, trade.price)), true);
            let account = OwnMoney { own_money: self.cash + held - short };
            let (for_a_purchase, for_a_short_sale) = (models.margin.part_for_a_purchase(&account), models.margin.part_for_a_short_sale(&account));
            let part = if buying { for_a_purchase } else { for_a_short_sale };
            it_may_borrow = buying && for_a_purchase < 1.0;
            let its_own_money_is_what_carries = it_may_borrow || anything_is_sold_short || !buying;
            let not_tied_up = self.cash + held * (1.0 - for_a_purchase) - short * (1.0 + for_a_short_sale);
            let it_may_trade = buying || models.margin.it_may_sell_short(&account);
            if !it_may_trade || !it_pays(not_tied_up, part * price + fee) {
                if in_full_or_not_now {
                    return Opened::NotInFull;
                }
                let can_carry = if !it_may_trade {
                    Thousandths(0)
                } else if its_own_money_is_what_carries {
                    most_steps_carried(not_tied_up, part, trade, step, wanted_units, models)
                } else {
                    most_steps_paid_by(self.cash, trade, step, models)
                };
                let trades = models.not_enough_cash.trades(&ShortOfCash { trade: *trade, wanted: wanted_units.as_units(), can_carry: can_carry.as_units() });
                units = Thousandths::at_most(trades, step).min(can_carry);
                if units.0 <= 0 {
                    return if its_own_money_is_what_carries { Opened::NotCarried } else { Opened::Nothing };
                }
                (price, fee) = price_and_fee(trade, units, models);
            }
        }
        if !buying {
            self.cash += price - fee;
            self.lots.open(id, security, Thousandths(-units.0), step, None).expect("an order opens one lot, under its own id");
        } else {
            // Where it borrows nothing, what costs within a billionth beyond the cash spends all of it.
            self.cash = if it_may_borrow { self.cash - (price + fee) } else { (self.cash - (price + fee)).max(0.0) };
            self.lots.open(id, security, units, step, None).expect("an order opens one lot, under its own id");
        }
        Opened::Lot(Traded { units, fee, the_rest_dropped: units < wanted_units })
    }

    // None where nothing is closed, or where a sale's fee is more than it brings in and the account does not carry the
    // rest. A purchase that closes a lot sold short is always made: what the cash does not pay of it is a loan.
    pub fn close(&mut self, lot: u64, trade: &Trade, wanted: Close, models: &BrokerModels) -> Result<Option<Closed<ClosingOrders>>, String> {
        let Some(held) = self.lots.lot(lot) else {
            return Err(format!("no lot {lot} is held"));
        };
        let (size, sold_short) = (held.size(), held.is_sold_short());
        let wanted_units = match wanted {
            Close::Every => size,
            Close::Units(units) => units,
        };
        let units = wanted_units.min(size);
        if units.0 <= 0 {
            return Ok(None);
        }
        let (price, fee) = price_and_fee(trade, units, models);
        if sold_short {
            let whole_lot = self.lots.close(lot, units)?;
            self.cash -= price + fee;
            return Ok(Some(Closed { traded: Traded { units, fee, the_rest_dropped: units < wanted_units }, whole_lot }));
        }
        if price - fee < 0.0 && self.cash + (price - fee) < 0.0 {
            let (held_before, short) = self.held_and_short(Some((trade.order.security, trade.price)), true);
            let account = OwnMoney { own_money: self.cash + held_before - short };
            let (while_held, while_short) = (models.margin.part_while_held(&account), models.margin.part_for_a_short_sale(&account));
            if while_held >= 1.0 || self.cash + (price - fee) + (held_before - price) * (1.0 - while_held) - short * (1.0 + while_short) < 0.0 {
                return Ok(None);
            }
        }
        let whole_lot = self.lots.close(lot, units)?;
        self.cash += price - fee;
        Ok(Some(Closed { traded: Traded { units, fee, the_rest_dropped: units < wanted_units }, whole_lot }))
    }
}

#[cfg(test)]
#[path = "../../tests/dokimos/broker/account.rs"]
mod tests;

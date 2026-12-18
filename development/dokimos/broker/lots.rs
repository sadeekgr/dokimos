use std::collections::BTreeMap;
use std::collections::btree_map::Values;

use crate::broker::thousandths::Thousandths;

// Units below nought are sold short.
pub struct Lot<ClosingOrders> {
    pub id: u64,
    pub security: usize,
    pub units: Thousandths,
    pub step: Thousandths,
    pub closing_orders: Option<ClosingOrders>,
}

impl<ClosingOrders> Lot<ClosingOrders> {
    pub fn is_sold_short(&self) -> bool {
        self.units.0 < 0
    }

    pub fn size(&self) -> Thousandths {
        Thousandths(self.units.0.abs())
    }

    // A lot trades in whole steps, with or without what an event left over them.
    fn trades_in(&self, units: Thousandths) -> bool {
        let over = units.over_whole_steps(self.step);
        over.0 == 0 || over == self.size().over_whole_steps(self.step)
    }

    fn part_of(&self, units: Thousandths, what_is_done: &str) -> Result<(), String> {
        if units.0 > 0 && units < self.size() && self.trades_in(units) {
            return Ok(());
        }
        let (id, held, step, asked) = (self.id, self.size().as_units(), self.step.as_units(), units.as_units());
        let over = self.size().over_whole_steps(self.step);
        let and_over = if over.0 == 0 { String::new() } else { format!(" and {} over them", over.as_units()) };
        let holds = if self.is_sold_short() { "is short of" } else { "holds" };
        Err(format!("lot {id} {holds} {held} units in steps of {step}{and_over}, so {asked} of them cannot be {what_is_done}"))
    }

    fn with_its_sign(&self, units: Thousandths) -> Thousandths {
        if self.is_sold_short() { Thousandths(-units.0) } else { units }
    }
}

// `units`: those held less those sold short. Each list holds ids, oldest first.
struct OfOneSecurity {
    units: Thousandths,
    sold_short: Thousandths,
    lots: Vec<u64>,
    with_closing_orders: Vec<u64>,
}

// Every change to a lot is made here, so what is kept of each security always says what its lots say.
pub struct Lots<ClosingOrders> {
    held: BTreeMap<u64, Lot<ClosingOrders>>,
    of_each_security: Vec<OfOneSecurity>,
    lots_sold_short: usize,
}

// Units left with a part of their step, as an event leaves them, trade from then in the finest step the broker allows.
pub fn step_holding(units: Thousandths, step: Thousandths, finest: Thousandths) -> Thousandths {
    if units.is_whole_number_of(step) { step } else { step.min(finest) }
}

fn put_among(ids: &mut Vec<u64>, id: u64) {
    if let Err(place) = ids.binary_search(&id) {
        ids.insert(place, id);
    }
}

fn taken_from(ids: &mut Vec<u64>, id: u64) {
    if let Ok(place) = ids.binary_search(&id) {
        ids.remove(place);
    }
}

impl<ClosingOrders> Lots<ClosingOrders> {
    pub fn new() -> Lots<ClosingOrders> {
        Lots { held: BTreeMap::new(), of_each_security: Vec::new(), lots_sold_short: 0 }
    }

    fn kept_of(&mut self, security: usize) -> &mut OfOneSecurity {
        while self.of_each_security.len() <= security {
            self.of_each_security.push(OfOneSecurity { units: Thousandths(0), sold_short: Thousandths(0), lots: Vec::new(), with_closing_orders: Vec::new() });
        }
        &mut self.of_each_security[security]
    }

    pub fn open(&mut self, id: u64, security: usize, units: Thousandths, step: Thousandths, closing_orders: Option<ClosingOrders>) -> Result<(), String> {
        if units.0 == 0 {
            return Err(format!("lot {id} would open with no units"));
        }
        if self.held.contains_key(&id) {
            return Err(format!("lot {id} is already held"));
        }
        let of_its_security = self.kept_of(security);
        of_its_security.units = Thousandths(of_its_security.units.0 + units.0);
        if units.0 < 0 {
            of_its_security.sold_short = Thousandths(of_its_security.sold_short.0 - units.0);
        }
        put_among(&mut of_its_security.lots, id);
        if closing_orders.is_some() {
            put_among(&mut of_its_security.with_closing_orders, id);
        }
        self.lots_sold_short += (units.0 < 0) as usize;
        self.held.insert(id, Lot { id, security, units, step, closing_orders });
        Ok(())
    }

    pub fn lot(&self, id: u64) -> Option<&Lot<ClosingOrders>> {
        self.held.get(&id)
    }

    // Oldest first.
    pub fn every(&self) -> Values<'_, u64, Lot<ClosingOrders>> {
        self.held.values()
    }

    pub fn lots_of(&self, security: usize) -> &[u64] {
        match self.of_each_security.get(security) {
            Some(of_its_security) => &of_its_security.lots,
            None => &[],
        }
    }

    pub fn lots_with_closing_orders_of(&self, security: usize) -> &[u64] {
        match self.of_each_security.get(security) {
            Some(of_its_security) => &of_its_security.with_closing_orders,
            None => &[],
        }
    }

    // Those held less those sold short.
    pub fn units_of(&self, security: usize) -> Thousandths {
        match self.of_each_security.get(security) {
            Some(of_its_security) => of_its_security.units,
            None => Thousandths(0),
        }
    }

    // Above nought.
    pub fn units_sold_short_of(&self, security: usize) -> Thousandths {
        match self.of_each_security.get(security) {
            Some(of_its_security) => of_its_security.sold_short,
            None => Thousandths(0),
        }
    }

    pub fn units_held_of(&self, security: usize) -> Thousandths {
        Thousandths(self.units_of(security).0 + self.units_sold_short_of(security).0)
    }

    pub fn anything_is_sold_short(&self) -> bool {
        self.lots_sold_short > 0
    }

    // Those the lot has: they are changed in place, and removed only by stating them as none.
    pub fn closing_orders_mut(&mut self, id: u64) -> Option<&mut ClosingOrders> {
        self.held.get_mut(&id)?.closing_orders.as_mut()
    }

    // `units` is above nought for a lot sold short too. Returned: the lot, where it is closed whole.
    pub fn close(&mut self, id: u64, units: Thousandths) -> Result<Option<Lot<ClosingOrders>>, String> {
        let Some(lot) = self.held.get_mut(&id) else {
            return Err(format!("no lot {id} is held"));
        };
        let (security, all_of_it, sold_short, closed) = (lot.security, units == lot.size(), lot.is_sold_short(), lot.with_its_sign(units));
        if !all_of_it {
            lot.part_of(units, "closed")?;
            lot.units = Thousandths(lot.units.0 - closed.0);
        }
        let of_its_security = &mut self.of_each_security[security];
        of_its_security.units = Thousandths(of_its_security.units.0 - closed.0);
        if sold_short {
            of_its_security.sold_short = Thousandths(of_its_security.sold_short.0 - units.0);
        }
        if !all_of_it {
            return Ok(None);
        }
        taken_from(&mut of_its_security.lots, id);
        taken_from(&mut of_its_security.with_closing_orders, id);
        self.lots_sold_short -= sold_short as usize;
        Ok(self.held.remove(&id))
    }

    // None removes them. Returned: those the lot had.
    pub fn state_closing_orders(&mut self, id: u64, closing_orders: Option<ClosingOrders>) -> Result<Option<ClosingOrders>, String> {
        let Some(lot) = self.held.get_mut(&id) else {
            return Err(format!("no lot {id} is held"));
        };
        let with_closing_orders = &mut self.of_each_security[lot.security].with_closing_orders;
        if closing_orders.is_some() {
            put_among(with_closing_orders, id);
        } else {
            taken_from(with_closing_orders, id);
        }
        Ok(std::mem::replace(&mut lot.closing_orders, closing_orders))
    }

    pub fn split_off(&mut self, id: u64, units: Thousandths, new_id: u64, closing_orders: Option<ClosingOrders>) -> Result<(), String> {
        let Some(lot) = self.held.get(&id) else {
            return Err(format!("no lot {id} is held"));
        };
        lot.part_of(units, "split off")?;
        let split_off = lot.with_its_sign(units);
        let (security, step, left) = (lot.security, lot.step, Thousandths(lot.units.0 - split_off.0));
        self.open(new_id, security, split_off, step, closing_orders)?;
        self.held.get_mut(&id).expect("the lot was held a line above").units = left;
        // The units opened were already counted in their security's.
        let of_its_security = &mut self.of_each_security[security];
        of_its_security.units = Thousandths(of_its_security.units.0 - split_off.0);
        if split_off.0 < 0 {
            of_its_security.sold_short = Thousandths(of_its_security.sold_short.0 - units.0);
        }
        Ok(())
    }

    // The lots left with less than a thousandth of a unit end; they are handed back. Nought ends every lot of
    // `security`. A lot sold short is rounded as a lot held is: to the thousandth nearer nought.
    pub fn each_unit_becomes(&mut self, security: usize, units: f64, finest: Thousandths) -> Vec<Lot<ClosingOrders>> {
        let (mut ended, mut still_held, mut still_sold_short) = (Vec::new(), 0, 0);
        for id in self.lots_of(security).to_vec() {
            let lot = self.held.get_mut(&id).expect("a lot listed under its security is held");
            let sold_short = lot.is_sold_short();
            lot.units = lot.with_its_sign(lot.size().times(units));
            lot.step = step_holding(lot.size(), lot.step, finest);
            still_held += lot.units.0;
            still_sold_short += if sold_short { lot.size().0 } else { 0 };
            if lot.units.0 != 0 {
                continue;
            }
            if let Some(lot) = self.held.remove(&id) {
                ended.push(lot);
            }
            self.lots_sold_short -= sold_short as usize;
            taken_from(&mut self.of_each_security[security].lots, id);
            taken_from(&mut self.of_each_security[security].with_closing_orders, id);
        }
        if let Some(of_its_security) = self.of_each_security.get_mut(security) {
            (of_its_security.units, of_its_security.sold_short) = (Thousandths(still_held), Thousandths(still_sold_short));
        }
        ended
    }
}

#[cfg(test)]
#[path = "../../tests/dokimos/broker/lots.rs"]
mod tests;

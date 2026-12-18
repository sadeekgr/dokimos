use std::collections::BTreeMap;
use std::collections::btree_map::Iter;

// Assumes ids rise with each order placed, so the list, kept in the order of the ids, is in the order the orders were
// placed, whatever order they reach the broker in.

pub struct WaitingOrders<Order> {
    waiting: BTreeMap<u64, Order>,
}

impl<Order> WaitingOrders<Order> {
    pub fn new() -> WaitingOrders<Order> {
        WaitingOrders { waiting: BTreeMap::new() }
    }

    pub fn add(&mut self, id: u64, order: Order) -> Result<(), String> {
        if self.waiting.contains_key(&id) {
            return Err(format!("order {id} is already waiting"));
        }
        self.waiting.insert(id, order);
        Ok(())
    }

    // Each with its id, in the order they were placed. None can end while the list is gone through.
    pub fn every(&self) -> Iter<'_, u64, Order> {
        self.waiting.iter()
    }

    pub fn order(&self, id: u64) -> Option<&Order> {
        self.waiting.get(&id)
    }

    pub fn order_mut(&mut self, id: u64) -> Option<&mut Order> {
        self.waiting.get_mut(&id)
    }

    pub fn end(&mut self, id: u64) -> Result<Order, String> {
        match self.waiting.remove(&id) {
            Some(order) => Ok(order),
            None => Err(format!("order {id} is not waiting: it has ended, or has not reached the broker")),
        }
    }
}

#[cfg(test)]
#[path = "../../tests/dokimos/broker/waiting_orders.rs"]
mod tests;

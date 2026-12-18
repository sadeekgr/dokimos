use crate::broker::ways::Way;
use crate::broker::ways::questions::WaitingOrder;

// Orders when units change: whether an order still waiting as its security's units next change (a split, a stock
// dividend, a share given up) is kept across the change. Asked as the order is placed, and of the exits of a position
// as they are placed. Keeping is no part of the engine yet: an order kept stops the run, saying so.
pub trait OrdersWhenUnitsChange {
    fn kept(&self, question: &WaitingOrder) -> bool;
}

// A profile that leaves it out cancels such an order, as many brokers do (§7.6).
pub const DEFAULT: &str = cancelled::Cancelled::NAME;

// Every way of this concept, each a file of its own in this folder, as build.rs finds them.
include!(concat!(env!("OUT_DIR"), "/ways_of_orders_when_units_change.rs"));

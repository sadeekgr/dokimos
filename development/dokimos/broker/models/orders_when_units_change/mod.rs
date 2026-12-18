use crate::broker::models::Model;
use crate::broker::models::questions::WaitingOrder;

// Only cancelling is built: an order kept stops the run, saying so.
pub trait OrdersWhenUnitsChange {
    fn kept(&self, question: &WaitingOrder) -> bool;
}

// As many brokers do.
pub const DEFAULT: &str = cancelled::Cancelled::NAME;

// The models, one file each in this folder, as build.rs lists them.
include!(concat!(env!("OUT_DIR"), "/models_of_orders_when_units_change.rs"));

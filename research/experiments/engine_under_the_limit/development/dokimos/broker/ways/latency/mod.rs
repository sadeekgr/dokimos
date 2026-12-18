use crate::broker::ways::questions::SentOrder;
use crate::broker::ways::Way;

// Latency: when the broker has an order. Asked once for each order a decision places, as it is placed.
pub trait Latency {
    fn received_at(&self, sent: &SentOrder) -> i64;
}

// A profile that leaves latency out takes a fixed one.
pub const DEFAULT: &str = fixed::Fixed::NAME;

// Every way of latency, each a file of its own in this folder, as build.rs finds them.
include!(concat!(env!("OUT_DIR"), "/ways_of_latency.rs"));

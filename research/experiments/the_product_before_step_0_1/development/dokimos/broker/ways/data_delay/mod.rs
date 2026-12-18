use crate::broker::ways::Way;
use crate::broker::ways::questions::DatasetRead;

// The data delay: how late the strategy sees a dataset's values, as on a delayed feed (D94). Asked once for each
// dataset the strategy reads, as the run starts: a time in nanoseconds, nought or more. It is no part of any dataset's
// known times, and the broker's own data is never delayed.
pub trait DataDelay {
    fn delay_of(&self, dataset: &DatasetRead) -> i64;
}

// A profile that leaves the data delay out sees every value as it becomes known.
pub const DEFAULT: &str = fixed::Fixed::NAME;

// Every way of the data delay, each a file of its own in this folder, as build.rs finds them.
include!(concat!(env!("OUT_DIR"), "/ways_of_data_delay.rs"));

use super::Latency;
use crate::broker::ways::questions::SentOrder;
use crate::broker::ways::{Parameter, Values, Way};

// The decision's moment and one time, the same for every order (D107): a number of seconds, nought or more, kept to the
// nanosecond.
pub struct Fixed {
    nanoseconds: i64,
}

impl Way for Fixed {
    const NAME: &'static str = "fixed";
    const PARAMETERS: &'static [Parameter] = &[Parameter::nought_or_more("seconds", 0.0)];

    fn built(values: &Values) -> Fixed {
        Fixed { nanoseconds: (values.number("seconds") * 1e9).round() as i64 }
    }
}

impl Latency for Fixed {
    fn received_at(&self, sent: &SentOrder) -> i64 {
        sent.decided_at.saturating_add(self.nanoseconds)
    }
}

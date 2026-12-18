use super::Latency;
use crate::broker::models::questions::SentOrder;
use crate::broker::models::{Setting, Values, Model};

pub struct Fixed {
    nanoseconds: i64,
}

impl Model for Fixed {
    const NAME: &'static str = "fixed";
    const SETTINGS: &'static [Setting] = &[Setting::nought_or_more("seconds", 0.0, "s")];

    fn built(values: &Values) -> Fixed {
        Fixed { nanoseconds: (values.number("seconds") * 1e9).round() as i64 }
    }
}

impl Latency for Fixed {
    fn received_at(&self, sent: &SentOrder) -> i64 {
        sent.decided_at.saturating_add(self.nanoseconds)
    }
}

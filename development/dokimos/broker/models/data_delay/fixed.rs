use super::DataDelay;
use crate::broker::models::questions::DatasetRead;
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

impl DataDelay for Fixed {
    fn delay_of(&self, _dataset: &DatasetRead) -> i64 {
        self.nanoseconds
    }
}

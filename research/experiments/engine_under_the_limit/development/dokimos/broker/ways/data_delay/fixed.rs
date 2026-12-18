use super::DataDelay;
use crate::broker::ways::questions::DatasetRead;
use crate::broker::ways::{Parameter, Values, Way};

// One time for every dataset the strategy reads: a number of seconds, nought or more, kept to the nanosecond.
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

impl DataDelay for Fixed {
    fn delay_of(&self, _dataset: &DatasetRead) -> i64 {
        self.nanoseconds
    }
}

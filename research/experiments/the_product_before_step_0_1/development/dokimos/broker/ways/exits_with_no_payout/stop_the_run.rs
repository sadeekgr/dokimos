use super::ExitsWithNoPayout;
use crate::broker::ways::questions::ExitWithoutPayout;
use crate::broker::ways::{Parameter, Values, Way};

// The run stops, naming the share and the moment.
pub struct StopTheRun;

impl Way for StopTheRun {
    const NAME: &'static str = "stop_the_run";
    const PARAMETERS: &'static [Parameter] = &[];

    fn built(_values: &Values) -> StopTheRun {
        StopTheRun
    }
}

impl ExitsWithNoPayout for StopTheRun {
    fn stops_the_run(&self, _question: &ExitWithoutPayout) -> bool {
        true
    }
}

use super::ExitsWithNoPayout;
use crate::broker::models::questions::ExitWithoutPayout;
use crate::broker::models::{Setting, Values, Model};

pub struct StopTheRun;

impl Model for StopTheRun {
    const NAME: &'static str = "stop_the_run";
    const SETTINGS: &'static [Setting] = &[];

    fn built(_values: &Values) -> StopTheRun {
        StopTheRun
    }
}

impl ExitsWithNoPayout for StopTheRun {
    fn stops_the_run(&self, _question: &ExitWithoutPayout) -> bool {
        true
    }
}

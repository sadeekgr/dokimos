use super::Trigger;
use crate::registry::{Parameter, Values, Way};

// Fires while every trigger it holds fires: a list of ways of its own concept, each of which may hold others.
pub struct AllOf {
    of: Vec<Box<dyn Trigger>>,
}

impl Way for AllOf {
    const NAME: &'static str = "all_of";
    const PARAMETERS: &'static [Parameter] = &[Parameter::parts("of", super::concept)];

    fn built(values: &Values) -> AllOf {
        AllOf { of: values.parts("of", super::WAYS) }
    }
}

impl Trigger for AllOf {
    fn fires(&self, inputs: &[(&str, f64)]) -> bool {
        for each in &self.of {
            if !each.fires(inputs) {
                return false;
            }
        }
        true
    }
}

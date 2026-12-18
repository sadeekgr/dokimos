use super::{Trigger, value_of};
use crate::registry::{Parameter, Values, Way};

// Fires while an input lies above a level, or below it: a text (which input), a choice (which side) and a number.
pub struct Threshold {
    input: String,
    above: bool,
    level: f64,
}

impl Way for Threshold {
    const NAME: &'static str = "threshold";
    const PARAMETERS: &'static [Parameter] = &[
        Parameter::text("input", None),
        Parameter::choice("side", "above", &["above", "below"]),
        Parameter::number("level", 0.0, f64::NEG_INFINITY, f64::INFINITY),
    ];

    fn built(values: &Values) -> Threshold {
        Threshold { input: values.text("input").to_string(), above: values.text("side") == "above", level: values.number("level") }
    }
}

impl Trigger for Threshold {
    fn fires(&self, inputs: &[(&str, f64)]) -> bool {
        let value = value_of(inputs, &self.input);
        if self.above { value > self.level } else { value < self.level }
    }
}

use super::{Trigger, value_of};
use crate::parts::fees::{self, Fees};
use crate::registry::{Parameter, Values, Way};

// Fires while trading one unit at an input's price costs less than a level. Made up, to hold a way of another concept.
pub struct FeeBelow {
    fees: Box<dyn Fees>,
    price: String,
    level: f64,
}

impl Way for FeeBelow {
    const NAME: &'static str = "fee_below";
    const PARAMETERS: &'static [Parameter] = &[Parameter::part("fees", fees::concept), Parameter::text("price", None), Parameter::nought_or_more("level", 1.0)];

    fn built(values: &Values) -> FeeBelow {
        FeeBelow { fees: values.part("fees", fees::WAYS), price: values.text("price").to_string(), level: values.number("level") }
    }
}

impl Trigger for FeeBelow {
    fn fires(&self, inputs: &[(&str, f64)]) -> bool {
        self.fees.fee(1.0, value_of(inputs, &self.price)) < self.level
    }
}

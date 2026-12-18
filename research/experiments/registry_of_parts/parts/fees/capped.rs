use super::Fees;
use crate::registry::{Parameter, Values, Way};

// A fee never more than a most. It holds the way whose fee it caps, any way of fees, itself included: the plan's own
// example of a way that holds a way (PLAN §26.2, rule 5).
pub struct Capped {
    of: Box<dyn Fees>,
    most: f64,
}

impl Way for Capped {
    const NAME: &'static str = "capped";
    const PARAMETERS: &'static [Parameter] = &[Parameter::part("of", super::concept), Parameter::nought_or_more("most", f64::INFINITY)];

    fn built(values: &Values) -> Capped {
        Capped { of: values.part("of", super::WAYS), most: values.number("most") }
    }
}

impl Fees for Capped {
    fn fee(&self, units: f64, price: f64) -> f64 {
        self.of.fee(units, price).min(self.most)
    }
}

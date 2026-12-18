// A number of units, counted in thousandths of a unit, so that every sum and difference of units is exact.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Debug)]
pub struct Thousandths(pub i64);

pub const ONE_UNIT: Thousandths = Thousandths(1_000);
pub const ONE_THOUSANDTH: Thousandths = Thousandths(1);

impl Thousandths {
    pub fn as_units(self) -> f64 {
        self.0 as f64 / 1_000.0
    }

    // A billionth of a unit is added first, so that a rounding in the last digit of `units` loses no step.
    pub fn at_most(units: f64, step: Thousandths) -> Thousandths {
        if !(units > 0.0) || !units.is_finite() {
            return Thousandths(0);
        }
        let thousandths = ((units + 1e-9) * 1_000.0).floor() as i64;
        Thousandths(thousandths - thousandths % step.0)
    }

    // None where `units` is no whole number of thousandths.
    pub fn exactly(units: f64) -> Option<Thousandths> {
        let thousandths = units * 1_000.0;
        let whole = thousandths.round();
        if thousandths.is_finite() && (thousandths - whole).abs() <= 1e-6 { Some(Thousandths(whole as i64)) } else { None }
    }

    pub fn over_whole_steps(self, step: Thousandths) -> Thousandths {
        Thousandths(self.0 % step.0)
    }

    pub fn is_whole_number_of(self, step: Thousandths) -> bool {
        self.over_whole_steps(step).0 == 0
    }

    pub fn times(self, each_unit_becomes: f64) -> Thousandths {
        Thousandths::at_most(self.as_units() * each_unit_becomes, ONE_THOUSANDTH)
    }
}

#[cfg(test)]
#[path = "../../tests/dokimos/broker/thousandths.rs"]
mod tests;

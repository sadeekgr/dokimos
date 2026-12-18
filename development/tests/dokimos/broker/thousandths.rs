use super::*;

#[test]
fn units_are_rounded_down_to_their_step_and_a_rounding_in_the_last_digit_loses_no_step() {
    assert_eq!(Thousandths::at_most(9.9999999999, ONE_UNIT), Thousandths(10_000));
    assert_eq!(Thousandths::at_most(4.5, ONE_UNIT), Thousandths(4_000));
    assert_eq!(Thousandths::at_most(4.5, ONE_THOUSANDTH), Thousandths(4_500));
    assert_eq!(Thousandths::at_most(1.0 / 3.0, ONE_THOUSANDTH), Thousandths(333));
    assert_eq!(Thousandths::at_most(-2.0, ONE_UNIT), Thousandths(0));
    assert_eq!(Thousandths::at_most(f64::NAN, ONE_UNIT), Thousandths(0));
}

#[test]
fn an_order_s_units_are_taken_exactly_or_not_at_all() {
    assert_eq!(Thousandths::exactly(2.5), Some(Thousandths(2_500)));
    assert_eq!(Thousandths::exactly(0.1 + 0.2), Some(Thousandths(300)));
    assert_eq!(Thousandths::exactly(2.0004), None);
    assert!(Thousandths(4_000).is_whole_number_of(ONE_UNIT) && !Thousandths(1_500).is_whole_number_of(ONE_UNIT));
}

// Three for two on 3 units, one for three on 10, and a stock dividend of 5% on 7.
#[test]
fn units_an_event_changes_are_rounded_down_to_a_thousandth() {
    assert_eq!(Thousandths(3_000).times(1.5), Thousandths(4_500));
    assert_eq!(Thousandths(10_000).times(1.0 / 3.0), Thousandths(3_333));
    assert_eq!(Thousandths(7_000).times(1.05), Thousandths(7_350));
}

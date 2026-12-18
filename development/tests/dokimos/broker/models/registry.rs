// Compiled as a part of broker/models/registry.rs. Two questions made up here hold what no model of the broker takes
// yet: `charge`, what a trade of some units at a price is charged, and `trigger`, whether something fires given the
// value of each input now.
use super::*;
use crate::broker::fills::Size;
use crate::broker::models::fees;
use crate::broker::models::questions::{OrderDetails, Trade, TradedUnits};
use crate::broker::models::{listed_questions, models_in_words};

trait Charge {
    fn charged(&self, units: f64, price: f64) -> f64;
}

struct ByValue {
    per_order: f64,
    percentage_of_value: f64,
}

impl Model for ByValue {
    const NAME: &'static str = "by_value";
    const SETTINGS: &'static [Setting] = &[Setting::nought_or_more("per_order", 0.0, "for each order"), Setting::percentage("percentage_of_value", 0.0, "% of the value")];

    fn built(values: &Values) -> ByValue {
        ByValue { per_order: values.number("per_order"), percentage_of_value: values.number("percentage_of_value") }
    }
}

impl Charge for ByValue {
    fn charged(&self, units: f64, price: f64) -> f64 {
        self.per_order + self.percentage_of_value / 100.0 * units * price
    }
}

// Never more than a most: it holds the model whose charge it caps, any model of `charge`, itself included.
struct Capped {
    of: Box<dyn Charge>,
    most: f64,
}

impl Model for Capped {
    const NAME: &'static str = "capped";
    const SETTINGS: &'static [Setting] = &[Setting::model("of", charge), Setting::nought_or_more("most", f64::INFINITY, "at the most")];

    fn built(values: &Values) -> Capped {
        Capped { of: values.model("of", CHARGES), most: values.number("most") }
    }
}

impl Charge for Capped {
    fn charged(&self, units: f64, price: f64) -> f64 {
        self.of.charged(units, price).min(self.most)
    }
}

fn boxed_charge<Each: Model + Charge + 'static>(values: &Values) -> Box<dyn Charge> {
    Box::new(Each::built(values))
}

const CHARGES: &[ListedModel<dyn Charge>] = &[
    ListedModel { name: ByValue::NAME, settings: ByValue::SETTINGS, needs_ticks: false, built: boxed_charge::<ByValue> },
    ListedModel { name: Capped::NAME, settings: Capped::SETTINGS, needs_ticks: false, built: boxed_charge::<Capped> },
];

fn charge() -> ListedQuestion {
    ListedQuestion::of("charge", ByValue::NAME, CHARGES)
}

trait Trigger {
    fn fires(&self, inputs: &[(&str, f64)]) -> bool;
}

fn value_of(inputs: &[(&str, f64)], name: &str) -> f64 {
    for (input, value) in inputs {
        if *input == name {
            return *value;
        }
    }
    f64::NAN
}

// Fires while an input lies above a level, or below it.
struct Threshold {
    input: String,
    above: bool,
    level: f64,
}

impl Model for Threshold {
    const NAME: &'static str = "threshold";
    const SETTINGS: &'static [Setting] = &[
        Setting::text("input", None, "trend"),
        Setting::one_of("side", "above", &["above", "below"]),
        Setting::number("level", 0.0, f64::NEG_INFINITY, f64::INFINITY, "as its level"),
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

// Fires while every trigger it holds fires.
struct AllOf {
    of: Vec<Box<dyn Trigger>>,
}

impl Model for AllOf {
    const NAME: &'static str = "all_of";
    const SETTINGS: &'static [Setting] = &[Setting::models("of", trigger)];

    fn built(values: &Values) -> AllOf {
        AllOf { of: values.models("of", TRIGGERS) }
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

// Fires while one unit at an input's price is charged less than a level: a model of one question holds a model of
// another.
struct ChargeBelow {
    charge: Box<dyn Charge>,
    price: String,
    level: f64,
}

impl Model for ChargeBelow {
    const NAME: &'static str = "charge_below";
    const SETTINGS: &'static [Setting] = &[Setting::model("charge", charge), Setting::text("price", None, "close"), Setting::nought_or_more("level", 1.0, "at the most")];

    fn built(values: &Values) -> ChargeBelow {
        ChargeBelow { charge: values.model("charge", CHARGES), price: values.text("price").to_string(), level: values.number("level") }
    }
}

impl Trigger for ChargeBelow {
    fn fires(&self, inputs: &[(&str, f64)]) -> bool {
        self.charge.charged(1.0, value_of(inputs, &self.price)) < self.level
    }
}

fn boxed_trigger<Each: Model + Trigger + 'static>(values: &Values) -> Box<dyn Trigger> {
    Box::new(Each::built(values))
}

const TRIGGERS: &[ListedModel<dyn Trigger>] = &[
    ListedModel { name: AllOf::NAME, settings: AllOf::SETTINGS, needs_ticks: false, built: boxed_trigger::<AllOf> },
    ListedModel { name: ChargeBelow::NAME, settings: ChargeBelow::SETTINGS, needs_ticks: false, built: boxed_trigger::<ChargeBelow> },
    ListedModel { name: Threshold::NAME, settings: Threshold::SETTINGS, needs_ticks: false, built: boxed_trigger::<Threshold> },
];

fn trigger() -> ListedQuestion {
    ListedQuestion::of("trigger", Threshold::NAME, TRIGGERS)
}

fn number(value: f64) -> Stated {
    Stated::Number(value)
}

fn text(value: &str) -> Stated {
    Stated::Text(value.to_string())
}

fn named(model: &str, settings: Vec<(&str, Stated)>) -> ModelStated {
    let mut stated = Vec::with_capacity(settings.len());
    for (name, value) in settings {
        stated.push((name.to_string(), value));
    }
    ModelStated { model: model.to_string(), settings: stated }
}

fn held(model: &str, settings: Vec<(&str, Stated)>) -> Stated {
    Stated::Model(named(model, settings))
}

fn in_full(question: &ListedQuestion, stated: &ModelStated) -> ModelInFull {
    model_in_full(question, &stated.model, &stated.settings).unwrap()
}

fn charge_of(stated: &ModelStated) -> Box<dyn Charge> {
    built(CHARGES, &in_full(&charge(), stated))
}

fn trigger_of(stated: &ModelStated) -> Box<dyn Trigger> {
    built(TRIGGERS, &in_full(&trigger(), stated))
}

fn refused(question: &ListedQuestion, stated: &ModelStated) -> String {
    match model_in_full(question, &stated.model, &stated.settings) {
        Ok(taken) => panic!("taken where it was to be refused: {taken:?}"),
        Err(why) => why,
    }
}

fn trade_of(units: f64, price: f64) -> TradedUnits {
    let order = OrderDetails { security: 0, number: 1, what: "market", order_type: "market", price: f64::NAN, buying: true, size: Size::Units(units), decided_at: 0, received_at: 0 };
    TradedUnits { trade: Trade { order, moment: 0, price, price_shown: price }, units }
}

// The broker's own fee model, given a dollar an order and a tenth of a percent of the value traded: its other two
// settings take their defaults, and 10 units at 100 are charged 1 + 0.001 * 1,000.
#[test]
fn a_model_of_numbers_alone_is_stated_checked_and_built_as_before() {
    let given = [("per_order", number(1.0)), ("percentage_of_value_traded", number(0.1))];
    let (in_full, by_parts) = build_model("fees", fees::DEFAULT, fees::MODELS, "by_parts", &given).unwrap();
    let every_setting_in_the_order_declared = vec![("per_order", Value::Number(1.0)), ("per_unit", Value::Number(0.0)), ("least", Value::Number(0.0)), ("percentage_of_value_traded", Value::Number(0.1))];
    assert_eq!(in_full, ModelInFull { model: "by_parts", values: every_setting_in_the_order_declared });
    assert_eq!(by_parts.fee(&trade_of(10.0, 100.0)), 1.0 + 0.001 * 10.0 * 100.0);
    let given_in_another_order = [("percentage_of_value_traded", number(0.1)), ("per_order", number(1.0))];
    assert_eq!(build_model("fees", fees::DEFAULT, fees::MODELS, "by_parts", &given_in_another_order).unwrap().0, in_full);
}

// A charge of 1% of the value, never more than 5. 10 units at 20 are worth 200: charged 2. 100 units at 20 are worth
// 2,000: 20, capped at 5. A cap of 3 on that cap: 3. A cap that names no model caps the default one, which charges
// nothing; named by its name alone, the model held takes its defaults: a cap so named has no top, and caps the default.
#[test]
fn a_model_holds_a_model_the_profile_names_and_so_on_down() {
    let one_percent = held("by_value", vec![("percentage_of_value", number(1.0))]);
    let capped_at_5 = named("capped", vec![("most", number(5.0)), ("of", one_percent)]);
    assert_eq!(charge_of(&capped_at_5).charged(10.0, 20.0), 2.0);
    assert_eq!(charge_of(&capped_at_5).charged(100.0, 20.0), 5.0);
    let a_cap_on_the_cap = named("capped", vec![("most", number(3.0)), ("of", Stated::Model(capped_at_5))]);
    assert_eq!(charge_of(&a_cap_on_the_cap).charged(100.0, 20.0), 3.0);
    let naming_no_model = named("capped", vec![("most", number(3.0))]);
    assert_eq!(in_full(&charge(), &naming_no_model).values[0], ("of", Value::Model(ModelInFull { model: "by_value", values: vec![("per_order", Value::Number(0.0)), ("percentage_of_value", Value::Number(0.0))] })));
    assert_eq!(charge_of(&naming_no_model).charged(100.0, 20.0), 0.0);
    let by_its_name_alone = named("capped", vec![("most", number(3.0)), ("of", text("by_value"))]);
    assert_eq!(in_full(&charge(), &by_its_name_alone), in_full(&charge(), &naming_no_model));
    let the_default_at_its_defaults = Value::Model(ModelInFull { model: "by_value", values: vec![("per_order", Value::Number(0.0)), ("percentage_of_value", Value::Number(0.0))] });
    let a_cap_with_no_top = Value::Model(ModelInFull { model: "capped", values: vec![("of", the_default_at_its_defaults), ("most", Value::Number(f64::INFINITY))] });
    let a_cap_by_its_name_alone = named("capped", vec![("most", number(3.0)), ("of", text("capped"))]);
    assert_eq!(in_full(&charge(), &a_cap_by_its_name_alone).values, vec![("of", a_cap_with_no_top), ("most", Value::Number(3.0))]);
}

// The trend above 1 and the curve above 0, the side left to its default. Then that, and the swing below 0.3.
#[test]
fn a_model_holds_a_list_of_models_with_texts_and_names_among_a_few() {
    let trend_above_1 = named("threshold", vec![("input", text("trend")), ("level", number(1.0))]);
    let curve_above_0 = named("threshold", vec![("input", text("curve")), ("side", text("above")), ("level", number(0.0))]);
    let both = named("all_of", vec![("of", Stated::Models(vec![trend_above_1, curve_above_0]))]);
    assert!(trigger_of(&both).fires(&[("trend", 1.2), ("curve", 0.4)]));
    assert!(!trigger_of(&both).fires(&[("trend", 1.2), ("curve", -0.1)]));
    assert!(!trigger_of(&both).fires(&[("trend", 0.9), ("curve", 0.4)]));
    let swing_below = named("threshold", vec![("input", text("swing")), ("side", text("below")), ("level", number(0.3))]);
    let all_three = named("all_of", vec![("of", Stated::Models(vec![both, swing_below]))]);
    assert!(trigger_of(&all_three).fires(&[("trend", 1.2), ("curve", 0.4), ("swing", 0.2)]));
    assert!(!trigger_of(&all_three).fires(&[("trend", 1.2), ("curve", 0.4), ("swing", 0.5)]));
    let holding_none = named("all_of", vec![]);
    assert_eq!(in_full(&trigger(), &holding_none).values, vec![("of", Value::Models(vec![]))]);
    assert!(trigger_of(&holding_none).fires(&[]));
}

// A tenth of a percent of one unit's price, below a half: 0.1 at a close of 100, 0.9 at 900.
#[test]
fn a_model_of_one_question_holds_a_model_of_another() {
    let cheap = named("charge_below", vec![("price", text("close")), ("level", number(0.5)), ("charge", held("by_value", vec![("percentage_of_value", number(0.1))]))]);
    assert!(trigger_of(&cheap).fires(&[("close", 100.0)]));
    assert!(!trigger_of(&cheap).fires(&[("close", 900.0)]));
}

#[test]
fn what_does_not_fit_is_refused_in_plain_words_at_any_depth_before_anything_is_built() {
    let (charge, trigger) = (charge(), trigger());
    assert_eq!(refused(&charge, &named("flat", vec![])), "charge has no model flat: its models are by_value and capped");
    assert_eq!(refused(&charge, &named("capped", vec![("of", held("flat", vec![]))])), "charge has no model flat: its models are by_value and capped");
    let three_deep = named("capped", vec![("of", held("capped", vec![("of", held("by_value", vec![("per_order", number(-1.0))]))]))]);
    assert_eq!(refused(&charge, &three_deep), "charge by_value: per_order is -1, and must be a number of 0 or more");
    assert_eq!(refused(&charge, &named("by_value", vec![("percentage_of_value", number(150.0))])), "charge by_value: percentage_of_value is 150, and must be a number from 0 to 100");
    assert_eq!(refused(&charge, &named("by_value", vec![("per_order", text("one"))])), "charge by_value: per_order takes a number, not the text one");
    assert_eq!(refused(&charge, &named("by_value", vec![("per_order", number(1.0)), ("per_order", number(2.0))])), "charge by_value is given its per_order twice");
    assert_eq!(refused(&charge, &named("by_value", vec![("each_order", number(1.0))])), "charge by_value has no setting each_order: its settings are per_order and percentage_of_value");
    assert_eq!(refused(&charge, &named("capped", vec![("of", number(1.0))])), "charge capped: of takes a model of charge, not the number 1");
    assert_eq!(refused(&trigger, &named("threshold", vec![("level", number(1.0))])), "trigger threshold needs its input");
    assert_eq!(refused(&trigger, &named("threshold", vec![("input", text("trend")), ("side", text("beside"))])), "trigger threshold: side is beside, and must be above or below");
    assert_eq!(refused(&trigger, &named("threshold", vec![("input", text("trend")), ("side", number(1.0))])), "trigger threshold: side takes above or below, not the number 1");
    assert_eq!(refused(&trigger, &named("threshold", vec![("input", number(3.0))])), "trigger threshold: input takes a text, not the number 3");
    assert_eq!(refused(&trigger, &named("threshold", vec![("input", held("threshold", vec![]))])), "trigger threshold: input takes a text, not the model threshold");
    assert_eq!(refused(&trigger, &named("threshold", vec![("input", text("trend")), ("level", number(f64::NAN))])), "trigger threshold: level is NaN, and must be a number");
    assert_eq!(refused(&trigger, &named("all_of", vec![("of", text("threshold"))])), "trigger all_of: of takes a list of models of trigger, not the text threshold");
    assert_eq!(refused(&trigger, &named("charge_below", vec![("price", text("close")), ("charge", Stated::Models(vec![named("by_value", vec![]), named("capped", vec![])]))])), "trigger charge_below: charge takes a model of charge, not a list of 2 models");
    let a_wrong_name_in_a_list = named("all_of", vec![("of", Stated::Models(vec![named("threshold", vec![("inputs", text("trend"))])]))]);
    assert_eq!(refused(&trigger, &a_wrong_name_in_a_list), "trigger threshold has no setting inputs: its settings are input, side and level");
    assert_eq!(refused(&trigger, &named("all_of", vec![("of", Stated::Models(vec![named("charge_below", vec![("price", text("close")), ("charge", held("capped", vec![("most", number(-5.0))]))])]))])), "charge capped: most is -5, and must be a number of 0 or more");
    let whole_ticks = listed_questions().remove(5);
    assert_eq!(refused(&whole_ticks, &named("ticks", vec![("count", number(1.5))])), "penetration ticks: count is 1.5, and must be a whole number of 0 or more");
    assert_eq!(refused(&whole_ticks, &named("ticks", vec![("count", text("one"))])), "penetration ticks: count takes a whole number, not the text one");
}

#[test]
fn each_value_of_a_model_in_full_has_a_name_of_its_own_with_those_of_the_models_it_holds_under_it() {
    let capped = named("capped", vec![("most", number(5.0)), ("of", held("by_value", vec![("per_order", number(1.0))]))]);
    let mut values = Vec::new();
    each_value_under_its_name("charge", &in_full(&charge(), &capped), &mut values);
    let by_name = [
        ("charge", Value::Text("capped".to_string())), ("charge.of", Value::Text("by_value".to_string())), ("charge.of.per_order", Value::Number(1.0)),
        ("charge.of.percentage_of_value", Value::Number(0.0)), ("charge.most", Value::Number(5.0)),
    ];
    assert_eq!(values.len(), by_name.len());
    for ((name, value), (its_name, its_value)) in values.iter().zip(&by_name) {
        assert_eq!((name.as_str(), value), (*its_name, its_value));
    }
    let both = named("all_of", vec![("of", Stated::Models(vec![named("threshold", vec![("input", text("trend"))]), named("threshold", vec![("input", text("curve")), ("side", text("below"))])]))]);
    let mut values = Vec::new();
    each_value_under_its_name("entry", &in_full(&trigger(), &both), &mut values);
    let mut names = Vec::new();
    for (name, _) in &values {
        names.push(name.as_str());
    }
    assert_eq!(names, ["entry", "entry.of.0", "entry.of.0.input", "entry.of.0.side", "entry.of.0.level", "entry.of.1", "entry.of.1.input", "entry.of.1.side", "entry.of.1.level"]);
    assert_eq!(values[7].1, Value::Text("below".to_string()));
}

#[test]
fn a_model_is_said_in_words_each_number_with_its_unit_and_the_models_it_holds_inside_it() {
    let capped = named("capped", vec![("most", number(5.0)), ("of", held("by_value", vec![("per_order", number(1.0)), ("percentage_of_value", number(0.1))]))]);
    assert_eq!(in_words(&charge(), &in_full(&charge(), &capped)), "capped: of (by_value: 1 for each order, 0.1% of the value), 5 at the most");
    let both = named("all_of", vec![("of", Stated::Models(vec![named("threshold", vec![("input", text("trend")), ("level", number(1.0))]), named("threshold", vec![("input", text("curve")), ("side", text("below"))])]))]);
    assert_eq!(in_words(&trigger(), &in_full(&trigger(), &both)), "all_of: of [(threshold: input trend, side above, 1 as its level), (threshold: input curve, side below, 0 as its level)]");
    assert_eq!(in_words(&trigger(), &in_full(&trigger(), &named("all_of", vec![]))), "all_of: of []");
    let a_part_written_for_a_percentage = (String::from("slippage"), named("by_order_kind", vec![("market_percentage_of_price", number(0.0002))]));
    let profile = [
        (String::from("fees"), named("by_parts", vec![("per_unit", number(0.005)), ("least", number(1.0)), ("percentage_of_value_traded", number(0.1))])),
        (String::from("units"), named("fractional", vec![])),
        a_part_written_for_a_percentage,
    ];
    let lines = models_in_words(&profile).unwrap();
    assert_eq!(lines.len(), 21);
    assert_eq!(lines[..6], [
        "latency fixed: 0 s", "units fractional", "fees by_parts: 0 for each order, 0.005 for each unit, 1 at the least, 0.1% of the value traded",
        "spread fixed: 0% of the price as half the spread", "slippage by_order_kind: 0.0002% of the price at the market, 0% of the price after a level", "penetration ticks: 1 times the tick",
    ]);
    assert_eq!(lines[15..], [
        "cash_interest at_the_rate: 0% a year kept by the broker",
        "margin by_percentage: 100% of what is held from its own money as a purchase is made, 100% of what is held from its own money while it is held, 0 of its own money at the least to borrow, 100% of what is short from its own money as a short sale is made, 100% of what is short from its own money while it is short, 0 of its own money at the least to sell short",
        "loan_interest at_the_rate: 0% a year added by the broker",
        "short_selling never",
        "held_and_short_together never",
        "borrow_fee nothing",
    ]);
}

// A threshold is asked at its examples, then at a level of 10 below and 10 above, for no bound is stated, and on its
// other side. A cap is asked with the default model inside it, at no cap and at a cap of nought.
#[test]
fn the_contracts_ask_a_model_at_each_number_s_lowest_and_highest_and_at_each_name_among_a_few() {
    let at_examples = vec![("input", Value::Text("trend".to_string())), ("side", Value::Text("above".to_string())), ("level", Value::Number(0.0))];
    let mut ten_below = at_examples.clone();
    ten_below[2].1 = Value::Number(-10.0);
    let mut ten_above = at_examples.clone();
    ten_above[2].1 = Value::Number(10.0);
    let mut on_its_other_side = at_examples.clone();
    on_its_other_side[1].1 = Value::Text("below".to_string());
    assert_eq!(value_sets("trigger", "threshold", Threshold::SETTINGS), vec![at_examples, on_its_other_side, ten_below, ten_above]);
    let the_default_inside = Value::Model(ModelInFull { model: "by_value", values: vec![("per_order", Value::Number(0.0)), ("percentage_of_value", Value::Number(0.0))] });
    let no_cap = vec![("of", the_default_inside.clone()), ("most", Value::Number(f64::INFINITY))];
    let a_cap_of_nought = vec![("of", the_default_inside), ("most", Value::Number(0.0))];
    assert_eq!(value_sets("charge", "capped", Capped::SETTINGS), vec![no_cap.clone(), a_cap_of_nought, no_cap]);
    for values in value_sets("charge", "capped", Capped::SETTINGS) {
        assert_eq!(built_with(&CHARGES[1], &values).charged(10.0, 20.0), 0.0);
    }
}

#[test]
#[should_panic(expected = "a model reads its setting input as a number, and declares it as Text(\"trend\")")]
fn a_model_that_reads_a_setting_as_another_kind_than_it_declares_stops() {
    let threshold = in_full(&trigger(), &named("threshold", vec![("input", text("trend"))]));
    Values { named: &threshold.values }.number("input");
}

#[test]
#[should_panic(expected = "a model asks for its setting inputs, which it does not declare")]
fn a_model_that_asks_for_a_setting_it_does_not_declare_stops() {
    let threshold = in_full(&trigger(), &named("threshold", vec![("input", text("trend"))]));
    Values { named: &threshold.values }.text("inputs");
}

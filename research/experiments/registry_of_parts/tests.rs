use crate::parts::fees;
use crate::parts::trigger;
use crate::registry::{Named, Stated, built, in_full, one_line_each};

fn number(value: f64) -> Stated {
    Stated::Number(value)
}

fn text(value: &str) -> Stated {
    Stated::Text(value.to_string())
}

fn refused(concept: &crate::registry::Concept, named: &Named) -> String {
    match in_full(concept, named) {
        Ok(taken) => panic!("taken where it was to be refused: {taken:?}"),
        Err(why) => why,
    }
}

// The broker's own way, declared and built by the product's lines, still takes its numbers and its defaults.
#[test]
fn a_way_of_numbers_alone_is_declared_and_built_as_today() {
    let stated = Named::of("by_parts", vec![("per_order", number(1.0)), ("share_of_the_trade", number(0.001))]);
    let checked = in_full(&fees::concept(), &stated).unwrap();
    assert_eq!(checked.values.len(), 4);
    let way = built(fees::WAYS, &checked);
    assert_eq!(way.fee(10.0, 100.0), 1.0 + 0.001 * 10.0 * 100.0);
}

// {"capped": {"most": 5, "of": {"by_parts": {"share_of_the_trade": 0.01}}}}: the profile names the way held as it names
// any way (PLAN §26.2, rule 5), and a way holds a way that holds a way.
#[test]
fn a_way_holds_a_way_the_profile_names_and_so_on_down() {
    let by_parts = Named::of("by_parts", vec![("share_of_the_trade", number(0.01))]);
    let capped = Named::of("capped", vec![("most", number(5.0)), ("of", Stated::Way(by_parts))]);
    let way = built(fees::WAYS, &in_full(&fees::concept(), &capped).unwrap());
    assert_eq!(way.fee(10.0, 20.0), 2.0);
    assert_eq!(way.fee(100.0, 20.0), 5.0);
    let twice = Named::of("capped", vec![("most", number(3.0)), ("of", Stated::Way(capped))]);
    assert_eq!(built(fees::WAYS, &in_full(&fees::concept(), &twice).unwrap()).fee(100.0, 20.0), 3.0);
    let with_its_default = built(fees::WAYS, &in_full(&fees::concept(), &Named::of("capped", vec![("most", number(3.0))])).unwrap());
    assert_eq!(with_its_default.fee(100.0, 20.0), 0.0);
}

// The plan's entry rule (§7.5): all_of [trend above 1.0, curve above 0.0]. A list of ways, each with a text, a choice
// and a number.
#[test]
fn a_way_holds_a_list_of_ways_with_texts_and_choices() {
    let trend = Named::of("threshold", vec![("input", text("trend")), ("level", number(1.0))]);
    let curve = Named::of("threshold", vec![("input", text("curve")), ("side", text("above")), ("level", number(0.0))]);
    let entry = Named::of("all_of", vec![("of", Stated::Ways(vec![trend, curve]))]);
    let way = built(trigger::WAYS, &in_full(&trigger::concept(), &entry).unwrap());
    assert!(way.fires(&[("trend", 1.2), ("curve", 0.4)]));
    assert!(!way.fires(&[("trend", 1.2), ("curve", -0.1)]));
    assert!(!way.fires(&[("trend", 0.9), ("curve", 0.4)]));
    let nested = Named::of("all_of", vec![("of", Stated::Ways(vec![entry, Named::of("threshold", vec![("input", text("vol")), ("side", text("below")), ("level", number(0.3))])]))]);
    let way = built(trigger::WAYS, &in_full(&trigger::concept(), &nested).unwrap());
    assert!(way.fires(&[("trend", 1.2), ("curve", 0.4), ("vol", 0.2)]));
    assert!(!way.fires(&[("trend", 1.2), ("curve", 0.4), ("vol", 0.5)]));
}

#[test]
fn a_way_of_one_concept_holds_a_way_of_another() {
    let cheap = Named::of("fee_below", vec![("price", text("close")), ("level", number(0.5)), ("fees", Stated::Way(Named::of("by_parts", vec![("share_of_the_trade", number(0.001))])))]);
    let way = built(trigger::WAYS, &in_full(&trigger::concept(), &cheap).unwrap());
    assert!(way.fires(&[("close", 100.0)]));
    assert!(!way.fires(&[("close", 900.0)]));
}

// Each refusal comes before anything is built, in plain words, also for a way held deep inside another.
#[test]
fn what_does_not_fit_is_refused_in_plain_words_at_any_depth() {
    let fees = fees::concept();
    let trigger = trigger::concept();
    let held = Named::of("capped", vec![("of", Stated::Way(Named::of("flat", vec![])))]);
    assert_eq!(refused(&fees, &held), "fees has no way flat: its ways are by_parts and capped");
    let deep = Named::of("capped", vec![("of", Stated::Way(Named::of("capped", vec![("of", Stated::Way(Named::of("by_parts", vec![("least", number(-1.0))])))])))]);
    assert_eq!(refused(&fees, &deep), "fees by_parts: least is -1, and must lie from 0 to inf");
    assert_eq!(refused(&trigger, &Named::of("threshold", vec![("level", number(1.0))])), "trigger threshold needs its input");
    assert_eq!(refused(&trigger, &Named::of("threshold", vec![("input", text("trend")), ("side", text("beside"))])), "trigger threshold: side is beside, and must be above or below");
    assert_eq!(refused(&trigger, &Named::of("threshold", vec![("input", number(3.0))])), "trigger threshold: input takes a text, not Number(3.0)");
    assert_eq!(refused(&fees, &Named::of("by_parts", vec![("per_order", text("one"))])), "fees by_parts: per_order takes a number, not Text(\"one\")");
    assert_eq!(refused(&fees, &Named::of("capped", vec![("of", number(1.0))])), "fees capped: of takes a way, not Number(1.0)");
    assert_eq!(refused(&trigger, &Named::of("all_of", vec![("of", Stated::Ways(vec![Named::of("threshold", vec![("inputs", text("trend"))])]))])), "trigger threshold has no parameter inputs");
}

// A run records every value, defaults included, each as a column of the table of runs (PLAN §8.4.3): a way held shows
// under its parameter's name.
#[test]
fn every_value_of_a_way_in_full_is_one_line_with_the_ways_it_holds_under_it() {
    let capped = Named::of("capped", vec![("most", number(5.0)), ("of", Stated::Way(Named::of("by_parts", vec![("per_order", number(1.0))])))]);
    let mut lines = Vec::new();
    one_line_each("fees", &in_full(&fees::concept(), &capped).unwrap(), &mut lines);
    let mut written = Vec::new();
    for (name, value) in &lines {
        written.push(format!("{name} = {value}"));
    }
    assert_eq!(
        written,
        ["fees = capped", "fees.of = by_parts", "fees.of.per_order = 1", "fees.of.per_unit = 0", "fees.of.least = 0", "fees.of.share_of_the_trade = 0", "fees.most = 5"]
    );
}

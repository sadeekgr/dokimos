// What a setting takes. No model of the broker takes a text, a name among a few, a model or a list of models yet.
#[allow(dead_code)]
#[derive(Clone, Copy)]
pub enum Takes {
    // Both `low` and `high` are allowed. With no default it must be given. `example` is the value the contracts ask
    // the model at. `unit` follows the number where the setting is said in words: "% of the price", "for each order".
    Number { default: Option<f64>, example: f64, low: f64, high: f64, whole: bool, unit: &'static str },
    // With no default it must be given.
    Text { default: Option<&'static str>, example: &'static str },
    OneOf { default: &'static str, among: &'static [&'static str] },
    // A model of a question, held inside this one. Left out, it is that question's default model at its defaults, so
    // a question's default model cannot hold a model of that question: its defaults would never end.
    Model { of: fn() -> ListedQuestion },
    // Left out, the list holds none.
    Models { of: fn() -> ListedQuestion },
}

pub struct Setting {
    pub name: &'static str,
    pub takes: Takes,
}

#[allow(dead_code)]
impl Setting {
    pub const fn number(name: &'static str, default: f64, low: f64, high: f64, unit: &'static str) -> Setting {
        Setting { name, takes: Takes::Number { default: Some(default), example: default, low, high, whole: false, unit } }
    }

    pub const fn whole_number(name: &'static str, default: f64, low: f64, high: f64, unit: &'static str) -> Setting {
        Setting { name, takes: Takes::Number { default: Some(default), example: default, low, high, whole: true, unit } }
    }

    pub const fn percentage(name: &'static str, default: f64, unit: &'static str) -> Setting {
        Setting::number(name, default, 0.0, 100.0, unit)
    }

    // No top: one would be a guess.
    pub const fn nought_or_more(name: &'static str, default: f64, unit: &'static str) -> Setting {
        Setting::number(name, default, 0.0, f64::INFINITY, unit)
    }

    // For a value only the order knows, such as a limit's price.
    pub const fn given(name: &'static str, example: f64, low: f64, high: f64, unit: &'static str) -> Setting {
        Setting { name, takes: Takes::Number { default: None, example, low, high, whole: false, unit } }
    }

    pub const fn text(name: &'static str, default: Option<&'static str>, example: &'static str) -> Setting {
        Setting { name, takes: Takes::Text { default, example } }
    }

    pub const fn one_of(name: &'static str, default: &'static str, among: &'static [&'static str]) -> Setting {
        Setting { name, takes: Takes::OneOf { default, among } }
    }

    pub const fn model(name: &'static str, of: fn() -> ListedQuestion) -> Setting {
        Setting { name, takes: Takes::Model { of } }
    }

    pub const fn models(name: &'static str, of: fn() -> ListedQuestion) -> Setting {
        Setting { name, takes: Takes::Models { of } }
    }
}

// A value as a profile or an order states it, not yet checked. A text also names a model that is given no setting.
#[derive(Clone, Debug, PartialEq)]
pub enum Stated {
    Number(f64),
    Text(String),
    Model(ModelStated),
    Models(Vec<ModelStated>),
}

#[derive(Clone, Debug, PartialEq)]
pub struct ModelStated {
    pub model: String,
    pub settings: Vec<(String, Stated)>,
}

// A value once checked against what its setting takes.
#[derive(Clone, Debug, PartialEq)]
pub enum Value {
    Number(f64),
    Text(String),
    Model(ModelInFull),
    Models(Vec<ModelInFull>),
}

// A model with a value for each of its settings, in the order it declares them.
#[derive(Clone, Debug, PartialEq)]
pub struct ModelInFull {
    pub model: &'static str,
    pub values: Vec<(&'static str, Value)>,
}

pub trait Model {
    const NAME: &'static str;
    const SETTINGS: &'static [Setting];
    const NEEDS_TICKS: bool = false;
    fn built(values: &Values) -> Self;
}

// Asking for a setting the model does not declare, or as another kind than it declares, is a mistake in the model.
pub struct Values<'a> {
    named: &'a [(&'static str, Value)],
}

#[allow(dead_code)]
impl Values<'_> {
    fn value(&self, name: &str) -> &Value {
        for (setting, value) in self.named {
            if *setting == name {
                return value;
            }
        }
        panic!("a model asks for its setting {name}, which it does not declare")
    }

    pub fn number(&self, name: &str) -> f64 {
        match self.value(name) {
            Value::Number(number) => *number,
            other => panic!("a model reads its setting {name} as a number, and declares it as {other:?}"),
        }
    }

    // A text, or the one name chosen among a few.
    pub fn text(&self, name: &str) -> &str {
        match self.value(name) {
            Value::Text(text) => text,
            other => panic!("a model reads its setting {name} as a text, and declares it as {other:?}"),
        }
    }

    pub fn model<Trait: ?Sized>(&self, name: &str, models: &[ListedModel<Trait>]) -> Box<Trait> {
        match self.value(name) {
            Value::Model(held) => built(models, held),
            other => panic!("a model reads its setting {name} as a model it holds, and declares it as {other:?}"),
        }
    }

    pub fn models<Trait: ?Sized>(&self, name: &str, models: &[ListedModel<Trait>]) -> Vec<Box<Trait>> {
        match self.value(name) {
            Value::Models(each) => {
                let mut held = Vec::with_capacity(each.len());
                for one in each {
                    held.push(built(models, one));
                }
                held
            }
            other => panic!("a model reads its setting {name} as the models it holds, and declares it as {other:?}"),
        }
    }
}

pub struct ListedModel<Trait: ?Sized> {
    pub name: &'static str,
    pub settings: &'static [Setting],
    pub needs_ticks: bool,
    pub built: fn(&Values) -> Box<Trait>,
}

pub fn built<Trait: ?Sized>(models: &[ListedModel<Trait>], in_full: &ModelInFull) -> Box<Trait> {
    for model in models {
        if model.name == in_full.model {
            return (model.built)(&Values { named: &in_full.values });
        }
    }
    unreachable!("no model {} is listed, and its values were checked", in_full.model)
}

pub fn built_with<Trait: ?Sized>(model: &ListedModel<Trait>, values: &[(&'static str, Value)]) -> Box<Trait> {
    (model.built)(&Values { named: values })
}

pub fn model_chosen_for<'a>(in_full: &'a [(&'static str, ModelInFull)], question: &str) -> &'a ModelInFull {
    for (its_question, chosen) in in_full {
        if *its_question == question {
            return chosen;
        }
    }
    unreachable!("models in full hold every question, and {question} is not among them")
}

pub fn it_needs_ticks<Trait: ?Sized>(models: &[ListedModel<Trait>], chosen: &ModelInFull) -> bool {
    for model in models {
        if model.name == chosen.model {
            return model.needs_ticks;
        }
    }
    false
}

// A question's name, and each of its models with its settings, the default model first.
pub struct ListedQuestion {
    pub name: &'static str,
    pub models: Vec<(&'static str, &'static [Setting])>,
}

impl ListedQuestion {
    pub fn of<Trait: ?Sized>(name: &'static str, default: &str, models: &[ListedModel<Trait>]) -> ListedQuestion {
        let mut listed = Vec::with_capacity(models.len());
        for model in models {
            if model.name == default {
                listed.push((model.name, model.settings));
            }
        }
        for model in models {
            if model.name != default {
                listed.push((model.name, model.settings));
            }
        }
        ListedQuestion { name, models: listed }
    }

    fn settings_of(&self, named: &str) -> Option<(&'static str, &'static [Setting])> {
        for (model, settings) in &self.models {
            if *model == named {
                return Some((*model, *settings));
            }
        }
        None
    }
}

fn listed(names: &[&str], last_joined_by: &str) -> String {
    match names.len() {
        0 => "none".to_string(),
        1 => names[0].to_string(),
        count => format!("{} {last_joined_by} {}", names[..count - 1].join(", "), names[count - 1]),
    }
}

pub fn names_of_the_models(question: &ListedQuestion) -> String {
    let mut names = Vec::with_capacity(question.models.len());
    for (model, _) in &question.models {
        names.push(*model);
    }
    listed(&names, "and")
}

fn names_of_the_settings(settings: &[Setting]) -> String {
    let mut names = Vec::with_capacity(settings.len());
    for setting in settings {
        names.push(setting.name);
    }
    listed(&names, "and")
}

fn range_of_a_number(low: f64, high: f64, whole: bool) -> String {
    let kind = if whole { "a whole number" } else { "a number" };
    if low == f64::NEG_INFINITY && high == f64::INFINITY {
        kind.to_string()
    } else if high == f64::INFINITY {
        format!("{kind} of {low} or more")
    } else {
        format!("{kind} from {low} to {high}")
    }
}

fn what_it_takes(takes: &Takes) -> String {
    match takes {
        Takes::Number { whole: true, .. } => "a whole number".to_string(),
        Takes::Number { .. } => "a number".to_string(),
        Takes::Text { .. } => "a text".to_string(),
        Takes::OneOf { among, .. } => listed(among, "or"),
        Takes::Model { of } => format!("a model of {}", of().name),
        Takes::Models { of } => format!("a list of models of {}", of().name),
    }
}

fn what_is_stated(stated: &Stated) -> String {
    match stated {
        Stated::Number(number) => format!("the number {number}"),
        Stated::Text(text) => format!("the text {text}"),
        Stated::Model(named) => format!("the model {}", named.model),
        Stated::Models(each) => format!("a list of {} models", each.len()),
    }
}

const NO_SETTING_GIVEN: &[(&str, Stated)] = &[];

fn checked(question: &str, model: &str, setting: &Setting, stated: &Stated) -> Result<Value, String> {
    let name = setting.name;
    match (setting.takes, stated) {
        (Takes::Number { low, high, whole, .. }, Stated::Number(number)) => {
            if low <= *number && *number <= high && (!whole || *number == number.trunc()) {
                Ok(Value::Number(*number))
            } else {
                Err(format!("{question} {model}: {name} is {number}, and must be {}", range_of_a_number(low, high, whole)))
            }
        }
        (Takes::Text { .. }, Stated::Text(text)) => Ok(Value::Text(text.clone())),
        (Takes::OneOf { among, .. }, Stated::Text(text)) => {
            if among.contains(&text.as_str()) {
                Ok(Value::Text(text.clone()))
            } else {
                Err(format!("{question} {model}: {name} is {text}, and must be {}", listed(among, "or")))
            }
        }
        (Takes::Model { of }, Stated::Text(named)) => Ok(Value::Model(model_in_full(&of(), named, NO_SETTING_GIVEN)?)),
        (Takes::Model { of }, Stated::Model(named)) => Ok(Value::Model(model_in_full(&of(), &named.model, &named.settings)?)),
        (Takes::Models { of }, Stated::Models(each)) => {
            let held_question = of();
            let mut held = Vec::with_capacity(each.len());
            for named in each {
                held.push(model_in_full(&held_question, &named.model, &named.settings)?);
            }
            Ok(Value::Models(held))
        }
        (takes, other) => Err(format!("{question} {model}: {name} takes {}, not {}", what_it_takes(&takes), what_is_stated(other))),
    }
}

fn default_of(question: &str, model: &str, setting: &Setting) -> Result<Value, String> {
    match setting.takes {
        Takes::Number { default: Some(number), .. } => Ok(Value::Number(number)),
        Takes::Text { default: Some(text), .. } => Ok(Value::Text(text.to_string())),
        Takes::Number { default: None, .. } | Takes::Text { default: None, .. } => Err(format!("{question} {model} needs its {}", setting.name)),
        Takes::OneOf { default, .. } => Ok(Value::Text(default.to_string())),
        Takes::Model { of } => {
            let held_question = of();
            let its_default = held_question.models[0].0;
            Ok(Value::Model(model_in_full(&held_question, its_default, NO_SETTING_GIVEN)?))
        }
        Takes::Models { .. } => Ok(Value::Models(Vec::new())),
    }
}

// A value for each setting, in the order the model declares them: as given, once checked, or its default.
fn values_of<Name: AsRef<str>>(question: &str, model: &str, settings: &'static [Setting], given: &[(Name, Stated)]) -> Result<Vec<(&'static str, Value)>, String> {
    for (name, _) in given {
        let name = name.as_ref();
        let mut declared = false;
        for setting in settings {
            declared = declared || setting.name == name;
        }
        if !declared && settings.is_empty() {
            return Err(format!("{question} {model} has no setting {name}: it has none"));
        }
        if !declared {
            return Err(format!("{question} {model} has no setting {name}: its settings are {}", names_of_the_settings(settings)));
        }
    }
    let mut in_full = Vec::with_capacity(settings.len());
    for setting in settings {
        let mut stated = None;
        for (name, value) in given {
            if name.as_ref() == setting.name {
                if stated.is_some() {
                    return Err(format!("{question} {model} is given its {} twice", setting.name));
                }
                stated = Some(value);
            }
        }
        let value = match stated {
            Some(stated) => checked(question, model, setting, stated)?,
            None => default_of(question, model, setting)?,
        };
        in_full.push((setting.name, value));
    }
    Ok(in_full)
}

pub fn model_in_full<Name: AsRef<str>>(question: &ListedQuestion, named: &str, given: &[(Name, Stated)]) -> Result<ModelInFull, String> {
    match question.settings_of(named) {
        Some((model, settings)) => Ok(ModelInFull { model, values: values_of(question.name, model, settings, given)? }),
        None => Err(format!("{} has no model {named}: its models are {}", question.name, names_of_the_models(question))),
    }
}

fn find_model<'a, Trait: ?Sized>(question: &'static str, default: &str, models: &'a [ListedModel<Trait>], named: &str) -> Result<&'a ListedModel<Trait>, String> {
    for model in models {
        if model.name == named {
            return Ok(model);
        }
    }
    Err(format!("{question} has no model {named}: its models are {}", names_of_the_models(&ListedQuestion::of(question, default, models))))
}

// The question is listed only where the model is refused: an order's type is built for each order and each of its
// closing orders.
pub fn build_model<Trait: ?Sized, Name: AsRef<str>>(
    question: &'static str,
    default: &str,
    models: &[ListedModel<Trait>],
    named: &str,
    given: &[(Name, Stated)],
) -> Result<(ModelInFull, Box<Trait>), String> {
    let model = find_model(question, default, models, named)?;
    let in_full = ModelInFull { model: model.name, values: values_of(question, model.name, model.settings, given)? };
    let built = (model.built)(&Values { named: &in_full.values });
    Ok((in_full, built))
}

// Each question's model in full, in the order of the questions: the one the profile names, or its default.
pub fn models_in_full_of(questions: &[ListedQuestion], profile: &[(String, ModelStated)]) -> Result<Vec<(&'static str, ModelInFull)>, String> {
    for (question_named, _) in profile {
        let mut times_named = 0;
        for (its_question, _) in profile {
            if its_question == question_named {
                times_named += 1;
            }
        }
        let mut found = false;
        for question in questions {
            found = found || question.name == question_named.as_str();
        }
        if !found {
            let mut each = Vec::with_capacity(questions.len());
            for question in questions {
                each.push(format!("{}: {}", question.name, names_of_the_models(question)));
            }
            return Err(format!("a profile names the question {question_named}, and the questions, with their models, are {}", each.join("; ")));
        }
        if times_named > 1 {
            return Err(format!("the profile names {question_named} twice"));
        }
    }
    let mut in_full = Vec::with_capacity(questions.len());
    for question in questions {
        let mut chosen = None;
        for (its_question, stated) in profile {
            if its_question.as_str() == question.name {
                chosen = Some(stated);
            }
        }
        let model = match chosen {
            Some(stated) => model_in_full(question, &stated.model, &stated.settings)?,
            None => model_in_full(question, question.models[0].0, NO_SETTING_GIVEN)?,
        };
        in_full.push((question.name, model));
    }
    Ok(in_full)
}

fn within_reach(bound: f64, example: f64) -> f64 {
    if bound.is_finite() { bound } else { bound.signum() * (example.abs() * 10.0).max(10.0) }
}

// The sets of values the contracts ask a model at: every setting at its example, then each number at its lowest and
// its highest, and each name among a few in turn. A model held is asked at its default only, and a list as none.
pub fn value_sets(question: &str, model: &str, settings: &'static [Setting]) -> Vec<Vec<(&'static str, Value)>> {
    let mut at_examples = Vec::with_capacity(settings.len());
    for setting in settings {
        let value = match setting.takes {
            Takes::Number { example, .. } => Value::Number(example),
            Takes::Text { example, .. } => Value::Text(example.to_string()),
            _ => default_of(question, model, setting).expect("a name among a few, a model held and a list of models have a default"),
        };
        at_examples.push((setting.name, value));
    }
    let mut sets = vec![at_examples.clone()];
    for (place, setting) in settings.iter().enumerate() {
        let mut others = Vec::new();
        match setting.takes {
            Takes::Number { example, low, high, .. } => {
                others.push(Value::Number(within_reach(low, example)));
                others.push(Value::Number(within_reach(high, example)));
            }
            Takes::OneOf { default, among } => {
                for name in among {
                    if *name != default {
                        others.push(Value::Text(name.to_string()));
                    }
                }
            }
            _ => {}
        }
        for value in others {
            let mut set = at_examples.clone();
            set[place].1 = value;
            sets.push(set);
        }
    }
    sets
}

fn number_with_its_unit(number: f64, unit: &str) -> String {
    if unit.starts_with('%') { format!("{number}{unit}") } else { format!("{number} {unit}") }
}

// "by_parts: 1 for each order, 0.1% of the value traded": the model, then each setting, a number with its unit.
pub fn in_words(question: &ListedQuestion, in_full: &ModelInFull) -> String {
    let (_, settings) = question.settings_of(in_full.model).expect("a model in full is one of its question's");
    let mut said = Vec::with_capacity(settings.len());
    for (setting, (name, value)) in settings.iter().zip(&in_full.values) {
        said.push(match (setting.takes, value) {
            (Takes::Number { unit, .. }, Value::Number(number)) => number_with_its_unit(*number, unit),
            (Takes::Model { of }, Value::Model(held)) => format!("{name} ({})", in_words(&of(), held)),
            (Takes::Models { of }, Value::Models(each)) => {
                let held_question = of();
                let mut held = Vec::with_capacity(each.len());
                for one in each {
                    held.push(format!("({})", in_words(&held_question, one)));
                }
                format!("{name} [{}]", held.join(", "))
            }
            (_, Value::Text(text)) => format!("{name} {text}"),
            (_, other) => unreachable!("{name} holds {other:?}, which its setting does not take"),
        });
    }
    if said.is_empty() { in_full.model.to_string() } else { format!("{}: {}", in_full.model, said.join(", ")) }
}

// Each value of a model in full under a name of its own, for a table with a column a value: the model under `under`,
// a setting under `under.setting`, a model held and its settings under that, and those of a list by their place.
#[allow(dead_code)]
pub fn each_value_under_its_name(under: &str, in_full: &ModelInFull, named: &mut Vec<(String, Value)>) {
    named.push((under.to_string(), Value::Text(in_full.model.to_string())));
    for (setting, value) in &in_full.values {
        let its_name = format!("{under}.{setting}");
        match value {
            Value::Model(held) => each_value_under_its_name(&its_name, held, named),
            Value::Models(each) => {
                for (place, held) in each.iter().enumerate() {
                    each_value_under_its_name(&format!("{its_name}.{place}"), held, named);
                }
            }
            plain => named.push((its_name, plain.clone())),
        }
    }
}

#[cfg(test)]
#[path = "../../../tests/dokimos/broker/models/registry.rs"]
mod tests;

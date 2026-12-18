// An experiment, not the product: the broker's registry (development/dokimos/broker/ways/registry.rs) on a copy, with one
// change. There a parameter takes a number and nothing else. Here it takes a number, a text, one name among a few, a way
// of a concept held inside the way, or a list of such ways. The question: does the design carry these as easily as
// numbers? What stays as it is: a concept is a trait, a way is a struct in a file of its own, found by build.rs, which
// declares its name and its parameters and builds itself from their values once they are checked.

// What a parameter takes.
#[derive(Clone, Copy)]
pub enum Takes {
    Number { default: f64, example: f64, low: f64, high: f64, whole: bool },
    // Any text, such as the name of an input. With no default it must be given.
    Text { default: Option<&'static str> },
    Choice { default: &'static str, among: &'static [&'static str] },
    // A way of a concept, held inside this way: left out, it is that concept's default way at its defaults.
    Part { of: fn() -> Concept },
    Parts { of: fn() -> Concept },
}

pub struct Parameter {
    pub name: &'static str,
    pub takes: Takes,
}

impl Parameter {
    // The four that the broker's ways use today, unchanged for whoever declares a way.
    pub const fn number(name: &'static str, default: f64, low: f64, high: f64) -> Parameter {
        Parameter { name, takes: Takes::Number { default, example: default, low, high, whole: false } }
    }

    pub const fn whole_number(name: &'static str, default: f64, low: f64, high: f64) -> Parameter {
        Parameter { name, takes: Takes::Number { default, example: default, low, high, whole: true } }
    }

    pub const fn nought_or_more(name: &'static str, default: f64) -> Parameter {
        Parameter::number(name, default, 0.0, f64::INFINITY)
    }

    pub const fn given(name: &'static str, example: f64, low: f64, high: f64) -> Parameter {
        Parameter { name, takes: Takes::Number { default: f64::NAN, example, low, high, whole: false } }
    }

    // The four that are new.
    pub const fn text(name: &'static str, default: Option<&'static str>) -> Parameter {
        Parameter { name, takes: Takes::Text { default } }
    }

    pub const fn choice(name: &'static str, default: &'static str, among: &'static [&'static str]) -> Parameter {
        Parameter { name, takes: Takes::Choice { default, among } }
    }

    pub const fn part(name: &'static str, of: fn() -> Concept) -> Parameter {
        Parameter { name, takes: Takes::Part { of } }
    }

    pub const fn parts(name: &'static str, of: fn() -> Concept) -> Parameter {
        Parameter { name, takes: Takes::Parts { of } }
    }
}

// A value as a profile or a formula states it, and as it stands once checked. Today this is f64.
#[derive(Clone, Debug, PartialEq)]
pub enum Stated {
    Number(f64),
    Text(String),
    Way(Named),
    Ways(Vec<Named>),
}

// A way by its name, with the values of the parameters it is given.
#[derive(Clone, Debug, PartialEq)]
pub struct Named {
    pub way: String,
    pub values: Vec<(String, Stated)>,
}

impl Named {
    pub fn of(way: &str, values: Vec<(&str, Stated)>) -> Named {
        let mut named = Vec::with_capacity(values.len());
        for (name, value) in values {
            named.push((name.to_string(), value));
        }
        Named { way: way.to_string(), values: named }
    }
}

pub trait Way {
    const NAME: &'static str;
    const PARAMETERS: &'static [Parameter];
    const NEEDS_TICKS: bool = false;
    fn built(values: &Values) -> Self;
}

// The values of a way's parameters, once checked: every one it declares. Asking for one it does not declare, or as
// another kind than it declares, is a mistake in the way.
pub struct Values<'a> {
    named: &'a [(String, Stated)],
}

impl Values<'_> {
    fn stated(&self, name: &str) -> &Stated {
        for (parameter, value) in self.named {
            if parameter == name {
                return value;
            }
        }
        panic!("a way asks for its parameter {name}, which it does not declare")
    }

    pub fn number(&self, name: &str) -> f64 {
        match self.stated(name) {
            Stated::Number(value) => *value,
            other => panic!("a way reads {name} as a number, and declares it as {other:?}"),
        }
    }

    pub fn text(&self, name: &str) -> &str {
        match self.stated(name) {
            Stated::Text(value) => value,
            other => panic!("a way reads {name} as text, and declares it as {other:?}"),
        }
    }

    // The way held under a name, built from the list of its concept's ways.
    pub fn part<Trait: ?Sized>(&self, name: &str, ways: &[ListedWay<Trait>]) -> Box<Trait> {
        match self.stated(name) {
            Stated::Way(named) => built(ways, named),
            other => panic!("a way reads {name} as a way it holds, and declares it as {other:?}"),
        }
    }

    pub fn parts<Trait: ?Sized>(&self, name: &str, ways: &[ListedWay<Trait>]) -> Vec<Box<Trait>> {
        match self.stated(name) {
            Stated::Ways(each) => {
                let mut held = Vec::with_capacity(each.len());
                for named in each {
                    held.push(built(ways, named));
                }
                held
            }
            other => panic!("a way reads {name} as the ways it holds, and declares it as {other:?}"),
        }
    }
}

pub struct ListedWay<Trait: ?Sized> {
    pub name: &'static str,
    pub parameters: &'static [Parameter],
    pub needs_ticks: bool,
    pub built: fn(&Values) -> Box<Trait>,
}

// A way built from its values in full.
pub fn built<Trait: ?Sized>(ways: &[ListedWay<Trait>], in_full: &Named) -> Box<Trait> {
    for way in ways {
        if way.name == in_full.way {
            return (way.built)(&Values { named: &in_full.values });
        }
    }
    unreachable!("no way {}, and the values were checked", in_full.way)
}

// A concept as values are checked against it: its name, and each way's name and parameters, its default first.
pub struct Concept {
    pub name: &'static str,
    ways: Vec<(&'static str, &'static [Parameter])>,
}

impl Concept {
    pub fn of<Trait: ?Sized>(name: &'static str, default: &str, ways: &[ListedWay<Trait>]) -> Concept {
        let mut listed = Vec::with_capacity(ways.len());
        for way in ways {
            if way.name == default {
                listed.push((way.name, way.parameters));
            }
        }
        for way in ways {
            if way.name != default {
                listed.push((way.name, way.parameters));
            }
        }
        Concept { name, ways: listed }
    }
}

fn listed(names: &[&str]) -> String {
    match names.len() {
        0 => "none".to_string(),
        1 => names[0].to_string(),
        count => format!("{} and {}", names[..count - 1].join(", "), names[count - 1]),
    }
}

fn names_of_the_ways(concept: &Concept) -> String {
    let mut names = Vec::with_capacity(concept.ways.len());
    for (way, _) in &concept.ways {
        names.push(*way);
    }
    listed(&names)
}

// One value against what its parameter takes, refused in plain words where it does not fit. A way held is checked
// against its own concept, and so on down.
fn checked(concept: &str, way: &str, parameter: &Parameter, stated: &Stated) -> Result<Stated, String> {
    let name = parameter.name;
    match (parameter.takes, stated) {
        (Takes::Number { low, high, whole, .. }, Stated::Number(value)) => {
            if low <= *value && *value <= high && (!whole || *value == value.trunc()) {
                Ok(Stated::Number(*value))
            } else {
                Err(format!("{concept} {way}: {name} is {value}, and must lie from {low} to {high}"))
            }
        }
        (Takes::Text { .. }, Stated::Text(text)) => Ok(Stated::Text(text.clone())),
        (Takes::Choice { among, .. }, Stated::Text(text)) => {
            if among.contains(&text.as_str()) {
                Ok(Stated::Text(text.clone()))
            } else {
                Err(format!("{concept} {way}: {name} is {text}, and must be {}", listed(among).replace(" and ", " or ")))
            }
        }
        (Takes::Part { of }, Stated::Way(named)) => Ok(Stated::Way(in_full(&of(), named)?)),
        (Takes::Parts { of }, Stated::Ways(each)) => {
            let held_concept = of();
            let mut held = Vec::with_capacity(each.len());
            for named in each {
                held.push(in_full(&held_concept, named)?);
            }
            Ok(Stated::Ways(held))
        }
        (takes, other) => {
            let wanted = match takes {
                Takes::Number { .. } => "a number",
                Takes::Text { .. } => "a text",
                Takes::Choice { .. } => "one of its names",
                Takes::Part { .. } => "a way",
                Takes::Parts { .. } => "a list of ways",
            };
            Err(format!("{concept} {way}: {name} takes {wanted}, not {other:?}"))
        }
    }
}

// What a parameter left out takes, or a refusal where it must be given.
fn default_of(concept: &str, way: &str, parameter: &Parameter) -> Result<Stated, String> {
    match parameter.takes {
        Takes::Number { default, .. } if default.is_nan() => Err(format!("{concept} {way} needs its {}", parameter.name)),
        Takes::Number { default, .. } => Ok(Stated::Number(default)),
        Takes::Text { default: None } => Err(format!("{concept} {way} needs its {}", parameter.name)),
        Takes::Text { default: Some(text) } => Ok(Stated::Text(text.to_string())),
        Takes::Choice { default, .. } => Ok(Stated::Text(default.to_string())),
        Takes::Part { of } => {
            let held_concept = of();
            let its_default = held_concept.ways[0].0;
            Ok(Stated::Way(in_full(&held_concept, &Named { way: its_default.to_string(), values: Vec::new() })?))
        }
        Takes::Parts { .. } => Ok(Stated::Ways(Vec::new())),
    }
}

// A way of a concept with every parameter's value, in the order the way declares them: each as given, once checked, or
// at its default. Refused, in plain words, where the concept has no such way, the way no such parameter, a parameter is
// given twice, or a value does not fit.
pub fn in_full(concept: &Concept, named: &Named) -> Result<Named, String> {
    let mut found = None;
    for (way, parameters) in &concept.ways {
        if *way == named.way {
            found = Some((*way, *parameters));
        }
    }
    let (way, parameters) = match found {
        Some(found) => found,
        None => return Err(format!("{} has no way {}: its ways are {}", concept.name, named.way, names_of_the_ways(concept))),
    };
    let mut values: Vec<Option<Stated>> = vec![None; parameters.len()];
    for (name, stated) in &named.values {
        let mut place = None;
        for (number, parameter) in parameters.iter().enumerate() {
            if parameter.name == name {
                place = Some(number);
            }
        }
        let place = match place {
            Some(place) => place,
            None => return Err(format!("{} {way} has no parameter {name}", concept.name)),
        };
        if values[place].is_some() {
            return Err(format!("{} {way} is given its {name} twice", concept.name));
        }
        values[place] = Some(checked(concept.name, way, &parameters[place], stated)?);
    }
    let mut every = Vec::with_capacity(parameters.len());
    for (parameter, value) in parameters.iter().zip(values) {
        let value = match value {
            Some(value) => value,
            None => default_of(concept.name, way, parameter)?,
        };
        every.push((parameter.name.to_string(), value));
    }
    Ok(Named { way: way.to_string(), values: every })
}

// Every value of a way in full as one line each, for a table with a column for each setting: a way held shows under its
// parameter's name, and its own values under that.
pub fn one_line_each(under: &str, in_full: &Named, lines: &mut Vec<(String, String)>) {
    lines.push((under.to_string(), in_full.way.clone()));
    for (name, value) in &in_full.values {
        let its_name = format!("{under}.{name}");
        match value {
            Stated::Number(number) => lines.push((its_name, number.to_string())),
            Stated::Text(text) => lines.push((its_name, text.clone())),
            Stated::Way(held) => one_line_each(&its_name, held, lines),
            Stated::Ways(each) => {
                for (place, held) in each.iter().enumerate() {
                    one_line_each(&format!("{its_name}.{place}"), held, lines);
                }
            }
        }
    }
}

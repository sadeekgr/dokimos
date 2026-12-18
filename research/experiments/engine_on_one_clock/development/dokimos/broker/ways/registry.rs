// What every way of the broker shares, whatever its concept (broker/ways/mod.rs): it declares its name and its
// parameters, and it builds itself from the values of its parameters once a profile is checked. Here a profile is
// checked against the concepts and their ways, and every way is listed with its parameters, from what the ways declare.

// A profile's ways: for each concept it names, a way and the values of the parameters it names.
pub type ProfileWays = Vec<(String, String, Vec<(String, f64)>)>;

// A parameter of a way: its name, its default (no number where it has none and must be given), a value the contracts ask
// the way at, the lowest and the highest value that make sense (both taken), and whether it is a whole number. A way
// declares each through one of the functions below.
pub struct Parameter {
    name: &'static str,
    default: f64,
    example: f64,
    low: f64,
    high: f64,
    whole: bool,
}

impl Parameter {
    // A number from the lowest value to the highest, which is infinite where no top is assumed.
    pub const fn number(name: &'static str, default: f64, low: f64, high: f64) -> Parameter {
        Parameter { name, default, example: default, low, high, whole: false }
    }

    pub const fn whole_number(name: &'static str, default: f64, low: f64, high: f64) -> Parameter {
        Parameter { name, default, example: default, low, high, whole: true }
    }

    // Nought or more, with no top assumed (a top would be a guess).
    pub const fn nought_or_more(name: &'static str, default: f64) -> Parameter {
        Parameter::number(name, default, 0.0, f64::INFINITY)
    }

    // A number that must be given, with no default, such as a limit's price, which only the order knows; the contracts
    // ask the way at the example.
    pub const fn given(name: &'static str, example: f64, low: f64, high: f64) -> Parameter {
        Parameter { name, default: f64::NAN, example, low, high, whole: false }
    }
}

// What a way of any concept declares and does: its name, its parameters, and how it is built from their values once a
// profile is checked. It is then asked through its concept's trait.
pub trait Way {
    const NAME: &'static str;
    const PARAMETERS: &'static [Parameter];
    // Whether it needs the dataset's tick sizes, the price increment of its trading (§26.2, rule 7).
    const NEEDS_TICKS: bool = false;
    fn built(values: &Values) -> Self;
}

// The values of a way's parameters, once they are checked: each one the way declares, as the profile or the order gives
// it or at its default.
pub struct Values<'a> {
    named: &'a [(&'a str, f64)],
}

impl Values<'_> {
    // Asking for a parameter the way does not declare is a mistake in the way.
    pub fn number(&self, name: &str) -> f64 {
        for (parameter, value) in self.named {
            if *parameter == name {
                return *value;
            }
        }
        panic!("a way asks for its parameter {name}, which it does not declare")
    }
}

// A way as its concept lists it: its name, its parameters, and how it is built as the concept's trait object. Each
// concept's list is written by build.rs, from the files in the concept's folder.
pub struct ListedWay<Trait: ?Sized> {
    pub name: &'static str,
    pub parameters: &'static [Parameter],
    pub needs_ticks: bool,
    pub built: fn(&Values) -> Box<Trait>,
}

// Values named as a way reads them, from values named by owned text.
fn named_by_str(values: &[(String, f64)]) -> Vec<(&str, f64)> {
    let mut named = Vec::with_capacity(values.len());
    for (name, value) in values {
        named.push((name.as_str(), *value));
    }
    named
}

// The way a profile's ways in full choose for a concept, built from its values.
pub fn way_chosen<Trait: ?Sized>(ways: &[ListedWay<Trait>], chosen: &(String, String, Vec<(String, f64)>)) -> Box<Trait> {
    for way in ways {
        if way.name == chosen.1 {
            return (way.built)(&Values { named: &named_by_str(&chosen.2) });
        }
    }
    unreachable!("{} has no way {}, and the profile was checked", chosen.0, chosen.1)
}

// What a profile's ways in full choose for a concept: its way and the values of its parameters. Ways in full hold every
// concept.
pub fn way_chosen_for<'a>(in_full: &'a [(String, String, Vec<(String, f64)>)], concept: &str) -> &'a (String, String, Vec<(String, f64)>) {
    for chosen in in_full {
        if chosen.0 == concept {
            return chosen;
        }
    }
    unreachable!("ways in full hold every concept, and {concept} is not among them")
}

// Whether the way a profile's ways in full choose for a concept needs the dataset's tick sizes.
pub fn it_needs_ticks<Trait: ?Sized>(ways: &[ListedWay<Trait>], chosen: &(String, String, Vec<(String, f64)>)) -> bool {
    for way in ways {
        if way.name == chosen.1 {
            return way.needs_ticks;
        }
    }
    false
}

// A way built from values given straight, as its contract is checked (contracts.rs).
pub fn built_with<Trait: ?Sized>(way: &ListedWay<Trait>, values: &[(&str, f64)]) -> Box<Trait> {
    (way.built)(&Values { named: values })
}

// The sets of values a way's contract is checked at: every parameter at its example, its default where it has one, then
// each in turn at its lowest and at a high value, its highest where it has one, else ten times its example or ten.
pub fn value_sets(parameters: &[Parameter]) -> Vec<Vec<(&'static str, f64)>> {
    let mut at_defaults = Vec::with_capacity(parameters.len());
    for parameter in parameters {
        at_defaults.push((parameter.name, parameter.example));
    }
    let mut sets = vec![at_defaults.clone()];
    for (place, parameter) in parameters.iter().enumerate() {
        let high = if parameter.high.is_finite() { parameter.high } else { (parameter.example.abs() * 10.0).max(10.0) };
        for value in [parameter.low, high] {
            let mut set = at_defaults.clone();
            set[place].1 = value;
            sets.push(set);
        }
    }
    sets
}

// A concept as a profile is checked against: its name, and the name and the parameters of each of its ways, its default
// first and then the others in the order its list gives them.
pub struct Concept {
    name: &'static str,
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

// "a, b and c", for a message.
fn listed(names: &[&str]) -> String {
    match names.len() {
        0 => "none".to_string(),
        1 => names[0].to_string(),
        count => format!("{} and {}", names[..count - 1].join(", "), names[count - 1]),
    }
}

pub fn names_of_the_ways(concept: &Concept) -> String {
    let mut names = Vec::with_capacity(concept.ways.len());
    for (way, _) in &concept.ways {
        names.push(*way);
    }
    listed(&names)
}

fn names_of_the_parameters(parameters: &[Parameter]) -> String {
    let mut names = Vec::with_capacity(parameters.len());
    for parameter in parameters {
        names.push(parameter.name);
    }
    listed(&names)
}

// The values a parameter may take, in words.
fn its_domain(parameter: &Parameter) -> String {
    let kind = if parameter.whole { "a whole number" } else { "a number" };
    if parameter.high == f64::INFINITY {
        format!("{kind} of {} or more", parameter.low)
    } else {
        format!("{kind} from {} to {}", parameter.low, parameter.high)
    }
}

fn it_lies_in_its_domain(parameter: &Parameter, value: f64) -> bool {
    parameter.low <= value && value <= parameter.high && (!parameter.whole || value == value.trunc())
}

// The values of a way's parameters, in the order the way declares them: each as the profile gives it, or its default. One
// with no default must be given.
fn values_of<Name: AsRef<str>>(concept: &str, way: &str, parameters: &[Parameter], given: &[(Name, f64)]) -> Result<Vec<(&'static str, f64)>, String> {
    let mut values: Vec<Option<f64>> = vec![None; parameters.len()];
    for (name, value) in given {
        let name = name.as_ref();
        let mut found = None;
        for (place, parameter) in parameters.iter().enumerate() {
            if parameter.name == name {
                found = Some(place);
            }
        }
        let place = match found {
            Some(place) => place,
            None if parameters.is_empty() => return Err(format!("{concept} {way} has no parameter {name}: it has none")),
            None => return Err(format!("{concept} {way} has no parameter {name}: its parameters are {}", names_of_the_parameters(parameters))),
        };
        if values[place].is_some() {
            return Err(format!("the profile gives {concept} {way} its {name} twice"));
        }
        let parameter = &parameters[place];
        if !it_lies_in_its_domain(parameter, *value) {
            return Err(format!("{concept} {way}: {name} is {value}, and must be {}", its_domain(parameter)));
        }
        values[place] = Some(*value);
    }
    let mut in_full = Vec::with_capacity(values.len());
    for (parameter, value) in parameters.iter().zip(values) {
        match value {
            Some(value) => in_full.push((parameter.name, value)),
            None if parameter.default.is_nan() => return Err(format!("{concept} {way} needs its {}", parameter.name)),
            None => in_full.push((parameter.name, parameter.default)),
        }
    }
    Ok(in_full)
}

// Whether values give every parameter of a way, in the order it declares them, each in its domain: then they are its
// values in full as they stand.
fn they_are_in_full(parameters: &[Parameter], given: &[(&str, f64)]) -> bool {
    if given.len() != parameters.len() {
        return false;
    }
    for (parameter, (name, value)) in parameters.iter().zip(given) {
        if parameter.name != *name || !it_lies_in_its_domain(parameter, *value) {
            return false;
        }
    }
    true
}

// The way of a concept a name chooses, refused where the concept has none by that name, naming its ways, the default
// first.
fn find_way<'a, Trait: ?Sized>(concept: &'static str, default: &str, ways: &'a [ListedWay<Trait>], named: &str) -> Result<&'a ListedWay<Trait>, String> {
    for way in ways {
        if way.name == named {
            return Ok(way);
        }
    }
    let listed_by_concept = Concept::of(concept, default, ways);
    Err(format!("{concept} has no way {named}: its ways are {}", names_of_the_ways(&listed_by_concept)))
}

// One way of a concept, chosen by its name with the values of its parameters, checked as a profile's ways are: its name
// and the way built. Values that give every parameter in order, each in its domain, are taken as they stand, with no
// copy: an order's type is built so, once for each order and each of its exits.
pub fn build_way<Trait: ?Sized>(
    concept: &'static str,
    default: &str,
    ways: &[ListedWay<Trait>],
    named: &str,
    given: &[(&str, f64)],
) -> Result<(&'static str, Box<Trait>), String> {
    let way = find_way(concept, default, ways, named)?;
    if they_are_in_full(way.parameters, given) {
        return Ok((way.name, (way.built)(&Values { named: given })));
    }
    let values = values_of(concept, way.name, way.parameters, given)?;
    Ok((way.name, (way.built)(&Values { named: &values })))
}

// The value of each parameter of a way of a concept chosen by its name, checked as build_way checks them.
pub fn values_in_full<Trait: ?Sized>(concept: &'static str, default: &str, ways: &[ListedWay<Trait>], named: &str, given: &[(&str, f64)]) -> Result<Vec<(&'static str, f64)>, String> {
    let way = find_way(concept, default, ways, named)?;
    values_of(concept, way.name, way.parameters, given)
}

// A profile's ways in full, once checked: every concept in the order given, with its way and every parameter's value. A concept
// the profile leaves out takes its default way, and a parameter it leaves out its default. It refuses, in plain words, a
// concept or a way that does not exist, saying which do; a parameter its way does not have; a value outside its
// domain; and a concept or a parameter given twice.
pub fn ways_in_full_of(concepts: &[Concept], profile: &[(String, String, Vec<(String, f64)>)]) -> Result<ProfileWays, String> {
    let mut chosen: Vec<Option<(usize, Vec<(&'static str, f64)>)>> = vec![None; concepts.len()];
    for (concept_named, way_named, given) in profile {
        let mut found = None;
        for (place, concept) in concepts.iter().enumerate() {
            if concept.name == concept_named.as_str() {
                found = Some(place);
            }
        }
        let place = match found {
            Some(place) => place,
            None => {
                let mut each = Vec::with_capacity(concepts.len());
                for concept in concepts {
                    each.push(format!("{}: {}", concept.name, names_of_the_ways(concept)));
                }
                return Err(format!("a profile names the concept {concept_named}, and the concepts, with their ways, are {}", each.join("; ")));
            }
        };
        let concept = &concepts[place];
        if chosen[place].is_some() {
            return Err(format!("the profile names {} twice", concept.name));
        }
        let mut way_found = None;
        for (way_place, (way, _)) in concept.ways.iter().enumerate() {
            if *way == way_named.as_str() {
                way_found = Some(way_place);
            }
        }
        let way_place = match way_found {
            Some(way_place) => way_place,
            None => return Err(format!("{} has no way {way_named}: its ways are {}", concept.name, names_of_the_ways(concept))),
        };
        let (way, parameters) = concept.ways[way_place];
        chosen[place] = Some((way_place, values_of(concept.name, way, parameters, given)?));
    }
    let mut in_full = Vec::with_capacity(concepts.len());
    for (concept, its_choice) in concepts.iter().zip(chosen) {
        let (way_place, values) = match its_choice {
            Some(choice) => choice,
            None => (0, values_of::<&str>(concept.name, concept.ways[0].0, concept.ways[0].1, &[])?),
        };
        let mut named = Vec::with_capacity(values.len());
        for (name, value) in values {
            named.push((name.to_string(), value));
        }
        in_full.push((concept.name.to_string(), concept.ways[way_place].0.to_string(), named));
    }
    Ok(in_full)
}

// Every concept, each way of it, and each way's parameters: name, default, lowest, highest, whether a whole number.
pub type EveryWay = Vec<(String, Vec<(String, Vec<(String, f64, f64, f64, bool)>)>)>;

pub fn every_way(concepts: &[Concept]) -> EveryWay {
    let mut every = Vec::with_capacity(concepts.len());
    for concept in concepts {
        let mut ways = Vec::with_capacity(concept.ways.len());
        for (way, parameters) in &concept.ways {
            let mut listed = Vec::with_capacity(parameters.len());
            for parameter in *parameters {
                listed.push((parameter.name.to_string(), parameter.default, parameter.low, parameter.high, parameter.whole));
            }
            ways.push((way.to_string(), listed));
        }
        every.push((concept.name.to_string(), ways));
    }
    every
}

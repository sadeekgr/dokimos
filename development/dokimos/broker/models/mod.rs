pub mod questions;
mod contracts;
mod registry;

pub use registry::{ListedModel, ListedQuestion, Model, ModelInFull, ModelStated, Setting, Stated, Takes, Value, Values};
use contracts::WhatAModelWasAsked;
use registry::{build_model, built, in_words, it_needs_ticks, model_chosen_for, names_of_the_models};

macro_rules! broker_s_questions {
    ($($question:ident: $its_trait:ident),* $(,)?) => {
        $(mod $question;)*

        pub fn listed_questions() -> Vec<ListedQuestion> {
            vec![$(ListedQuestion::of(stringify!($question), $question::DEFAULT, $question::MODELS)),*]
        }

        pub struct BrokerModels {
            $(pub $question: Box<dyn $question::$its_trait>,)*
            ticks: Vec<(f64, f64)>,
            needs_ticks: bool,
        }

        impl BrokerModels {
            // `ticks`: (lowest price of a band, its tick), the bands rising.
            pub fn from_profile(profile: &[(String, ModelStated)], ticks: Vec<(f64, f64)>) -> Result<BrokerModels, String> {
                let in_full = models_in_full_of(profile)?;
                let needs_ticks = it_needs_ticks(penetration::MODELS, model_chosen_for(&in_full, "penetration"));
                Ok(BrokerModels { $($question: built($question::MODELS, model_chosen_for(&in_full, stringify!($question))),)* ticks, needs_ticks })
            }
        }

        pub fn every_model_asked() -> Vec<WhatAModelWasAsked> {
            let mut told = Vec::new();
            $(contracts::every_model_of(stringify!($question), $question::MODELS, contracts::$question, &mut told);)*
            contracts::every_model_of("order_type", order_type::MODELS, contracts::order_type, &mut told);
            told
        }
    };
}

// Order type is chosen by each order, not by the profile, so it is not in the list below.
mod order_type;
pub use order_type::OrderType;

pub struct NamedOrderType {
    pub name: &'static str,
    pub model: Box<dyn OrderType>,
}

pub fn build_order_type_in_full<Name: AsRef<str>>(named: &str, given: &[(Name, Stated)]) -> Result<(NamedOrderType, ModelInFull), String> {
    let (in_full, model) = build_model("order_type", order_type::DEFAULT, order_type::MODELS, named, given)?;
    Ok((NamedOrderType { name: in_full.model, model }, in_full))
}

pub fn build_order_type<Name: AsRef<str>>(named: &str, given: &[(Name, Stated)]) -> Result<NamedOrderType, String> {
    let (its_type, _) = build_order_type_in_full(named, given)?;
    Ok(its_type)
}

pub fn question_of_order_types() -> ListedQuestion {
    ListedQuestion::of("order_type", order_type::DEFAULT, order_type::MODELS)
}

pub fn order_type_named(named: &str) -> Result<&'static str, String> {
    for model in order_type::MODELS {
        if model.name == named {
            return Ok(model.name);
        }
    }
    Err(format!("the order types are {}, not {named:?}", names_of_the_models(&question_of_order_types())))
}

broker_s_questions! {
    latency: Latency,
    units: Units,
    fees: Fees,
    spread: Spread,
    slippage: Slippage,
    penetration: Penetration,
    fill_probability: FillProbability,
    resolver: Resolver,
    data_delay: DataDelay,
    settlement: Settlement,
    not_enough_cash: NotEnoughCash,
    orders_when_units_change: OrdersWhenUnitsChange,
    event_cash: EventCash,
    fractions_after_events: FractionsAfterEvents,
    exits_with_no_payout: ExitsWithNoPayout,
    cash_interest: CashInterest,
    margin: Margin,
    loan_interest: LoanInterest,
    short_selling: ShortSelling,
    held_and_short_together: HeldAndShortTogether,
    borrow_fee: BorrowFee,
}

pub fn models_in_full_of(profile: &[(String, ModelStated)]) -> Result<Vec<(&'static str, ModelInFull)>, String> {
    registry::models_in_full_of(&listed_questions(), profile)
}

// One line for each question: "fees by_parts: 1 for each order, 0.1% of the value traded".
pub fn models_in_words(profile: &[(String, ModelStated)]) -> Result<Vec<String>, String> {
    let questions = listed_questions();
    let mut lines = Vec::with_capacity(questions.len());
    for (question, (_, in_full)) in questions.iter().zip(models_in_full_of(profile)?) {
        lines.push(format!("{} {}", question.name, in_words(question, &in_full)));
    }
    Ok(lines)
}

pub fn data_delays(profile: &[(String, ModelStated)], datasets: &[String]) -> Result<Vec<i64>, String> {
    let models = BrokerModels::from_profile(profile, Vec::new())?;
    let mut delays = Vec::with_capacity(datasets.len());
    for name in datasets {
        delays.push(models.data_delay.delay_of(&questions::DatasetRead { name }));
    }
    Ok(delays)
}

impl BrokerModels {
    pub fn tick_at(&self, price: f64) -> f64 {
        let mut tick = f64::NAN;
        for (lowest, its_tick) in &self.ticks {
            if price >= *lowest {
                tick = *its_tick;
            }
        }
        tick
    }

    pub fn lacks_the_ticks_it_needs(&self) -> bool {
        self.needs_ticks && self.ticks.is_empty()
    }
}

// The broker's ways: the parts of the broker that can be modelled in more than one way (§26). Each concept is a
// question the engine asks, with one request that holds what the engine knows at that moment (questions.rs):
//
//   latency                   when the broker has an order
//   units                     how many units trade of those wanted
//   fees                      what a fill is charged, given its units and price
//   spread                    half the spread, as a share of the price
//   slippage                  what the market costs beyond the spread, as a share of the price
//   penetration               how far, in price, the price must go through a limit to fill
//   fill_probability          whether a limit the bar reaches inside it fills there
//   resolver                  the outcome taken where a bar cannot tell which exit came first
//   data_delay                how late the strategy sees each dataset it reads
//   settlement                from what moment the cash of a sale can buy
//   not_enough_cash           what an order trades whose cash cannot pay all it wants
//   orders_when_units_change  whether an order waiting as its security's units change is kept
//   event_cash                the moment the cash an event pays reaches the account
//   fractions_after_events    whether a fraction of a unit an event leaves is kept
//   exits_with_no_payout      whether a holding whose share leaves with no payout stops the run
//   cash_interest             the rate the broker pays on cash, given the rate in effect
//   order_type                the level an order waits for, and whether it trades at the market: chosen by each order
//
// One struct, BrokerWays, holds the way chosen for each, built from a profile, and the engine asks each through its
// concept: `ways.latency.received_at(...)`. It never names a way. What the plan fixes stays in the engine: the time
// rule and the fill rule's moments and prices; rules A to C; that a limit pays neither spread nor slippage; finer bars
// before the resolver; sales before purchases; the account and every corporate action; and which session types each
// order type fills in, a setting of the profile.
//
// A profile is data: for each concept, the name of a way and the values of its parameters. A concept it leaves out
// takes its default way, and a parameter left out its default. The profile is checked before anything is replayed.
//
// Asking never changes a way. Only the fees' fee_charged may: it is called once for each real fill, never for a quote,
// so a way of fees may keep a state, such as this month's volume, that no quote touches.
//
// Each concept is a trait, in the mod.rs of its folder here, with a method for its question; where most of its ways
// answer alike, the method has a default. Each way is a struct in a file of its own in its concept's folder, named
// after the way, its parameters its fields: it declares its name and its parameters, builds itself from their values
// (registry.rs), and implements its concept's trait. build.rs finds the files and lists the ways. The concepts' modules
// are private to this one, so nothing outside it can name a way.

pub mod questions;
mod contracts;
mod registry;

pub use registry::{Parameter, ListedWay, EveryWay, ProfileWays, Values, Way};
use contracts::WhatAWayWasAsked;
use registry::{Concept, it_needs_ticks, names_of_the_ways, values_in_full, build_way, way_chosen, way_chosen_for};

// The concepts, listed once: each line gives a concept's folder here and the trait its ways answer through, and from
// the list come the concepts' modules, the concepts a profile is checked against (in the order of a profile's ways in
// full, §26.1), the fields of BrokerWays, and the asking of every way its concept's contract (contracts.rs, a function
// named after the concept). A new concept is its folder, its question in questions.rs, its contract, and one line in
// the list.
macro_rules! broker_s_concepts {
    ($($concept:ident: $its_trait:ident),* $(,)?) => {
        $(mod $concept;)*

        fn concepts() -> Vec<Concept> {
            vec![$(Concept::of(stringify!($concept), $concept::DEFAULT, $concept::WAYS)),*]
        }

        // The way chosen for each concept, held as its concept's trait: whoever asks never knows which way it holds.
        pub struct BrokerWays {
            $(pub $concept: Box<dyn $concept::$its_trait>,)*
            ticks: Vec<(f64, f64)>,
            needs_ticks: bool,
        }

        impl BrokerWays {
            // The ways a profile names, with the dataset's tick sizes: (the lowest price of a band, the tick in it), the
            // bands rising, a price taking the tick of the last band at or below it. None are given where the dataset
            // states none.
            pub fn from_profile(profile: &[(String, String, Vec<(String, f64)>)], ticks: Vec<(f64, f64)>) -> Result<BrokerWays, String> {
                let in_full = ways_in_full_of(profile)?;
                let needs_ticks = it_needs_ticks(penetration::WAYS, way_chosen_for(&in_full, "penetration"));
                Ok(BrokerWays { $($concept: way_chosen($concept::WAYS, way_chosen_for(&in_full, stringify!($concept))),)* ticks, needs_ticks })
            }
        }

        // Every way of every concept, asked its concept's contract (§26.2, rule 4), order type's too.
        pub fn every_way_asked() -> Vec<WhatAWayWasAsked> {
            let mut told = Vec::new();
            $(contracts::every_way_of(stringify!($concept), $concept::WAYS, contracts::$concept, &mut told);)*
            contracts::every_way_of("order_type", order_type::WAYS, contracts::order_type, &mut told);
            told
        }
    };
}

// Order type is a concept of the broker's ways that each order chooses, not the profile (§26.2, rule 8): it is not in
// the list above, and an order names its type's way and the values of its parameters as a profile names a way.
mod order_type;
pub use order_type::OrderType;

// An order's type, as an order holds it: the name of its way, and the way, built from the order's own values.
pub struct NamedOrderType {
    pub name: &'static str,
    pub way: Box<dyn OrderType>,
}

// An order's type, by the name of its way and the values of its parameters, refused in plain words where the way or a
// parameter does not exist, a value lies outside its range or one that must be given is not.
pub fn build_order_type(named: &str, given: &[(&str, f64)]) -> Result<NamedOrderType, String> {
    let (name, way) = build_way("order_type", order_type::DEFAULT, order_type::WAYS, named, given)?;
    Ok(NamedOrderType { name, way })
}

// An order's type, with the value of each of its parameters, the defaults included.
pub fn build_order_type_in_full(named: &str, given: &[(&str, f64)]) -> Result<(NamedOrderType, Vec<(&'static str, f64)>), String> {
    let values = values_in_full("order_type", order_type::DEFAULT, order_type::WAYS, named, given)?;
    Ok((build_order_type(named, given)?, values))
}

// The name of the order type a profile names, refused in plain words where there is none by that name.
pub fn order_type_named(named: &str) -> Result<&'static str, String> {
    for way in order_type::WAYS {
        if way.name == named {
            return Ok(way.name);
        }
    }
    Err(format!("the order types are {}, not {named:?}", names_of_the_ways(&Concept::of("order_type", order_type::DEFAULT, order_type::WAYS))))
}

// The type of an order a share of the account makes: at the market, which takes no parameter.
pub fn at_the_market() -> NamedOrderType {
    match build_order_type(order_type::DEFAULT, &[]) {
        Ok(at_the_market) => at_the_market,
        Err(refused) => unreachable!("the default order type takes no parameter: {refused}"),
    }
}

// Every way of order type with its parameters, the default first: the types an order may name.
pub fn order_types() -> Vec<(String, Vec<(String, f64, f64, f64, bool)>)> {
    let mut each = registry::every_way(&[Concept::of("order_type", order_type::DEFAULT, order_type::WAYS)]);
    each.remove(0).1
}

broker_s_concepts! {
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
}

// A profile's ways in full, once checked: every concept in the order above, with its way and every parameter's value.
pub fn ways_in_full_of(profile: &[(String, String, Vec<(String, f64)>)]) -> Result<ProfileWays, String> {
    registry::ways_in_full_of(&concepts(), profile)
}

// The delay of each dataset named, in nanoseconds, from the way a profile chooses: asked once, as a run starts.
pub fn data_delays(profile: &[(String, String, Vec<(String, f64)>)], datasets: &[String]) -> Result<Vec<i64>, String> {
    let ways = BrokerWays::from_profile(profile, Vec::new())?;
    let mut delays = Vec::with_capacity(datasets.len());
    for name in datasets {
        delays.push(ways.data_delay.delay_of(&questions::DatasetRead { name }));
    }
    Ok(delays)
}

pub fn every_way() -> EveryWay {
    registry::every_way(&concepts())
}

impl BrokerWays {
    // The tick at a price: that of the last band at or below it, no number where the dataset states none.
    pub fn tick_at(&self, price: f64) -> f64 {
        let mut tick = f64::NAN;
        for (lowest, its_tick) in &self.ticks {
            if price >= *lowest {
                tick = *its_tick;
            }
        }
        tick
    }

    // Whether a way chosen needs the dataset's tick sizes and the dataset states none: a limit is then refused.
    pub fn lacks_the_ticks_it_needs(&self) -> bool {
        self.needs_ticks && self.ticks.is_empty()
    }
}

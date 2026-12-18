use std::cmp::Reverse;
use std::collections::BinaryHeap;
use std::convert::Infallible;

use crate::broker::account::Account;
use crate::broker::fills::{Anchor, Bars, Expiry, Looked, Sessions, Size, fill_at_the_open_of, where_an_order_fills};
use crate::broker::orders::{
    STOP_LOSS, TAKE_PROFIT, CaseThatCannotBeTold, ExitOrder, Exit, ExitsLooked, HoldsFinerBars, Entry, Exits, OrderExits, price_traded, exit_at_the_open_of, exit_that_fills,
};
use crate::broker::ways::questions::{Bar, CashEarning, TradedUnits, FractionLeft, Level, Sale, Trade, WaitingOrder, CashFromEvent, ExitWithoutPayout, SentOrder, AtTheMarket, OrderDetails, Side};
use crate::broker::ways::{NamedOrderType, BrokerWays, at_the_market};
use crate::engine::tape::{AFTER_EVERYTHING, Stretches, Tape};
use crate::engine::time_rule::{TimedFill, how_it_breaks_the_time_rule};
use crate::information::point_in_time_index::rows_known_by;

// The official prices of one security, which an account is valued at: one for each bar of the days, with the moment
// the bar ends and the moment its price became known, which is `known_from` plus a step. Both rise from one bar to the
// next.
pub struct OfficialPrices<'a> {
    pub ends: &'a [i64],
    pub known_from: &'a [i64],
    pub known_step: i64,
    pub prices: &'a [f64],
}

// A decision made beforehand: at a moment, the share of the account's worth wanted in a security.
pub struct Decision {
    pub moment: i64,
    pub security: usize,
    pub share: f64,
}

// What an event gives the holder of one unit of a security, as the day it takes effect starts: the units that unit
// becomes, or none where the unit is given up; cash; and units of something else. That other thing is a security of
// the run, which the account then holds, or it is not, and the account is owed its worth at the price stated, from the
// moment that price is known. The price is no number where the dataset states none. Cash is paid when the broker's
// ways say (event cash), given the start of the pay date the record states, where it states one.
pub struct GivenByAnEvent {
    pub moment: i64,
    pub security: usize,
    pub units_for_each_held: f64,
    pub cash_for_each_held: f64,
    pub cash_known_from: i64,
    pub unit_is_given_up: bool,
    pub units_of_another: f64,
    pub other: Option<usize>,
    pub price_of_one_of_them: f64,
    pub price_known_from: i64,
    pub account_cannot_take_it: bool,
    pub cash_paid_on: Option<i64>,
}

// The settings of a run that are no way of the broker's: the cash it starts with, and for each order type the profile
// names, by the name of its way, the session types it fills in: pre-market, regular, after-hours (D106). Everything else
// the broker does that can be modelled in more than one way is asked of its ways (broker/ways/).
// The cash rate is the run's: each rate in effect from a moment on, until the next, a share a year; with none stated,
// cash earns nothing (§13: the cash rate is accounting, not information).
pub struct Settings {
    pub starting_cash: f64,
    pub types_that_fill: Vec<(&'static str, [bool; 3])>,
    pub cash_rate: Vec<(i64, f64)>,
}

impl Settings {
    // The session types an order type fills in: none where the profile names it in none.
    pub fn fills_in(&self, order_type: &str) -> [bool; 3] {
        for (name, session_types) in &self.types_that_fill {
            if *name == order_type {
                return *session_types;
            }
        }
        [false; 3]
    }
}

// An order a strategy places: its security, its type, size and expiry, the exits that close what it buys once it fills
// (an order that sells has none), and its number, by which it is cancelled. Nought numbers no order.
pub struct PlacedOrder {
    pub security: usize,
    pub order_type: NamedOrderType,
    pub size: Size,
    pub expiry: Expiry,
    pub exits: Option<Box<OrderExits>>,
    pub number: u64,
}

// What a strategy decides at a moment: the share of the account's worth it wants in some securities, the orders it
// places, and the numbers of the orders it cancels.
pub struct Decided {
    pub shares: Vec<(usize, f64)>,
    pub orders: Vec<PlacedOrder>,
    pub cancelled: Vec<u64>,
}

// An order the broker has, with its type, the level its type says it waits for, asked once as it is placed, the price
// it states (no number at the market), the session types its type fills in, and how long it waits. It can fill in the
// bars that start from the moment the broker has it until its waiting ends: at its expiry, or at `no_bar_from`, the
// moment a cancel of it reached the broker, whichever is first. Until its fate is known it is looked for among the bars
// as each becomes known: the bar to look at next, and the bars it has been active in. It is done once it has filled,
// lapsed or been cancelled. Nothing is kept of a fill that is to come: a fill is found and settled in one step.
struct HeldOrder {
    security: usize,
    decided_at: i64,
    received_at: i64,
    its_type: NamedOrderType,
    level: Option<Level>,
    price: f64,
    size: Size,
    what: &'static str,
    number: u64,
    exits: Option<Box<OrderExits>>,
    expiry: Expiry,
    fills_in: [bool; 3],
    no_bar_from: i64,
    next_bar: usize,
    active_in: usize,
    looked_for: bool,
    done: bool,
    other_exit: Option<usize>,
    listed_as_trading_nothing: bool,
}

impl HeldOrder {
    // An order the broker has, as its ways are told of it, with its type and its exits, its fate not yet known.
    fn waiting(told: OrderDetails, its_type: NamedOrderType, exits: Option<Box<OrderExits>>, expiry: Expiry, fills_in: [bool; 3]) -> HeldOrder {
        let level = its_type.way.level(&Side { buying: told.buying });
        HeldOrder {
            security: told.security,
            decided_at: told.decided_at,
            received_at: told.received_at,
            its_type,
            level,
            price: told.price,
            size: told.size,
            what: told.what,
            number: told.number,
            exits,
            expiry,
            fills_in,
            no_bar_from: i64::MAX,
            next_bar: 0,
            active_in: 0,
            looked_for: false,
            done: false,
            other_exit: None,
            listed_as_trading_nothing: false,
        }
    }

    // The order as the broker's ways are told of it.
    fn as_told(&self) -> OrderDetails {
        OrderDetails {
            security: self.security,
            number: self.number,
            what: self.what,
            order_type: self.its_type.name,
            price: self.price,
            buying: self.size.buys(),
            size: self.size,
            decided_at: self.decided_at,
            received_at: self.received_at,
        }
    }

    // The moment its waiting ends: no bar that starts from then on fills it. Never, for one that waits until it is
    // cancelled or for a number of bars and has not been cancelled.
    fn waits_until(&self) -> i64 {
        match self.expiry {
            Expiry::BarsStartingBefore(moment) => moment.min(self.no_bar_from),
            _ => self.no_bar_from,
        }
    }
}

// Units bought are above nought, and units sold below. The price is the one paid or received for a unit; the price
// shown is the bars', before half the spread and the slippage.
pub struct RecordedFill {
    pub moment: i64,
    pub security: usize,
    pub units: f64,
    pub price: f64,
    pub decided_at: i64,
    pub received_at: i64,
    pub what: &'static str,
    pub fee: f64,
    pub price_shown: f64,
    pub number: u64,
    pub in_its_bar: &'static str,
}

// The worth is no number at a close where the account holds something no price is stated for.
pub struct Replayed {
    pub fills: Vec<RecordedFill>,
    pub valued_at: Vec<i64>,
    pub cash: Vec<f64>,
    pub worth: Vec<f64>,
    pub units_held: Vec<(i64, usize, f64)>,
    pub orders_that_traded_nothing: Vec<(i64, usize)>,
    pub handed_out_with_no_price: Vec<(i64, usize)>,
    pub cases_that_cannot_be_told: Vec<CaseThatCannotBeTold>,
    pub cash_paid_with_no_pay_date: Vec<(i64, usize)>,
    pub time_rule_broken: Vec<(i64, usize, u64, &'static str)>,
    pub changes_by_events: Vec<(i64, usize, f64, f64)>,
    pub interest_paid: Vec<(i64, f64)>,
}

pub enum Stopped<Failure> {
    GaveWhatTheAccountCannotTake { security: usize, moment: i64 },
    FilledBeforeTheBrokerHadIt { security: usize, moment: i64 },
    NotBuilt { what: &'static str, security: usize, moment: i64 },
    DecisionFailed(Failure),
}

// An order made and not yet filled, as a decision sees it: its number, when it was decided, its security, what it is,
// its price (no number for a market order), the money or the units it trades (no number where it is not stated so),
// and whether it sells every unit.
pub type UnfilledOrder = (u64, i64, usize, &'static str, f64, f64, f64, bool);

// The account as a decision sees it: its cash, the units it holds of each security, what each holding is worth at the
// last price known of it (no number where none is known), the fills since the decision before, and the orders made and
// not yet filled.
pub struct AccountAsKnown<'a> {
    pub cash: f64,
    pub units: &'a [f64],
    pub worth_of_each_holding: &'a [f64],
    pub fills_since_the_decision_before: &'a [RecordedFill],
    pub orders_not_yet_filled: Vec<UnfilledOrder>,
    pub receivable: f64,
}

// Whoever decides: at a moment, given the account as known then, what it wants.
pub trait Decides {
    type Failure;
    fn decided(&mut self, moment: i64, account: &AccountAsKnown) -> Result<Decided, Self::Failure>;
}

// Decisions made before the run, handed out in the order of their moments.
pub struct DecidedBeforehand<'a> {
    decisions: &'a [Decision],
    by_moment: Vec<usize>,
    next: usize,
}

impl DecidedBeforehand<'_> {
    pub fn new(decisions: &[Decision]) -> DecidedBeforehand<'_> {
        let mut keyed: Vec<(i64, usize)> = Vec::with_capacity(decisions.len());
        for (number, decision) in decisions.iter().enumerate() {
            keyed.push((decision.moment, number));
        }
        keyed.sort_unstable();
        let mut by_moment = Vec::with_capacity(keyed.len());
        for (_, number) in keyed {
            by_moment.push(number);
        }
        DecidedBeforehand { decisions, by_moment, next: 0 }
    }

    pub fn moments(&self) -> Vec<i64> {
        let mut moments: Vec<i64> = Vec::new();
        for number in &self.by_moment {
            if moments.last() != Some(&self.decisions[*number].moment) {
                moments.push(self.decisions[*number].moment);
            }
        }
        moments
    }
}

impl Decides for DecidedBeforehand<'_> {
    type Failure = Infallible;

    fn decided(&mut self, moment: i64, _account: &AccountAsKnown) -> Result<Decided, Infallible> {
        let mut shares = Vec::new();
        while self.next < self.by_moment.len() && self.decisions[self.by_moment[self.next]].moment == moment {
            let decision = &self.decisions[self.by_moment[self.next]];
            shares.push((decision.security, decision.share));
            self.next += 1;
        }
        Ok(Decided { shares, orders: Vec::new(), cancelled: Vec::new() })
    }
}

// There is one clock, and nothing has two moments. What happens at one moment, in this order. First the engine learns
// what has become known by then of the bars that started earlier, and settles it at once: the fills at their first
// prices, then the fills inside them and at their closes. Then the account is valued for a close whose price is known
// from then; then, as a day starts, the interest on the cash held until then, what events give, and the cash owed that
// is paid then; then the decisions. Last comes what is known as it happens: the first price of a bar that starts at that
// moment, where its dataset says it is known as the bar starts, and the fills at it. A fill takes effect as its price
// becomes known, and that is the moment it is recorded at. The clock holds only what is set to come at a stated
// moment: a valuing, interest, an event, a sum owed. Fills are never set on it.
const VALUING: u8 = 0;
const INTEREST_IS_PAID: u8 = 1;
const WHAT_AN_EVENT_GIVES: u8 = 2;
const RECEIVABLE_IS_PAID: u8 = 3;
const DECISION: u8 = 4;
// At one moment sales fill before purchases, since they pay for them. A sale that needs units a purchase of its own
// security buys at that moment, or that sells every unit, fills after those purchases (§22.3, rule 4).
const SALE: u8 = 0;
const PURCHASE: u8 = 1;
const SALE_AFTER_THE_PURCHASES: u8 = 2;

type Clock = BinaryHeap<Reverse<(i64, u8, u8, usize)>>;

const YEAR_OF_360_DAYS: f64 = 360.0 * 86_400.0 * 1e9;

// The interest on the cash held from one moment to another: the cash, at each rate the broker pays over the stretch,
// for the share of a year of 360 days each rate lasted. Before the first rate the run states, nothing is paid; cash of
// nought or less earns nothing.
fn interest_on(cash: f64, from: i64, to: i64, rates: &[(i64, f64)], ways: &BrokerWays) -> f64 {
    if cash <= 0.0 {
        return 0.0;
    }
    let mut paid = 0.0;
    for (place, (starts, rate)) in rates.iter().enumerate() {
        let ends = match rates.get(place + 1) {
            Some((next, _)) => *next,
            None => i64::MAX,
        };
        let (begins, finishes) = ((*starts).max(from), ends.min(to));
        if finishes > begins {
            paid += cash * ways.cash_interest.rate_paid(&CashEarning { moment: begins, cash, rate: *rate }) * (finishes - begins) as f64 / YEAR_OF_360_DAYS;
        }
    }
    paid
}

// A receivable: cash the account is owed and has not yet received. It counts in the account's worth at once, and
// reaches its cash only at the moment it is paid. A decision sees it beside its cash from the moment it is known.
struct Receivable {
    security: usize,
    worth: f64,
    known_from: i64,
    paid: bool,
}

fn be_owed(security: usize, worth: f64, paid_at: i64, known_from: i64, receivables: &mut Vec<Receivable>, not_yet_paid: &mut f64, clock: &mut Clock) {
    *not_yet_paid += worth;
    clock.push(Reverse((paid_at, RECEIVABLE_IS_PAID, 0, receivables.len())));
    receivables.push(Receivable { security, worth, known_from, paid: false });
}

// The receivable a decision at a moment sees: the sums known by then and not yet paid.
fn receivable_as_known(receivables: &[Receivable], moment: i64) -> f64 {
    let mut known = 0.0;
    for each in receivables {
        if !each.paid && each.known_from <= moment {
            known += each.worth;
        }
    }
    known
}

// What is kept of each security to value a holding of it: the moment and the price of the account's last fill, the
// moment it was handed to the account with the price stated for it then, and each change an event made to the number
// of units, with its moment.
struct ToValueIt {
    last_fill: (i64, f64),
    handed_out_at: (i64, f64),
    changes_of_units: Vec<(i64, f64)>,
}

// The price one unit held now is valued at: the last official price whose moment is at or before `moment`, or the
// price of the security's last fill where there is none yet. `moments` is when the prices' bars ended, or when they
// became known. Where there is neither, the account's worth takes the price stated when the units were handed to it;
// a decision takes none, since that price may not be known yet. A price made before an event changed the number of
// units is a price of the units of that time, so it is divided by the units one of them has become since.
fn price_to_value_at(moments: &[i64], official: &OfficialPrices, to_value_it: &ToValueIt, moment: i64, for_the_account_s_worth: bool) -> f64 {
    let official_prices_by_then = rows_known_by(moments, moment);
    let (made_at, price) = if official_prices_by_then > 0 {
        (official.ends[official_prices_by_then - 1], official.prices[official_prices_by_then - 1])
    } else if !to_value_it.last_fill.1.is_nan() || !for_the_account_s_worth {
        to_value_it.last_fill
    } else {
        to_value_it.handed_out_at
    };
    let mut units_one_has_become = 1.0;
    for (changed_at, units_for_each_held) in &to_value_it.changes_of_units {
        if *changed_at > made_at {
            units_one_has_become *= units_for_each_held;
        }
    }
    price / units_one_has_become
}

// The account valued at a moment, as it stands then: each holding at the official price of the close the valuing is for
// (the last whose bar had ended by `prices_of`), with its cash and what it is owed and not yet paid. The moment is the
// one the valuing is made at: the moment that close's prices are known from. The units held are listed for each
// security held then, and for each held at the valuing before, a holding sold off since showing as nought; so where two
// valuings share a moment, the last row of each security there is the last valuing's.
#[allow(clippy::too_many_arguments)]
fn valued(
    moment: i64,
    prices_of: i64,
    account: &Account,
    official_prices: &[OfficialPrices],
    to_value_each: &[ToValueIt],
    not_yet_paid: f64,
    units_at_the_valuing_before: &mut Vec<f64>,
    replayed: &mut Replayed,
) {
    let mut price_of_each_security = vec![0.0; account.units.len()];
    for (security, units) in account.units.iter().enumerate() {
        if *units != 0.0 {
            let official = &official_prices[security];
            price_of_each_security[security] = price_to_value_at(official.ends, official, &to_value_each[security], prices_of, true);
        }
        if *units != 0.0 || units_at_the_valuing_before[security] != 0.0 {
            replayed.units_held.push((moment, security, *units));
        }
    }
    units_at_the_valuing_before.clone_from(&account.units);
    replayed.valued_at.push(moment);
    replayed.cash.push(account.cash);
    replayed.worth.push(account.worth_at(&price_of_each_security) + not_yet_paid);
}

// The money an order moves: the share wanted of the account's worth, less the worth held in the security, each
// holding at the last price known of it, and one with no price known counted as nought. It is written so that a share
// of one spends the cash there is to the cent, with no holding added to it and taken away again.
fn money_to_move(cash: f64, worth_of_each_holding: &[f64], security: usize, share: f64) -> f64 {
    let (mut held_in_it, mut held_in_the_others) = (0.0, 0.0);
    for (holding, worth) in worth_of_each_holding.iter().enumerate() {
        if worth.is_nan() {
            continue;
        }
        if holding == security {
            held_in_it = *worth;
        } else {
            held_in_the_others += worth;
        }
    }
    share * (cash + held_in_the_others) - (1.0 - share) * held_in_it
}

// The moment after every bar, as the information layer counts it.
const AFTER_EVERY_BAR: i64 = 1 << 62;

// The end of the regular session of the day in which the broker has an order, or of the next session where it has it
// after that day's has ended; after the last session, after every bar. With no sessions stated, an order to the end of
// its day is refused before the run (lib.rs).
fn end_of_its_day(sessions: Option<&Sessions>, received_at: i64) -> i64 {
    match sessions {
        Some(sessions) => {
            let ended = rows_known_by(sessions.session_ends, received_at);
            if ended < sessions.session_ends.len() { sessions.session_ends[ended] } else { AFTER_EVERY_BAR }
        }
        None => AFTER_EVERY_BAR,
    }
}

// The price an order states: that of the level its type waits for, no number for one that waits for none.
fn stated_price(level: Option<Level>) -> f64 {
    match level {
        Some(level) => level.price,
        None => f64::NAN,
    }
}

const KEPT_ACROSS_A_CHANGE: &str = "an order kept across a change of its security's units, which the engine does not adjust yet";

// The exits of a position, looked for among the bars as each becomes known: the entry they close, the orders that are
// its stop-loss and its take-profit, and the bar to look at next.
struct ExitsLookedFor {
    entry: Entry,
    stop_loss: Option<usize>,
    take_profit: Option<usize>,
    next_bar: usize,
    over: bool,
}

// One thing learned of a bar: its first price, or the whole of it. Things learned are taken in the order of the moments
// they became known at. At one moment, in the order they happened in: a bar's first price at its start, the whole of
// it at its end, and where a bar ends as another starts, the one that ends first.
const WHOLE_BAR: u8 = 0;
const FIRST_PRICE: u8 = 1;

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
struct Learned {
    known_at: i64,
    happened_at: i64,
    which: u8,
    security: usize,
    bar_number: usize,
}

// A fill found: the order or the exit that fills, the price the bars show for it, its bar, and where in the bar.
#[derive(Clone, Copy)]
struct Found {
    place: usize,
    price_shown: f64,
    bar_number: usize,
    anchor: Anchor,
    at_the_open: bool,
}

// The fills found at one moment, in the order they are settled in: sales, purchases, then the sales that wait for the
// purchases; within each, in the order the orders were placed in.
type FoundAtOneMoment = BinaryHeap<Reverse<(u8, usize, usize)>>;

// The orders of a run and where each stands: every order, those a decision may still see, and the share orders of each
// security. And what is still looked for among the bars as they become known: the orders of each security whose fate
// is not known yet, the exits of each position still held, and how far each security's bars have been looked at, their
// first prices and the whole of them. A cancel of a number is kept, since the exits of an order of that number may
// come to be only after it.
struct OrderBook {
    all: Vec<HeldOrder>,
    waiting: Vec<usize>,
    share_orders_of_each: Vec<Vec<usize>>,
    looked_for_of_each: Vec<Vec<usize>>,
    exits_looked_for: Vec<ExitsLookedFor>,
    exits_looked_for_of_each: Vec<Vec<usize>>,
    first_prices_looked_at: Vec<usize>,
    whole_bars_looked_at: Vec<usize>,
    cancels_of_numbers: Vec<(u64, i64, i64)>,
}

impl OrderBook {
    fn anything_is_looked_for_in(&self, security: usize) -> bool {
        !self.looked_for_of_each[security].is_empty() || !self.exits_looked_for_of_each[security].is_empty()
    }

    // Places an order decided at `decided_at`. The broker has it at the moment its ways say. Nothing is known yet of
    // where it fills: it is looked for among the bars as each becomes known. An order until the end of its day waits
    // until the end of the day the broker has it in. Where nothing was looked for in its security, the bars already
    // known are passed over: an order decided now can fill in none of them.
    fn place(&mut self, tape: &Tape, sessions: Option<&Sessions>, settings: &Settings, ways: &BrokerWays, order: PlacedOrder, decided_at: i64) {
        let (buying, what) = (order.size.buys(), order.order_type.name);
        let level = order.order_type.way.level(&Side { buying });
        let price = stated_price(level);
        let exits = match &order.exits {
            Some(exits) => Some(exits.prices),
            None => None,
        };
        let sent = SentOrder { security: order.security, number: order.number, what, order_type: what, price, buying, size: order.size, expiry: order.expiry, exits, decided_at };
        let received_at = ways.latency.received_at(&sent);
        let expiry = match order.expiry {
            Expiry::AtTheEndOfTheDay => Expiry::BarsStartingBefore(end_of_its_day(sessions, received_at)),
            stated => stated,
        };
        let told = OrderDetails { security: order.security, number: order.number, what, order_type: what, price, buying, size: order.size, decided_at, received_at };
        if !self.anything_is_looked_for_in(order.security) {
            self.first_prices_looked_at[order.security] = self.first_prices_looked_at[order.security].max(tape.first_prices_known_before(order.security, decided_at));
            self.whole_bars_looked_at[order.security] = self.whole_bars_looked_at[order.security].max(tape.whole_bars_known_by(order.security, decided_at));
        }
        let mut placed = HeldOrder::waiting(told, order.order_type, order.exits, expiry, settings.fills_in(what));
        placed.looked_for = true;
        self.looked_for_of_each[order.security].push(self.all.len());
        self.waiting.push(self.all.len());
        self.all.push(placed);
    }

    // Lists an order as having traded nothing, once. An exit is never listed: it is part of the order whose position
    // it closes.
    fn list_as_trading_nothing(&mut self, place: usize, traded_nothing: &mut Vec<(i64, usize)>) {
        let order = &mut self.all[place];
        if !order.listed_as_trading_nothing && order.what != STOP_LOSS && order.what != TAKE_PROFIT {
            order.listed_as_trading_nothing = true;
            traded_nothing.push((order.decided_at, order.security));
        }
    }

    // The share orders of a security the broker still has, those done forgotten: a decision looks at these alone.
    fn share_orders_still_held(&mut self, security: usize) -> Vec<usize> {
        let mut still = Vec::with_capacity(self.share_orders_of_each[security].len());
        for place in &self.share_orders_of_each[security] {
            if !self.all[*place].done {
                still.push(*place);
            }
        }
        self.share_orders_of_each[security].clone_from(&still);
        still
    }

    // The first order of a number the broker still has, a position's exits included.
    fn first_still_held(&self, number: u64) -> Option<usize> {
        for place in &self.waiting {
            if self.all[*place].number == number && !self.all[*place].done {
                return Some(*place);
            }
        }
        None
    }

    // The moment a cancel of an order, decided at `decided_at`, reaches the broker: as an order would, after the ways'
    // latency.
    fn a_cancel_reaches_the_broker_at(&self, ways: &BrokerWays, order: usize, decided_at: i64) -> i64 {
        let held = &self.all[order];
        let sent = SentOrder {
            security: held.security, number: held.number, what: held.what, order_type: held.its_type.name, price: held.price, buying: held.size.buys(), size: held.size,
            expiry: held.expiry, exits: None, decided_at,
        };
        ways.latency.received_at(&sent)
    }

    // A cancel of a number, as it reaches the broker: no bar that starts from then on fills an order of that number, or
    // an exit of a position one of them took. A bar that started before keeps what it does, since nothing in a bar says
    // what came first in it (§7.6, rule C). No moment is worked out for the cancel to act at: it only ends the span of
    // bars its orders can fill in, as an expiry does.
    fn cancel_from(&mut self, number: u64, decided_at: i64, reaches_at: i64) {
        for place in &self.waiting {
            let order = &mut self.all[*place];
            if order.number == number && !order.done {
                order.no_bar_from = order.no_bar_from.min(reaches_at);
            }
        }
        for looked_for in &mut self.exits_looked_for {
            if !looked_for.over && looked_for.entry.order.number == number {
                looked_for.entry.exits_cancelled_at = looked_for.entry.exits_cancelled_at.min(reaches_at);
            }
        }
        self.cancels_of_numbers.push((number, decided_at, reaches_at));
    }

    // The first moment a cancel of an order's number reached the broker, of the cancels decided after the order was;
    // never, where there is none. The exits of an order that fills after its cancel was sent are cancelled from then.
    fn its_number_was_cancelled_from(&self, number: u64, decided_at: i64) -> i64 {
        let mut reached = i64::MAX;
        for (cancelled, cancel_decided_at, reaches_at) in &self.cancels_of_numbers {
            if *cancelled == number && *cancel_decided_at >= decided_at {
                reached = reached.min(*reaches_at);
            }
        }
        reached
    }

    // Whether an order at the market may still fill although a cancel of it reaches the broker at a moment, as far as
    // is known by `known_by`. Such an order fills in the first stretch it is active in that has a bar, and a cancel
    // takes it out of the stretches that start from the cancel on. So it may still fill where a stretch it can fill in
    // starts before the cancel reaches the broker and is not known to have no bar. The stretches whose bars are known
    // whole had none it could fill in, or it would have filled.
    fn it_may_still_fill(&self, tape: &Tape, stretches: &Stretches, order: usize, reaches_at: i64, known_by: i64) -> bool {
        let held = &self.all[order];
        if !stretches.it_states_a_clock() {
            return false;
        }
        let no_stretch_from = reaches_at.min(held.waits_until());
        let known_whole = tape.handed(held.security, AFTER_EVERYTHING, known_by);
        let looked_up_to = if known_whole.starts.is_empty() { i64::MIN } else { known_whole.end_of(known_whole.starts.len() - 1) };
        let from = held.received_at.max(looked_up_to);
        let mut stretch = match stretches.under_way_at(from) {
            Some(under_way) => Some(under_way),
            None => stretches.first_starting_from(from),
        };
        while let Some((start, end)) = stretch {
            if start >= no_stretch_from {
                break;
            }
            if stretches.it_can_fill_from(start, &held.fills_in) && !tape.it_is_known_to_have_no_bar(held.security, start, end, known_by) {
                return true;
            }
            stretch = stretches.first_starting_from(end);
        }
        false
    }

    // The orders still waiting, as a decision sees them: those not done.
    fn waiting_as_a_decision_sees_them(&mut self) -> Vec<UnfilledOrder> {
        let mut still = Vec::with_capacity(self.waiting.len());
        let mut seen = Vec::with_capacity(self.waiting.len());
        for number in &self.waiting {
            let order = &self.all[*number];
            if order.done {
                continue;
            }
            still.push(*number);
            let (money, units, every_unit) = match order.size {
                Size::Money(sum) => (sum, f64::NAN, false),
                Size::Units(units) => (f64::NAN, units, false),
                Size::EveryUnit => (f64::NAN, f64::NAN, true),
            };
            seen.push((order.number, order.decided_at, order.security, order.what, order.price, money, units, every_unit));
        }
        self.waiting = still;
        seen
    }

    // Settles what can no longer fill by a moment: an order whose waiting has ended, and the exits of a position that
    // were cancelled, once no bar that starts before that end can still come to be known. The order is then listed as
    // having traded nothing.
    fn settle_what_can_no_longer_fill(&mut self, tape: &Tape, stretches: &Stretches, moment: i64, traded_nothing: &mut Vec<(i64, usize)>) {
        for security in 0..self.looked_for_of_each.len() {
            for among_them in 0..self.looked_for_of_each[security].len() {
                let place = self.looked_for_of_each[security][among_them];
                let order = &self.all[place];
                if order.done || !order.looked_for || order.waits_until() > moment || !no_bar_that_starts_before_can_still_come(tape, stretches, security, order.waits_until(), moment) {
                    continue;
                }
                self.all[place].done = true;
                self.all[place].looked_for = false;
                self.list_as_trading_nothing(place, traded_nothing);
            }
            for among_them in 0..self.exits_looked_for_of_each[security].len() {
                let number = self.exits_looked_for_of_each[security][among_them];
                let cancelled_from = self.exits_looked_for[number].entry.exits_cancelled_at;
                if self.exits_looked_for[number].over || cancelled_from > moment || !no_bar_that_starts_before_can_still_come(tape, stretches, security, cancelled_from, moment) {
                    continue;
                }
                self.exits_are_over(number);
            }
        }
    }

    // The exits of a position are over with neither filled: its two orders are done.
    fn exits_are_over(&mut self, number: usize) {
        self.exits_looked_for[number].over = true;
        for place in [self.exits_looked_for[number].stop_loss, self.exits_looked_for[number].take_profit].into_iter().flatten() {
            self.all[place].done = true;
        }
    }
}

// Whether no bar of a security that starts before a moment can still come to be known, as far as is known by
// `known_by`: the last stretch that starts before it is known whole, or is known to have no bar. A table that states no
// clock has no stretches: every bar there is that started before it is known.
fn no_bar_that_starts_before_can_still_come(tape: &Tape, stretches: &Stretches, security: usize, before: i64, known_by: i64) -> bool {
    if !stretches.it_states_a_clock() {
        return tape.bars_that_started_before_are_known(security, before, known_by);
    }
    match stretches.last_starting_before(before) {
        Some((start, end)) => tape.whole_bar_is_settled(security, start, end, known_by),
        None => true,
    }
}

// An exit as the exits are settled with, from the order that holds it: its type, its price, the level its type waits
// for and the session types its type fills in.
fn exit_held(orders: &[HeldOrder], place: Option<usize>) -> Option<ExitOrder<'_>> {
    match place {
        Some(place) => {
            let held = &orders[place];
            Some(ExitOrder { its_type: &held.its_type, price: held.price, level: held.level, fills_in: held.fills_in })
        }
        None => None,
    }
}

// Looks at the first price of a bar for the exits of one position, where that bar is the next they are looked for in.
// It answers the exit that price fills, where it fills one.
fn first_price_for_the_exits(orders: &mut OrderBook, number: usize, bar_number: usize, at_its_open: &Bar, sessions: Option<&Sessions>, ways: &BrokerWays) -> Option<Found> {
    if orders.exits_looked_for[number].over || orders.exits_looked_for[number].next_bar != bar_number {
        return None;
    }
    let (stop_loss, take_profit) = (orders.exits_looked_for[number].stop_loss, orders.exits_looked_for[number].take_profit);
    for place in [stop_loss, take_profit].into_iter().flatten() {
        if orders.all[place].done {
            return None;
        }
    }
    let filled = {
        let exits = Exits { stop_loss: exit_held(&orders.all, stop_loss), take_profit: exit_held(&orders.all, take_profit) };
        exit_at_the_open_of(bar_number, at_its_open, &orders.exits_looked_for[number].entry, &exits, sessions, ways)
    }?;
    orders.exits_looked_for[number].over = true;
    let place = if filled.exit == Exit::Stop { stop_loss } else { take_profit }?;
    Some(Found { place, price_shown: filled.price, bar_number: filled.bar_number, anchor: Anchor::Open, at_the_open: true })
}

// Looks for the exits of one position among the bars known whole. It answers the exit that fills, where one does; where
// the exits are found to be cancelled, they are over.
fn look_for_the_exits<Finer: HoldsFinerBars>(
    orders: &mut OrderBook,
    number: usize,
    known_whole: &Bars,
    sessions: Option<&Sessions>,
    ways: &BrokerWays,
    finer: &mut Finer,
    cases: &mut Vec<CaseThatCannotBeTold>,
) -> Option<Found> {
    if orders.exits_looked_for[number].over {
        return None;
    }
    let (stop_loss, take_profit) = (orders.exits_looked_for[number].stop_loss, orders.exits_looked_for[number].take_profit);
    for place in [stop_loss, take_profit].into_iter().flatten() {
        if orders.all[place].done {
            orders.exits_looked_for[number].over = true;
            return None;
        }
    }
    let looked = {
        let exits = Exits { stop_loss: exit_held(&orders.all, stop_loss), take_profit: exit_held(&orders.all, take_profit) };
        let looked_for = &orders.exits_looked_for[number];
        exit_that_fills(known_whole, &looked_for.entry, &exits, sessions, ways, finer, cases, looked_for.next_bar)
    };
    match looked {
        ExitsLooked::Filled(filled) => {
            orders.exits_looked_for[number].over = true;
            let place = if filled.exit == Exit::Stop { stop_loss } else { take_profit }?;
            Some(Found { place, price_shown: filled.price, bar_number: filled.bar_number, anchor: Anchor::Open, at_the_open: filled.at_the_open })
        }
        ExitsLooked::Cancelled => {
            orders.exits_are_over(number);
            None
        }
        ExitsLooked::WaitFrom(next_bar) => {
            orders.exits_looked_for[number].next_bar = next_bar;
            None
        }
    }
}

// Everything of a run that changes as it goes: the account, what each holding is valued by, the orders, what the account
// is owed, the clock of what is still to come, and what the run gives.
struct Replaying {
    account: Account,
    to_value_each: Vec<ToValueIt>,
    orders: OrderBook,
    receivables: Vec<Receivable>,
    not_yet_paid: f64,
    clock: Clock,
    replayed: Replayed,
    account_last_changed_at: i64,
    it_changed_since_it_was_last_valued: bool,
    units_at_the_valuing_before: Vec<f64>,
}

// Looks at one thing learned of a bar, for every order of its security whose fate is not known and every position's
// exits: a bar's first price for the orders the broker has had from its start; the whole of a bar for those it can
// still fill. Each fill found is added to those found at this moment, and an order found to have lapsed is done and
// listed as having traded nothing. Nothing here is handed anything that is not known yet.
fn look_at<Finer: HoldsFinerBars, Failure>(
    run: &mut Replaying,
    learned: &Learned,
    tape: &Tape,
    sessions: Option<&Sessions>,
    ways: &BrokerWays,
    finer: &mut Finer,
    found: &mut Vec<Found>,
) -> Result<(), Stopped<Failure>> {
    let (security, bar_number, known_at) = (learned.security, learned.bar_number, learned.known_at);
    if learned.which == FIRST_PRICE {
        let Some(at_its_open) = tape.first_price_of(security, bar_number, known_at) else {
            return Ok(());
        };
        for among_them in 0..run.orders.looked_for_of_each[security].len() {
            let place = run.orders.looked_for_of_each[security][among_them];
            let order = &run.orders.all[place];
            if order.done || !order.looked_for {
                continue;
            }
            let it_can_fill = match sessions {
                Some(sessions) => match sessions.type_of(at_its_open.start) {
                    Some(session_type) => order.fills_in[session_type],
                    None => false,
                },
                None => true,
            };
            if at_its_open.start >= order.waits_until() || !it_can_fill {
                continue;
            }
            let told = order.as_told();
            if let Some(fill) = fill_at_the_open_of(bar_number, &at_its_open, &told, order.level, ways) {
                if fill.moment < told.received_at {
                    return Err(Stopped::FilledBeforeTheBrokerHadIt { security, moment: told.decided_at });
                }
                found.push(Found { place, price_shown: fill.price, bar_number, anchor: fill.anchor, at_the_open: true });
                run.orders.all[place].looked_for = false;
            }
        }
        for among_them in 0..run.orders.exits_looked_for_of_each[security].len() {
            let number = run.orders.exits_looked_for_of_each[security][among_them];
            if let Some(exit) = first_price_for_the_exits(&mut run.orders, number, bar_number, &at_its_open, sessions, ways) {
                found.push(exit);
            }
        }
        return Ok(());
    }
    let known_whole = tape.handed(security, learned.happened_at, known_at);
    let looked_for = std::mem::take(&mut run.orders.looked_for_of_each[security]);
    let mut still = Vec::with_capacity(looked_for.len());
    for place in looked_for {
        let order = &run.orders.all[place];
        if order.done || !order.looked_for {
            continue;
        }
        let told = order.as_told();
        match where_an_order_fills(&known_whole, sessions, &order.fills_in, &told, order.level, order.expiry, order.no_bar_from, ways, order.next_bar, order.active_in) {
            Looked::Fills(fill) => {
                if fill.moment < told.received_at {
                    return Err(Stopped::FilledBeforeTheBrokerHadIt { security, moment: told.decided_at });
                }
                found.push(Found { place, price_shown: fill.price, bar_number: fill.bar_number, anchor: fill.anchor, at_the_open: fill.at_the_open });
                run.orders.all[place].looked_for = false;
            }
            Looked::Lapses(_) => {
                run.orders.all[place].done = true;
                run.orders.all[place].looked_for = false;
                run.orders.list_as_trading_nothing(place, &mut run.replayed.orders_that_traded_nothing);
            }
            Looked::Waits { next_bar, active_in } => {
                (run.orders.all[place].next_bar, run.orders.all[place].active_in) = (next_bar, active_in);
                still.push(place);
            }
        }
    }
    run.orders.looked_for_of_each[security] = still;
    let exits = std::mem::take(&mut run.orders.exits_looked_for_of_each[security]);
    let mut still = Vec::with_capacity(exits.len());
    for number in exits {
        if let Some(exit) = look_for_the_exits(&mut run.orders, number, &known_whole, sessions, ways, finer, &mut run.replayed.cases_that_cannot_be_told) {
            found.push(exit);
        }
        if !run.orders.exits_looked_for[number].over {
            still.push(number);
        }
    }
    run.orders.exits_looked_for_of_each[security] = still;
    Ok(())
}

// Whether a purchase of a security is still among the fills found at this moment and not yet settled.
fn a_purchase_of_it_is_still_to_settle(at_this_moment: &FoundAtOneMoment, orders: &OrderBook, security: usize) -> bool {
    for Reverse((side, place, _)) in at_this_moment.iter() {
        if *side == PURCHASE && orders.all[*place].security == security && !orders.all[*place].done {
            return true;
        }
    }
    false
}

// Settles a fill found: the account trades, at the moment the fill's price became known, which is the moment the fill is
// recorded at. The broker's ways give the units that trade and the costs. An order that fills with exits has them
// placed as it fills; they are looked for at once in what is known of the entry's own bar, and an exit that fills there
// joins the fills found at this moment.
#[allow(clippy::too_many_arguments)]
fn settle_a_fill<Finer: HoldsFinerBars, Failure>(
    run: &mut Replaying,
    filled: Found,
    learned: &Learned,
    tape: &Tape,
    sessions: Option<&Sessions>,
    settings: &Settings,
    ways: &mut BrokerWays,
    finer: &mut Finer,
    at_this_moment: &mut FoundAtOneMoment,
    found: &mut Vec<Found>,
) -> Result<(), Stopped<Failure>> {
    let (number, moment) = (filled.place, learned.known_at);
    run.orders.all[number].done = true;
    run.orders.all[number].looked_for = false;
    if let Some(other) = run.orders.all[number].other_exit {
        run.orders.all[other].done = true;
    }
    let its_exits = run.orders.all[number].exits.take();
    let order = &run.orders.all[number];
    let (security, size, shown) = (order.security, order.size, filled.price_shown);
    let (decided_at, received_at, what, order_number, level) = (order.decided_at, order.received_at, order.what, order.number, order.level);
    let buying = size.buys();
    let details = order.as_told();
    // The fill's bar: one known whole, or, for a fill at a first price, the bar as it is known at its start.
    let bar = if filled.at_the_open {
        match tape.first_price_of(security, filled.bar_number, moment) {
            Some(at_its_open) => at_its_open,
            None => return Err(Stopped::NotBuilt { what: "a fill at a first price the engine has not been told", security, moment }),
        }
    } else {
        let known_whole = tape.handed(security, AFTER_EVERYTHING, moment);
        if filled.bar_number >= known_whole.starts.len() {
            return Err(Stopped::NotBuilt { what: "a fill in a bar the engine has not been told", security, moment });
        }
        known_whole.bar(filled.bar_number)
    };
    let at_the_market = AtTheMarket::of(details, moment, filled.at_the_open, shown, bar);
    let traded = price_traded(ways, &at_the_market, order.its_type.way.as_ref());
    let trade = Trade { order: details, moment, price: traded, price_shown: shown };
    let (units, fee) = match size {
        Size::Money(sum) if buying => run.account.buy_for(&trade, sum, ways),
        Size::Money(sum) => run.account.sell_for(&trade, -sum, ways),
        Size::Units(units) if buying => run.account.buy_units(&trade, units, ways),
        Size::Units(units) => run.account.sell_units(&trade, -units, ways),
        Size::EveryUnit => run.account.sell_every_unit(&trade, ways),
    };
    // A fill that moves no unit: its order traded nothing.
    if units == 0.0 {
        run.orders.list_as_trading_nothing(number, &mut run.replayed.orders_that_traded_nothing);
        return Ok(());
    }
    ways.fees.fee_charged(&TradedUnits { trade, units }, fee);
    if !buying && ways.settlement.settles_at(&Sale { trade, units, cash: units * traded - fee }) > moment {
        return Err(Stopped::NotBuilt { what: "the cash of a sale that settles after the sale, which the engine does not hold back yet", security, moment });
    }
    run.to_value_each[security].last_fill = (moment, shown);
    let an_exit = what == STOP_LOSS || what == TAKE_PROFIT;
    let timed = TimedFill {
        moment,
        decided_at,
        received_at,
        at_the_open: filled.at_the_open,
        anchor: filled.anchor,
        start: bar.start,
        end: bar.end,
        an_exit,
        price_shown: shown,
        prices: bar.prices,
        comes_down: match level {
            Some(level) => level.comes_down,
            None => !buying,
        },
    };
    if let Some(why) = how_it_breaks_the_time_rule(&timed) {
        run.replayed.time_rule_broken.push((moment, security, order_number, why));
    }
    run.replayed.fills.push(RecordedFill {
        moment,
        security,
        units: if buying { units } else { -units },
        price: traded,
        decided_at,
        received_at,
        what,
        fee,
        price_shown: shown,
        number: order_number,
        // A fill at a bar's first price that is known as the bar starts comes after that moment's valuing, as a bar's
        // open does today. One known later is settled with everything else learned at its moment, before a valuing.
        in_its_bar: if filled.at_the_open && moment == bar.start {
            "open"
        } else if filled.at_the_open {
            "open, known later"
        } else if an_exit || matches!(filled.anchor, Anchor::Level(_)) {
            "level"
        } else {
            "close"
        },
    });
    (run.account_last_changed_at, run.it_changed_since_it_was_last_valued) = (moment, true);
    let Some(its_exits) = its_exits else {
        return Ok(());
    };
    // The exits the order states, each a sale of the units bought, an order of its type that the broker has as the order
    // fills: a stop-loss is a stop order, a take-profit a limit order. A cancel of the order's number that reached the
    // broker already cancels them from then.
    let OrderExits { prices: exits, stop_loss, take_profit } = *its_exits;
    let exits_cancelled_at = run.orders.its_number_was_cancelled_from(order_number, decided_at);
    let entry = Entry { order: details, level, bar_number: filled.bar_number, anchor: filled.anchor, filled_at: moment, units, exits_cancelled_at };
    let first = run.orders.all.len();
    let mut place_of_each = [None, None];
    for (place, (its_type, price, what_exit)) in [(stop_loss, exits.stop, STOP_LOSS), (take_profit, exits.target, TAKE_PROFIT)].into_iter().enumerate() {
        let Some(its_type) = its_type else {
            continue;
        };
        let told = OrderDetails { security, number: order_number, what: what_exit, order_type: its_type.name, price, buying: false, size: Size::Units(-units), decided_at, received_at: moment };
        place_of_each[place] = Some(run.orders.all.len());
        run.orders.waiting.push(run.orders.all.len());
        let fills_in = settings.fills_in(its_type.name);
        run.orders.all.push(HeldOrder::waiting(told, its_type, None, Expiry::WhenCancelled, fills_in));
    }
    if run.orders.all.len() == first + 2 {
        run.orders.all[first].other_exit = Some(first + 1);
        run.orders.all[first + 1].other_exit = Some(first);
    }
    let looked_for = run.orders.exits_looked_for.len();
    run.orders.exits_looked_for.push(ExitsLookedFor { stop_loss: place_of_each[0], take_profit: place_of_each[1], next_bar: entry.bar_number, entry, over: false });
    run.orders.exits_looked_for_of_each[security].push(looked_for);
    let at_once = if learned.which == FIRST_PRICE {
        first_price_for_the_exits(&mut run.orders, looked_for, filled.bar_number, &bar, sessions, ways)
    } else {
        let known_whole = tape.handed(security, learned.happened_at, moment);
        look_for_the_exits(&mut run.orders, looked_for, &known_whole, sessions, ways, finer, &mut run.replayed.cases_that_cannot_be_told)
    };
    if let Some(exit) = at_once {
        at_this_moment.push(Reverse((SALE, exit.place, found.len())));
        found.push(exit);
    }
    Ok(())
}

// Learns what has become known by a moment of the bars of every security something is looked for in, and settles it:
// each thing in the order it became known in, and the fills it brings at once, sales before purchases. The first price
// of a bar that starts at the very moment asked, where it is known as the bar starts, comes after that moment's
// decisions: it is left for the next time unless `with_the_bars_that_start_then`.
#[allow(clippy::too_many_arguments)]
fn learn<Finer: HoldsFinerBars, Failure>(
    run: &mut Replaying,
    up_to: i64,
    with_the_bars_that_start_then: bool,
    tape: &Tape,
    sessions: Option<&Sessions>,
    settings: &Settings,
    ways: &mut BrokerWays,
    finer: &mut Finer,
) -> Result<(), Stopped<Failure>> {
    let mut learned: Vec<Learned> = Vec::new();
    for security in 0..tape.securities() {
        if !run.orders.anything_is_looked_for_in(security) {
            continue;
        }
        let mut bar_number = run.orders.first_prices_looked_at[security];
        while let Some((start, known_at)) = tape.first_price_known(security, bar_number, up_to) {
            if known_at == up_to && start == up_to && !with_the_bars_that_start_then {
                break;
            }
            learned.push(Learned { known_at, happened_at: start, which: FIRST_PRICE, security, bar_number });
            bar_number += 1;
        }
        run.orders.first_prices_looked_at[security] = bar_number;
        let mut bar_number = run.orders.whole_bars_looked_at[security];
        while let Some((end, known_at)) = tape.whole_bar_known(security, bar_number, up_to) {
            learned.push(Learned { known_at, happened_at: end, which: WHOLE_BAR, security, bar_number });
            bar_number += 1;
        }
        run.orders.whole_bars_looked_at[security] = bar_number;
    }
    learned.sort_unstable();
    let mut next = 0;
    while next < learned.len() {
        let first_of_them = learned[next];
        let mut found: Vec<Found> = Vec::new();
        while next < learned.len() && (learned[next].known_at, learned[next].happened_at, learned[next].which) == (first_of_them.known_at, first_of_them.happened_at, first_of_them.which) {
            look_at(run, &learned[next], tape, sessions, ways, finer, &mut found)?;
            next += 1;
        }
        let mut at_this_moment: FoundAtOneMoment = BinaryHeap::new();
        for (among_them, each) in found.iter().enumerate() {
            let side = if run.orders.all[each.place].size.buys() { PURCHASE } else { SALE };
            at_this_moment.push(Reverse((side, each.place, among_them)));
        }
        while let Some(Reverse((side, place, among_them))) = at_this_moment.pop() {
            let order = &run.orders.all[place];
            if order.done {
                continue;
            }
            let held = run.account.units[order.security];
            let waits_for_the_purchases = match order.size {
                Size::EveryUnit => true,
                Size::Units(units) => -units > held,
                Size::Money(money) => -money > held * found[among_them].price_shown,
            };
            if side == SALE && waits_for_the_purchases && a_purchase_of_it_is_still_to_settle(&at_this_moment, &run.orders, order.security) {
                at_this_moment.push(Reverse((SALE_AFTER_THE_PURCHASES, place, among_them)));
                continue;
            }
            let filled = found[among_them];
            settle_a_fill(run, filled, &first_of_them, tape, sessions, settings, ways, finer, &mut at_this_moment, &mut found)?;
        }
    }
    Ok(())
}

// The order the bars that could not tell are listed in: by their end, their security, and then what each allowed, took
// and was settled by, so that two runs that find the same cases list them the same.
fn in_the_order_of_their_bars(one: &CaseThatCannotBeTold, other: &CaseThatCannotBeTold) -> std::cmp::Ordering {
    (one.moment, one.security, one.possible, one.taken as u8, one.settled_by).cmp(&(other.moment, other.security, other.possible, other.taken as u8, other.settled_by))
}

// One account replayed over the bars of its securities, on one clock: everything takes effect at the moment its dataset
// says it is known, and nothing has an earlier moment of its own. At each moment of decision, whoever decides is given
// the account as it stands, and names the share of its worth it wants in some securities, the orders it places and the
// orders it cancels. A share becomes a market order stated in money. The broker fills each order in the first bar that
// lets it, among the bars that start while the order waits; which price it gets is said by the bar, and the fill takes
// effect as that price becomes known. What the broker does that can be modelled in more than one way is asked of its
// ways (broker/ways/). An order that fills with exits closes what it bought by them; a bar that cannot tell which exit
// came first is settled by finer bars, where there are any, then by the ways' resolver, and listed. An event changes
// the units held as the day it takes effect starts, and the cash it pays counts in the account's worth from then and
// reaches its cash when the ways say. The account is valued for each official close from its first decision on, as that
// close's price becomes known. An order not yet filled as an event changes its security's units is cancelled, and so
// are the exits of a position held then.
#[allow(clippy::too_many_arguments)]
pub fn account_replayed<Decider: Decides, Finer: HoldsFinerBars>(
    tape: &Tape,
    official_prices: &[OfficialPrices],
    given: &[GivenByAnEvent],
    moments_of_decision: &[i64],
    decider: &mut Decider,
    finer: &mut Finer,
    sessions: Option<&Sessions>,
    settings: &Settings,
    ways: &mut BrokerWays,
) -> Result<Replayed, Stopped<Decider::Failure>> {
    let securities = tape.securities();
    let stretches = Stretches { length: tape.length(), sessions };
    let mut to_value_each: Vec<ToValueIt> = Vec::with_capacity(securities);
    for _ in 0..securities {
        to_value_each.push(ToValueIt { last_fill: (i64::MIN, f64::NAN), handed_out_at: (i64::MIN, f64::NAN), changes_of_units: Vec::new() });
    }
    let mut run = Replaying {
        account: Account::new(settings.starting_cash, securities),
        to_value_each,
        orders: OrderBook {
            all: Vec::new(),
            waiting: Vec::new(),
            share_orders_of_each: vec![Vec::new(); securities],
            looked_for_of_each: vec![Vec::new(); securities],
            exits_looked_for: Vec::new(),
            exits_looked_for_of_each: vec![Vec::new(); securities],
            first_prices_looked_at: vec![0; securities],
            whole_bars_looked_at: vec![0; securities],
            cancels_of_numbers: Vec::new(),
        },
        receivables: Vec::new(),
        not_yet_paid: 0.0,
        clock: BinaryHeap::new(),
        replayed: Replayed {
            fills: Vec::new(),
            valued_at: Vec::new(),
            cash: Vec::new(),
            worth: Vec::new(),
            units_held: Vec::new(),
            orders_that_traded_nothing: Vec::new(),
            handed_out_with_no_price: Vec::new(),
            cases_that_cannot_be_told: Vec::new(),
            cash_paid_with_no_pay_date: Vec::new(),
            time_rule_broken: Vec::new(),
            changes_by_events: Vec::new(),
            interest_paid: Vec::new(),
        },
        account_last_changed_at: i64::MIN,
        it_changed_since_it_was_last_valued: false,
        units_at_the_valuing_before: vec![0.0; securities],
    };
    let mut fills_seen_by_a_decision = 0;
    let mut first_decision = i64::MAX;
    for moment in moments_of_decision {
        first_decision = first_decision.min(*moment);
    }
    // Each official close, with the moment the last of its prices is known from: the account is valued for it then.
    let mut closes: Vec<(i64, i64)> = Vec::new();
    for official in official_prices {
        for (end, known_from) in official.ends.iter().zip(official.known_from) {
            closes.push((*end, known_from + official.known_step));
        }
    }
    closes.sort_unstable();
    let mut valued_for: Vec<(i64, i64)> = Vec::new();
    for (close, known_at) in closes {
        match valued_for.last_mut() {
            Some((last, known_from)) if *last == close => *known_from = (*known_from).max(known_at),
            _ => valued_for.push((close, known_at)),
        }
    }
    // A switch of the experiment, read from the environment: with DOKIMOS_MODEL_VALUED=at_the_close the account is
    // valued at each close's own moment, as the product's core does, and not as that close's price becomes known. It
    // tells apart what the one clock changes in the record of a valuing from what it changes in a run.
    let valued_at_the_close = match std::env::var("DOKIMOS_MODEL_VALUED") {
        Ok(stated) => stated == "at_the_close",
        Err(_) => false,
    };
    let mut last_close = i64::MIN;
    for (number, (close, known_from)) in valued_for.iter().enumerate() {
        last_close = *close;
        if *close >= first_decision {
            run.clock.push(Reverse((if valued_at_the_close { *close } else { (*known_from).max(*close) }, VALUING, 0, number)));
        }
    }
    for (number, event) in given.iter().enumerate() {
        run.clock.push(Reverse((event.moment, WHAT_AN_EVENT_GIVES, 0, number)));
    }
    // The decisions are asked at their own moments, in the order of their moments.
    let mut decisions_in_order: Vec<(i64, usize)> = Vec::with_capacity(moments_of_decision.len());
    for (number, moment) in moments_of_decision.iter().enumerate() {
        decisions_in_order.push((*moment, number));
    }
    decisions_in_order.sort_unstable();
    let mut decisions_asked = 0;
    // Interest on cash is paid as each session's day starts, for the time since it was last paid, from the first
    // decision to the last close.
    let mut interest_paid_until = first_decision;
    if let Some(sessions) = sessions
        && last_close > i64::MIN
        && !settings.cash_rate.is_empty()
    {
        for (number, starts) in sessions.pre_market_starts.iter().enumerate() {
            if *starts > first_decision && *starts <= last_close {
                run.clock.push(Reverse((*starts, INTEREST_IS_PAID, 0, number)));
            }
        }
    }

    loop {
        let decision = decisions_in_order.get(decisions_asked).copied();
        let the_clock_comes_first = match (run.clock.peek(), decision) {
            (Some(Reverse((moment, what, _, _))), Some((decided_at, _))) => (*moment, *what) < (decided_at, DECISION),
            (Some(_), None) => true,
            (None, _) => false,
        };
        let (moment, what, number) = if the_clock_comes_first {
            match run.clock.pop() {
                Some(Reverse((moment, what, _, number))) => (moment, what, number),
                None => break,
            }
        } else {
            match decision {
                Some((decided_at, number)) => {
                    decisions_asked += 1;
                    (decided_at, DECISION, number)
                }
                None => break,
            }
        };
        learn(&mut run, moment, false, tape, sessions, settings, ways, finer)?;
        if what == VALUING {
            valued(moment, valued_for[number].0, &run.account, official_prices, &run.to_value_each, run.not_yet_paid, &mut run.units_at_the_valuing_before, &mut run.replayed);
            run.it_changed_since_it_was_last_valued = false;
        } else if what == INTEREST_IS_PAID {
            let interest = interest_on(run.account.cash, interest_paid_until, moment, &settings.cash_rate, ways);
            interest_paid_until = moment;
            if interest != 0.0 {
                run.account.be_paid(interest);
                run.replayed.interest_paid.push((moment, interest));
                (run.account_last_changed_at, run.it_changed_since_it_was_last_valued) = (moment, true);
            }
        } else if what == WHAT_AN_EVENT_GIVES {
            let event = &given[number];
            if event.units_for_each_held != 1.0 {
                run.to_value_each[event.security].changes_of_units.push((moment, event.units_for_each_held));
            }
            // A change of a security's units cancels, at this moment, the orders of it still waiting and the exits of
            // a position held in it. The ways are asked about each now, as the change comes. A bar that started before
            // the change and is not known yet would bring fills in the units of before: the engine does not adjust
            // those, so such a run stops.
            if event.unit_is_given_up || event.units_for_each_held != 1.0 {
                if run.orders.anything_is_looked_for_in(event.security) && !tape.bars_that_started_before_are_known(event.security, moment, moment) {
                    return Err(Stopped::NotBuilt { what: "a bar that becomes known only after its security's units have changed, which the engine does not adjust for yet", security: event.security, moment });
                }
                for place in std::mem::take(&mut run.orders.looked_for_of_each[event.security]) {
                    if run.orders.all[place].done || !run.orders.all[place].looked_for {
                        continue;
                    }
                    if ways.orders_when_units_change.kept(&WaitingOrder { order: run.orders.all[place].as_told(), change_at: moment }) {
                        return Err(Stopped::NotBuilt { what: KEPT_ACROSS_A_CHANGE, security: event.security, moment });
                    }
                    run.orders.all[place].done = true;
                    run.orders.all[place].looked_for = false;
                    run.orders.list_as_trading_nothing(place, &mut run.replayed.orders_that_traded_nothing);
                }
                for looked_for in std::mem::take(&mut run.orders.exits_looked_for_of_each[event.security]) {
                    if run.orders.exits_looked_for[looked_for].over {
                        continue;
                    }
                    for place in [run.orders.exits_looked_for[looked_for].stop_loss, run.orders.exits_looked_for[looked_for].take_profit].into_iter().flatten() {
                        if ways.orders_when_units_change.kept(&WaitingOrder { order: run.orders.all[place].as_told(), change_at: moment }) {
                            return Err(Stopped::NotBuilt { what: KEPT_ACROSS_A_CHANGE, security: event.security, moment });
                        }
                    }
                    run.orders.exits_are_over(looked_for);
                }
            }
            let held = run.account.units[event.security];
            if held == 0.0 {
                continue;
            }
            let other_held = match event.other {
                Some(other) => run.account.units[other],
                None => 0.0,
            };
            if event.account_cannot_take_it {
                if event.unit_is_given_up && !ways.exits_with_no_payout.stops_the_run(&ExitWithoutPayout { security: event.security, moment, units: held }) {
                    return Err(Stopped::NotBuilt { what: "a share that left with no payout stated, valued otherwise than by stopping the run", security: event.security, moment });
                }
                return Err(Stopped::GaveWhatTheAccountCannotTake { security: event.security, moment });
            }
            let cash = held * event.cash_for_each_held;
            if cash != 0.0 {
                if event.cash_paid_on.is_none() {
                    run.replayed.cash_paid_with_no_pay_date.push((moment, event.security));
                }
                let paid_at = ways.event_cash.paid_at(&CashFromEvent { security: event.security, takes_effect: moment, known_from: event.cash_known_from, pay_date: event.cash_paid_on, cash });
                if paid_at <= moment {
                    run.account.be_paid(cash);
                    run.replayed.changes_by_events.push((moment, event.security, 0.0, cash));
                } else {
                    be_owed(event.security, cash, paid_at, event.cash_known_from, &mut run.receivables, &mut run.not_yet_paid, &mut run.clock);
                }
            }
            if event.units_of_another > 0.0 {
                match event.other {
                    Some(other) => {
                        run.account.be_handed(other, held * event.units_of_another);
                        run.replayed.changes_by_events.push((moment, other, held * event.units_of_another, 0.0));
                        run.to_value_each[other].handed_out_at = (moment, event.price_of_one_of_them);
                    }
                    None if event.price_of_one_of_them.is_nan() => run.replayed.handed_out_with_no_price.push((moment, event.security)),
                    None => {
                        let worth = held * event.units_of_another * event.price_of_one_of_them;
                        let paid_at = ways.event_cash.paid_at(&CashFromEvent { security: event.security, takes_effect: moment, known_from: event.price_known_from, pay_date: event.cash_paid_on, cash: worth });
                        be_owed(event.security, worth, paid_at, event.price_known_from, &mut run.receivables, &mut run.not_yet_paid, &mut run.clock);
                    }
                }
            }
            let units_one_becomes = if event.unit_is_given_up { 0.0 } else { event.units_for_each_held };
            run.account.each_unit_becomes(event.security, units_one_becomes);
            if units_one_becomes != 1.0 {
                run.replayed.changes_by_events.push((moment, event.security, run.account.units[event.security] - held, 0.0));
            }
            // The ways are asked about a fraction of a unit the event leaves on a holding of whole units. A holding that
            // had a fraction already is one the broker trades in fractions, and it keeps the fraction.
            let mut touched = vec![(event.security, held)];
            if let Some(other) = event.other {
                touched.push((other, other_held));
            }
            for (security, before) in touched {
                let units = run.account.units[security];
                let fraction = units - units.floor();
                if before == before.floor() && fraction > 1e-9 && !ways.fractions_after_events.kept(&FractionLeft { security, moment, units, fraction }) {
                    return Err(Stopped::NotBuilt { what: "a fraction of a unit an event leaves, paid out, which the engine does not do yet", security, moment });
                }
            }
            (run.account_last_changed_at, run.it_changed_since_it_was_last_valued) = (moment, true);
        } else if what == RECEIVABLE_IS_PAID {
            if moment >= AFTER_EVERY_BAR {
                continue;
            }
            run.receivables[number].paid = true;
            run.account.be_paid(run.receivables[number].worth);
            run.replayed.changes_by_events.push((moment, run.receivables[number].security, 0.0, run.receivables[number].worth));
            run.not_yet_paid -= run.receivables[number].worth;
            (run.account_last_changed_at, run.it_changed_since_it_was_last_valued) = (moment, true);
        } else {
            run.orders.settle_what_can_no_longer_fill(tape, &stretches, moment, &mut run.replayed.orders_that_traded_nothing);
            let mut worth_of_each_holding = vec![0.0; securities];
            for security in 0..securities {
                if run.account.units[security] != 0.0 {
                    let official = &official_prices[security];
                    worth_of_each_holding[security] = run.account.units[security] * price_to_value_at(official.known_from, official, &run.to_value_each[security], moment - official.known_step, false);
                }
            }
            let as_known = AccountAsKnown {
                cash: run.account.cash,
                units: &run.account.units,
                worth_of_each_holding: &worth_of_each_holding,
                fills_since_the_decision_before: &run.replayed.fills[fills_seen_by_a_decision..],
                orders_not_yet_filled: run.orders.waiting_as_a_decision_sees_them(),
                receivable: receivable_as_known(&run.receivables, moment),
            };
            let receivable_now = as_known.receivable;
            let decided = match decider.decided(moment, &as_known) {
                Ok(decided) => decided,
                Err(failure) => return Err(Stopped::DecisionFailed(failure)),
            };
            fills_seen_by_a_decision = run.replayed.fills.len();
            for number in decided.cancelled {
                if let Some(order) = run.orders.first_still_held(number) {
                    let reaches_at = run.orders.a_cancel_reaches_the_broker_at(ways, order, moment);
                    run.orders.cancel_from(number, moment, reaches_at);
                }
            }
            let mut placed = Vec::with_capacity(decided.shares.len() + decided.orders.len());
            for (security, share) in decided.shares {
                // A share is a target: the share of the account's worth wanted in the security. An earlier share order
                // the broker still has is cancelled, unless it may still fill before the cancel can take it out of a
                // bar: then it stays, and its money counts as bought or sold.
                let (mut money_on_its_way, mut bought_on_its_way, mut sold_off_on_its_way) = (0.0, false, false);
                for place in run.orders.share_orders_still_held(security) {
                    let reaches_at = run.orders.a_cancel_reaches_the_broker_at(ways, place, moment);
                    if run.orders.it_may_still_fill(tape, &stretches, place, reaches_at, moment) {
                        match run.orders.all[place].size {
                            Size::Money(money) => {
                                money_on_its_way += money;
                                bought_on_its_way |= money > 0.0;
                            }
                            Size::EveryUnit => {
                                money_on_its_way -= worth_of_each_holding[security];
                                sold_off_on_its_way = true;
                            }
                            Size::Units(_) => {}
                        }
                    } else {
                        run.orders.all[place].no_bar_from = run.orders.all[place].no_bar_from.min(reaches_at);
                    }
                }
                let size = if share == 0.0 {
                    if bought_on_its_way || (run.account.units[security] > 0.0 && !sold_off_on_its_way) { Size::EveryUnit } else { continue }
                } else {
                    let money = money_to_move(run.account.cash + receivable_now, &worth_of_each_holding, security, share) - money_on_its_way;
                    if money != 0.0 { Size::Money(money) } else { continue }
                };
                placed.push((PlacedOrder { security, order_type: at_the_market(), size, expiry: Expiry::WhenCancelled, exits: None, number: 0 }, true));
            }
            for order in decided.orders {
                placed.push((order, false));
            }
            for (order, a_share) in placed {
                let security = order.security;
                if a_share {
                    run.orders.share_orders_of_each[security].push(run.orders.all.len());
                }
                run.orders.place(tape, sessions, settings, ways, order, moment);
            }
        }
    }
    learn(&mut run, AFTER_EVERYTHING, true, tape, sessions, settings, ways, finer)?;
    // An order still waiting as everything is known has traded nothing.
    for place in 0..run.orders.all.len() {
        if run.orders.all[place].looked_for && !run.orders.all[place].done {
            run.orders.list_as_trading_nothing(place, &mut run.replayed.orders_that_traded_nothing);
        }
    }
    // The two lists are given in a stated order, not in the order things were found in: the orders that traded nothing by
    // the moment each was decided and its security, the bars that could not tell by their end and their security.
    run.replayed.orders_that_traded_nothing.sort_unstable();
    run.replayed.cases_that_cannot_be_told.sort_by(in_the_order_of_their_bars);
    // What changed the account after it was last valued is shown in one more valuing, at the moment of the last change.
    // A sum whose day of payment lies after the dataset's last session is still owed then, and counts in that worth.
    if run.it_changed_since_it_was_last_valued {
        valued(run.account_last_changed_at, run.account_last_changed_at, &run.account, official_prices, &run.to_value_each, run.not_yet_paid, &mut run.units_at_the_valuing_before, &mut run.replayed);
    }
    Ok(run.replayed)
}

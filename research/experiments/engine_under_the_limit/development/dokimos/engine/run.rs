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
// it states (no number at the market), the session types its type fills in, and how long it waits. Once its fill is found: the price the bars show there,
// the place of its bar among its security's bars, where in the bar it fills, and the point of the clock it fills at.
// Until then it is looked for among the bars as they are handed over: the bar to look at next, the bars it has been
// active in, and the moment a change of its security's units cancels it from, once one has come. `lapses_at` is the
// moment it was found to lapse at, never until it is found; `waits_until` is the moment its waiting ends by the clock,
// stated as it is placed. An order is listed as having traded nothing once.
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
    price_shown: f64,
    bar_number: usize,
    anchor: Anchor,
    fills_at: Option<(i64, u8)>,
    lapses_at: i64,
    waits_until: i64,
    done: bool,
    other_exit: Option<usize>,
    looked_for: bool,
    next_bar: usize,
    active_in: usize,
    cancelled_from: i64,
    listed_as_trading_nothing: bool,
    fills_in: [bool; 3],
}

impl HeldOrder {
    // An order the broker has, as its ways are told of it, with its type and its exits, its fill not yet found: by the
    // clock it waits until `waits_until`.
    fn waiting(told: OrderDetails, its_type: NamedOrderType, exits: Option<Box<OrderExits>>, expiry: Expiry, waits_until: i64, fills_in: [bool; 3]) -> HeldOrder {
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
            price_shown: f64::NAN,
            bar_number: 0,
            anchor: Anchor::Open,
            fills_at: None,
            lapses_at: i64::MAX,
            waits_until,
            done: false,
            other_exit: None,
            looked_for: false,
            next_bar: 0,
            active_in: 0,
            cancelled_from: i64::MAX,
            listed_as_trading_nothing: false,
            fills_in,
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

// What the market does at one moment, in this order. First the bars whose stretch ends then are looked at for what
// waits. Then, what ends at a moment comes before what starts at it: the fills at the close of a bar that ends then,
// and the valuing at an official close; then, as a day starts, the interest on the cash held until then, what events
// give, and the cash owed that is paid then; then the cancels that act then, the decisions, the first prices of the
// bars that start then, and the fills at those opens. The market is replayed in this order and no other. A look at
// bars waits until their prices are known, and everything after it in this order waits behind it; a decision does not
// wait: it is asked at its own moment, and shown the account as far as it has been replayed by then.
const HANDING_OVER: u8 = 0;
const FILL_AT_A_CLOSE: u8 = 1;
const VALUING: u8 = 2;
const INTEREST_IS_PAID: u8 = 3;
const WHAT_AN_EVENT_GIVES: u8 = 4;
const RECEIVABLE_IS_PAID: u8 = 5;
const CANCEL: u8 = 6;
const DECISION: u8 = 7;
// The first prices of the bars that start at a moment are looked at here, after everything that ends, is given, is
// cancelled or is decided at that moment, for the fills at that open, which come next.
const FIRST_PRICES_KNOWN: u8 = 8;
const FILL_AT_AN_OPEN: u8 = 9;
// At one instant sales fill before purchases, since they pay for them. A sale that needs units a purchase of its own
// security buys at that instant, or that sells every unit, fills after the purchases of that instant (§22.3, rule 4).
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

// The account valued at a moment: each holding at the price to value it at then (an official price whose bar has
// ended), with its cash and what it is owed and not yet paid. The units held are listed for each security held then,
// and for each held at the valuing before, a holding sold off since showing as nought; so where two valuings share a
// moment, the last row of each security there is the last valuing's.
fn valued(
    moment: i64,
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
            price_of_each_security[security] = price_to_value_at(official.ends, official, &to_value_each[security], moment, true);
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

// What a cancel acts on: the orders of a number, a position's exits among them, or one order, which a share decision
// replaces.
#[derive(Clone, Copy)]
enum Cancelled {
    Number(u64),
    Order(usize),
}

// The exits of a position, looked for among the bars as they are handed over: the entry they close, the orders that
// are its stop-loss and its take-profit, and the bar to look at next.
struct ExitsLookedFor {
    entry: Entry,
    stop_loss: Option<usize>,
    take_profit: Option<usize>,
    next_bar: usize,
    over: bool,
}

// The orders of a run and where each stands: every order, those that may still fill, the share orders of each security
// that may, and the cancels decided. And what is still looked for among the bars as they are handed over: the orders
// of each security with no fill found yet, and the exits of each position still held.
struct OrderBook {
    all: Vec<HeldOrder>,
    waiting: Vec<usize>,
    share_orders_of_each: Vec<Vec<usize>>,
    cancels: Vec<Cancelled>,
    looked_for_of_each: Vec<Vec<usize>>,
    exits_looked_for: Vec<ExitsLookedFor>,
    exits_looked_for_of_each: Vec<Vec<usize>>,
}

// The moment an order's waiting ends for a decision that looks at it, where no fill has been found: the end of the last
// stretch that starts before its expiry, which is the last a bar it can fill in may cover. Never, for one that waits
// until it is cancelled or for a number of bars: that end is found as its bars are handed over.
fn waiting_ends_at(expiry: Expiry, stretches: &Stretches) -> i64 {
    match expiry {
        Expiry::BarsStartingBefore(moment) => match stretches.under_way_at(moment) {
            Some((_, end)) => end,
            None => moment,
        },
        _ => i64::MAX,
    }
}

impl OrderBook {
    // Places an order decided at `decided_at`. The broker has it at the moment its ways say. Nothing is known yet of
    // where it fills: it is looked for among the bars as each is handed over, before it expires or its security's
    // units change, which cancels it. An order until the end of its day waits until the end of the day the broker has
    // it in.
    fn place(&mut self, sessions: Option<&Sessions>, stretches: &Stretches, settings: &Settings, ways: &BrokerWays, order: PlacedOrder, decided_at: i64) {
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
        let mut placed = HeldOrder::waiting(told, order.order_type, order.exits, expiry, waiting_ends_at(expiry, stretches), settings.fills_in(what));
        placed.looked_for = true;
        self.looked_for_of_each[order.security].push(self.all.len());
        self.waiting.push(self.all.len());
        self.all.push(placed);
    }

    fn anything_is_looked_for(&self) -> bool {
        for looked_for in &self.looked_for_of_each {
            if !looked_for.is_empty() {
                return true;
            }
        }
        for looked_for in &self.exits_looked_for_of_each {
            if !looked_for.is_empty() {
                return true;
            }
        }
        false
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

    // Whether a purchase of a security the broker has is still to fill at a point of the clock.
    fn a_purchase_still_to_fill_at(&self, point: (i64, u8), security: usize) -> bool {
        for place in &self.waiting {
            let order = &self.all[*place];
            if order.security == security && !order.done && order.size.buys() && order.fills_at == Some(point) {
                return true;
            }
        }
        false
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

    // The moment a cancel of an order decided at `decided_at` acts from. It reaches the broker as an order would, after
    // the ways' latency. Where it arrives inside a stretch of the table's clock, it acts as that stretch ends, and the
    // stretch keeps whatever its bar did, since nothing in a bar says what came first in it (§7.6, rule C); whether the
    // stretch has a bar is not asked, since nothing can know it yet. Otherwise it acts as it arrives.
    fn cancel_acts_at(&self, tape: &Tape, stretches: &Stretches, ways: &BrokerWays, order: usize, decided_at: i64) -> i64 {
        let held = &self.all[order];
        let sent = SentOrder {
            security: held.security, number: held.number, what: held.what, order_type: held.its_type.name, price: held.price, buying: held.size.buys(), size: held.size,
            expiry: held.expiry, exits: None, decided_at,
        };
        let arrives = ways.latency.received_at(&sent);
        if !stretches.it_states_a_clock() {
            return match tape.end_of_a_bar_under_way_with_no_clock(held.security, arrives) {
                Some(end) => end,
                None => arrives,
            };
        }
        match stretches.under_way_at(arrives) {
            Some((_, end)) => end,
            None => arrives,
        }
    }

    // Whether an order at the market may still fill before a cancel acts, as far as is known by a moment. Such an order
    // fills in the first stretch it is active in that has a bar: at that stretch's first price where the broker had it
    // by the stretch's start, at its close where it had it inside. So it may still fill where one of those points lies
    // before the cancel acts, in a stretch it can fill in that is not known to have no bar. The stretches looked at
    // while it waited, those that ended by `looked_up_to`, had none for it.
    fn it_may_fill_before_a_cancel_acts(&self, tape: &Tape, stretches: &Stretches, order: usize, acts_at: i64, looked_up_to: i64, known_by: i64) -> bool {
        let held = &self.all[order];
        if !stretches.it_states_a_clock() {
            return false;
        }
        let from = held.received_at.max(looked_up_to);
        let mut stretch = match stretches.under_way_at(from) {
            Some(under_way) => Some(under_way),
            None => stretches.first_starting_from(from),
        };
        while let Some((start, end)) = stretch {
            if start >= acts_at {
                break;
            }
            let its_fill_would_come_first = if held.received_at <= start { true } else { end <= acts_at };
            if its_fill_would_come_first && stretches.it_can_fill_from(start, &held.fills_in) && !tape.it_is_known_to_have_no_bar(held.security, start, end, known_by) {
                return true;
            }
            stretch = stretches.first_starting_from(end);
        }
        false
    }

    // A cancel acting now: every order it names that has not filled is done, and listed as having traded nothing.
    fn cancel(&mut self, cancelled: Cancelled, traded_nothing: &mut Vec<(i64, usize)>) {
        let mut each = Vec::new();
        match cancelled {
            Cancelled::Order(order) => each.push(order),
            Cancelled::Number(number) => {
                for place in &self.waiting {
                    if self.all[*place].number == number {
                        each.push(*place);
                    }
                }
            }
        }
        for place in each {
            if !self.all[place].done {
                self.all[place].done = true;
                self.all[place].looked_for = false;
                self.list_as_trading_nothing(place, traded_nothing);
            }
        }
    }

    // The orders still waiting at a moment, as a decision sees them: those not done and not found to have lapsed. An
    // order whose waiting has ended by the clock is still shown while a look at bars is to come, since that look may
    // find it filled; where none is to come, it has lapsed.
    fn waiting_at(&mut self, moment: i64, no_look_is_to_come: bool) -> Vec<UnfilledOrder> {
        let mut still = Vec::with_capacity(self.waiting.len());
        let mut seen = Vec::with_capacity(self.waiting.len());
        for number in &self.waiting {
            let order = &self.all[*number];
            if order.done || order.price_shown.is_nan() && (order.lapses_at <= moment || order.waits_until <= moment && no_look_is_to_come) {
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
}

// Whether nothing more can fill what ends at a moment, an order or a position's exits: every stretch that starts before
// that moment has ended by `now`, so every bar it could fill in has been handed over and looked at. A table that states
// no clock cannot say so.
fn every_bar_before_has_been_looked_at(ends_at: i64, now: i64, stretches: &Stretches) -> bool {
    if ends_at == i64::MAX || !stretches.it_states_a_clock() {
        return false;
    }
    let last_end = match stretches.under_way_at(ends_at) {
        Some((_, end)) => end,
        None => ends_at,
    };
    now >= last_end
}

// Puts the next looks at bars on the clock, where something is looked for and none is on the clock yet: at the next
// moment a stretch ends or starts after a moment, by the table's clock, and not after the bars end. At such a moment the
// bars that end then are looked at, and then the first prices of those that start then. It answers the moment of the
// looks that are on the clock, or never.
fn next_looks_at_bars(orders: &OrderBook, tape: &Tape, stretches: &Stretches, after: i64, the_bars_end_at: i64, looked_next_at: i64, clock: &mut Clock) -> i64 {
    if looked_next_at < i64::MAX || !orders.anything_is_looked_for() {
        return looked_next_at;
    }
    let next = if stretches.it_states_a_clock() { stretches.next_edge_after(after) } else { tape.next_end_with_no_clock_after(after) };
    match next {
        Some(edge) if edge <= the_bars_end_at => {
            clock.push(Reverse((edge, HANDING_OVER, 0, 0)));
            clock.push(Reverse((edge, FIRST_PRICES_KNOWN, 0, 0)));
            edge
        }
        _ => i64::MAX,
    }
}

// Whether everything a look at bars needs is known by a moment: for every security something is looked for in, the
// whole bar of the stretch that ends at the look's moment, or the first price of the stretch that starts at it; or that
// the stretch has no bar. A table that states no clock has no stretches: every bar that had ended by then is known.
fn everything_a_look_needs_is_known(what: u8, edge: i64, known_by: i64, tape: &Tape, stretches: &Stretches, orders: &OrderBook) -> bool {
    let stretch = if what == HANDING_OVER { stretches.ending_at(edge) } else { stretches.starting_at(edge) };
    if let Some((start, end)) = stretch
        && let Some(settled_from) = tape.settled_for_every_security_from(start, end, what == HANDING_OVER)
        && settled_from <= known_by
    {
        return true;
    }
    for security in 0..tape.securities() {
        if orders.looked_for_of_each[security].is_empty() && orders.exits_looked_for_of_each[security].is_empty() {
            continue;
        }
        let settled = match stretch {
            Some((start, end)) if what == HANDING_OVER => tape.whole_bar_is_settled(security, start, end, known_by),
            Some((start, end)) => tape.first_price_is_settled(security, start, end, known_by),
            None => stretches.it_states_a_clock() || what != HANDING_OVER || tape.bars_that_ended_by_are_known(security, edge, known_by),
        };
        if !settled {
            return false;
        }
    }
    true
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

// Looks for the exits of one position among the bars handed over. One that fills is put on the clock at the moment it
// belongs to. It answers whether the exits are still looked for.
#[allow(clippy::too_many_arguments)]
fn look_for_the_exits<Finer: HoldsFinerBars>(
    orders: &mut OrderBook,
    number: usize,
    handed: &Bars,
    now: i64,
    sessions: Option<&Sessions>,
    stretches: &Stretches,
    ways: &BrokerWays,
    finer: &mut Finer,
    clock: &mut Clock,
    cases: &mut Vec<CaseThatCannotBeTold>,
) -> bool {
    let (stop_loss, take_profit) = (orders.exits_looked_for[number].stop_loss, orders.exits_looked_for[number].take_profit);
    let mut over = orders.exits_looked_for[number].over;
    for place in [stop_loss, take_profit].into_iter().flatten() {
        if orders.all[place].done {
            over = true;
        }
    }
    if over {
        orders.exits_looked_for[number].over = true;
        return false;
    }
    let looked = {
        let exits = Exits { stop_loss: exit_held(&orders.all, stop_loss), take_profit: exit_held(&orders.all, take_profit) };
        let looked_for = &orders.exits_looked_for[number];
        exit_that_fills(handed, &looked_for.entry, &exits, sessions, ways, finer, cases, looked_for.next_bar)
    };
    match looked {
        ExitsLooked::Filled(filled) => {
            let place = if filled.exit == Exit::Stop { stop_loss } else { take_profit };
            if let Some(place) = place {
                let at = if filled.at_the_open { FILL_AT_AN_OPEN } else { FILL_AT_A_CLOSE };
                clock.push(Reverse((filled.moment, at, SALE, place)));
                let held = &mut orders.all[place];
                (held.price_shown, held.bar_number, held.fills_at) = (filled.price, filled.bar_number, Some((filled.moment, at)));
            }
            orders.exits_looked_for[number].over = true;
            false
        }
        ExitsLooked::Cancelled => {
            orders.exits_looked_for[number].over = true;
            false
        }
        ExitsLooked::WaitFrom(next_bar) => {
            orders.exits_looked_for[number].next_bar = next_bar;
            if every_bar_before_has_been_looked_at(orders.exits_looked_for[number].entry.exits_cancelled_at, now, stretches) {
                orders.exits_looked_for[number].over = true;
                return false;
            }
            true
        }
    }
}

// Looks at the bars that had ended by a date and are known by a moment, for every order and every position's exits
// still looked for. A fill found is put on the clock at the moment it belongs to, and an order found to have lapsed is
// listed as having traded nothing. Nothing here is handed a bar that had not ended by the date, or that is not known.
#[allow(clippy::too_many_arguments)]
fn look_at_what_has_ended<Finer: HoldsFinerBars, Failure>(
    now: i64,
    known_by: i64,
    tape: &Tape,
    sessions: Option<&Sessions>,
    stretches: &Stretches,
    ways: &BrokerWays,
    finer: &mut Finer,
    orders: &mut OrderBook,
    clock: &mut Clock,
    replayed: &mut Replayed,
) -> Result<(), Stopped<Failure>> {
    for security in 0..tape.securities() {
        if orders.looked_for_of_each[security].is_empty() && orders.exits_looked_for_of_each[security].is_empty() {
            continue;
        }
        let handed = tape.handed(security, now, known_by);
        let looked_for = std::mem::take(&mut orders.looked_for_of_each[security]);
        let mut still = Vec::with_capacity(looked_for.len());
        for place in looked_for {
            if orders.all[place].done || !orders.all[place].looked_for {
                continue;
            }
            let (told, level, expiry) = (orders.all[place].as_told(), orders.all[place].level, orders.all[place].expiry);
            let (cancelled_from, next_bar, active_in) = (orders.all[place].cancelled_from, orders.all[place].next_bar, orders.all[place].active_in);
            let types = orders.all[place].fills_in;
            match where_an_order_fills(&handed, sessions, &types, &told, level, expiry, cancelled_from, ways, next_bar, active_in) {
                Looked::Fills(fill) => {
                    if fill.moment < told.received_at {
                        return Err(Stopped::FilledBeforeTheBrokerHadIt { security, moment: told.decided_at });
                    }
                    let at = if fill.at_the_open { FILL_AT_AN_OPEN } else { FILL_AT_A_CLOSE };
                    let side = if told.buying { PURCHASE } else { SALE };
                    clock.push(Reverse((fill.moment, at, side, place)));
                    let order = &mut orders.all[place];
                    (order.price_shown, order.bar_number, order.anchor, order.lapses_at, order.fills_at) = (fill.price, fill.bar_number, fill.anchor, fill.moment, Some((fill.moment, at)));
                    order.looked_for = false;
                }
                Looked::Lapses(at) => {
                    orders.all[place].lapses_at = at;
                    orders.all[place].looked_for = false;
                    orders.list_as_trading_nothing(place, &mut replayed.orders_that_traded_nothing);
                }
                Looked::Waits { next_bar, active_in } => {
                    let ends_at = match expiry {
                        Expiry::BarsStartingBefore(moment) => moment.min(cancelled_from),
                        _ => cancelled_from,
                    };
                    if every_bar_before_has_been_looked_at(ends_at, now, stretches) {
                        orders.all[place].lapses_at = ends_at;
                        orders.all[place].looked_for = false;
                        orders.list_as_trading_nothing(place, &mut replayed.orders_that_traded_nothing);
                    } else {
                        (orders.all[place].next_bar, orders.all[place].active_in) = (next_bar, active_in);
                        still.push(place);
                    }
                }
            }
        }
        orders.looked_for_of_each[security] = still;
        let exits = std::mem::take(&mut orders.exits_looked_for_of_each[security]);
        let mut still = Vec::with_capacity(exits.len());
        for number in exits {
            if look_for_the_exits(orders, number, &handed, now, sessions, stretches, ways, finer, clock, &mut replayed.cases_that_cannot_be_told) {
                still.push(number);
            }
        }
        orders.exits_looked_for_of_each[security] = still;
    }
    Ok(())
}

// Looks at the first price of the bar of each security that starts at a date, where it is known by a moment: for every
// order the broker has had from that bar's start, and the exits of every position held from it. A fill at that first
// price is put on the clock at the bar's start, the moment it belongs to. A table that states no clock has no stretch
// that starts at the date: the bar under way then is looked at.
#[allow(clippy::too_many_arguments)]
fn look_at_the_first_prices<Failure>(
    now: i64,
    known_by: i64,
    tape: &Tape,
    stretches: &Stretches,
    sessions: Option<&Sessions>,
    ways: &BrokerWays,
    orders: &mut OrderBook,
    clock: &mut Clock,
) -> Result<(), Stopped<Failure>> {
    for security in 0..tape.securities() {
        if orders.looked_for_of_each[security].is_empty() && orders.exits_looked_for_of_each[security].is_empty() {
            continue;
        }
        let Some((bar_number, at_its_open)) = tape.first_price_of_the_bar_under_way(security, now, known_by) else {
            continue;
        };
        if stretches.it_states_a_clock() && at_its_open.start != now {
            continue;
        }
        for among_them in 0..orders.looked_for_of_each[security].len() {
            let place = orders.looked_for_of_each[security][among_them];
            if orders.all[place].done || !orders.all[place].looked_for {
                continue;
            }
            let (told, level, expiry, cancelled_from) = (orders.all[place].as_told(), orders.all[place].level, orders.all[place].expiry, orders.all[place].cancelled_from);
            let ends_before = match expiry {
                Expiry::BarsStartingBefore(moment) => moment.min(cancelled_from),
                _ => cancelled_from,
            };
            let it_can_fill = match sessions {
                Some(sessions) => match sessions.type_of(at_its_open.start) {
                    Some(session_type) => orders.all[place].fills_in[session_type],
                    None => false,
                },
                None => true,
            };
            if at_its_open.start >= ends_before || !it_can_fill {
                continue;
            }
            if let Some(fill) = fill_at_the_open_of(bar_number, &at_its_open, &told, level, ways) {
                if fill.moment < told.received_at {
                    return Err(Stopped::FilledBeforeTheBrokerHadIt { security, moment: told.decided_at });
                }
                let side = if told.buying { PURCHASE } else { SALE };
                clock.push(Reverse((fill.moment, FILL_AT_AN_OPEN, side, place)));
                let order = &mut orders.all[place];
                (order.price_shown, order.bar_number, order.anchor, order.lapses_at, order.fills_at) = (fill.price, fill.bar_number, fill.anchor, fill.moment, Some((fill.moment, FILL_AT_AN_OPEN)));
                order.looked_for = false;
            }
        }
        for among_them in 0..orders.exits_looked_for_of_each[security].len() {
            let number = orders.exits_looked_for_of_each[security][among_them];
            look_at_the_first_price_for_the_exits(number, bar_number, &at_its_open, sessions, ways, orders, clock);
        }
    }
    Ok(())
}

// Looks at the first price of a bar under way for the exits of one position, where that bar is the next they are looked
// for in: an exit that price fills is put on the clock at the bar's start, the moment it belongs to.
fn look_at_the_first_price_for_the_exits(number: usize, bar_number: usize, at_its_open: &Bar, sessions: Option<&Sessions>, ways: &BrokerWays, orders: &mut OrderBook, clock: &mut Clock) {
    if orders.exits_looked_for[number].over || orders.exits_looked_for[number].next_bar != bar_number {
        return;
    }
    let (stop_loss, take_profit) = (orders.exits_looked_for[number].stop_loss, orders.exits_looked_for[number].take_profit);
    for place in [stop_loss, take_profit].into_iter().flatten() {
        if orders.all[place].done {
            return;
        }
    }
    let filled = {
        let exits = Exits { stop_loss: exit_held(&orders.all, stop_loss), take_profit: exit_held(&orders.all, take_profit) };
        exit_at_the_open_of(bar_number, at_its_open, &orders.exits_looked_for[number].entry, &exits, sessions, ways)
    };
    if let Some(filled) = filled {
        let place = if filled.exit == Exit::Stop { stop_loss } else { take_profit };
        if let Some(place) = place {
            clock.push(Reverse((filled.moment, FILL_AT_AN_OPEN, SALE, place)));
            let held = &mut orders.all[place];
            (held.price_shown, held.bar_number, held.fills_at) = (filled.price, filled.bar_number, Some((filled.moment, FILL_AT_AN_OPEN)));
        }
        orders.exits_looked_for[number].over = true;
    }
}

// The order the bars that could not tell are listed in: by their end, their security, and then what each allowed, took
// and was settled by, so that two runs that find the same cases list them the same.
fn in_the_order_of_their_bars(one: &CaseThatCannotBeTold, other: &CaseThatCannotBeTold) -> std::cmp::Ordering {
    (one.moment, one.security, one.possible, one.taken as u8, one.settled_by).cmp(&(other.moment, other.security, other.possible, other.taken as u8, other.settled_by))
}

// One account replayed over the bars of its securities. At each moment of decision, whoever decides is given the
// account as known then, and names the share of its worth it wants in some securities, the orders it places and the
// orders it cancels. A share becomes a market order stated in money. The broker fills each order where its bars first
// let it once it has the order. What the broker does that can be modelled in more than one way is asked of its ways
// (broker/ways/): among others when it has an order, the units that trade, the fees, half the spread and the slippage,
// a limit's penetration, and the outcome of a bar that cannot tell. An order that fills with exits closes what it
// bought by them; a bar that cannot tell which exit came first is settled by finer bars, where there are any, then by
// the ways' resolver, and listed. An event changes the units held as the day it takes effect starts, and the cash it
// pays counts in the account's worth from then and reaches its cash when the ways say. The account is valued at each
// official close from its first decision on. An order not yet filled as an event changes its security's units is
// cancelled, and so are the exits of a position held then: the only answer of the ways the engine applies yet.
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
    let the_bars_end_at = tape.ends_at();
    let mut account = Account::new(settings.starting_cash, securities);
    let mut to_value_each: Vec<ToValueIt> = Vec::with_capacity(securities);
    for _ in 0..securities {
        to_value_each.push(ToValueIt { last_fill: (i64::MIN, f64::NAN), handed_out_at: (i64::MIN, f64::NAN), changes_of_units: Vec::new() });
    }
    let mut orders = OrderBook {
        all: Vec::new(),
        waiting: Vec::new(),
        share_orders_of_each: vec![Vec::new(); securities],
        cancels: Vec::new(),
        looked_for_of_each: vec![Vec::new(); securities],
        exits_looked_for: Vec::new(),
        exits_looked_for_of_each: vec![Vec::new(); securities],
    };
    let mut receivables: Vec<Receivable> = Vec::new();
    let mut not_yet_paid = 0.0;
    let mut fills_seen_by_a_decision = 0;
    let mut account_last_changed_at = i64::MIN;
    let mut it_changed_since_it_was_last_valued = false;
    let mut units_at_the_valuing_before = vec![0.0; securities];
    // The moment of the next looks at bars that are on the clock, where anything is looked for; never, where nothing is.
    let mut handed_next_at = i64::MAX;
    // The moment up to which the bars that ended have been looked at: the moment of the last look at bars that ended.
    let mut looked_up_to = i64::MIN;
    let mut replayed = Replayed {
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
    };
    let mut first_decision = i64::MAX;
    for moment in moments_of_decision {
        first_decision = first_decision.min(*moment);
    }
    let mut closes: Vec<i64> = Vec::new();
    for official in official_prices {
        closes.extend_from_slice(official.ends);
    }
    closes.sort_unstable();
    closes.dedup();

    let mut clock: Clock = BinaryHeap::new();
    for (number, event) in given.iter().enumerate() {
        clock.push(Reverse((event.moment, WHAT_AN_EVENT_GIVES, 0, number)));
    }
    for (number, close) in closes.iter().enumerate() {
        if *close >= first_decision {
            clock.push(Reverse((*close, VALUING, 0, number)));
        }
    }
    // The decisions are no part of the market's clock: each is asked at its own moment, in the order of their moments.
    let mut decisions_in_order: Vec<(i64, usize)> = Vec::with_capacity(moments_of_decision.len());
    for (number, moment) in moments_of_decision.iter().enumerate() {
        decisions_in_order.push((*moment, number));
    }
    decisions_in_order.sort_unstable();
    let mut decisions_asked = 0;
    // Interest on cash is paid as each session's day starts, for the time since it was last paid, from the first
    // decision to the last close.
    let mut interest_paid_until = first_decision;
    if let (Some(sessions), Some(last_close)) = (sessions, closes.last()) {
        if !settings.cash_rate.is_empty() {
            for (number, starts) in sessions.pre_market_starts.iter().enumerate() {
                if *starts > first_decision && *starts <= *last_close {
                    clock.push(Reverse((*starts, INTEREST_IS_PAID, 0, number)));
                }
            }
        }
    }

    loop {
        // What is known is what is known at the next decision's moment, since nothing asks before it; after the last
        // decision, everything. The market's next step is taken where it comes before that decision in the market's
        // order and can be taken with what is known: a look at bars waits for their prices. Otherwise the decision is
        // asked, with the market replayed as far as it could be.
        let decision = decisions_in_order.get(decisions_asked).copied();
        let known_by = match decision {
            Some((decided_at, _)) => decided_at,
            None => AFTER_EVERYTHING,
        };
        let the_market_comes_first = match clock.peek() {
            Some(Reverse((moment, what, _, _))) => {
                let before_the_decision = match decision {
                    Some((decided_at, _)) => (*moment, *what) < (decided_at, DECISION),
                    None => true,
                };
                before_the_decision && ((*what != HANDING_OVER && *what != FIRST_PRICES_KNOWN) || everything_a_look_needs_is_known(*what, *moment, known_by, tape, &stretches, &orders))
            }
            None => false,
        };
        let (moment, what, side, number) = if the_market_comes_first {
            match clock.pop() {
                Some(Reverse(next)) => next,
                None => break,
            }
        } else {
            match decision {
                Some((decided_at, number)) => {
                    decisions_asked += 1;
                    (decided_at, DECISION, 0, number)
                }
                None => break,
            }
        };
        if what == HANDING_OVER {
            handed_next_at = i64::MAX;
            look_at_what_has_ended(moment, known_by, tape, sessions, &stretches, ways, finer, &mut orders, &mut clock, &mut replayed)?;
            looked_up_to = moment;
            handed_next_at = next_looks_at_bars(&orders, tape, &stretches, moment, the_bars_end_at, handed_next_at, &mut clock);
        } else if what == FIRST_PRICES_KNOWN {
            look_at_the_first_prices(moment, known_by, tape, &stretches, sessions, ways, &mut orders, &mut clock)?;
        } else if what == INTEREST_IS_PAID {
            let interest = interest_on(account.cash, interest_paid_until, moment, &settings.cash_rate, ways);
            interest_paid_until = moment;
            if interest != 0.0 {
                account.be_paid(interest);
                replayed.interest_paid.push((moment, interest));
                (account_last_changed_at, it_changed_since_it_was_last_valued) = (moment, true);
            }
        } else if what == WHAT_AN_EVENT_GIVES {
            let event = &given[number];
            if event.units_for_each_held != 1.0 {
                to_value_each[event.security].changes_of_units.push((moment, event.units_for_each_held));
            }
            // A change of a security's units cancels, from this moment, the orders of it still looked for and the exits
            // of a position held in it: no bar that starts from now on fills them. The ways are asked about each now,
            // as the change comes, since nothing told of it before. An order decided at this moment or after it stands:
            // one may be there already, since a decision does not wait for the market to be replayed up to it.
            if event.unit_is_given_up || event.units_for_each_held != 1.0 {
                for place in orders.looked_for_of_each[event.security].clone() {
                    if orders.all[place].done || !orders.all[place].looked_for || orders.all[place].cancelled_from <= moment || orders.all[place].decided_at >= moment {
                        continue;
                    }
                    if ways.orders_when_units_change.kept(&WaitingOrder { order: orders.all[place].as_told(), change_at: moment }) {
                        return Err(Stopped::NotBuilt { what: KEPT_ACROSS_A_CHANGE, security: event.security, moment });
                    }
                    orders.all[place].cancelled_from = moment;
                    orders.all[place].lapses_at = orders.all[place].lapses_at.min(moment);
                }
                for number in orders.exits_looked_for_of_each[event.security].clone() {
                    if orders.exits_looked_for[number].over || orders.exits_looked_for[number].entry.exits_cancelled_at <= moment {
                        continue;
                    }
                    for place in [orders.exits_looked_for[number].stop_loss, orders.exits_looked_for[number].take_profit].into_iter().flatten() {
                        if ways.orders_when_units_change.kept(&WaitingOrder { order: orders.all[place].as_told(), change_at: moment }) {
                            return Err(Stopped::NotBuilt { what: KEPT_ACROSS_A_CHANGE, security: event.security, moment });
                        }
                        orders.all[place].lapses_at = orders.all[place].lapses_at.min(moment);
                    }
                    orders.exits_looked_for[number].entry.exits_cancelled_at = moment;
                }
            }
            let held = account.units[event.security];
            if held == 0.0 {
                continue;
            }
            let other_held = match event.other {
                Some(other) => account.units[other],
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
                    replayed.cash_paid_with_no_pay_date.push((moment, event.security));
                }
                let paid_at = ways.event_cash.paid_at(&CashFromEvent { security: event.security, takes_effect: moment, known_from: event.cash_known_from, pay_date: event.cash_paid_on, cash });
                if paid_at <= moment {
                    account.be_paid(cash);
                    replayed.changes_by_events.push((moment, event.security, 0.0, cash));
                } else {
                    be_owed(event.security, cash, paid_at, event.cash_known_from, &mut receivables, &mut not_yet_paid, &mut clock);
                }
            }
            if event.units_of_another > 0.0 {
                match event.other {
                    Some(other) => {
                        account.be_handed(other, held * event.units_of_another);
                        replayed.changes_by_events.push((moment, other, held * event.units_of_another, 0.0));
                        to_value_each[other].handed_out_at = (moment, event.price_of_one_of_them);
                    }
                    None if event.price_of_one_of_them.is_nan() => replayed.handed_out_with_no_price.push((moment, event.security)),
                    None => {
                        let worth = held * event.units_of_another * event.price_of_one_of_them;
                        let paid_at = ways.event_cash.paid_at(&CashFromEvent { security: event.security, takes_effect: moment, known_from: event.price_known_from, pay_date: event.cash_paid_on, cash: worth });
                        be_owed(event.security, worth, paid_at, event.price_known_from, &mut receivables, &mut not_yet_paid, &mut clock);
                    }
                }
            }
            let units_one_becomes = if event.unit_is_given_up { 0.0 } else { event.units_for_each_held };
            account.each_unit_becomes(event.security, units_one_becomes);
            if units_one_becomes != 1.0 {
                replayed.changes_by_events.push((moment, event.security, account.units[event.security] - held, 0.0));
            }
            // The ways are asked about a fraction of a unit the event leaves on a holding of whole units. A holding that
            // had a fraction already is one the broker trades in fractions, and it keeps the fraction.
            let mut touched = vec![(event.security, held)];
            if let Some(other) = event.other {
                touched.push((other, other_held));
            }
            for (security, before) in touched {
                let units = account.units[security];
                let fraction = units - units.floor();
                if before == before.floor() && fraction > 1e-9 && !ways.fractions_after_events.kept(&FractionLeft { security, moment, units, fraction }) {
                    return Err(Stopped::NotBuilt { what: "a fraction of a unit an event leaves, paid out, which the engine does not do yet", security, moment });
                }
            }
            (account_last_changed_at, it_changed_since_it_was_last_valued) = (moment, true);
        } else if what == CANCEL {
            orders.cancel(orders.cancels[number], &mut replayed.orders_that_traded_nothing);
        } else if what == RECEIVABLE_IS_PAID {
            if moment >= AFTER_EVERY_BAR {
                continue;
            }
            receivables[number].paid = true;
            account.be_paid(receivables[number].worth);
            replayed.changes_by_events.push((moment, receivables[number].security, 0.0, receivables[number].worth));
            not_yet_paid -= receivables[number].worth;
            (account_last_changed_at, it_changed_since_it_was_last_valued) = (moment, true);
        } else if what == VALUING {
            valued(moment, &account, official_prices, &to_value_each, not_yet_paid, &mut units_at_the_valuing_before, &mut replayed);
            it_changed_since_it_was_last_valued = false;
        } else if what == DECISION {
            let mut worth_of_each_holding = vec![0.0; securities];
            for security in 0..securities {
                if account.units[security] != 0.0 {
                    let official = &official_prices[security];
                    worth_of_each_holding[security] = account.units[security] * price_to_value_at(official.known_from, official, &to_value_each[security], moment - official.known_step, false);
                }
            }
            let as_known = AccountAsKnown {
                cash: account.cash,
                units: &account.units,
                worth_of_each_holding: &worth_of_each_holding,
                fills_since_the_decision_before: &replayed.fills[fills_seen_by_a_decision..],
                orders_not_yet_filled: orders.waiting_at(moment, handed_next_at == i64::MAX || !stretches.it_states_a_clock()),
                receivable: receivable_as_known(&receivables, moment),
            };
            let receivable_now = as_known.receivable;
            let decided = match decider.decided(moment, &as_known) {
                Ok(decided) => decided,
                Err(failure) => return Err(Stopped::DecisionFailed(failure)),
            };
            fills_seen_by_a_decision = replayed.fills.len();
            for number in decided.cancelled {
                if let Some(order) = orders.first_still_held(number) {
                    let acts_at = orders.cancel_acts_at(tape, &stretches, ways, order, moment);
                    clock.push(Reverse((acts_at, CANCEL, 0, orders.cancels.len())));
                    orders.cancels.push(Cancelled::Number(number));
                }
            }
            let mut placed = Vec::with_capacity(decided.shares.len() + decided.orders.len());
            for (security, share) in decided.shares {
                // A share is a target: the share of the account's worth wanted in the security. An earlier share order
                // the broker still has may fill before a cancel can act: in a stretch that keeps what its bar does
                // because the cancel arrives inside it, or in one whose bar is not known yet. Such an order is not
                // cancelled: its money counts as bought or sold. Any other is cancelled.
                let (mut money_on_its_way, mut bought_on_its_way, mut sold_off_on_its_way) = (0.0, false, false);
                for place in orders.share_orders_still_held(security) {
                    // An earlier order that has lapsed with no fill found is on no way, and there is nothing to cancel.
                    if orders.all[place].fills_at.is_none() && (!orders.all[place].looked_for || orders.all[place].lapses_at <= moment) {
                        continue;
                    }
                    let acts_at = orders.cancel_acts_at(tape, &stretches, ways, place, moment);
                    let it_may_fill_first = orders.it_may_fill_before_a_cancel_acts(tape, &stretches, place, acts_at, looked_up_to, moment);
                    let earlier = &orders.all[place];
                    if it_may_fill_first {
                        match earlier.size {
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
                        clock.push(Reverse((acts_at, CANCEL, 0, orders.cancels.len())));
                        orders.cancels.push(Cancelled::Order(place));
                    }
                }
                let size = if share == 0.0 {
                    if bought_on_its_way || (account.units[security] > 0.0 && !sold_off_on_its_way) { Size::EveryUnit } else { continue }
                } else {
                    let money = money_to_move(account.cash + receivable_now, &worth_of_each_holding, security, share) - money_on_its_way;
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
                    orders.share_orders_of_each[security].push(orders.all.len());
                }
                orders.place(sessions, &stretches, settings, ways, order, moment);
            }
            // An order the broker has at this very moment can fill at the first price of a bar that starts at it.
            if orders.anything_is_looked_for() && (stretches.starting_at(moment).is_some() || !stretches.it_states_a_clock()) {
                clock.push(Reverse((moment, FIRST_PRICES_KNOWN, 0, 0)));
            }
            handed_next_at = next_looks_at_bars(&orders, tape, &stretches, moment, the_bars_end_at, handed_next_at, &mut clock);
        } else {
            if orders.all[number].done {
                continue;
            }
            let waiting_for_the_purchases = match orders.all[number].size {
                Size::EveryUnit => true,
                Size::Units(units) => -units > account.units[orders.all[number].security],
                Size::Money(money) => -money > account.units[orders.all[number].security] * orders.all[number].price_shown,
            };
            if side == SALE && waiting_for_the_purchases && orders.a_purchase_still_to_fill_at((moment, what), orders.all[number].security) {
                clock.push(Reverse((moment, what, SALE_AFTER_THE_PURCHASES, number)));
                continue;
            }
            orders.all[number].done = true;
            if let Some(other) = orders.all[number].other_exit {
                orders.all[other].done = true;
            }
            let its_exits = orders.all[number].exits.take();
            let order = &orders.all[number];
            let (security, size, shown) = (order.security, order.size, order.price_shown);
            let buying = size.buys();
            let details = order.as_told();
            // The fill's bar: one that had ended by the fill's moment, or the bar that starts at it where the fill is at
            // its first price, of which that first price alone is handed out.
            let handed = tape.handed(security, moment, known_by);
            let bar = if order.bar_number < handed.starts.len() {
                handed.bar(order.bar_number)
            } else {
                match tape.first_price_of_the_bar_under_way(security, moment, known_by) {
                    Some((bar_number, at_its_open)) if bar_number == order.bar_number => at_its_open,
                    _ => return Err(Stopped::NotBuilt { what: "a fill in a bar the engine has not been handed", security, moment }),
                }
            };
            let at_the_market = AtTheMarket::of(details, moment, what == FILL_AT_AN_OPEN, shown, bar);
            let traded = price_traded(ways, &at_the_market, order.its_type.way.as_ref());
            let trade = Trade { order: details, moment, price: traded, price_shown: shown };
            let (units, fee) = match size {
                Size::Money(sum) if buying => account.buy_for(&trade, sum, ways),
                Size::Money(sum) => account.sell_for(&trade, -sum, ways),
                Size::Units(units) if buying => account.buy_units(&trade, units, ways),
                Size::Units(units) => account.sell_units(&trade, -units, ways),
                Size::EveryUnit => account.sell_every_unit(&trade, ways),
            };
            // A fill that moves no unit: its order traded nothing. An exit that finds nothing left to sell is not listed,
            // since the order it belongs to bought.
            if units == 0.0 {
                orders.list_as_trading_nothing(number, &mut replayed.orders_that_traded_nothing);
                continue;
            }
            ways.fees.fee_charged(&TradedUnits { trade, units }, fee);
            if !buying && ways.settlement.settles_at(&Sale { trade, units, cash: units * traded - fee }) > moment {
                return Err(Stopped::NotBuilt { what: "the cash of a sale that settles after the sale, which the engine does not hold back yet", security, moment });
            }
            to_value_each[security].last_fill = (moment, shown);
            let timed = TimedFill {
                moment,
                decided_at: order.decided_at,
                received_at: order.received_at,
                at_the_open: what == FILL_AT_AN_OPEN,
                anchor: order.anchor,
                start: bar.start,
                end: bar.end,
                an_exit: order.what == STOP_LOSS || order.what == TAKE_PROFIT,
                price_shown: shown,
                prices: bar.prices,
                comes_down: match order.level {
                    Some(level) => level.comes_down,
                    None => !buying,
                },
            };
            if let Some(why) = how_it_breaks_the_time_rule(&timed) {
                replayed.time_rule_broken.push((moment, security, order.number, why));
            }
            let units_signed = if buying { units } else { -units };
            replayed.fills.push(RecordedFill {
                moment,
                security,
                units: units_signed,
                price: traded,
                decided_at: order.decided_at,
                received_at: order.received_at,
                what: order.what,
                fee,
                price_shown: shown,
                number: order.number,
                in_its_bar: if timed.at_the_open { "open" } else if timed.an_exit || matches!(timed.anchor, Anchor::Level(_)) { "level" } else { "close" },
            });
            (account_last_changed_at, it_changed_since_it_was_last_valued) = (moment, true);
            if let Some(its_exits) = its_exits {
                let OrderExits { prices: exits, stop_loss, take_profit } = *its_exits;
                // The exits the order states, each a sale of the units bought, an order of its type that the broker has as
                // the order fills: a stop-loss is a stop order, a take-profit a limit order. Nothing is known yet of
                // where they fill: they are looked for among the bars handed over, from the entry's own bar on, until
                // the security's units change.
                let (decided_at, order_number) = (order.decided_at, order.number);
                let entry = Entry { order: details, level: order.level, bar_number: order.bar_number, anchor: order.anchor, filled_at: moment, units, exits_cancelled_at: i64::MAX };
                let first = orders.all.len();
                let mut place_of_each = [None, None];
                for (place, (its_type, price, what_exit)) in [(stop_loss, exits.stop, STOP_LOSS), (take_profit, exits.target, TAKE_PROFIT)].into_iter().enumerate() {
                    let Some(its_type) = its_type else {
                        continue;
                    };
                    let told = OrderDetails {
                        security, number: order_number, what: what_exit, order_type: its_type.name, price, buying: false, size: Size::Units(-units), decided_at, received_at: moment,
                    };
                    place_of_each[place] = Some(orders.all.len());
                    orders.waiting.push(orders.all.len());
                    let fills_in = settings.fills_in(its_type.name);
                    orders.all.push(HeldOrder::waiting(told, its_type, None, Expiry::WhenCancelled, i64::MAX, fills_in));
                }
                if orders.all.len() == first + 2 {
                    orders.all[first].other_exit = Some(first + 1);
                    orders.all[first + 1].other_exit = Some(first);
                }
                let looked_for = orders.exits_looked_for.len();
                orders.exits_looked_for.push(ExitsLookedFor { stop_loss: place_of_each[0], take_profit: place_of_each[1], next_bar: entry.bar_number, entry, over: false });
                let handed = tape.handed(security, moment, known_by);
                if look_for_the_exits(&mut orders, looked_for, &handed, moment, sessions, &stretches, ways, finer, &mut clock, &mut replayed.cases_that_cannot_be_told) {
                    orders.exits_looked_for_of_each[security].push(looked_for);
                    if what == FILL_AT_AN_OPEN
                        && let Some((bar_number, at_its_open)) = tape.first_price_of_the_bar_under_way(security, moment, known_by)
                    {
                        look_at_the_first_price_for_the_exits(looked_for, bar_number, &at_its_open, sessions, ways, &mut orders, &mut clock);
                    }
                    handed_next_at = next_looks_at_bars(&orders, tape, &stretches, moment, the_bars_end_at, handed_next_at, &mut clock);
                }
            }
        }
    }
    // An order still looked for as the bars end has traded nothing.
    for place in 0..orders.all.len() {
        if orders.all[place].looked_for && !orders.all[place].done {
            orders.list_as_trading_nothing(place, &mut replayed.orders_that_traded_nothing);
        }
    }
    // The two lists are given in a stated order, not in the order things were found in: the orders that traded nothing by
    // the moment each was decided and its security, the bars that could not tell by their end and their security.
    replayed.orders_that_traded_nothing.sort_unstable();
    replayed.cases_that_cannot_be_told.sort_by(in_the_order_of_their_bars);
    // What changed the account after it was last valued is shown in one more valuing, at the moment of the last change:
    // a fill at an open made at the very moment of an official close comes after that close's valuing. A sum whose day
    // of payment lies after the dataset's last session is still owed then, and counts in that worth.
    if it_changed_since_it_was_last_valued {
        valued(account_last_changed_at, &account, official_prices, &to_value_each, not_yet_paid, &mut units_at_the_valuing_before, &mut replayed);
    }
    Ok(replayed)
}

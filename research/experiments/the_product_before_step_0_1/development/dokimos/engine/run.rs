use std::cmp::Reverse;
use std::collections::BinaryHeap;
use std::convert::Infallible;

use crate::broker::account::Account;
use crate::broker::fills::{Anchor, Bars, Expiry, Sessions, Size, where_an_order_fills};
use crate::broker::orders::{
    STOP_LOSS, TAKE_PROFIT, CaseThatCannotBeTold, ExitOrder, Exit, HoldsFinerBars, Entry, Exits, OrderExits, price_traded, exit_that_fills,
};
use crate::broker::ways::questions::{CashEarning, TradedUnits, FractionLeft, Level, Sale, Trade, WaitingOrder, CashFromEvent, ExitWithoutPayout, SentOrder, AtTheMarket, OrderDetails, Side};
use crate::broker::ways::{NamedOrderType, BrokerWays, at_the_market};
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
// it states (no number at the market), and how long it waits. Once its fill is found: the price the bars show there,
// the place of its bar among its security's bars, where in the bar it fills, and the point of the clock it fills at.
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
    done: bool,
    other_exit: Option<usize>,
}

impl HeldOrder {
    // An order the broker has, as its ways are told of it, with its type and its exits, its fill not yet found: it waits
    // until `lapses_at`.
    fn waiting(told: OrderDetails, its_type: NamedOrderType, exits: Option<Box<OrderExits>>, expiry: Expiry, lapses_at: i64) -> HeldOrder {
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
            lapses_at,
            done: false,
            other_exit: None,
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

// What happens at one moment, in this order. What ends at a moment comes before what starts at it: first the fills at
// the close of a bar that ends then, and the valuing at an official close; then, as a day starts, the interest on the
// cash held until then, what events give, and the cash owed that is paid then; then the cancels that act then, the
// decisions, and the fills at the open of a bar that starts then.
const FILL_AT_A_CLOSE: u8 = 0;
const VALUING: u8 = 1;
const INTEREST_IS_PAID: u8 = 2;
const WHAT_AN_EVENT_GIVES: u8 = 3;
const RECEIVABLE_IS_PAID: u8 = 4;
const CANCEL: u8 = 5;
const DECISION: u8 = 6;
const FILL_AT_AN_OPEN: u8 = 7;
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

// The moment a security's units next change after a point of the clock, a moment and what happens then, among the
// moments they change at, in order; never where they change no more. A change counts as its day starts: after the fills
// at a close of that moment, before the decisions and the fills at an open.
fn next_change(changes: &[i64], moment: i64, at: u8) -> i64 {
    let passed = if at < WHAT_AN_EVENT_GIVES { rows_known_by(changes, moment - 1) } else { rows_known_by(changes, moment) };
    if passed < changes.len() { changes[passed] } else { i64::MAX }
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

// An exit as the exits are settled with: its type, its price and the session types its type fills in.
fn exit_order<'a>(its_type: &'a Option<NamedOrderType>, price: f64, settings: &Settings) -> Option<ExitOrder<'a>> {
    match its_type {
        Some(its_type) => Some(ExitOrder { its_type, price, level: its_type.way.level(&Side { buying: false }), fills_in: settings.fills_in(its_type.name) }),
        None => None,
    }
}

// Why an order could not be placed: it would fill before the broker had it, or the broker's ways keep it across a change
// of its security's units, which the engine does not do yet.
enum NotPlaced {
    FilledBeforeTheBrokerHadIt(usize),
    NotBuilt(usize),
}

const KEPT_ACROSS_A_CHANGE: &str = "an order kept across a change of its security's units, which the engine does not adjust yet";

// What a cancel acts on: the orders of a number, a position's exits among them, or one order, which a share decision
// replaces.
#[derive(Clone, Copy)]
enum Cancelled {
    Number(u64),
    Order(usize),
}

// The orders of a run and where each stands: every order, those that may still fill, the share orders of each security
// that may, and the cancels decided.
struct OrderBook {
    all: Vec<HeldOrder>,
    waiting: Vec<usize>,
    share_orders_of_each: Vec<Vec<usize>>,
    cancels: Vec<Cancelled>,
}

impl OrderBook {
    // Places an order decided at `decided_at`. The broker has it at the moment its ways say. It fills where its bars
    // first let it, before it expires or its security's units next change, which cancels it; where it never fills, it
    // waits until it lapses, and is listed as having traded nothing: an order that waits for no level lapses as the
    // broker has it. An order until the end of its day waits until the end of the day the broker has it in.
    #[allow(clippy::too_many_arguments)]
    fn place(
        &mut self,
        bars: &Bars,
        sessions: Option<&Sessions>,
        settings: &Settings,
        ways: &BrokerWays,
        order: PlacedOrder,
        decided_at: i64,
        units_change_at: &[i64],
        clock: &mut Clock,
        traded_nothing: &mut Vec<(i64, usize)>,
    ) -> Result<(), NotPlaced> {
        let (buying, what) = (order.size.buys(), order.order_type.name);
        let level = order.order_type.way.level(&Side { buying });
        let price = stated_price(level);
        let exits = match &order.exits {
            Some(exits) => Some(exits.prices),
            None => None,
        };
        let sent = SentOrder { security: order.security, number: order.number, what, order_type: what, price, buying, size: order.size, expiry: order.expiry, exits, decided_at };
        let received_at = ways.latency.received_at(&sent);
        let types = settings.fills_in(what);
        let cancelled_at = next_change(units_change_at, decided_at, DECISION);
        let expiry = match order.expiry {
            Expiry::AtTheEndOfTheDay => Expiry::BarsStartingBefore(end_of_its_day(sessions, received_at)),
            stated => stated,
        };
        let told = OrderDetails { security: order.security, number: order.number, what, order_type: what, price, buying, size: order.size, decided_at, received_at };
        if cancelled_at < i64::MAX && ways.orders_when_units_change.kept(&WaitingOrder { order: told, change_at: cancelled_at }) {
            return Err(NotPlaced::NotBuilt(order.security));
        }
        let fill = where_an_order_fills(bars, sessions, &types, &told, level, expiry, cancelled_at, ways);
        let mut placed = HeldOrder::waiting(told, order.order_type, order.exits, expiry, i64::MAX);
        match fill {
            Ok(fill) => {
                if fill.moment < received_at {
                    return Err(NotPlaced::FilledBeforeTheBrokerHadIt(order.security));
                }
                let at = if fill.at_the_open { FILL_AT_AN_OPEN } else { FILL_AT_A_CLOSE };
                let side = if buying { PURCHASE } else { SALE };
                clock.push(Reverse((fill.moment, at, side, self.all.len())));
                (placed.price_shown, placed.bar_number, placed.anchor, placed.lapses_at, placed.fills_at) = (fill.price, fill.bar_number, fill.anchor, fill.moment, Some((fill.moment, at)));
            }
            Err(lapses_at) => {
                traded_nothing.push((decided_at, order.security));
                placed.lapses_at = lapses_at;
            }
        }
        self.waiting.push(self.all.len());
        self.all.push(placed);
        Ok(())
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
    // the ways' latency, and acts from the first point the bars vouch for: as it arrives, where no bar of the security is
    // under way, or at the end of the bar under way, which keeps whatever it did, since nothing in a bar says what came
    // first in it (§7.6, rule C).
    fn cancel_acts_at(&self, bars: &Bars, ways: &BrokerWays, order: usize, decided_at: i64) -> i64 {
        let held = &self.all[order];
        let sent = SentOrder {
            security: held.security, number: held.number, what: held.what, order_type: held.its_type.name, price: held.price, buying: held.size.buys(), size: held.size,
            expiry: held.expiry, exits: None, decided_at,
        };
        let arrives = ways.latency.received_at(&sent);
        let under_way = bars.first_that_ends_after(arrives);
        if under_way < bars.starts.len() && bars.starts[under_way] < arrives { bars.end_of(under_way) } else { arrives }
    }

    // A cancel acting now: every order it names that has not filled is done, and listed as having traded nothing where its
    // fill was to come.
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
            let order = &mut self.all[place];
            if !order.done {
                order.done = true;
                if order.fills_at.is_some() {
                    traded_nothing.push((order.decided_at, order.security));
                }
            }
        }
    }

    // The orders still waiting at a moment, as a decision sees them.
    fn waiting_at(&mut self, moment: i64) -> Vec<UnfilledOrder> {
        let mut still = Vec::with_capacity(self.waiting.len());
        let mut seen = Vec::with_capacity(self.waiting.len());
        for number in &self.waiting {
            let order = &self.all[*number];
            if order.done || order.lapses_at <= moment && order.price_shown.is_nan() {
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
    bars: &[Bars],
    official_prices: &[OfficialPrices],
    given: &[GivenByAnEvent],
    moments_of_decision: &[i64],
    decider: &mut Decider,
    finer: &mut Finer,
    sessions: Option<&Sessions>,
    settings: &Settings,
    ways: &mut BrokerWays,
) -> Result<Replayed, Stopped<Decider::Failure>> {
    let mut account = Account::new(settings.starting_cash, bars.len());
    let mut to_value_each: Vec<ToValueIt> = Vec::with_capacity(bars.len());
    for _ in 0..bars.len() {
        to_value_each.push(ToValueIt { last_fill: (i64::MIN, f64::NAN), handed_out_at: (i64::MIN, f64::NAN), changes_of_units: Vec::new() });
    }
    let mut units_change_at: Vec<Vec<i64>> = vec![Vec::new(); bars.len()];
    for event in given {
        if event.unit_is_given_up || event.units_for_each_held != 1.0 {
            units_change_at[event.security].push(event.moment);
        }
    }
    for changes in &mut units_change_at {
        changes.sort_unstable();
    }
    let mut orders = OrderBook { all: Vec::new(), waiting: Vec::new(), share_orders_of_each: vec![Vec::new(); bars.len()], cancels: Vec::new() };
    let mut receivables: Vec<Receivable> = Vec::new();
    let mut not_yet_paid = 0.0;
    let mut fills_seen_by_a_decision = 0;
    let mut account_last_changed_at = i64::MIN;
    let mut it_changed_since_it_was_last_valued = false;
    let mut units_at_the_valuing_before = vec![0.0; bars.len()];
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
    for (number, moment) in moments_of_decision.iter().enumerate() {
        clock.push(Reverse((*moment, DECISION, 0, number)));
    }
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

    while let Some(Reverse((moment, what, side, number))) = clock.pop() {
        if what == INTEREST_IS_PAID {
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
            let mut worth_of_each_holding = vec![0.0; bars.len()];
            for security in 0..bars.len() {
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
                orders_not_yet_filled: orders.waiting_at(moment),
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
                    let acts_at = orders.cancel_acts_at(&bars[orders.all[order].security], ways, order, moment);
                    clock.push(Reverse((acts_at, CANCEL, 0, orders.cancels.len())));
                    orders.cancels.push(Cancelled::Number(number));
                }
            }
            let mut placed = Vec::with_capacity(decided.shares.len() + decided.orders.len());
            for (security, share) in decided.shares {
                // A share is a target: the share of the account's worth wanted in the security. A share decision cancels the
                // security's earlier share orders the broker still has, each as any cancel acts; one its cancel cannot stop
                // in time, in a bar under way, is counted as bought or sold.
                let (mut money_on_its_way, mut bought_on_its_way, mut sold_off_on_its_way) = (0.0, false, false);
                for place in orders.share_orders_still_held(security) {
                    let earlier = &orders.all[place];
                    let acts_at = orders.cancel_acts_at(&bars[security], ways, place, moment);
                    match earlier.fills_at {
                        Some(point) if point < (acts_at, CANCEL) => match earlier.size {
                            Size::Money(money) => {
                                money_on_its_way += money;
                                bought_on_its_way |= money > 0.0;
                            }
                            Size::EveryUnit => {
                                money_on_its_way -= worth_of_each_holding[security];
                                sold_off_on_its_way = true;
                            }
                            Size::Units(_) => {}
                        },
                        _ => {
                            clock.push(Reverse((acts_at, CANCEL, 0, orders.cancels.len())));
                            orders.cancels.push(Cancelled::Order(place));
                        }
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
                match orders.place(&bars[security], sessions, settings, ways, order, moment, &units_change_at[security], &mut clock, &mut replayed.orders_that_traded_nothing) {
                    Ok(()) => {}
                    Err(NotPlaced::FilledBeforeTheBrokerHadIt(security)) => return Err(Stopped::FilledBeforeTheBrokerHadIt { security, moment }),
                    Err(NotPlaced::NotBuilt(security)) => return Err(Stopped::NotBuilt { what: KEPT_ACROSS_A_CHANGE, security, moment }),
                }
            }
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
            let bar = bars[security].bar(order.bar_number);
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
            if units == 0.0 {
                replayed.orders_that_traded_nothing.push((order.decided_at, security));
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
                // the order fills: a stop-loss is a stop order, a take-profit a limit order. Each waits until the
                // security's units next change, which the ways are asked about before the exits are settled.
                let exits_cancelled_at = next_change(&units_change_at[security], moment, what);
                let (decided_at, order_number) = (order.decided_at, order.number);
                let mut told_of_each = [None, None];
                for (place, (its_type, price, what_exit)) in [(&stop_loss, exits.stop, STOP_LOSS), (&take_profit, exits.target, TAKE_PROFIT)].into_iter().enumerate() {
                    let Some(its_type) = its_type else {
                        continue;
                    };
                    let told = OrderDetails {
                        security, number: order_number, what: what_exit, order_type: its_type.name, price, buying: false, size: Size::Units(-units), decided_at, received_at: moment,
                    };
                    if exits_cancelled_at < i64::MAX && ways.orders_when_units_change.kept(&WaitingOrder { order: told, change_at: exits_cancelled_at }) {
                        return Err(Stopped::NotBuilt { what: KEPT_ACROSS_A_CHANGE, security, moment });
                    }
                    told_of_each[place] = Some(told);
                }
                let exit_orders = Exits { stop_loss: exit_order(&stop_loss, exits.stop, settings), take_profit: exit_order(&take_profit, exits.target, settings) };
                let entry = Entry { order: details, level: order.level, bar_number: order.bar_number, anchor: order.anchor, filled_at: moment, units, exits_cancelled_at };
                let filled = exit_that_fills(&bars[security], &entry, &exit_orders, sessions, ways, finer, &mut replayed.cases_that_cannot_be_told);
                let first = orders.all.len();
                for ((its_type, told), exit) in [stop_loss, take_profit].into_iter().zip(told_of_each).zip([Exit::Stop, Exit::Target]) {
                    let (Some(its_type), Some(told)) = (its_type, told) else {
                        continue;
                    };
                    let mut held_exit = HeldOrder::waiting(told, its_type, None, Expiry::WhenCancelled, exits_cancelled_at);
                    if let Some(filled) = &filled {
                        if filled.exit == exit {
                            let at = if filled.at_the_open { FILL_AT_AN_OPEN } else { FILL_AT_A_CLOSE };
                            clock.push(Reverse((filled.moment, at, SALE, orders.all.len())));
                            (held_exit.price_shown, held_exit.bar_number, held_exit.fills_at) = (filled.price, filled.bar_number, Some((filled.moment, at)));
                        }
                    }
                    orders.waiting.push(orders.all.len());
                    orders.all.push(held_exit);
                }
                if orders.all.len() == first + 2 {
                    orders.all[first].other_exit = Some(first + 1);
                    orders.all[first + 1].other_exit = Some(first);
                }
            }
        }
    }
    // What changed the account after it was last valued is shown in one more valuing, at the moment of the last change:
    // a fill at an open made at the very moment of an official close comes after that close's valuing. A sum whose day
    // of payment lies after the dataset's last session is still owed then, and counts in that worth.
    if it_changed_since_it_was_last_valued {
        valued(account_last_changed_at, &account, official_prices, &to_value_each, not_yet_paid, &mut units_at_the_valuing_before, &mut replayed);
    }
    Ok(replayed)
}

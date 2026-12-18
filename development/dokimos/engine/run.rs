use std::cmp::Reverse;
use std::collections::BinaryHeap;

use crate::broker::broker::{AccountWithClosingOrders, Broker, ClosingOrdersHeld, ClosingOrdersStated, Ending, FillMade, OrderHeld, PriceKnown, it_takes};
use crate::broker::fills::{Expiry, FillsIn, Known, Sessions, Size};
use crate::broker::lots::Lots;
use crate::broker::orders::{CaseThatCannotBeTold, ClosingOrdersWanted, STOP_LOSS, TAKE_PROFIT};
use crate::broker::thousandths::{ONE_UNIT, Thousandths};
use crate::broker::models::questions::{CashEarning, CashFromEvent, ExitWithoutPayout, FractionLeft, LoanCosting, OrderDetails, OwnMoney, SentOrder, ShortHeld, Side};
use crate::broker::models::{BrokerModels, NamedOrderType};
use crate::engine::clock::{Clock, Days, Place, PricePoint};
use crate::engine::time_rule::{TimedFill, how_it_breaks_the_time_rule};
use crate::information::point_in_time_index::rows_known_by;

// Must match the information layer's moment after every bar.
const AFTER_EVERY_BAR: i64 = 1 << 62;

// As interest on dollars is counted.
const YEAR_OF_360_DAYS: f64 = 360.0 * 86_400.0 * 1e9;

// For each unit held, at `moment`, the start of the day the event takes effect. Where `other` is none, the units of
// another are of no security of the run, and the account is owed their worth.
#[derive(Clone, Copy)]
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

// `cash_rate`: (moment from which it holds, rate as a part a year).
pub struct Settings {
    pub starting_cash: f64,
    pub sessions: Sessions,
    pub types_that_fill: Vec<(&'static str, FillsIn)>,
    pub cash_rate: Vec<(i64, f64)>,
}

// An order opens a lot of its own in a security, or closes units of a lot.
pub enum Trades {
    Security(usize),
    Lot(u64),
}

pub struct Order {
    pub trades: Trades,
    pub order_type: NamedOrderType,
    pub size: Size,
    pub in_fractions: bool,
    pub expiry: Expiry,
    pub closing_orders: Option<Box<ClosingOrdersWanted>>,
}

// The closing orders of a lot, stated again: `closing_orders` none removes them. With `units`, those units are split off as a
// lot of their own, which takes them.
pub struct ClosingOrdersDecided {
    pub lot: u64,
    pub closing_orders: Option<Box<ClosingOrdersWanted>>,
    pub units: Option<f64>,
}

pub struct Decided {
    pub orders: Vec<Order>,
    pub cancelled: Vec<u64>,
    pub closing_orders: Vec<ClosingOrdersDecided>,
}

pub const CLOSING_ORDERS: &str = "closing orders";

pub enum Stopped {
    GaveWhatTheAccountCannotTake { security: usize, moment: i64 },
    FilledBeforeTheBrokerHadIt { security: usize, moment: i64 },
    NotBuilt { what: &'static str, security: usize, moment: i64 },
}

pub struct Replayed {
    pub valued_at: Vec<i64>,
    pub cash: Vec<f64>,
    pub worth: Vec<f64>,
    pub units_held: Vec<(i64, usize, f64)>,
    pub handed_out_with_no_price: Vec<(i64, usize)>,
    pub cash_paid_with_no_pay_date: Vec<(i64, usize)>,
    pub time_rule_broken: Vec<(i64, usize, u64, &'static str)>,
    pub changes_by_events: Vec<(i64, usize, f64, f64)>,
    pub interest_paid: Vec<(i64, f64)>,
    // (Moment, security, the cash it cost, below nought.)
    pub borrow_fees_paid: Vec<(i64, usize, f64)>,
    pub late: Vec<(i64, PricePoint)>,
    // For each fill, in the order they were made: whether it came after the valuing of its instant, as a fill at a
    // first price made at that very instant does.
    pub fills_made_after_the_valuing_of_their_instant: Vec<bool>,
}

enum Arriving {
    Order(OrderHeld),
    Cancel { id: u64, security: usize },
    ClosingOrders(ClosingOrdersStated),
}

// What acts at a place in a security's line of prices.
#[derive(Clone, Copy)]
enum ActsThere {
    Cancel,
    Expiry,
    ClosingOrdersStated,
}

// Counts in the account's worth at once, and reaches its cash when paid.
struct Receivable {
    security: usize,
    worth: f64,
    known_from: i64,
    paid: bool,
}

fn earlier(next: Option<i64>, candidate: Option<i64>) -> Option<i64> {
    match (next, candidate) {
        (Some(next), Some(candidate)) => Some(next.min(candidate)),
        (None, candidate) => candidate,
        (next, None) => next,
    }
}

// Above nought, what the cash earned; below nought, what the loan cost.
fn interest_on(cash: f64, from: i64, to: i64, rates: &[(i64, f64)], models: &BrokerModels) -> f64 {
    if cash == 0.0 {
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
            let rate_a_year = if cash > 0.0 {
                models.cash_interest.rate_paid(&CashEarning { moment: begins, cash, rate: *rate })
            } else {
                models.loan_interest.rate_charged(&LoanCosting { moment: begins, loan: -cash, rate: *rate })
            };
            paid += cash * rate_a_year * (finishes - begins) as f64 / YEAR_OF_360_DAYS;
        }
    }
    paid
}

fn end_of_its_day(days: &Days, received_at: i64) -> i64 {
    let ended = rows_known_by(&days.session_end, received_at);
    if ended < days.session_end.len() { days.session_end[ended] } else { i64::MAX }
}

fn sent(held: &OrderHeld, decided_at: i64) -> SentOrder {
    let details = held.details;
    let closing_orders = match &held.closing_orders {
        Some(closing_orders) => Some(closing_orders.prices),
        None => None,
    };
    SentOrder {
        security: details.security,
        number: details.number,
        what: details.what,
        order_type: details.order_type,
        price: details.price,
        buying: details.buying,
        size: details.size,
        expiry: held.expiry,
        closing_orders,
        decided_at,
    }
}

pub struct Run {
    clock: Clock,
    broker: Broker,
    account: AccountWithClosingOrders,
    models: BrokerModels,
    cash_rate: Vec<(i64, f64)>,
    events: Vec<GivenByAnEvent>,
    events_done: usize,
    moments_of_decision: Vec<i64>,
    asked: usize,
    first_decision: i64,
    last_id: u64,
    on_their_way: BinaryHeap<Reverse<(i64, usize)>>,
    arriving: Vec<Option<Arriving>>,
    receivables: Vec<Receivable>,
    to_be_paid: BinaryHeap<Reverse<(i64, usize)>>,
    not_yet_paid: f64,
    interest_paid_until: i64,
    loans_have_cost: f64,
    shorts_have_cost: f64,
    securities: usize,
    units_at_the_valuing_before: Vec<Thousandths>,
    account_last_changed_at: i64,
    changed_since_it_was_last_valued: bool,
    fills_looked_at: usize,
    times_moved_on: u64,
    instant_under_way: Option<i64>,
    // (id, what acts there) of each place the clock was told of, by its tag.
    places_waited_on: Vec<(u64, ActsThere)>,
    waits_for_the_decision: bool,
    ended: bool,
    replayed: Replayed,
}

impl Run {
    // `events` in the order of their moments.
    pub fn new(clock: Clock, settings: Settings, events: Vec<GivenByAnEvent>, mut moments_of_decision: Vec<i64>, models: BrokerModels) -> Result<Run, String> {
        for pair in events.windows(2) {
            if pair[1].moment < pair[0].moment {
                return Err("the events are given in the order of their moments".to_string());
            }
        }
        moments_of_decision.sort_unstable();
        moments_of_decision.dedup();
        let Some(first_decision) = moments_of_decision.first().copied() else {
            return Err("a run needs a moment at which its strategy decides".to_string());
        };
        // An account that buys back a short at a loss may come to owe cash, whatever its broker lends for a purchase.
        let it_may_come_to_owe_cash = models.margin.lends() || models.short_selling.it_ever_sells_short();
        if settings.cash_rate.is_empty() && it_may_come_to_owe_cash && models.loan_interest.counts_from_the_run_s_rate() {
            return Err("the broker lends, and a loan costs the run's rate: the run names a rate, or its profile states what a loan costs without one".to_string());
        }
        let securities = clock.securities();
        Ok(Run {
            clock,
            broker: Broker::new(settings.sessions, settings.types_that_fill),
            account: AccountWithClosingOrders::new(settings.starting_cash),
            models,
            cash_rate: settings.cash_rate,
            events,
            events_done: 0,
            moments_of_decision,
            asked: 0,
            first_decision,
            last_id: 0,
            on_their_way: BinaryHeap::new(),
            arriving: Vec::new(),
            receivables: Vec::new(),
            to_be_paid: BinaryHeap::new(),
            not_yet_paid: 0.0,
            interest_paid_until: first_decision,
            loans_have_cost: 0.0,
            shorts_have_cost: 0.0,
            securities,
            units_at_the_valuing_before: vec![Thousandths(0); securities],
            account_last_changed_at: i64::MIN,
            changed_since_it_was_last_valued: false,
            fills_looked_at: 0,
            times_moved_on: 0,
            instant_under_way: None,
            places_waited_on: Vec::new(),
            waits_for_the_decision: false,
            ended: false,
            replayed: Replayed {
                valued_at: Vec::new(),
                cash: Vec::new(),
                worth: Vec::new(),
                units_held: Vec::new(),
                handed_out_with_no_price: Vec::new(),
                cash_paid_with_no_pay_date: Vec::new(),
                time_rule_broken: Vec::new(),
                changes_by_events: Vec::new(),
                interest_paid: Vec::new(),
                borrow_fees_paid: Vec::new(),
                late: Vec::new(),
                fills_made_after_the_valuing_of_their_instant: Vec::new(),
            },
        })
    }

    pub fn replayed(&self) -> &Replayed {
        &self.replayed
    }

    pub fn fills(&self) -> &[FillMade] {
        &self.broker.fills
    }

    pub fn endings(&self) -> &[Ending] {
        &self.broker.endings
    }

    pub fn cases_that_cannot_be_told(&self) -> &[CaseThatCannotBeTold] {
        &self.broker.cases_that_cannot_be_told
    }

    // Interest is paid, and what is short is charged for, only as a day starts that the data still reaches.
    fn next_interest_moment(&self) -> Option<i64> {
        let days = self.broker.sessions().days()?;
        if self.cash_rate.is_empty() && !self.models.borrow_fee.it_ever_charges() {
            return None;
        }
        let paid = rows_known_by(&days.hours_start, self.interest_paid_until);
        days.hours_start.get(paid).copied()
    }

    fn next_instant(&self) -> Option<i64> {
        let from_the_clock = self.clock.next_instant();
        let interest = if from_the_clock.is_some() { self.next_interest_moment() } else { None };
        let event = match self.events.get(self.events_done) {
            Some(event) => Some(event.moment),
            None => None,
        };
        let payment = match self.to_be_paid.peek() {
            Some(Reverse((at, _))) => Some(*at),
            None => None,
        };
        let arrival = match self.on_their_way.peek() {
            Some(Reverse((at, _))) => Some(*at),
            None => None,
        };
        let mut next = from_the_clock;
        for candidate in [interest, self.moments_of_decision.get(self.asked).copied(), event, payment, arrival] {
            next = earlier(next, candidate);
        }
        next
    }

    // Returned: the moment of the strategy's next decision, or none once the run is over. While a decision is due, it is
    // the next one.
    pub fn forward_to_the_next_decision(&mut self) -> Result<Option<i64>, Stopped> {
        if self.waits_for_the_decision {
            return Ok(Some(self.clock.now()));
        }
        self.times_moved_on += 1;
        loop {
            if self.instant_under_way.take().is_some() {
                let made_now = self.clock.first_prices_made_now();
                self.checked(&made_now, &[], true)?;
            }
            if self.ended {
                return Ok(None);
            }
            let Some(instant) = self.next_instant() else {
                self.broker.the_data_ends(&mut self.account);
                if self.changed_since_it_was_last_valued {
                    self.valued(self.account_last_changed_at);
                }
                self.ended = true;
                return Ok(None);
            };
            self.up_to_the_decision(instant)?;
            self.instant_under_way = Some(instant);
            if self.moments_of_decision.get(self.asked) == Some(&instant) {
                self.asked += 1;
                self.waits_for_the_decision = true;
                return Ok(Some(instant));
            }
        }
    }

    // What follows is the account as it stands, by the run's clock: each is read while the run stands still, between
    // two calls that move it on, and nothing is made for a reader that does not ask.

    // Rises each time the run moves on or takes a decision, so a reader can tell whether what it read still stands.
    pub fn times_moved_on(&self) -> u64 {
        self.times_moved_on
    }

    pub fn now(&self) -> i64 {
        self.clock.now()
    }

    pub fn securities(&self) -> usize {
        self.securities
    }

    pub fn cash(&self) -> f64 {
        self.account.cash
    }

    // Cash owed to the account, known by now and not yet paid.
    pub fn receivable(&self) -> f64 {
        let (moment, mut receivable) = (self.clock.now(), 0.0);
        for each in &self.receivables {
            if !each.paid && each.known_from <= moment {
                receivable += each.worth;
            }
        }
        receivable
    }

    // To value a holding at, as a decision is shown it: no number where no price of the security is known yet.
    pub fn price_shown_of(&self, security: usize) -> f64 {
        self.account.price_to_value(security, false)
    }

    // At the prices a decision is shown: (its own money required while it holds what it does; its own money not tied
    // up as a lot is opened, which may be below nought; the part of a purchase that must be its own money; that of a
    // short sale; whether it may sell short).
    pub fn what_it_carries(&self) -> (f64, f64, f64, f64, bool) {
        let (held, short) = self.account.held_and_short(None, false);
        let (account, margin) = (OwnMoney { own_money: self.account.cash + held - short }, &self.models.margin);
        let (for_a_purchase, for_a_short_sale) = (margin.part_for_a_purchase(&account), margin.part_for_a_short_sale(&account));
        let required = margin.part_while_held(&account) * held + margin.part_while_short(&account) * short;
        let not_tied_up = self.account.cash + held * (1.0 - for_a_purchase) - short * (1.0 + for_a_short_sale);
        let it_may_sell_short = self.models.short_selling.it_ever_sells_short() && margin.it_may_sell_short(&account);
        (required, not_tied_up, for_a_purchase, for_a_short_sale, it_may_sell_short)
    }

    pub fn loans_have_cost(&self) -> f64 {
        self.loans_have_cost
    }

    pub fn shorts_have_cost(&self) -> f64 {
        self.shorts_have_cost
    }

    // At the price each is valued at as the day starts, over a year of 360 days.
    fn shorts_charged_for(&mut self, last_charged_at: i64, instant: i64) {
        for security in 0..self.securities {
            let (sold_short, price) = (self.account.lots.units_sold_short_of(security), self.account.price_to_value(security, true));
            if sold_short.0 == 0 || price.is_nan() {
                continue;
            }
            let worth = sold_short.as_units() * price;
            let fee = worth * self.models.borrow_fee.rate_charged(&ShortHeld { security, moment: instant, worth }) * (instant - last_charged_at) as f64 / YEAR_OF_360_DAYS;
            if fee != 0.0 {
                self.account.cash -= fee;
                self.shorts_have_cost += fee;
                self.replayed.borrow_fees_paid.push((instant, security, -fee));
                self.changed(instant);
            }
        }
    }

    // Those held less those sold short.
    pub fn units_of(&self, security: usize) -> Thousandths {
        self.account.units_of(security)
    }

    pub fn lots(&self) -> &Lots<ClosingOrdersHeld> {
        &self.account.lots
    }

    // In the order they were placed.
    pub fn orders_at_the_broker(&self) -> Vec<&OrderHeld> {
        self.broker.waiting()
    }

    // In the order they were placed.
    pub fn orders_on_their_way(&self) -> Vec<&OrderHeld> {
        let mut places = Vec::with_capacity(self.on_their_way.len());
        for Reverse((_, place)) in self.on_their_way.iter() {
            places.push(*place);
        }
        places.sort_unstable();
        let mut orders_on_their_way = Vec::new();
        for place in places {
            if let Some(Arriving::Order(held)) = &self.arriving[place] {
                orders_on_their_way.push(held);
            }
        }
        orders_on_their_way
    }

    // Everything decided is checked before any of it is taken. Each order is given the next id, then each statement of
    // closing orders. Returned: the ids, in that order.
    pub fn decided(&mut self, decided: Decided) -> Result<Vec<u64>, String> {
        if !self.waits_for_the_decision {
            return Err("no decision is due".to_string());
        }
        let moment = self.clock.now();
        let mut orders = Vec::with_capacity(decided.orders.len());
        for (place, order) in decided.orders.into_iter().enumerate() {
            orders.push(self.order_sent(self.last_id + 1 + place as u64, order, moment)?);
        }
        let mut cancels = Vec::with_capacity(decided.cancelled.len());
        for id in decided.cancelled {
            if id == 0 || id > self.last_id {
                return Err(format!("no order {id} was placed before this decision"));
            }
            if let Some(held) = self.order_still_held(id) {
                cancels.push((self.models.latency.received_at(&sent(held, moment)), id, held.details.security));
            }
        }
        let mut closing_orders = Vec::with_capacity(decided.closing_orders.len());
        for (place, stated) in decided.closing_orders.into_iter().enumerate() {
            closing_orders.push(self.closing_orders_sent(self.last_id + 1 + (orders.len() + place) as u64, stated, moment)?);
        }
        self.last_id += (orders.len() + closing_orders.len()) as u64;
        let mut ids = Vec::with_capacity(orders.len() + closing_orders.len());
        for (received_at, held) in orders {
            ids.push(held.details.number);
            self.sent_on(received_at, Arriving::Order(held));
        }
        for stated in closing_orders {
            ids.push(stated.details.number);
            self.sent_on(stated.details.received_at, Arriving::ClosingOrders(stated));
        }
        for (received_at, id, security) in cancels {
            self.sent_on(received_at, Arriving::Cancel { id, security });
        }
        self.waits_for_the_decision = false;
        self.times_moved_on += 1;
        self.arrivals();
        Ok(ids)
    }

    // (Its security, whether it is sold short), of a lot or of the lot an order still waiting opens.
    fn lot_named(&self, lot: u64) -> Option<(usize, bool)> {
        if let Some(held) = self.account.lots.lot(lot) {
            return Some((held.security, held.is_sold_short()));
        }
        match self.order_still_held(lot) {
            Some(opens_it) if opens_it.lot.is_none() => Some((opens_it.details.security, !opens_it.details.buying)),
            _ => None,
        }
    }

    fn closing_orders_sent(&self, id: u64, stated: ClosingOrdersDecided, moment: i64) -> Result<ClosingOrdersStated, String> {
        let Some((security, sold_short)) = self.lot_named(stated.lot) else {
            return Err(format!("closing orders {id} are stated for lot {}, which is not held", stated.lot));
        };
        let units = match stated.units {
            None => None,
            Some(units) => match Thousandths::exactly(units) {
                Some(thousandths) if thousandths.0 > 0 => Some(thousandths),
                _ => return Err(format!("closing orders {id} are stated for {units} units of lot {}: units above nought, counted to a thousandth", stated.lot)),
            },
        };
        // Those of a lot sold short buy its units back.
        let (buying, closing_orders) = (sold_short, stated.closing_orders);
        let size = match stated.units {
            Some(of_its_units) => Size::Units(if buying { of_its_units } else { -of_its_units }),
            None => Size::EveryUnit,
        };
        let prices = match &closing_orders {
            Some(closing_orders) => Some(closing_orders.prices),
            None => None,
        };
        let sent = SentOrder { security, number: id, what: CLOSING_ORDERS, order_type: CLOSING_ORDERS, price: f64::NAN, buying, size, expiry: Expiry::WhenCancelled, closing_orders: prices, decided_at: moment };
        let received_at = self.models.latency.received_at(&sent);
        let details = OrderDetails { security, number: id, what: CLOSING_ORDERS, order_type: CLOSING_ORDERS, price: f64::NAN, buying, size, decided_at: moment, received_at };
        Ok(ClosingOrdersStated { details, lot: stated.lot, units, closing_orders })
    }

    fn order_sent(&self, id: u64, order: Order, moment: i64) -> Result<(i64, OrderHeld), String> {
        let (security, lot, lot_is_sold_short) = match order.trades {
            Trades::Security(security) if security < self.clock.securities() => (security, None, false),
            Trades::Security(security) => return Err(format!("order {id} names security {security}, and the run holds {}", self.clock.securities())),
            Trades::Lot(lot) => match self.lot_named(lot) {
                Some((security, sold_short)) => (security, Some(lot), sold_short),
                None => return Err(format!("order {id} closes lot {lot}, which is not held")),
            },
        };
        // Every unit of a lot sold short is bought back.
        let buying = match order.size {
            Size::EveryUnit => lot_is_sold_short,
            _ => order.size.buys(),
        };
        let price = match order.order_type.model.level(&Side { buying }) {
            Some(level) => level.price,
            None => f64::NAN,
        };
        let what = order.order_type.name;
        let details = OrderDetails { security, number: id, what, order_type: what, price, buying, size: order.size, decided_at: moment, received_at: moment };
        let mut held = OrderHeld {
            details,
            its_type: order.order_type,
            lot,
            lot_is_sold_short,
            in_fractions: order.in_fractions,
            closing_orders: order.closing_orders,
            expiry: order.expiry,
            first_bar: 0,
            first_official_close: 0,
        };
        let received_at = self.models.latency.received_at(&sent(&held, moment));
        held.details.received_at = received_at;
        if held.expiry == Expiry::AtTheEndOfTheDay {
            let Some(days) = self.broker.sessions().days() else {
                return Err(format!("order {id} waits until the end of its day, and its market is always open"));
            };
            held.expiry = Expiry::BarsStartingBefore(end_of_its_day(days, received_at));
        }
        it_takes(&held, &self.models)?;
        Ok((received_at, held))
    }

    fn order_still_held(&self, id: u64) -> Option<&OrderHeld> {
        if let Some(held) = self.broker.order(id) {
            return Some(held);
        }
        for Reverse((_, place)) in self.on_their_way.iter() {
            if let Some(Arriving::Order(held)) = &self.arriving[*place]
                && held.details.number == id
            {
                return Some(held);
            }
        }
        None
    }

    fn sent_on(&mut self, received_at: i64, arriving: Arriving) {
        self.on_their_way.push(Reverse((received_at, self.arriving.len())));
        self.arriving.push(Some(arriving));
    }

    // An order is told what is made after it once, as it reaches the broker: the first bar that starts then or after,
    // and the first official close made after then.
    fn arrivals(&mut self) {
        let now = self.clock.now();
        while let Some(Reverse((at, place))) = self.on_their_way.peek().copied() {
            if at > now {
                break;
            }
            self.on_their_way.pop();
            match self.arriving[place].take() {
                Some(Arriving::Order(mut held)) => {
                    let (id, security, expiry) = (held.details.number, held.details.security, held.expiry);
                    (held.first_bar, held.first_official_close) = (self.clock.bars_started_before_now(security), self.clock.closing_auctions_held_by_now(security));
                    self.broker.order_reaches_it(held, &self.models).expect("an order is checked as it is decided");
                    if let Expiry::BarsStartingBefore(ends) = expiry {
                        self.it_acts_at(self.clock.place_after_the_bars_starting_before(security, ends), id, security, ActsThere::Expiry);
                    }
                }
                Some(Arriving::Cancel { id, security }) => {
                    if self.broker.cancel_reaches_it(id) {
                        self.it_acts_at(self.clock.place_after_the_bars_starting_before(security, now), id, security, ActsThere::Cancel);
                    }
                }
                Some(Arriving::ClosingOrders(stated)) => {
                    let (id, security) = (stated.details.number, stated.details.security);
                    self.broker.closing_orders_reach_it(stated);
                    self.it_acts_at(self.clock.place_after_the_bars_starting_before(security, now), id, security, ActsThere::ClosingOrdersStated);
                }
                None => unreachable!("what arrives is taken once"),
            }
        }
    }

    // The prices that became known now are checked before what reaches the broker now: none of them was made after it.
    fn up_to_the_decision(&mut self, instant: i64) -> Result<(), Stopped> {
        self.clock.forward_to(instant).expect("the loop moves the clock to its next instant, and only forward");
        for point in self.clock.late_now() {
            self.replayed.late.push((instant, *point));
        }
        let (known, places_reached) = (self.clock.known_now().to_vec(), self.clock.places_reached_now().to_vec());
        self.checked(&known, &places_reached, false)?;
        self.arrivals();
        let mut an_official_price_is_known = false;
        for official in self.clock.valued_now() {
            self.account.to_value(official.security).last_official = Some((official.made_at, official.price));
            an_official_price_is_known = true;
        }
        if an_official_price_is_known && instant >= self.first_decision {
            self.valued(instant);
        }
        if self.next_interest_moment() == Some(instant) {
            let interest = interest_on(self.account.cash, self.interest_paid_until, instant, &self.cash_rate, &self.models);
            let last_charged_at = self.interest_paid_until;
            self.interest_paid_until = instant;
            if interest != 0.0 {
                self.account.cash += interest;
                if interest < 0.0 {
                    self.loans_have_cost -= interest;
                }
                self.replayed.interest_paid.push((instant, interest));
                self.changed(instant);
            }
            if self.account.lots.anything_is_sold_short() {
                self.shorts_charged_for(last_charged_at, instant);
            }
        }
        while self.events_done < self.events.len() && self.events[self.events_done].moment <= instant {
            let event = self.events[self.events_done];
            self.events_done += 1;
            self.given(&event)?;
        }
        while let Some(Reverse((at, number))) = self.to_be_paid.peek().copied() {
            if at > instant {
                break;
            }
            self.to_be_paid.pop();
            let receivable = &mut self.receivables[number];
            receivable.paid = true;
            self.account.cash += receivable.worth;
            self.not_yet_paid -= receivable.worth;
            self.replayed.changes_by_events.push((at, receivable.security, 0.0, receivable.worth));
            self.changed(at);
        }
        Ok(())
    }

    fn price_known(&self, point: &PricePoint) -> PriceKnown {
        let (bar, known_at) = match point.known {
            Known::PartOfABar(bar_number, part) => {
                (self.clock.bar(point.security, bar_number).expect("a part of a bar handed out is known"), self.clock.stated_as_known_at(point.security, bar_number, part))
            }
            Known::OfficialClose { number, .. } => self.clock.official_close(point.security, number).expect("an official close handed out ends a session"),
        };
        PriceKnown { security: point.security, known: point.known, bar, known_at }
    }

    fn it_acts_at(&mut self, place: Place, id: u64, security: usize, acts_there: ActsThere) {
        let tag = self.places_waited_on.len();
        self.places_waited_on.push((id, acts_there));
        if self.clock.wait_for(security, place, tag) {
            self.place_reached(tag);
        }
    }

    fn place_reached(&mut self, tag: usize) {
        match self.places_waited_on[tag] {
            (id, ActsThere::Cancel) => self.broker.the_cancel_acts(id),
            (id, ActsThere::Expiry) => self.broker.lapses(id),
            (id, ActsThere::ClosingOrdersStated) => self.broker.closing_orders_are_stated(id, &mut self.account),
        }
    }

    // The points of one instant, handed to the broker in the order they were made: those made at one moment and
    // alike together, each the same part of a bar or each an official close. Each place reached, (place among the
    // points before which it comes, tag), comes in its turn. `after_the_decision`: they are the first prices made at
    // this very instant, checked once the strategy has been asked, and so after the instant's valuing.
    fn checked(&mut self, points: &[PricePoint], places_reached: &[(usize, usize)], after_the_decision: bool) -> Result<(), Stopped> {
        let moment = self.clock.now();
        let (mut first, mut next_place) = (0, 0);
        while first < points.len() {
            while next_place < places_reached.len() && places_reached[next_place].0 <= first {
                self.place_reached(places_reached[next_place].1);
                next_place += 1;
            }
            let (made_at, part) = (points[first].made_at, points[first].known.part());
            let mut together = Vec::new();
            while first < points.len() && points[first].made_at == made_at && points[first].known.part() == part {
                together.push(self.price_known(&points[first]));
                first += 1;
            }
            if let Err(not_built) = self.broker.check(&together, moment, &mut self.account, &mut self.models, &mut self.clock) {
                return Err(Stopped::NotBuilt { what: not_built.what, security: not_built.security, moment: not_built.moment });
            }
            self.fills_made(after_the_decision)?;
        }
        for (_, tag) in &places_reached[next_place..] {
            self.place_reached(*tag);
        }
        Ok(())
    }

    fn fills_made(&mut self, after_the_valuing_of_their_instant: bool) -> Result<(), Stopped> {
        while self.fills_looked_at < self.broker.fills.len() {
            let fill = &self.broker.fills[self.fills_looked_at];
            self.fills_looked_at += 1;
            self.replayed.fills_made_after_the_valuing_of_their_instant.push(after_the_valuing_of_their_instant);
            let recorded = &fill.recorded;
            let a_closing_order = recorded.what == STOP_LOSS || recorded.what == TAKE_PROFIT;
            // An official close goes to an order the broker had before it was made, and to a closing order whose lot was
            // taken by then; a bar's prices, to an order it had by the bar's start. A closing order may fill later in the
            // bar its lot was taken in, never at that bar's start.
            let made_before_the_broker_had_it = if fill.at_the_official_close {
                recorded.received_at > fill.bar.end || (!a_closing_order && recorded.received_at == fill.bar.end)
            } else {
                (fill.at_the_open || !a_closing_order) && recorded.received_at > fill.bar.start
            };
            if recorded.moment < recorded.received_at || made_before_the_broker_had_it {
                return Err(Stopped::FilledBeforeTheBrokerHadIt { security: recorded.security, moment: recorded.moment });
            }
            let timed = TimedFill {
                moment: recorded.moment,
                decided_at: recorded.decided_at,
                received_at: recorded.received_at,
                at_the_open: fill.at_the_open,
                at_the_official_close: fill.at_the_official_close,
                anchor: fill.anchor,
                start: fill.bar.start,
                end: fill.bar.end,
                known_at: fill.known_at,
                a_closing_order,
                price_shown: recorded.price_shown,
                prices: fill.bar.prices,
                comes_down: fill.comes_down,
            };
            if let Some(why) = how_it_breaks_the_time_rule(&timed) {
                self.replayed.time_rule_broken.push((recorded.moment, recorded.security, recorded.number, why));
            }
            self.account.to_value(recorded.security).last_fill = Some((recorded.moment, recorded.price_shown));
            (self.account_last_changed_at, self.changed_since_it_was_last_valued) = (recorded.moment, true);
        }
        Ok(())
    }

    fn changed(&mut self, moment: i64) {
        (self.account_last_changed_at, self.changed_since_it_was_last_valued) = (moment, true);
    }

    fn owed(&mut self, security: usize, worth: f64, paid_at: i64, known_from: i64) {
        self.not_yet_paid += worth;
        if paid_at < AFTER_EVERY_BAR {
            self.to_be_paid.push(Reverse((paid_at, self.receivables.len())));
        }
        self.receivables.push(Receivable { security, worth, known_from, paid: false });
    }

    fn given(&mut self, event: &GivenByAnEvent) -> Result<(), Stopped> {
        let (moment, security) = (event.moment, event.security);
        if event.units_for_each_held != 1.0 {
            self.account.to_value(security).changes_of_units.push((moment, event.units_for_each_held));
        }
        let held = self.account.units_of(security);
        let units_one_becomes = if event.unit_is_given_up { 0.0 } else { event.units_for_each_held };
        if held.0 == 0 {
            return self.units_changed(security, units_one_becomes, moment);
        }
        let other_held = match event.other {
            Some(other) => self.account.units_of(other),
            None => Thousandths(0),
        };
        if event.account_cannot_take_it {
            if event.unit_is_given_up && !self.models.exits_with_no_payout.stops_the_run(&ExitWithoutPayout { security, moment, units: held.as_units() }) {
                return Err(Stopped::NotBuilt { what: "a share that left with no payout stated, valued otherwise than by stopping the run", security, moment });
            }
            return Err(Stopped::GaveWhatTheAccountCannotTake { security, moment });
        }
        let cash = held.as_units() * event.cash_for_each_held;
        if cash != 0.0 {
            if event.cash_paid_on.is_none() {
                self.replayed.cash_paid_with_no_pay_date.push((moment, security));
            }
            let paid_at = self.models.event_cash.paid_at(&CashFromEvent { security, takes_effect: moment, known_from: event.cash_known_from, pay_date: event.cash_paid_on, cash });
            if paid_at <= moment {
                self.account.cash += cash;
                self.replayed.changes_by_events.push((moment, security, 0.0, cash));
            } else {
                self.owed(security, cash, paid_at, event.cash_known_from);
            }
        }
        if event.units_of_another > 0.0 {
            match event.other {
                Some(other) => {
                    self.last_id += 1;
                    self.broker.handed_out(self.last_id, other, held.as_units() * event.units_of_another, &mut self.account, &self.models).expect("units handed out open a lot under an id no lot has");
                    let opened = Thousandths(self.account.units_of(other).0 - other_held.0);
                    self.replayed.changes_by_events.push((moment, other, opened.as_units(), 0.0));
                    self.account.to_value(other).handed_out_at = Some((moment, event.price_of_one_of_them));
                }
                None if event.price_of_one_of_them.is_nan() => self.replayed.handed_out_with_no_price.push((moment, security)),
                None => {
                    let worth = held.as_units() * event.units_of_another * event.price_of_one_of_them;
                    let paid_at =
                        self.models.event_cash.paid_at(&CashFromEvent { security, takes_effect: moment, known_from: event.price_known_from, pay_date: event.cash_paid_on, cash: worth });
                    self.owed(security, worth, paid_at, event.price_known_from);
                }
            }
        }
        if units_one_becomes != 1.0 {
            self.units_changed(security, units_one_becomes, moment)?;
            let changed_by = Thousandths(self.account.units_of(security).0 - held.0);
            self.replayed.changes_by_events.push((moment, security, changed_by.as_units(), 0.0));
        }
        let mut touched = vec![(security, held)];
        if let Some(other) = event.other {
            touched.push((other, other_held));
        }
        for (security, before) in touched {
            let units = self.account.units_of(security);
            if before.is_whole_number_of(ONE_UNIT) && !units.is_whole_number_of(ONE_UNIT) {
                let left = FractionLeft { security, moment, units: units.as_units(), fraction: units.over_whole_steps(ONE_UNIT).as_units() };
                if !self.models.fractions_after_events.kept(&left) {
                    return Err(Stopped::NotBuilt { what: "a fraction of a unit an event leaves, paid out, which the engine does not do yet", security, moment });
                }
            }
        }
        self.changed(moment);
        Ok(())
    }

    // Whether or not any of the security is held, its waiting orders see its units change.
    fn units_changed(&mut self, security: usize, units_one_becomes: f64, moment: i64) -> Result<(), Stopped> {
        if units_one_becomes == 1.0 {
            return Ok(());
        }
        match self.broker.units_change(security, units_one_becomes, moment, &mut self.account, &self.models) {
            Ok(()) => Ok(()),
            Err(not_built) => Err(Stopped::NotBuilt { what: not_built.what, security: not_built.security, moment: not_built.moment }),
        }
    }

    fn valued(&mut self, moment: i64) {
        let mut worth = self.account.cash;
        for security in 0..self.securities {
            let units = self.account.units_of(security);
            if units.0 != 0 {
                worth += units.as_units() * self.account.price_to_value(security, true);
            }
            if units.0 != 0 || self.units_at_the_valuing_before[security].0 != 0 {
                self.replayed.units_held.push((moment, security, units.as_units()));
            }
            self.units_at_the_valuing_before[security] = units;
        }
        self.replayed.valued_at.push(moment);
        self.replayed.cash.push(self.account.cash);
        self.replayed.worth.push(worth + self.not_yet_paid);
        self.changed_since_it_was_last_valued = false;
    }
}

#[cfg(test)]
#[path = "../../tests/dokimos/engine/run.rs"]
mod tests;

use std::collections::BTreeMap;

use crate::broker::account::{Account, Close, Opened, ToOpen, Traded};
use crate::broker::fills::{
    Anchor, Expiry, FillsIn, Known, PartOfABar, SessionOfABar, Sessions, Size, it_fills_in, it_takes_part_in_an_auction, price_at_its_other_prices, price_made_alone, session_of_the_bar_from,
};
use crate::broker::lots::{Lot, step_holding};
use crate::broker::orders::{
    STOP_LOSS, TAKE_PROFIT, CanFill, CaseThatCannotBeTold, Entry, Outcome, ClosingOrder, ClosingOrderPrices, StopLossAndTakeProfit, HoldsFinerBars, ClosingOrdersWanted, WhereTaken, closing_order_at_a_price_made_alone,
    closing_order_at_the_other_prices, closing_order_details, price_traded,
};
use crate::broker::thousandths::{ONE_THOUSANDTH, ONE_UNIT, Thousandths};
use crate::broker::waiting_orders::WaitingOrders;
use crate::broker::models::questions::{AtTheMarket, Bar, Level, OrderDetails, Sale, ShortSale, Side, Trade, TradedUnits, WaitingOrder};
use crate::broker::models::{BrokerModels, NamedOrderType};

pub const KEPT_ACROSS_A_CHANGE: &str = "an order kept across a change of its security's units, which the engine does not adjust yet";
const SETTLES_LATER: &str = "the cash of a sale that settles after the sale, which the engine does not hold back yet";

pub const FILLED: &str = "filled";
pub const THE_REST_DROPPED: &str = "filled in part, the rest dropped";
pub const TRADED_NOTHING: &str = "traded nothing";
pub const REFUSED_FOR_CASH: &str = "refused: the cash does not pay for it";
pub const REFUSED_AS_NOT_CARRIED: &str = "refused: its own money does not carry it";
pub const REFUSED_AS_ITS_SECURITY_IS_HELD: &str = "refused: its security is held, and a sale of what is held names its lot";
pub const REFUSED_AS_ITS_SECURITY_IS_SOLD_SHORT: &str = "refused: its security is sold short, and a purchase that closes a short names its lot";
pub const LAPSED: &str = "lapsed";
pub const CANCELLED: &str = "cancelled";
pub const CANCELLED_AS_ITS_UNITS_CHANGED: &str = "cancelled as its security's units changed";
pub const ITS_LOT_IS_NOT_HELD: &str = "its lot is not held";
pub const STILL_WAITING_AS_THE_DATA_ENDS: &str = "still waiting as the data ends";
pub const THE_STOP_LOSS_FILLED: &str = "the stop-loss filled";
pub const THE_TAKE_PROFIT_FILLED: &str = "the take-profit filled";
pub const ITS_LOT_WAS_CLOSED: &str = "its lot was closed";
pub const NOT_MADE: &str = "not made: its fee is more than it brings in and the cash together";
pub const CLOSING_ORDERS_STATED: &str = "closing orders stated";
pub const STATED_AGAIN: &str = "stated again";
pub const REMOVED: &str = "removed";

// `units` is above nought for a purchase, below for a sale. `price_shown` is the bars', before half the spread and the
// slippage.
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

// `known_at`: the moment its table states the price it was made at known. `bar`: for a fill at an official close, the
// session that close ends.
pub struct FillMade {
    pub recorded: RecordedFill,
    pub bar: Bar,
    pub known_at: i64,
    pub anchor: Anchor,
    pub at_the_open: bool,
    pub at_the_official_close: bool,
    pub comes_down: bool,
}

// A lot's closing orders end once, together, under the lot's id.
pub struct Ending {
    pub id: u64,
    pub security: usize,
    pub decided_at: i64,
    pub ending: String,
    pub traded: bool,
}

pub struct NotBuilt {
    pub what: &'static str,
    pub security: usize,
    pub moment: i64,
}

// `lot`: the lot it closes; none opens one. `in_fractions`: a purchase that trades in thousandths, and opens a lot that
// does. What was made after the broker had it, each by its number among its security's: the bars from `first_bar` on,
// which start as it reaches the broker or after, and the official closes from `first_official_close` on.
pub struct OrderHeld {
    pub details: OrderDetails,
    pub its_type: NamedOrderType,
    pub lot: Option<u64>,
    pub lot_is_sold_short: bool,
    pub in_fractions: bool,
    pub closing_orders: Option<Box<ClosingOrdersWanted>>,
    pub expiry: Expiry,
    pub first_bar: usize,
    pub first_official_close: usize,
}

// A lot's closing orders as a later decision states them: for all its units, or for `units` of them, which are split
// off as the lot `details.number`. `closing_orders`: none removes them.
pub struct ClosingOrdersStated {
    pub details: OrderDetails,
    pub lot: u64,
    pub units: Option<Thousandths>,
    pub closing_orders: Option<Box<ClosingOrdersWanted>>,
}

// An order that opens a lot carries the step it trades in.
#[derive(Clone, Copy)]
enum Trading {
    Opens(ToOpen, Thousandths),
    Closes(u64, Close),
}

// `bars_it_could_fill_in` is counted only for an order that lapses after a number of them.
struct Waiting {
    held: OrderHeld,
    level: Option<Level>,
    trading: Trading,
    fills_in: FillsIn,
    came_while_its_market_was_open: bool,
    met_a_price: bool,
    cancel_sent: bool,
    ends_once_it_has_met_a_price: bool,
    bars_it_could_fill_in: usize,
}

struct ClosingOrderHeld {
    its_type: NamedOrderType,
    price: f64,
    level: Option<Level>,
    fills_in: FillsIn,
}

// `met_at`: the price point they were last met at.
pub struct ClosingOrdersHeld {
    stop_loss: Option<ClosingOrderHeld>,
    take_profit: Option<ClosingOrderHeld>,
    where_taken: WhereTaken,
    met_at: Option<Known>,
}

fn price_of(order: &Option<ClosingOrderHeld>) -> f64 {
    match order {
        Some(order) => order.price,
        None => f64::NAN,
    }
}

impl ClosingOrdersHeld {
    pub fn prices(&self) -> ClosingOrderPrices {
        ClosingOrderPrices { stop: price_of(&self.stop_loss), target: price_of(&self.take_profit) }
    }
}

// What a waiting order met at one price point: the price it gets there, before costs, and where in its bar. `point` is
// the place of its security's point among those handed to the broker.
struct Met {
    id: u64,
    point: usize,
    opens: bool,
    shown: f64,
    anchor: Anchor,
}

// Each list in the order the orders were placed. `to_count_the_bar_for` holds (place of the order's point, id).
struct Asked {
    met: Vec<Met>,
    to_count_the_bar_for: Vec<(usize, u64)>,
    meeting_their_first_price: Vec<u64>,
}

pub type AccountWithClosingOrders = Account<ClosingOrdersHeld>;

// `bar` as far as it is known: for an official close, the session it ends as one bar, known by its last price alone.
// `known_at`: the moment its table states it known.
#[derive(Clone, Copy)]
pub struct PriceKnown {
    pub security: usize,
    pub known: Known,
    pub bar: Bar,
    pub known_at: i64,
}

// From where the closing orders of a lot taken at `point` start: the bar it was taken in and where in it; for a lot
// taken at an official close, the start of the first bar after it.
fn closing_orders_start_from(point: &PriceKnown, anchor: Anchor) -> (usize, Anchor) {
    match point.known {
        Known::PartOfABar(bar_number, _) => (bar_number, anchor),
        Known::OfficialClose { next_bar, .. } => (next_bar, Anchor::Open),
    }
}

pub fn types_fill_in(types_that_fill: &[(&'static str, FillsIn)], order_type: &str) -> FillsIn {
    for (name, session_types) in types_that_fill {
        if *name == order_type {
            return *session_types;
        }
    }
    [false; 4]
}

fn closing_order_held(its_type: Option<NamedOrderType>, price: f64, buying: bool, types_that_fill: &[(&'static str, FillsIn)]) -> Option<ClosingOrderHeld> {
    let its_type = its_type?;
    let (level, fills_in) = (its_type.model.level(&Side { buying }), types_fill_in(types_that_fill, its_type.name));
    Some(ClosingOrderHeld { its_type, price, level, fills_in })
}

// `of_a_lot_sold_short`: they buy; those of a lot held sell.
fn closing_orders_held(closing_orders: ClosingOrdersWanted, where_taken: WhereTaken, of_a_lot_sold_short: bool, types_that_fill: &[(&'static str, FillsIn)]) -> ClosingOrdersHeld {
    ClosingOrdersHeld {
        stop_loss: closing_order_held(closing_orders.stop_loss, closing_orders.prices.stop, of_a_lot_sold_short, types_that_fill),
        take_profit: closing_order_held(closing_orders.take_profit, closing_orders.prices.target, of_a_lot_sold_short, types_that_fill),
        where_taken,
        met_at: None,
    }
}

fn closing_order_of(held: &Option<ClosingOrderHeld>) -> Option<ClosingOrder<'_>> {
    match held {
        Some(order) => Some(ClosingOrder { its_type: &order.its_type, price: order.price, level: order.level, fills_in: order.fills_in }),
        None => None,
    }
}

fn stop_loss_and_take_profit_of(closing: &ClosingOrdersHeld) -> StopLossAndTakeProfit<'_> {
    StopLossAndTakeProfit { stop_loss: closing_order_of(&closing.stop_loss), take_profit: closing_order_of(&closing.take_profit) }
}

fn entry_of(lot: &Lot<ClosingOrdersHeld>, closing: &ClosingOrdersHeld) -> Entry {
    Entry { id: lot.id, where_taken: closing.where_taken, units: lot.units.as_units() }
}

// At an official close, only an order that takes part in the closing auction.
fn it_can_meet(level: Option<Level>, fills_in: &FillsIn, point: &PriceKnown, session: SessionOfABar) -> bool {
    it_fills_in(fills_in, session) && (point.known.part().is_some() || it_takes_part_in_an_auction(level))
}

// `anchor`: where in its bar a fill at the bar's other prices came.
fn place_in_its_bar(known: Known, anchor: Anchor) -> &'static str {
    match (known, anchor) {
        (Known::OfficialClose { .. }, _) => "official close",
        (Known::PartOfABar(_, PartOfABar::FirstPrice), _) | (_, Anchor::Open) => "open",
        (_, Anchor::Level(_)) => "level",
        (_, Anchor::Close) => "close",
    }
}

fn it_can_fill(closing_order: &Option<ClosingOrder>, point: &PriceKnown, session: SessionOfABar) -> bool {
    match closing_order {
        Some(closing_order) => it_can_meet(closing_order.level, &closing_order.fills_in, point, session),
        None => false,
    }
}

// From where in `point` the closing orders of a lot meet it, or none where they do not: a part of a bar, from the bar
// the lot was taken in on; an official close, as a whole.
fn closing_orders_meet_it_from(closing: &ClosingOrdersHeld, point: &PriceKnown) -> Option<Anchor> {
    if closing.met_at == Some(point.known) {
        return None;
    }
    let Known::PartOfABar(bar_number, part) = point.known else {
        return Some(Anchor::Close);
    };
    let taken_in = closing.where_taken.bar_number;
    if bar_number < taken_in {
        return None;
    }
    let anchor = if bar_number > taken_in { Anchor::Open } else { closing.where_taken.anchor };
    if anchor == Anchor::Close || (part == PartOfABar::FirstPrice && anchor != Anchor::Open) { None } else { Some(anchor) }
}

// An order meets what was made after the broker had it, in a session its type fills in: every price of a bar that
// started by then, and every official close where it takes part in the closing auction.
fn it_meets(waiting: &Waiting, point: &PriceKnown, session: SessionOfABar) -> bool {
    let made_after_the_broker_had_it = match point.known {
        Known::PartOfABar(bar_number, _) => bar_number >= waiting.held.first_bar,
        Known::OfficialClose { number, .. } => number >= waiting.held.first_official_close,
    };
    made_after_the_broker_had_it && it_can_meet(waiting.level, &waiting.fills_in, point, session)
}

const NO_POINT: usize = usize::MAX;

fn stated(id: u64, units: f64, step: Thousandths) -> Result<Thousandths, String> {
    match Thousandths::exactly(units) {
        Some(thousandths) if thousandths.is_whole_number_of(step) => Ok(thousandths),
        Some(_) => Err(format!("order {id} asks for {units} units and trades in steps of {}", step.as_units())),
        None => Err(format!("order {id} asks for {units} units: units are counted to a thousandth")),
    }
}

fn trading_of(held: &OrderHeld, models: &BrokerModels) -> Result<Trading, String> {
    if matches!(held.details.size, Size::Units(nothing) | Size::Money(nothing) if nothing == 0.0) {
        return Err(format!("order {} asks for nothing", held.details.number));
    }
    match held.lot {
        None => opening_of(held, models),
        Some(lot) => close_of(held, lot),
    }
}

pub fn it_takes(held: &OrderHeld, models: &BrokerModels) -> Result<(), String> {
    match trading_of(held, models) {
        Ok(_) => Ok(()),
        Err(refused) => Err(refused),
    }
}

fn opening_of(held: &OrderHeld, models: &BrokerModels) -> Result<Trading, String> {
    let (id, details, step) = (held.details.number, &held.details, if held.in_fractions { ONE_THOUSANDTH } else { ONE_UNIT });
    if step < models.units.finest_step() {
        return Err(format!("order {id} trades in fractions, and this broker trades whole units only"));
    }
    if matches!(details.size, Size::EveryUnit) {
        return Err(format!("order {id} states every unit and names no lot"));
    }
    if !details.buying && !models.short_selling.it_may_be_sold_short(&ShortSale { security: details.security, moment: details.decided_at }) {
        return Err(format!("order {id} sells and names no lot: this broker does not sell its security short"));
    }
    match details.size {
        Size::Units(units) => Ok(Trading::Opens(ToOpen::Units(stated(id, units.abs(), step)?), step)),
        Size::Money(sum) => Ok(Trading::Opens(ToOpen::Money(sum.abs()), step)),
        Size::EveryUnit => unreachable!("an order for every unit was refused above"),
    }
}

fn close_of(held: &OrderHeld, lot: u64) -> Result<Trading, String> {
    let id = held.details.number;
    if held.closing_orders.is_some() {
        return Err(format!("order {id} closes a lot and states closing orders: only an order that opens a lot states them"));
    }
    if held.in_fractions {
        return Err(format!("order {id} closes a lot and trades in fractions: a close trades in what its lot trades in"));
    }
    match held.details.size {
        Size::Units(units) if (units > 0.0) == held.lot_is_sold_short => Ok(Trading::Closes(lot, Close::Units(stated(id, units.abs(), ONE_THOUSANDTH)?))),
        Size::Units(_) if held.lot_is_sold_short => Err(format!("order {id} sells and names a lot sold short: a lot sold short is closed by buying")),
        Size::Units(_) => Err(format!("order {id} buys and names a lot held: a purchase opens a lot of its own")),
        Size::EveryUnit => Ok(Trading::Closes(lot, Close::Every)),
        Size::Money(_) => Err(format!("order {id} closes a lot for a sum of money: a close states a number of units")),
    }
}

pub struct Broker {
    sessions: Sessions,
    types_that_fill: Vec<(&'static str, FillsIn)>,
    waiting: WaitingOrders<Waiting>,
    closing_orders_to_state: BTreeMap<u64, ClosingOrdersStated>,
    pub fills: Vec<FillMade>,
    pub endings: Vec<Ending>,
    pub cases_that_cannot_be_told: Vec<CaseThatCannotBeTold>,
}

impl Broker {
    pub fn new(sessions: Sessions, types_that_fill: Vec<(&'static str, FillsIn)>) -> Broker {
        Broker {
            sessions,
            types_that_fill,
            waiting: WaitingOrders::new(),
            closing_orders_to_state: BTreeMap::new(),
            fills: Vec::new(),
            endings: Vec::new(),
            cases_that_cannot_be_told: Vec::new(),
        }
    }

    pub fn sessions(&self) -> &Sessions {
        &self.sessions
    }

    pub fn order(&self, id: u64) -> Option<&OrderHeld> {
        match self.waiting.order(id) {
            Some(waiting) => Some(&waiting.held),
            None => None,
        }
    }

    // In the order they were placed.
    pub fn waiting(&self) -> Vec<&OrderHeld> {
        let mut held = Vec::new();
        for (_, waiting) in self.waiting.every() {
            held.push(&waiting.held);
        }
        held
    }

    pub fn order_reaches_it(&mut self, held: OrderHeld, models: &BrokerModels) -> Result<(), String> {
        let trading = trading_of(&held, models)?;
        let level = held.its_type.model.level(&Side { buying: held.details.buying });
        let fills_in = types_fill_in(&self.types_that_fill, held.its_type.name);
        let came_while_its_market_was_open = it_fills_in(&fills_in, session_of_the_bar_from(&self.sessions, held.details.received_at));
        let waiting = Waiting { held, level, trading, fills_in, came_while_its_market_was_open, met_a_price: false, cancel_sent: false, ends_once_it_has_met_a_price: false, bars_it_could_fill_in: 0 };
        self.waiting.add(waiting.held.details.number, waiting)
    }

    // Returned: whether the order still waits.
    pub fn cancel_reaches_it(&mut self, id: u64) -> bool {
        match self.waiting.order_mut(id) {
            Some(waiting) => {
                waiting.cancel_sent = true;
                true
            }
            None => false,
        }
    }

    // An order that came while its market was open would have traded as it reached the market: it meets its first
    // price before it ends.
    pub fn the_cancel_acts(&mut self, id: u64) {
        let Some(waiting) = self.waiting.order_mut(id) else {
            return;
        };
        if waiting.came_while_its_market_was_open && !waiting.met_a_price {
            waiting.ends_once_it_has_met_a_price = true;
            return;
        }
        self.ended(id, CANCELLED.to_string(), false);
    }

    pub fn lapses(&mut self, id: u64) {
        self.ended(id, LAPSED.to_string(), false);
    }

    pub fn closing_orders_reach_it(&mut self, stated: ClosingOrdersStated) {
        self.closing_orders_to_state.insert(stated.details.number, stated);
    }

    // Called at their place among their security's prices: they meet every price handed over after this, and none
    // before.
    pub fn closing_orders_are_stated(&mut self, id: u64, account: &mut AccountWithClosingOrders) {
        let Some(stated) = self.closing_orders_to_state.remove(&id) else {
            return;
        };
        let (details, lot) = (stated.details, stated.lot);
        let held = match account.lots.lot(lot) {
            Some(held) => Some(held.is_sold_short()),
            None => None,
        };
        let closing = match (stated.closing_orders, held) {
            (Some(closing_orders), Some(sold_short)) => {
                let where_taken = WhereTaken { order: details, level: None, bar_number: 0, anchor: Anchor::Open, at: details.received_at };
                Some(closing_orders_held(*closing_orders, where_taken, sold_short, &self.types_that_fill))
            }
            _ => None,
        };
        let outcome = if held.is_none() {
            ITS_LOT_IS_NOT_HELD.to_string()
        } else if let Some(units) = stated.units {
            match account.lots.split_off(lot, units, id, closing) {
                Ok(()) => CLOSING_ORDERS_STATED.to_string(),
                Err(refused) => format!("refused: {refused}"),
            }
        } else {
            self.closing_orders_ended(account, lot, if closing.is_some() { STATED_AGAIN } else { REMOVED }, false);
            account.lots.state_closing_orders(lot, closing).expect("the lot is held");
            CLOSING_ORDERS_STATED.to_string()
        };
        self.endings.push(Ending { id, security: details.security, decided_at: details.decided_at, ending: outcome, traded: false });
    }

    fn closing_orders_never_stated(&mut self, id: u64, ending: &str) {
        if let Some(stated) = self.closing_orders_to_state.remove(&id) {
            let details = stated.details;
            self.endings.push(Ending { id, security: details.security, decided_at: details.decided_at, ending: ending.to_string(), traded: false });
        }
    }

    fn it_has_met_a_price(&mut self, id: u64) {
        let Some(waiting) = self.waiting.order_mut(id) else {
            return;
        };
        waiting.met_a_price = true;
        if waiting.ends_once_it_has_met_a_price {
            self.ended(id, CANCELLED.to_string(), false);
        }
    }

    fn ended(&mut self, id: u64, ending: String, traded: bool) {
        if let Ok(waiting) = self.waiting.end(id) {
            let details = waiting.held.details;
            self.endings.push(Ending { id, security: details.security, decided_at: details.decided_at, ending, traded });
        }
    }

    fn closing_orders_ended(&mut self, account: &mut AccountWithClosingOrders, id: u64, ending: &str, traded: bool) {
        let Some(lot) = account.lots.lot(id) else {
            return;
        };
        let (security, decided_at) = match &lot.closing_orders {
            Some(closing) => (lot.security, closing.where_taken.order.decided_at),
            None => return,
        };
        account.lots.state_closing_orders(id, None).expect("the lot is held");
        self.endings.push(Ending { id, security, decided_at, ending: ending.to_string(), traded });
    }

    // Its fee told to the fee model, a sale's settlement asked, and its fill recorded.
    fn made(&mut self, recorded: RecordedFill, trade: &Trade, point: &PriceKnown, anchor: Anchor, at_the_open: bool, comes_down: bool, models: &mut BrokerModels) -> Result<(), NotBuilt> {
        let units = recorded.units.abs();
        models.fees.fee_charged(&TradedUnits { trade: *trade, units }, recorded.fee);
        if recorded.units < 0.0 && models.settlement.settles_at(&Sale { trade: *trade, units, cash: units * recorded.price - recorded.fee }) > recorded.moment {
            return Err(NotBuilt { what: SETTLES_LATER, security: recorded.security, moment: recorded.moment });
        }
        let at_the_official_close = matches!(point.known, Known::OfficialClose { .. });
        self.fills.push(FillMade { recorded, bar: point.bar, known_at: point.known_at, anchor, at_the_open, at_the_official_close, comes_down });
        Ok(())
    }

    // Points of one instant made at one moment and alike, each a part of a bar or each an official close, one for each
    // security.
    pub fn check<Finer: HoldsFinerBars>(
        &mut self,
        points: &[PriceKnown],
        moment: i64,
        account: &mut AccountWithClosingOrders,
        models: &mut BrokerModels,
        finer: &mut Finer,
    ) -> Result<(), NotBuilt> {
        let mut sessions = Vec::with_capacity(points.len());
        for point in points {
            sessions.push(session_of_the_bar_from(&self.sessions, point.bar.start));
        }
        let asked = self.every_order_asked_once(points, &sessions, models);
        for (place, point) in points.iter().enumerate() {
            for id in account.lots.lots_with_closing_orders_of(point.security).to_vec() {
                self.closing_orders_met(id, point, sessions[place], moment, account, models, finer)?;
            }
        }
        // Closes, then the orders that open a lot and that the account carries in full, until a round trades nothing,
        // since a fill can make another possible; then the first it does not carry is settled, and the rounds go on.
        loop {
            loop {
                let mut traded = false;
                for opens in [false, true] {
                    for met in &asked.met {
                        if met.opens == opens {
                            traded |= self.traded_at_the_price_it_met(met, &points[met.point], sessions[met.point], moment, account, models, finer, false)?;
                        }
                    }
                }
                if !traded {
                    break;
                }
            }
            if !self.first_order_the_account_does_not_carry_settled(&asked, points, &sessions, moment, account, models, finer)? {
                break;
            }
        }
        for (_, id) in &asked.to_count_the_bar_for {
            self.bar_counted_for(*id);
        }
        for id in &asked.meeting_their_first_price {
            self.it_has_met_a_price(*id);
        }
        Ok(())
    }

    // What an order is asked rests on the order and the bar alone, never on the account, so the answer holds for every
    // round of the instant.
    fn every_order_asked_once(&self, points: &[PriceKnown], sessions: &[SessionOfABar], models: &BrokerModels) -> Asked {
        let mut point_of_each_security = Vec::new();
        for (place, point) in points.iter().enumerate() {
            if point_of_each_security.len() <= point.security {
                point_of_each_security.resize(point.security + 1, NO_POINT);
            }
            point_of_each_security[point.security] = place;
        }
        let mut asked = Asked { met: Vec::new(), to_count_the_bar_for: Vec::new(), meeting_their_first_price: Vec::new() };
        for (id, waiting) in self.waiting.every() {
            let place = match point_of_each_security.get(waiting.held.details.security) {
                Some(place) if *place != NO_POINT => *place,
                _ => continue,
            };
            let (point, held) = (&points[place], &waiting.held);
            if !it_meets(waiting, point, sessions[place]) {
                continue;
            }
            if !waiting.met_a_price {
                asked.meeting_their_first_price.push(*id);
            }
            let found = match point.known {
                Known::PartOfABar(_, PartOfABar::FirstPrice) => price_made_alone(point.bar, true, &held.details, waiting.level, models),
                Known::PartOfABar(_, PartOfABar::OtherPrices) => {
                    if matches!(held.expiry, Expiry::AfterBars(_)) {
                        asked.to_count_the_bar_for.push((place, *id));
                    }
                    price_at_its_other_prices(point.bar, &held.details, waiting.level, models)
                }
                Known::OfficialClose { .. } => price_made_alone(point.bar, false, &held.details, waiting.level, models),
            };
            if let Some((shown, anchor)) = found {
                asked.met.push(Met { id: *id, point: place, opens: matches!(waiting.trading, Trading::Opens(..)), shown, anchor });
            }
        }
        // By the place of their point, then in the order they were placed.
        asked.to_count_the_bar_for.sort_unstable();
        asked
    }

    // An order that lapses after a number of bars it could fill in has seen one more of them.
    fn bar_counted_for(&mut self, id: u64) {
        let Some(waiting) = self.waiting.order_mut(id) else {
            return;
        };
        waiting.bars_it_could_fill_in += 1;
        if let Expiry::AfterBars(bars) = waiting.held.expiry
            && waiting.bars_it_could_fill_in >= bars
        {
            self.ended(id, LAPSED.to_string(), false);
        }
    }

    // Returned: whether an order that opens a lot was left to settle.
    #[allow(clippy::too_many_arguments)]
    fn first_order_the_account_does_not_carry_settled<Finer: HoldsFinerBars>(
        &mut self,
        asked: &Asked,
        points: &[PriceKnown],
        sessions: &[SessionOfABar],
        moment: i64,
        account: &mut AccountWithClosingOrders,
        models: &mut BrokerModels,
        finer: &mut Finer,
    ) -> Result<bool, NotBuilt> {
        for met in &asked.met {
            if met.opens && self.waiting.order(met.id).is_some() {
                self.traded_at_the_price_it_met(met, &points[met.point], sessions[met.point], moment, account, models, finer, true)?;
                return Ok(true);
            }
        }
        Ok(false)
    }

    // Returned: whether it traded. An order that opens a lot the account does not carry in full is left for a later
    // round, unless `settling_what_the_cash_does_not_pay`.
    #[allow(clippy::too_many_arguments)]
    fn traded_at_the_price_it_met<Finer: HoldsFinerBars>(
        &mut self,
        met: &Met,
        point: &PriceKnown,
        session: SessionOfABar,
        moment: i64,
        account: &mut AccountWithClosingOrders,
        models: &mut BrokerModels,
        finer: &mut Finer,
        settling_what_the_cash_does_not_pay: bool,
    ) -> Result<bool, NotBuilt> {
        let Some(waiting) = self.waiting.order(met.id) else {
            return Ok(false);
        };
        let (id, shown, anchor) = (met.id, met.shown, met.anchor);
        let (details, level, trading) = (waiting.held.details, waiting.level, waiting.trading);
        let at_the_open = matches!(point.known, Known::PartOfABar(_, PartOfABar::FirstPrice));
        let traded_at = price_traded(models, &AtTheMarket::of(details, moment, at_the_open, shown, point.bar), waiting.held.its_type.model.as_ref());
        let trade = Trade { order: details, moment, price: traded_at, price_shown: shown };
        let (traded, whole_lot) = match trading {
            Trading::Opens(wanted, step) => match account.open(id, &trade, wanted, step, !settling_what_the_cash_does_not_pay, models) {
                Opened::Lot(traded) => {
                    let closing_orders = match self.waiting.order_mut(id) {
                        Some(waiting) => waiting.held.closing_orders.take(),
                        None => None,
                    };
                    if let Some(closing_orders) = closing_orders {
                        // A lot is taken as its trade is made, which is before that trade's price is known.
                        let made_at = if at_the_open { point.bar.start } else { point.bar.end };
                        let (bar_number, anchor) = closing_orders_start_from(point, anchor);
                        let where_taken = WhereTaken { order: details, level, bar_number, anchor, at: made_at };
                        account.lots.state_closing_orders(id, Some(closing_orders_held(*closing_orders, where_taken, !details.buying, &self.types_that_fill))).expect("the lot its order has just opened is held");
                    }
                    (traded, None)
                }
                Opened::NotInFull => return Ok(false),
                Opened::NotCarried => {
                    self.ended(id, REFUSED_AS_NOT_CARRIED.to_string(), false);
                    return Ok(false);
                }
                Opened::OtherSideStands => {
                    self.ended(id, if details.buying { REFUSED_AS_ITS_SECURITY_IS_SOLD_SHORT } else { REFUSED_AS_ITS_SECURITY_IS_HELD }.to_string(), false);
                    return Ok(false);
                }
                Opened::Nothing => {
                    // Its sum pays no step at this price; or, where it is settled, the cash pays none it may buy.
                    self.ended(id, if settling_what_the_cash_does_not_pay { REFUSED_FOR_CASH } else { TRADED_NOTHING }.to_string(), false);
                    return Ok(false);
                }
            },
            Trading::Closes(lot, close) => {
                // A lot's id is that of the order that opens it: while that order waits, so does a close of its lot.
                if account.lots.lot(lot).is_none() {
                    if self.waiting.order(lot).is_none() {
                        self.ended(id, ITS_LOT_IS_NOT_HELD.to_string(), false);
                    }
                    return Ok(false);
                }
                match account.close(lot, &trade, close, models) {
                    Ok(Some(closed)) => (closed.traded, closed.whole_lot),
                    Ok(None) => {
                        self.ended(id, TRADED_NOTHING.to_string(), false);
                        return Ok(false);
                    }
                    Err(refused) => {
                        self.ended(id, format!("refused: {refused}"), false);
                        return Ok(false);
                    }
                }
            }
        };
        let Traded { units, fee, the_rest_dropped } = traded;
        let (buying, opens) = (details.buying, matches!(trading, Trading::Opens(..)));
        let recorded = RecordedFill {
            moment,
            security: details.security,
            units: if buying { units.as_units() } else { -units.as_units() },
            price: traded_at,
            decided_at: details.decided_at,
            received_at: details.received_at,
            what: details.what,
            fee,
            price_shown: shown,
            number: id,
            in_its_bar: place_in_its_bar(point.known, anchor),
        };
        let comes_down = match level {
            Some(level) => level.comes_down,
            None => !buying,
        };
        self.made(recorded, &trade, point, anchor, at_the_open, comes_down, models)?;
        self.ended(id, if the_rest_dropped { THE_REST_DROPPED } else { FILLED }.to_string(), true);
        if let Some(lot) = whole_lot
            && let Some(closing) = lot.closing_orders
        {
            self.endings.push(Ending { id: lot.id, security: lot.security, decided_at: closing.where_taken.order.decided_at, ending: ITS_LOT_WAS_CLOSED.to_string(), traded: false });
        }
        if opens {
            self.closing_orders_met(id, point, session, moment, account, models, finer)?;
        }
        Ok(true)
    }

    #[allow(clippy::too_many_arguments)]
    fn closing_orders_met<Finer: HoldsFinerBars>(
        &mut self,
        id: u64,
        point: &PriceKnown,
        session: SessionOfABar,
        moment: i64,
        account: &mut AccountWithClosingOrders,
        models: &mut BrokerModels,
        finer: &mut Finer,
    ) -> Result<(), NotBuilt> {
        let Some(lot) = account.lots.lot(id) else {
            return Ok(());
        };
        let Some(closing) = &lot.closing_orders else {
            return Ok(());
        };
        let Some(anchor) = closing_orders_meet_it_from(closing, point) else {
            return Ok(());
        };
        let closing_orders = stop_loss_and_take_profit_of(closing);
        let can_fill = CanFill { stop: it_can_fill(&closing_orders.stop_loss, point, session), target: it_can_fill(&closing_orders.take_profit, point, session) };
        let entry = entry_of(lot, closing);
        let filled = match (can_fill.stop || can_fill.target, point.known) {
            (false, _) => None,
            (true, Known::PartOfABar(_, PartOfABar::FirstPrice)) => closing_order_at_a_price_made_alone(point.bar, true, &entry, &closing_orders, models, can_fill),
            (true, Known::OfficialClose { .. }) => closing_order_at_a_price_made_alone(point.bar, false, &entry, &closing_orders, models, can_fill),
            (true, Known::PartOfABar(bar_number, PartOfABar::OtherPrices)) => {
                closing_order_at_the_other_prices(&point.bar, bar_number, anchor, &entry, &closing_orders, can_fill, &self.sessions, models, finer, &mut self.cases_that_cannot_be_told)
            }
        };
        let Some(filled) = filled else {
            if let Some(closing) = account.lots.closing_orders_mut(id) {
                closing.met_at = Some(point.known);
            }
            return Ok(());
        };
        let (closing_order, what, ending) = match filled.outcome {
            Outcome::Stop => (&closing_orders.stop_loss, STOP_LOSS, THE_STOP_LOSS_FILLED),
            _ => (&closing_orders.take_profit, TAKE_PROFIT, THE_TAKE_PROFIT_FILLED),
        };
        let Some(closing_order) = closing_order else {
            return Ok(());
        };
        let details = closing_order_details(&entry, closing_order, what);
        let filled_at = if filled.at_the_open { Anchor::Open } else { Anchor::Level(filled.price) };
        let traded_at = price_traded(models, &AtTheMarket::of(details, moment, filled.at_the_open, filled.price, point.bar), closing_order.its_type.model.as_ref());
        let comes_down = match closing_order.level {
            Some(level) => level.comes_down,
            None => !details.buying,
        };
        let trade = Trade { order: details, moment, price: traded_at, price_shown: filled.price };
        let Some(closed) = account.close(id, &trade, Close::Every, models).expect("the closing orders of a held lot close all of it") else {
            self.closing_orders_ended(account, id, NOT_MADE, false);
            return Ok(());
        };
        let units = closed.traded.units.as_units();
        let recorded = RecordedFill {
            moment,
            security: details.security,
            units: if details.buying { units } else { -units },
            price: traded_at,
            decided_at: details.decided_at,
            received_at: details.received_at,
            what,
            fee: closed.traded.fee,
            price_shown: filled.price,
            number: id,
            in_its_bar: place_in_its_bar(point.known, filled_at),
        };
        self.made(recorded, &trade, point, filled_at, filled.at_the_open, comes_down, models)?;
        self.endings.push(Ending { id, security: details.security, decided_at: details.decided_at, ending: ending.to_string(), traded: true });
        Ok(())
    }

    // An event changes the units of `security`: each unit becomes `units`, nought where the unit is given up.
    pub fn units_change(&mut self, security: usize, units: f64, moment: i64, account: &mut AccountWithClosingOrders, models: &BrokerModels) -> Result<(), NotBuilt> {
        let mut cancelled = Vec::new();
        for (id, waiting) in self.waiting.every() {
            if waiting.held.details.security != security {
                continue;
            }
            if models.orders_when_units_change.kept(&WaitingOrder { order: waiting.held.details, change_at: moment }) {
                return Err(NotBuilt { what: KEPT_ACROSS_A_CHANGE, security, moment });
            }
            cancelled.push(*id);
        }
        let with_closing_orders = account.lots.lots_with_closing_orders_of(security).to_vec();
        for id in &with_closing_orders {
            let Some(lot) = account.lots.lot(*id) else {
                continue;
            };
            let Some(closing) = &lot.closing_orders else {
                continue;
            };
            let (closing_orders, entry) = (stop_loss_and_take_profit_of(closing), entry_of(lot, closing));
            for (closing_order, what) in [(&closing_orders.stop_loss, STOP_LOSS), (&closing_orders.take_profit, TAKE_PROFIT)] {
                if let Some(closing_order) = closing_order
                    && models.orders_when_units_change.kept(&WaitingOrder { order: closing_order_details(&entry, closing_order, what), change_at: moment })
                {
                    return Err(NotBuilt { what: KEPT_ACROSS_A_CHANGE, security, moment });
                }
            }
        }
        for id in cancelled {
            self.ended(id, CANCELLED_AS_ITS_UNITS_CHANGED.to_string(), false);
        }
        for id in with_closing_orders {
            self.closing_orders_ended(account, id, CANCELLED_AS_ITS_UNITS_CHANGED, false);
        }
        // Closing orders stated before the change, at prices of the units as they were.
        let mut stated_before_it = Vec::new();
        for (id, stated) in &self.closing_orders_to_state {
            if stated.details.security == security {
                stated_before_it.push(*id);
            }
        }
        for id in stated_before_it {
            self.closing_orders_never_stated(id, CANCELLED_AS_ITS_UNITS_CHANGED);
        }
        account.lots.each_unit_becomes(security, units, models.units.finest_step());
        Ok(())
    }

    // `units` below nought open a lot sold short.
    pub fn handed_out(&mut self, id: u64, security: usize, units: f64, account: &mut AccountWithClosingOrders, models: &BrokerModels) -> Result<(), String> {
        let how_many = Thousandths::at_most(units.abs(), ONE_THOUSANDTH);
        if how_many.0 == 0 {
            return Ok(());
        }
        let with_their_sign = if units < 0.0 { Thousandths(-how_many.0) } else { how_many };
        account.lots.open(id, security, with_their_sign, step_holding(how_many, ONE_UNIT, models.units.finest_step()), None)
    }

    // An order whose cancel has reached the broker ends as cancelled, whether or not the cancel has acted.
    pub fn the_data_ends(&mut self, account: &mut AccountWithClosingOrders) {
        let mut still_waiting = Vec::new();
        for (id, waiting) in self.waiting.every() {
            still_waiting.push((*id, if waiting.cancel_sent { CANCELLED } else { STILL_WAITING_AS_THE_DATA_ENDS }));
        }
        for (id, ending) in still_waiting {
            self.ended(id, ending.to_string(), false);
        }
        let mut with_closing_orders = Vec::new();
        for lot in account.lots.every() {
            if lot.closing_orders.is_some() {
                with_closing_orders.push(lot.id);
            }
        }
        for id in with_closing_orders {
            self.closing_orders_ended(account, id, STILL_WAITING_AS_THE_DATA_ENDS, false);
        }
        let never_stated: Vec<u64> = self.closing_orders_to_state.keys().copied().collect();
        for id in never_stated {
            self.closing_orders_never_stated(id, STILL_WAITING_AS_THE_DATA_ENDS);
        }
    }
}

#[cfg(test)]
#[path = "../../tests/dokimos/broker/broker.rs"]
mod tests;

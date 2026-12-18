use crate::broker::fills::{BarPrices, Trigger, Anchor, Bars, FillsIn, Sessions, Size, at_or_above, at_or_below, at_or_beyond, it_can_fill_in, fill_in_bar, price_made_alone, trigger_from, trigger_in};
use crate::broker::models::questions::{CaseToResolve, TradedUnits, Level, LimitInBar, Trade, AtTheMarket, Bar, OrderDetails};
use crate::broker::models::{NamedOrderType, BrokerModels, OrderType};

pub fn price_traded(models: &BrokerModels, at_the_market: &AtTheMarket, its_type: &dyn OrderType) -> f64 {
    let against = if its_type.trades_at_the_market() { models.spread.half_spread(at_the_market) + models.slippage.slippage(at_the_market) } else { 0.0 };
    let shown = at_the_market.price_shown;
    if at_the_market.order.buying { shown * (1.0 + against) } else { shown * (1.0 - against) }
}

// Either is no number where not set.
#[derive(Clone, Copy, Debug)]
pub struct ClosingOrderPrices {
    pub stop: f64,
    pub target: f64,
}

pub const STOP_LOSS_TYPE: &str = "stop";
pub const TAKE_PROFIT_TYPE: &str = "limit";
pub const STOP_LOSS: &str = "stop loss";
pub const TAKE_PROFIT: &str = "take profit";

pub struct ClosingOrdersWanted {
    pub prices: ClosingOrderPrices,
    pub stop_loss: Option<NamedOrderType>,
    pub take_profit: Option<NamedOrderType>,
}

pub struct ClosingOrder<'a> {
    pub its_type: &'a NamedOrderType,
    pub price: f64,
    pub level: Option<Level>,
    pub fills_in: FillsIn,
}

pub struct StopLossAndTakeProfit<'a> {
    pub stop_loss: Option<ClosingOrder<'a>>,
    pub take_profit: Option<ClosingOrder<'a>>,
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Outcome {
    Nothing,
    Stop,
    Target,
}

// The place of each outcome in every array of three outcomes.
pub const OUTCOMES: [Outcome; 3] = [Outcome::Nothing, Outcome::Stop, Outcome::Target];

#[derive(Clone, Copy, PartialEq)]
enum Reached {
    Surely,
    Perhaps,
    Never,
}

// By three rules: A, a level is reached if and only if it lies between the low and the high; B, levels on one side of
// the open are reached nearer first; C, once at a level, the price still travels to the close. So after a position
// taken where the price came down to a level from the open, the low comes after, the high may come before or after,
// and the price then travels to the close.
fn reached_after(anchor: Anchor, level: f64, prices: &BarPrices) -> Reached {
    if level.is_nan() || !(at_or_above(level, prices.low) && at_or_below(level, prices.high)) {
        return Reached::Never;
    }
    match anchor {
        Anchor::Open => Reached::Surely,
        Anchor::Close => Reached::Never,
        Anchor::Level(taken_at) if at_or_below(taken_at, prices.open) => {
            if at_or_below(level, taken_at.max(prices.close)) { Reached::Surely } else { Reached::Perhaps }
        }
        Anchor::Level(taken_at) => {
            if at_or_above(level, taken_at.min(prices.close)) { Reached::Surely } else { Reached::Perhaps }
        }
    }
}

fn price_at(anchor: Anchor, prices: &BarPrices) -> f64 {
    match anchor {
        Anchor::Open => prices.open,
        Anchor::Level(level) => level,
        Anchor::Close => prices.close,
    }
}

fn how_many_and_the_first(possible: &[bool; 3]) -> (usize, Outcome) {
    let (mut how_many, mut first) = (0, Outcome::Nothing);
    for place in (0..3).rev() {
        if possible[place] {
            how_many += 1;
            first = OUTCOMES[place];
        }
    }
    (how_many, first)
}

// A closing order already at or beyond its level as the position is taken fills there and then. No rule orders two
// closing orders that may both be reached: one lies below the price taken at, the other above.
pub struct InABar {
    pub possible: [bool; 3],
    pub price_of_the_stop: f64,
    pub price_of_the_target: f64,
    pub level_of_the_target: f64,
    pub at_the_open: bool,
}

pub fn closing_orders_in_a_bar(anchor: Anchor, prices: &BarPrices, stop: Option<Trigger>, target: Option<Trigger>) -> InABar {
    let taken_at = price_at(anchor, prices);
    let at_the_open = anchor == Anchor::Open;
    let (stop_at, price_of_the_stop) = match stop {
        Some(stop) => (stop.at, stop.price),
        None => (f64::NAN, f64::NAN),
    };
    let (target_at, price_of_the_target) = match target {
        Some(target) => (target.at, target.price),
        None => (f64::NAN, f64::NAN),
    };
    if anchor != Anchor::Close
        && let Some(stop) = stop
        && fills_as_it_is_taken(&stop, anchor, taken_at)
    {
        return InABar { possible: [false, true, false], price_of_the_stop: taken_at, price_of_the_target: f64::NAN, level_of_the_target: target_at, at_the_open };
    }
    if anchor != Anchor::Close
        && let Some(target) = target
        && fills_as_it_is_taken(&target, anchor, taken_at)
    {
        return InABar { possible: [false, false, true], price_of_the_stop: f64::NAN, price_of_the_target: taken_at, level_of_the_target: target_at, at_the_open };
    }
    let (stop_reached, target_reached) = (reached_after(anchor, stop_at, prices), reached_after(anchor, target_at, prices));
    let neither_surely = stop_reached != Reached::Surely && target_reached != Reached::Surely;
    InABar { possible: [neither_surely, stop_reached != Reached::Never, target_reached != Reached::Never], price_of_the_stop, price_of_the_target, level_of_the_target: target_at, at_the_open: false }
}

fn fills_as_it_is_taken(trigger: &Trigger, anchor: Anchor, taken_at: f64) -> bool {
    if anchor == Anchor::Open { trigger.fills_at_its_open } else { trigger.fills_at(taken_at) }
}

pub const BY_FINER_BARS: u8 = 1;
pub const BY_THE_RULE: u8 = 2;
pub const BY_FINER_BARS_THEN_THE_RULE: u8 = 3;

pub struct FinerBars {
    pub starts: Vec<i64>,
    pub length: i64,
    pub opens: Vec<f64>,
    pub highs: Vec<f64>,
    pub lows: Vec<f64>,
    pub closes: Vec<f64>,
}

impl FinerBars {
    pub fn as_bars(&self) -> Bars<'_> {
        Bars { starts: &self.starts, ends: None, length: self.length, opens: &self.opens, highs: Some(&self.highs), lows: Some(&self.lows), closes: &self.closes, finer: true }
    }
}

pub trait HoldsFinerBars {
    fn finer_bars(&mut self, security: usize, start: i64, end: i64) -> Option<FinerBars>;
}

pub struct ClosingOrderFilled {
    pub outcome: Outcome,
    pub price: f64,
    pub at_the_open: bool,
}

// `moment` is the bar's end.
pub struct CaseThatCannotBeTold {
    pub moment: i64,
    pub security: usize,
    pub possible: [bool; 3],
    pub taken: Outcome,
    pub settled_by: u8,
}

// From where a lot's closing orders start: the bar it was taken in and where in it, or, for a lot taken at an official
// close, the start of the first bar after it. `order` is the order that opened it, `at` the moment its trade was made:
// the bar's start for a first price and its end for any other, and for an official close the moment it was made.
#[derive(Clone, Copy, Debug)]
pub struct WhereTaken {
    pub order: OrderDetails,
    pub level: Option<Level>,
    pub bar_number: usize,
    pub anchor: Anchor,
    pub at: i64,
}

// A lot as its closing orders meet it: its id, where it was taken, and its units now, below nought where it is sold
// short. The closing orders of a lot held sell, and those of a lot sold short buy.
#[derive(Clone, Copy, Debug)]
pub struct Entry {
    pub id: u64,
    pub where_taken: WhereTaken,
    pub units: f64,
}

pub fn closing_order_details(entry: &Entry, closing_order: &ClosingOrder, what: &'static str) -> OrderDetails {
    let opened_by = entry.where_taken.order;
    OrderDetails {
        security: opened_by.security,
        number: entry.id,
        what,
        order_type: closing_order.its_type.name,
        price: closing_order.price,
        buying: entry.units < 0.0,
        size: Size::Units(-entry.units),
        decided_at: opened_by.decided_at,
        received_at: entry.where_taken.at,
    }
}

// `order` is set only for a closing order that waits behind others, whose fill the models are asked about.
struct ClosingOrderInABar {
    level: Level,
    trigger: Trigger,
    order: Option<OrderDetails>,
}

fn closing_order_in_a_bar(closing_order: Option<&ClosingOrder>, what: &'static str, entry: &Entry, bar: &Bar, it_can_fill: bool, models: &BrokerModels) -> Option<ClosingOrderInABar> {
    let closing_order = closing_order?;
    let level = closing_order.level?;
    if !it_can_fill {
        return None;
    }
    if !level.behind_others {
        return Some(ClosingOrderInABar { level, trigger: trigger_from(level, 0.0, at_or_beyond(bar.prices.open, level.price, level.comes_down)), order: None });
    }
    let order = closing_order_details(entry, closing_order, what);
    let trigger = trigger_in(level, &order, *bar, models);
    Some(ClosingOrderInABar { level, trigger, order: Some(order) })
}

fn trigger_of(closing_order: &Option<ClosingOrderInABar>) -> Option<Trigger> {
    match closing_order {
        Some(closing_order) => Some(closing_order.trigger),
        None => None,
    }
}

fn it_fills_where_reached(closing_order: &Option<ClosingOrderInABar>, bar: &Bar, models: &BrokerModels) -> bool {
    match closing_order {
        Some(ClosingOrderInABar { level, order: Some(order), .. }) => models.fill_probability.fills(&LimitInBar { order: *order, limit: level.price, bar: *bar, tick: models.tick_at(level.price) }),
        _ => true,
    }
}

// A closing order the bar reaches inside it that the fill probability does not fill is taken as one that cannot fill in the bar.
fn closing_orders_in(bar: &Bar, anchor: Anchor, entry: &Entry, closing_orders: &StopLossAndTakeProfit, models: &BrokerModels, stop_can_fill: bool, target_can_fill: bool) -> InABar {
    let mut stop = closing_order_in_a_bar(closing_orders.stop_loss.as_ref(), STOP_LOSS, entry, bar, stop_can_fill, models);
    let mut target = closing_order_in_a_bar(closing_orders.take_profit.as_ref(), TAKE_PROFIT, entry, bar, target_can_fill, models);
    let mut in_a_bar = closing_orders_in_a_bar(anchor, &bar.prices, trigger_of(&stop), trigger_of(&target));
    if in_a_bar.possible[2] && !in_a_bar.at_the_open && !it_fills_where_reached(&target, bar, models) {
        target = None;
        in_a_bar = closing_orders_in_a_bar(anchor, &bar.prices, trigger_of(&stop), None);
    }
    if in_a_bar.possible[1] && !in_a_bar.at_the_open && !it_fills_where_reached(&stop, bar, models) {
        stop = None;
        in_a_bar = closing_orders_in_a_bar(anchor, &bar.prices, trigger_of(&stop), trigger_of(&target));
    }
    in_a_bar
}

// The fees are quotes, not charges. An outcome the bar does not allow is worth no number. A lot sold short is worth
// what buying it back costs, below nought.
fn worth_of_each_outcome(in_a_bar: &InABar, bar: &Bar, entry: &Entry, closing_orders: &StopLossAndTakeProfit, models: &BrokerModels) -> [f64; 3] {
    let units = entry.units;
    let moment = if in_a_bar.at_the_open { bar.start } else { bar.end };
    let mut worth = [f64::NAN; 3];
    if in_a_bar.possible[0] {
        worth[0] = units * bar.prices.close;
    }
    for (place, closing_order, what, shown) in [(1, &closing_orders.stop_loss, STOP_LOSS, in_a_bar.price_of_the_stop), (2, &closing_orders.take_profit, TAKE_PROFIT, in_a_bar.price_of_the_target)] {
        if let (true, Some(closing_order)) = (in_a_bar.possible[place], closing_order) {
            let order = closing_order_details(entry, closing_order, what);
            let traded = price_traded(models, &AtTheMarket::of(order, moment, in_a_bar.at_the_open, shown, *bar), closing_order.its_type.model.as_ref());
            worth[place] = units * traded - models.fees.fee(&TradedUnits { trade: Trade { order, moment, price: traded, price_shown: shown }, units: units.abs() });
        }
    }
    worth
}

fn price_of(closing_order: &Option<ClosingOrder>) -> f64 {
    match closing_order {
        Some(closing_order) => closing_order.price,
        None => f64::NAN,
    }
}

fn resolved_outcome(in_a_bar: &InABar, bar: &Bar, anchor: Anchor, entry: &Entry, closing_orders: &StopLossAndTakeProfit, models: &BrokerModels) -> Outcome {
    let worth = worth_of_each_outcome(in_a_bar, bar, entry, closing_orders, models);
    models.resolver.outcome_taken(&CaseToResolve {
        entry: entry.where_taken.order,
        units: entry.units,
        bar: *bar,
        taken_at: anchor,
        stop: in_a_bar.price_of_the_stop,
        target: price_of(&closing_orders.take_profit),
        target_level: in_a_bar.level_of_the_target,
        possible: in_a_bar.possible,
        worth,
    })
}

fn it_can_fill(closing_order: &Option<ClosingOrder>, bars: &Bars, sessions: &Sessions, bar_number: usize) -> bool {
    match closing_order {
        Some(closing_order) => it_can_fill_in(bars, sessions, &closing_order.fills_in, bar_number),
        None => false,
    }
}

#[derive(Clone, Copy)]
pub struct CanFill {
    pub stop: bool,
    pub target: bool,
}

// For a lot held from before it: the closing order a price made alone meets, if any, by the rule any order meets it
// by. That price is the first price of `bar` where `at_the_open`, otherwise the official close that `bar`, a session,
// ends with. At most one of the two is met: one lies below the price the lot was taken at, the other above.
pub fn closing_order_at_a_price_made_alone(bar: Bar, at_the_open: bool, entry: &Entry, closing_orders: &StopLossAndTakeProfit, models: &BrokerModels, can_fill: CanFill) -> Option<ClosingOrderFilled> {
    for (closing_order, what, outcome, it_can_fill) in [(&closing_orders.stop_loss, STOP_LOSS, Outcome::Stop, can_fill.stop), (&closing_orders.take_profit, TAKE_PROFIT, Outcome::Target, can_fill.target)] {
        if let (true, Some(closing_order)) = (it_can_fill, closing_order)
            && closing_order.level.is_some()
            && let Some((price, _)) = price_made_alone(bar, at_the_open, &closing_order_details(entry, closing_order, what), closing_order.level, models)
        {
            return Some(ClosingOrderFilled { outcome, price, at_the_open });
        }
    }
    None
}

// `anchor`: where in the bar the lot was taken; its start for a lot held from before the bar, whose closing orders its
// first price did not meet.
#[allow(clippy::too_many_arguments)]
pub fn closing_order_at_the_other_prices<Finer: HoldsFinerBars>(
    bar: &Bar,
    bar_number: usize,
    anchor: Anchor,
    entry: &Entry,
    closing_orders: &StopLossAndTakeProfit,
    can_fill: CanFill,
    sessions: &Sessions,
    models: &BrokerModels,
    finer: &mut Finer,
    cases: &mut Vec<CaseThatCannotBeTold>,
) -> Option<ClosingOrderFilled> {
    let in_a_bar = closing_orders_in(bar, anchor, entry, closing_orders, models, can_fill.stop, can_fill.target);
    let (how_many, outcome) = how_many_and_the_first(&in_a_bar.possible);
    if how_many == 1 {
        return if outcome == Outcome::Nothing { None } else { Some(fill_of(outcome, &in_a_bar)) };
    }
    let mut taken = None;
    let mut settled_by = BY_THE_RULE;
    if let Some(finer_bars) = finer.finer_bars(entry.where_taken.order.security, bar.start, bar.end)
        && let Some((by_them, rule_was_needed)) = settled_on_finer_bars(&finer_bars.as_bars(), entry, bar_number, closing_orders, sessions, models)
    {
        settled_by = if rule_was_needed { BY_FINER_BARS_THEN_THE_RULE } else { BY_FINER_BARS };
        taken = Some(by_them);
    }
    let (outcome, filled) = match taken {
        Some(Some(filled)) => (filled.outcome, Some(filled)),
        Some(None) => (Outcome::Nothing, None),
        None => {
            let outcome = resolved_outcome(&in_a_bar, bar, anchor, entry, closing_orders, models);
            let filled = if outcome == Outcome::Nothing { None } else { Some(fill_of(outcome, &in_a_bar)) };
            (outcome, filled)
        }
    };
    cases.push(CaseThatCannotBeTold { moment: bar.end, security: entry.where_taken.order.security, possible: in_a_bar.possible, taken: outcome, settled_by });
    filled
}

fn fill_of(outcome: Outcome, in_a_bar: &InABar) -> ClosingOrderFilled {
    let price = if outcome == Outcome::Stop { in_a_bar.price_of_the_stop } else { in_a_bar.price_of_the_target };
    ClosingOrderFilled { outcome, price, at_the_open: in_a_bar.at_the_open }
}

// A finer bar says which closing order came and at what price, never when it is known: it fills at the other prices of
// the broker's bar.
fn on_the_broker_s_bar(outcome: Outcome, in_a_finer_bar: &InABar) -> ClosingOrderFilled {
    let price = if outcome == Outcome::Stop { in_a_finer_bar.price_of_the_stop } else { in_a_finer_bar.price_of_the_target };
    ClosingOrderFilled { outcome, price, at_the_open: false }
}

// None where the entry, taken inside this bar, is not found again among the finer bars. The bool says whether the
// resolver had to settle a finer bar.
#[allow(clippy::too_many_arguments)]
fn settled_on_finer_bars(finer: &Bars, entry: &Entry, bar_number: usize, closing_orders: &StopLossAndTakeProfit, sessions: &Sessions, models: &BrokerModels) -> Option<(Option<ClosingOrderFilled>, bool)> {
    let mut first = 0;
    let mut anchor = Anchor::Open;
    if bar_number == entry.where_taken.bar_number && entry.where_taken.anchor != Anchor::Open {
        let mut found = None;
        for finer_bar in 0..finer.starts.len() {
            if let Some(fill) = fill_in_bar(finer, finer_bar, &entry.where_taken.order, entry.where_taken.level, models) {
                found = Some(fill);
                break;
            }
        }
        match found {
            Some(fill) => {
                first = fill.bar_number;
                anchor = fill.anchor;
            }
            None => return None,
        }
    }
    let mut rule_was_needed = false;
    for finer_bar in first..finer.starts.len() {
        if finer_bar > first {
            anchor = Anchor::Open;
        }
        let stop_can_fill = it_can_fill(&closing_orders.stop_loss, finer, sessions, finer_bar);
        let target_can_fill = it_can_fill(&closing_orders.take_profit, finer, sessions, finer_bar);
        if !stop_can_fill && !target_can_fill {
            continue;
        }
        let finer_one = finer.bar(finer_bar);
        let in_a_bar = closing_orders_in(&finer_one, anchor, entry, closing_orders, models, stop_can_fill, target_can_fill);
        let (how_many, only_one) = how_many_and_the_first(&in_a_bar.possible);
        let outcome = if how_many == 1 {
            only_one
        } else {
            rule_was_needed = true;
            resolved_outcome(&in_a_bar, &finer_one, anchor, entry, closing_orders, models)
        };
        if outcome != Outcome::Nothing {
            return Some((Some(on_the_broker_s_bar(outcome, &in_a_bar)), rule_was_needed));
        }
    }
    Some((None, rule_was_needed))
}

#[cfg(test)]
#[path = "../../tests/dokimos/broker/orders.rs"]
mod tests;

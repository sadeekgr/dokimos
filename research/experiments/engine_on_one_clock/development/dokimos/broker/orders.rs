use crate::broker::fills::{BarPrices, Trigger, Anchor, Bars, Sessions, Size, at_or_above, at_or_below, at_or_beyond, it_can_fill_in, fill_in_bar, trigger_from, trigger_in};
use crate::broker::ways::questions::{CaseToResolve, TradedUnits, Level, LimitInBar, Trade, AtTheMarket, Bar, OrderDetails};
use crate::broker::ways::{NamedOrderType, BrokerWays, OrderType};

// The price of one unit as it trades: the price the bars show, moved against the order by half the spread and the
// slippage, which the broker's ways give, where its type trades at the market: a market order, or a stop once it fires.
// A limit pays neither: it risks not filling instead (§7.6).
pub fn price_traded(ways: &BrokerWays, at_the_market: &AtTheMarket, its_type: &dyn OrderType) -> f64 {
    let against = if its_type.trades_at_the_market() { ways.spread.half_spread(at_the_market) + ways.slippage.slippage(at_the_market) } else { 0.0 };
    let shown = at_the_market.price_shown;
    if at_the_market.order.buying { shown * (1.0 + against) } else { shown * (1.0 - against) }
}

// How a position bought by an order is closed, once that order has filled: a stop that sells it where the price comes
// down to its level, and a target, a limit that sells it where the price rises to its level. Either is no number where
// none is set. Filling one cancels the other.
#[derive(Clone, Copy, Debug)]
pub struct ExitPrices {
    pub stop: f64,
    pub target: f64,
}

// A stop-loss is an order of the stop type and a take-profit one of the limit type, each a way of order type, and the
// record calls each by what it does (§7.6).
pub const STOP_LOSS_TYPE: &str = "stop";
pub const TAKE_PROFIT_TYPE: &str = "limit";
pub const STOP_LOSS: &str = "stop loss";
pub const TAKE_PROFIT: &str = "take profit";

// The exits an order sets, as the broker holds them until the order fills: their prices, and their types, built as the
// order is read, a stop-loss's and a take-profit's, either none where the order sets none.
pub struct OrderExits {
    pub prices: ExitPrices,
    pub stop_loss: Option<NamedOrderType>,
    pub take_profit: Option<NamedOrderType>,
}

// One exit of a position, as an order of its type: the type, the price the order set, the level the type says the exit,
// a sale, waits for, and the session types the type fills in.
pub struct ExitOrder<'a> {
    pub its_type: &'a NamedOrderType,
    pub price: f64,
    pub level: Option<Level>,
    pub fills_in: [bool; 3],
}

// The exits of a position: either is none where the order sets none.
pub struct Exits<'a> {
    pub stop_loss: Option<ExitOrder<'a>>,
    pub take_profit: Option<ExitOrder<'a>>,
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Exit {
    Nothing,
    Stop,
    Target,
}

// Each outcome by its place: nothing, the stop, the target.
pub const OUTCOMES: [Exit; 3] = [Exit::Nothing, Exit::Stop, Exit::Target];

#[derive(Clone, Copy, PartialEq)]
enum Reached {
    Surely,
    Perhaps,
    Never,
}

// Whether a level is reached after the moment a position was taken in a bar, by the three rules of §7.6: A, a level is
// reached if and only if it lies between the low and the high; B, levels on one side of the open are first reached
// nearer first; C, once at a level, the price still travels to the close. Taken at the open, the whole bar follows.
// Taken where the price came down to a level from the open, the low comes after it, and the high may come before it
// or after; from that level the price travels to the close. Taken at the close, nothing follows in the bar.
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

// How many outcomes a bar allows, and the first of them.
fn how_many_and_the_first(possible: &[bool; 3]) -> (usize, Exit) {
    let (mut how_many, mut first) = (0, Exit::Nothing);
    for place in (0..3).rev() {
        if possible[place] {
            how_many += 1;
            first = OUTCOMES[place];
        }
    }
    (how_many, first)
}

// What the exits of a position may do in one bar, from the moment it was taken: which outcomes the bar allows, the
// price each exit fills at, with whether it fills at the open, and the level the target waits for. An exit whose level
// the price is at or beyond as the position is taken fills there and then. Otherwise, where both exits may be reached,
// no rule orders them: one lies below the price the position was taken at, the other above it. An exit that cannot
// fill in the bar, or is not set, is none.
pub struct InABar {
    pub possible: [bool; 3],
    pub price_of_the_stop: f64,
    pub price_of_the_target: f64,
    pub level_of_the_target: f64,
    pub at_the_open: bool,
}

pub fn exits_in_a_bar(anchor: Anchor, prices: &BarPrices, stop: Option<Trigger>, target: Option<Trigger>) -> InABar {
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

// Whether an exit fills where the position is taken: at the open of the bar its trigger is of by the open's rule, at a
// level by the rule of any one price the bars show.
fn fills_as_it_is_taken(trigger: &Trigger, anchor: Anchor, taken_at: f64) -> bool {
    if anchor == Anchor::Open { trigger.fills_at_its_open } else { trigger.fills_at(taken_at) }
}

// How a bar that could not tell was settled.
pub const BY_FINER_BARS: u8 = 1;
pub const BY_THE_RULE: u8 = 2;
pub const BY_FINER_BARS_THEN_THE_RULE: u8 = 3;

// The bars of one bar's time at a finer resolution, as the broker's data holds them, where it holds any.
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

// Whoever can hand over finer bars: for a security and the time of one bar, its finer bars, or none.
pub trait HoldsFinerBars {
    fn finer_bars(&mut self, security: usize, start: i64, end: i64) -> Option<FinerBars>;
}

// The exit that filled, with its price as the bars show it, its moment, whether it filled at an open, and the place of
// the bar of the broker's data it filled in. A finer bar may say which exit came and at what price, never when it is
// known: an exit it settles is recorded at the end of the broker's bar it lies in.
pub struct ExitFilled {
    pub exit: Exit,
    pub price: f64,
    pub moment: i64,
    pub at_the_open: bool,
    pub bar_number: usize,
}

// A bar that could not tell: its end, its security, the outcomes it allowed (nothing, the stop, the target), the one
// taken, and how.
pub struct CaseThatCannotBeTold {
    pub moment: i64,
    pub security: usize,
    pub possible: [bool; 3],
    pub taken: Exit,
    pub settled_by: u8,
}

// Where the price is when the position is taken, for the exits: the order that took it, and the level its type waits
// for; its bar, and where in it it filled; the moment it filled at and the units it bought, which the exits sell; and the
// moment the exits are cancelled at, as the security's units next change.
pub struct Entry {
    pub order: OrderDetails,
    pub level: Option<Level>,
    pub bar_number: usize,
    pub anchor: Anchor,
    pub filled_at: i64,
    pub units: f64,
    pub exits_cancelled_at: i64,
}

// One exit of an entry, as the broker's ways are told of it: an order of the exit's type that sells the units bought,
// with the entry's number, placed as the entry filled.
fn exit_details(entry: &Entry, exit: &ExitOrder, what: &'static str) -> OrderDetails {
    OrderDetails {
        security: entry.order.security,
        number: entry.order.number,
        what,
        order_type: exit.its_type.name,
        price: exit.price,
        buying: false,
        size: Size::Units(-entry.units),
        decided_at: entry.order.decided_at,
        received_at: entry.filled_at,
    }
}

// An exit as a bar finds it: the level its type waits for, where it reacts, the penetration taken, and its order where
// one waiting behind others has the broker's ways asked about it. None where it is not set, waits for no level, or
// cannot fill in the bar.
struct ExitInBar {
    level: Level,
    trigger: Trigger,
    order: Option<OrderDetails>,
}

fn exit_in_bar(exit: Option<&ExitOrder>, what: &'static str, entry: &Entry, bar: &Bar, it_can_fill: bool, ways: &BrokerWays) -> Option<ExitInBar> {
    let exit = exit?;
    let level = exit.level?;
    if !it_can_fill {
        return None;
    }
    if !level.behind_others {
        return Some(ExitInBar { level, trigger: trigger_from(level, 0.0, at_or_beyond(bar.prices.open, level.price, level.comes_down)), order: None });
    }
    let order = exit_details(entry, exit, what);
    let trigger = trigger_in(level, &order, *bar, ways);
    Some(ExitInBar { level, trigger, order: Some(order) })
}

fn trigger_of(exit: &Option<ExitInBar>) -> Option<Trigger> {
    match exit {
        Some(exit) => Some(exit.trigger),
        None => None,
    }
}

// Whether an exit the bar reaches inside it fills there: one that waits behind others fills where the broker's ways say
// so (fill probability); any other does.
fn it_fills_where_reached(exit: &Option<ExitInBar>, bar: &Bar, ways: &BrokerWays) -> bool {
    match exit {
        Some(ExitInBar { level, order: Some(order), .. }) => ways.fill_probability.fills(&LimitInBar { order: *order, limit: level.price, bar: *bar, tick: ways.tick_at(level.price) }),
        _ => true,
    }
}

// What the exits may do in a bar, each asked of its type, with the penetration of one that waits behind others. An exit
// the bar reaches inside it, not at its open, that does not fill there by the fill probability, is one that cannot fill
// in the bar.
fn exits_in(bar: &Bar, anchor: Anchor, entry: &Entry, exits: &Exits, ways: &BrokerWays, stop_can_fill: bool, target_can_fill: bool) -> InABar {
    let mut stop = exit_in_bar(exits.stop_loss.as_ref(), STOP_LOSS, entry, bar, stop_can_fill, ways);
    let mut target = exit_in_bar(exits.take_profit.as_ref(), TAKE_PROFIT, entry, bar, target_can_fill, ways);
    let mut in_a_bar = exits_in_a_bar(anchor, &bar.prices, trigger_of(&stop), trigger_of(&target));
    if in_a_bar.possible[2] && !in_a_bar.at_the_open && !it_fills_where_reached(&target, bar, ways) {
        target = None;
        in_a_bar = exits_in_a_bar(anchor, &bar.prices, trigger_of(&stop), None);
    }
    if in_a_bar.possible[1] && !in_a_bar.at_the_open && !it_fills_where_reached(&stop, bar, ways) {
        stop = None;
        in_a_bar = exits_in_a_bar(anchor, &bar.prices, trigger_of(&stop), trigger_of(&target));
    }
    in_a_bar
}

// What the units held are worth at the bar's close after each outcome the bar allows, costs paid (§25.2, rule 7): still
// held, at the close; sold by an exit, at its price moved by half the spread and the slippage where its type trades at
// the market, less its fee. The fees are quotes. An outcome the bar does not allow is worth no number.
fn worth_of_each_outcome(in_a_bar: &InABar, bar: &Bar, entry: &Entry, exits: &Exits, ways: &BrokerWays) -> [f64; 3] {
    let units = entry.units;
    let moment = if in_a_bar.at_the_open { bar.start } else { bar.end };
    let mut worth = [f64::NAN; 3];
    if in_a_bar.possible[0] {
        worth[0] = units * bar.prices.close;
    }
    for (place, exit, what, shown) in [(1, &exits.stop_loss, STOP_LOSS, in_a_bar.price_of_the_stop), (2, &exits.take_profit, TAKE_PROFIT, in_a_bar.price_of_the_target)] {
        if let (true, Some(exit)) = (in_a_bar.possible[place], exit) {
            let order = exit_details(entry, exit, what);
            let traded = price_traded(ways, &AtTheMarket::of(order, moment, in_a_bar.at_the_open, shown, *bar), exit.its_type.way.as_ref());
            worth[place] = units * traded - ways.fees.fee(&TradedUnits { trade: Trade { order, moment, price: traded, price_shown: shown }, units });
        }
    }
    worth
}

// The price an exit was set at, no number where it is not set.
fn price_of(exit: &Option<ExitOrder>) -> f64 {
    match exit {
        Some(exit) => exit.price,
        None => f64::NAN,
    }
}

// The outcome the broker's resolver takes for a bar that cannot tell, once each outcome is weighed.
fn resolved_outcome(in_a_bar: &InABar, bar: &Bar, anchor: Anchor, entry: &Entry, exits: &Exits, ways: &BrokerWays) -> Exit {
    let worth = worth_of_each_outcome(in_a_bar, bar, entry, exits, ways);
    ways.resolver.outcome_taken(&CaseToResolve {
        entry: entry.order,
        units: entry.units,
        bar: *bar,
        taken_at: anchor,
        stop: in_a_bar.price_of_the_stop,
        target: price_of(&exits.take_profit),
        target_level: in_a_bar.level_of_the_target,
        possible: in_a_bar.possible,
        worth,
    })
}

// Whether an exit can fill in a bar: it is set, and the bar is of a session type its type fills in.
fn it_can_fill(exit: &Option<ExitOrder>, bars: &Bars, sessions: Option<&Sessions>, bar_number: usize) -> bool {
    match exit {
        Some(exit) => it_can_fill_in(bars, sessions, &exit.fills_in, bar_number),
        None => false,
    }
}

// Whether an exit can fill in a bar that starts at a moment: it is set, and that moment is of a session type its type
// fills in.
fn it_can_fill_from(exit: &Option<ExitOrder>, sessions: Option<&Sessions>, start: i64) -> bool {
    let Some(exit) = exit else {
        return false;
    };
    match sessions {
        Some(sessions) => match sessions.type_of(start) {
            Some(session_type) => exit.fills_in[session_type],
            None => false,
        },
        None => true,
    }
}

// The exit of a position that fills at a bar's first price, where one does, given the bar as it is known at its start.
// Only a position held from that start can: one taken later in the bar waits for the rest of it.
pub fn exit_at_the_open_of(bar_number: usize, at_its_open: &Bar, entry: &Entry, exits: &Exits, sessions: Option<&Sessions>, ways: &BrokerWays) -> Option<ExitFilled> {
    if at_its_open.start >= entry.exits_cancelled_at {
        return None;
    }
    let anchor = if bar_number > entry.bar_number { Anchor::Open } else { entry.anchor };
    if anchor != Anchor::Open {
        return None;
    }
    let stop_can_fill = it_can_fill_from(&exits.stop_loss, sessions, at_its_open.start);
    let target_can_fill = it_can_fill_from(&exits.take_profit, sessions, at_its_open.start);
    if !stop_can_fill && !target_can_fill {
        return None;
    }
    let in_a_bar = exits_in(at_its_open, anchor, entry, exits, ways, stop_can_fill, target_can_fill);
    let (how_many, outcome) = how_many_and_the_first(&in_a_bar.possible);
    if how_many == 1 && outcome != Exit::Nothing && in_a_bar.at_the_open { Some(fill_of(outcome, &in_a_bar, bar_number, at_its_open)) } else { None }
}

// What a look at the bars handed over so far tells of a position's exits: the one that fills; that they are cancelled;
// or that they still wait, with the bar to look at next.
pub enum ExitsLooked {
    Filled(ExitFilled),
    Cancelled,
    WaitFrom(usize),
}

// The first exit that fills among the bars handed over so far, looked at from `from_bar` on, the entry's bar at first,
// until the exits are cancelled, and every bar that could not tell. A bar whose outcome no rule tells is settled by the
// finer bars of its time where there are any, then by the broker's resolver. Where the bars handed over run out, the
// exits wait.
#[allow(clippy::too_many_arguments)]
pub fn exit_that_fills<Finer: HoldsFinerBars>(
    bars: &Bars,
    entry: &Entry,
    exits: &Exits,
    sessions: Option<&Sessions>,
    ways: &BrokerWays,
    finer: &mut Finer,
    cases: &mut Vec<CaseThatCannotBeTold>,
    from_bar: usize,
) -> ExitsLooked {
    let security = entry.order.security;
    for bar_number in from_bar..bars.starts.len() {
        if bars.starts[bar_number] >= entry.exits_cancelled_at {
            return ExitsLooked::Cancelled;
        }
        let anchor = if bar_number > entry.bar_number { Anchor::Open } else { entry.anchor };
        let stop_can_fill = it_can_fill(&exits.stop_loss, bars, sessions, bar_number);
        let target_can_fill = it_can_fill(&exits.take_profit, bars, sessions, bar_number);
        if !stop_can_fill && !target_can_fill {
            continue;
        }
        let bar = bars.bar(bar_number);
        let in_a_bar = exits_in(&bar, anchor, entry, exits, ways, stop_can_fill, target_can_fill);
        let (how_many, outcome) = how_many_and_the_first(&in_a_bar.possible);
        if how_many == 1 {
            if outcome != Exit::Nothing {
                return ExitsLooked::Filled(fill_of(outcome, &in_a_bar, bar_number, &bar));
            }
            continue;
        }
        let mut settled_by = BY_THE_RULE;
        let mut taken = None;
        if let Some(finer_bars) = finer.finer_bars(security, bar.start, bar.end) {
            if let Some((by_them, rule_was_needed)) = settled_on_finer_bars(&finer_bars.as_bars(), entry, bar_number, &bar, exits, sessions, ways) {
                settled_by = if rule_was_needed { BY_FINER_BARS_THEN_THE_RULE } else { BY_FINER_BARS };
                taken = Some(by_them);
            }
        }
        let (outcome, filled) = match taken {
            Some(Some(filled)) => (filled.exit, Some(filled)),
            Some(None) => (Exit::Nothing, None),
            None => {
                settled_by = BY_THE_RULE;
                let outcome = resolved_outcome(&in_a_bar, &bar, anchor, entry, exits, ways);
                let filled = if outcome == Exit::Nothing { None } else { Some(fill_of(outcome, &in_a_bar, bar_number, &bar)) };
                (outcome, filled)
            }
        };
        cases.push(CaseThatCannotBeTold { moment: bar.end, security, possible: in_a_bar.possible, taken: outcome, settled_by });
        if let Some(filled) = filled {
            return ExitsLooked::Filled(filled);
        }
    }
    ExitsLooked::WaitFrom(bars.starts.len())
}

fn fill_of(outcome: Exit, in_a_bar: &InABar, bar_number: usize, bar: &Bar) -> ExitFilled {
    let price = if outcome == Exit::Stop { in_a_bar.price_of_the_stop } else { in_a_bar.price_of_the_target };
    let moment = if in_a_bar.at_the_open { bar.start } else { bar.end };
    ExitFilled { exit: outcome, price, moment, at_the_open: in_a_bar.at_the_open, bar_number }
}

// An exit the finer bars settle, recorded on the broker's bar it lies in, at that bar's end, at the price the finer bars
// show.
fn on_the_broker_s_bar(outcome: Exit, in_a_finer_bar: &InABar, bar_number: usize, bar: &Bar) -> ExitFilled {
    let price = if outcome == Exit::Stop { in_a_finer_bar.price_of_the_stop } else { in_a_finer_bar.price_of_the_target };
    ExitFilled { exit: outcome, price, moment: bar.end, at_the_open: false, bar_number }
}

// The exits settled on the finer bars of one bar's time, the broker's bar `bar`. Where the position was taken in that
// bar, its entry is found again among the finer bars first. Where a finer bar cannot tell either, the broker's resolver
// settles it, and says so. Where the entry is not found among them, they cannot settle the bar: it is none, and the
// bar is left to the resolver.
#[allow(clippy::too_many_arguments)]
fn settled_on_finer_bars(finer: &Bars, entry: &Entry, bar_number: usize, bar: &Bar, exits: &Exits, sessions: Option<&Sessions>, ways: &BrokerWays) -> Option<(Option<ExitFilled>, bool)> {
    let mut first = 0;
    let mut anchor = Anchor::Open;
    if bar_number == entry.bar_number && entry.anchor != Anchor::Open {
        let mut found = None;
        for finer_bar in 0..finer.starts.len() {
            if let Some(fill) = fill_in_bar(finer, finer_bar, &entry.order, entry.level, true, ways) {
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
        let stop_can_fill = it_can_fill(&exits.stop_loss, finer, sessions, finer_bar);
        let target_can_fill = it_can_fill(&exits.take_profit, finer, sessions, finer_bar);
        if !stop_can_fill && !target_can_fill {
            continue;
        }
        let finer_one = finer.bar(finer_bar);
        let in_a_bar = exits_in(&finer_one, anchor, entry, exits, ways, stop_can_fill, target_can_fill);
        let (how_many, only_one) = how_many_and_the_first(&in_a_bar.possible);
        let outcome = if how_many == 1 {
            only_one
        } else {
            rule_was_needed = true;
            resolved_outcome(&in_a_bar, &finer_one, anchor, entry, exits, ways)
        };
        if outcome != Exit::Nothing {
            return Some((Some(on_the_broker_s_bar(outcome, &in_a_bar, bar_number, bar)), rule_was_needed));
        }
    }
    Some((None, rule_was_needed))
}

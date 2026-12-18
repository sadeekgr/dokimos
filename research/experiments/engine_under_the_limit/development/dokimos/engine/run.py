# The model's copy of the product's engine/run.py (research/experiments/engine_under_the_limit/the_model.py). It differs in
# one thing: it tells the core when the prices of the bars are known, as the dataset's description states it.
from dataclasses import dataclass, field

import polars as pl

from dokimos import _core
from dokimos.broker.account import CHANGES_BY_EVENTS, DOES_NOT_BALANCE, FILLS, INTEREST_PAID, Portfolio, as_named, fills_as_a_table, where_the_account_does_not_balance
from dokimos.broker.profiles import MARKET, way_named
from dokimos.core.moments import MOMENT
from dokimos.core.sessions import AFTER_HOURS_END, PRE_MARKET_START, SESSION_END, SESSION_START
from dokimos.data.declarations import END_OF_THE_DAY_S_HOURS, START_OF_THE_DAY_IT_TAKES_EFFECT
from dokimos.information.context import AFTER_EVERY_BAR, BEFORE_EVERY_BAR, SUBJECT, TAKES_EFFECT, UNITS, Context, column_served_from, nanoseconds_of, nanoseconds_since_1970
from dokimos.information.working_copy import moments_that_serve_days

CASH, CASH_KNOWN_FROM, UNITS_OF_ANOTHER, PRICE_OF_ONE, OTHER, PRICE_KNOWN_FROM, CANNOT_BE_TAKEN = "cash", "cash_known_from", "units_of_another", "price_of_one", "other", "price_known_from", "cannot_be_taken"
PAID_ON = "paid_on"
DECISIONS_MADE_BEFOREHAND = {"moment": MOMENT, "security": pl.String, "share": pl.Float64}
WHEN_CANCELLED, AT_THE_END_OF_THE_DAY, AFTER_BARS = "when cancelled", "at the end of the day", "after bars"


# The columns of the core's other tables of a run: a moment is to the nanosecond, a security by its place in the run.
AT_EACH_CLOSE = {"moment": pl.Int64, "cash": pl.Float64, "worth": pl.Float64}
UNITS_HELD = {"moment": pl.Int64, "security": pl.UInt32, "units": pl.Float64}
ORDERS_THAT_TRADED_NOTHING = {"decided_at": pl.Int64, "security": pl.UInt32}
AT_A_MOMENT = {"moment": pl.Int64, "security": pl.UInt32}
TIME_RULE_BROKEN = {"moment": pl.Int64, "security": pl.UInt32, "number": pl.UInt64, "why": pl.String}
CASES_THAT_CANNOT_BE_TOLD = {
    "moment": pl.Int64, "security": pl.UInt32, "nothing": pl.Boolean, "stop": pl.Boolean, "target": pl.Boolean, "taken": pl.String, "settled_by": pl.String,
}


# One of the core's tables of a run, from its columns: its moments in UTC, and each security by its name.
def run_table(columns, schema, names):
    table = pl.DataFrame(columns, schema=schema)
    moments = [column for column in ("moment", "decided_at") if column in schema]
    named = [names.gather(table["security"])] if "security" in schema else []
    return table.with_columns(pl.col(moments).cast(MOMENT), *named)


# An order a strategy places: its security, and the units it buys (above nought) or sells (below), or the money it
# trades. Its type is a way of the broker's order types, named as a profile names a way: "market", the default, or
# {"limit": {"price": 98.0}}, {"stop": {"price": 103.0}}; `_core.order_types()` lists them with their parameters, and
# the core checks the type as the order is made. It waits until it is cancelled, until the end of the day's regular
# session, or for a number of the bars it can fill in. A purchase may carry exits: a stop-loss and a take-profit that
# sell what it bought once it fills; filling one cancels the other. Its name lets a later decision cancel it, its exits
# with it. A name is held by one order at a time: while an order holding it still waits or still has exits waiting, and
# no decision has cancelled it, no other order is given that name.
#   Order(security="US:SPY@2021-01-04", units=10, order_type={"limit": {"price": 370.0}})
@dataclass(frozen=True)
class Order:
    security: str
    units: float = None
    money: float = None
    order_type: object = MARKET
    expires: str = WHEN_CANCELLED
    after_bars: int = None
    stop_loss: float = None
    take_profit: float = None
    name: str = None
    # Its type as the core takes it, checked: the way's name, the value of each parameter, and whether it waits for a
    # level, which needs bars that state their high and low.
    type_in_full: tuple = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        if (self.units is None) == (self.money is None) or 0 in (self.units, self.money):
            raise ValueError(f"an order for {self.security} states the units it trades or the money, one of them and not nought")
        try:
            object.__setattr__(self, "type_in_full", _core.order_type_in_full(*way_named("order_type", self.order_type)))
        except ValueError as refused:
            raise ValueError(f"an order for {self.security}: {refused}") from None
        if self.expires not in (WHEN_CANCELLED, AT_THE_END_OF_THE_DAY, AFTER_BARS) or (self.expires == AFTER_BARS) != (self.after_bars is not None):
            raise ValueError(f"an order for {self.security} expires {WHEN_CANCELLED}, {AT_THE_END_OF_THE_DAY}, or {AFTER_BARS} with their number")
        if self.after_bars is not None and self.after_bars < 1:
            raise ValueError(f"an order for {self.security} waits for one bar or more, not {self.after_bars}")
        has_exits = self.stop_loss is not None or self.take_profit is not None
        if has_exits and (self.units or self.money) < 0:
            raise ValueError(f"an order for {self.security} that sells has no exits: selling short is not built")
        if self.stop_loss is not None and self.take_profit is not None and self.stop_loss >= self.take_profit:
            raise ValueError(f"an order for {self.security} has a stop-loss of {self.stop_loss}, at or above its take-profit of {self.take_profit}")


# What a strategy decides at a moment: the share of the account's worth it wants in some securities, the orders it
# places, and the names of the orders it cancels.
@dataclass(frozen=True)
class Decided:
    shares: dict = None
    orders: tuple = ()
    cancel: tuple = ()


# Decisions made as the run goes. At each of the moments `at`, `decide` is given the Context of that moment, with the
# account in it, and returns the share of the account's worth wanted in each security it names: a mapping, or nothing.
# securities are those it may come to name; its Context also holds the datasets of `also_reads`, and its universe.
@dataclass(frozen=True)
class DecidedInTheRun:
    decide: object
    at: object
    securities: tuple
    universe: object = None
    also_reads: tuple = ()


# The rate a run's cash earns, as a dataset states it: one subject of one of its tables of revised values, its value a
# percent a year, such as the 3-month T-bill rate (the macro set's DTB3 in its observations). It is accounting, not
# information (§13): each period's latest value, whenever it became known, is the rate in effect from the start of the
# period's day by the traded dataset's sessions, until the next value; a period with no value keeps the rate before it.
# A series that quotes a discount, as a T-bill's rate is quoted, states the days of the bill it is quoted on
# (`discount_on_a_bill_of_days`, 91 for DTB3): a discount is taken off the bill's face value, so it is less than what
# the bill earns, and cash then earns what the bill does.
#   CashRate(macro, "DTB3", discount_on_a_bill_of_days=91)
@dataclass(frozen=True)
class CashRate:
    dataset: object
    subject: str
    table: str = "observations"
    value: str = "value"
    discount_on_a_bill_of_days: int = None

    def __post_init__(self):
        days = self.discount_on_a_bill_of_days
        if days is not None and (not isinstance(days, int) or days < 1):
            raise ValueError(f"a bill a discount is quoted on lasts a whole number of days, one or more: {days}")


# The rate over a year of 360 days that grows cash, paid each day, as a bill grows to its face value. A bill of `days`
# quoted at a discount, a share a year, costs its face value less the discount for its days over a year of 360.
def rate_a_bill_at_a_discount_earns(discount, days):
    return 360.0 * ((1.0 - discount * days / 360.0) ** (-1.0 / days) - 1.0)


# The rates in effect, each from a moment on, a share a year, in the order of their moments. Every period before the
# traded dataset's first session counts from that session's start, so the last of them is the rate in effect there; a
# period after its last session counts for nothing.
def rates_in_effect(cash_rate, sessions):
    period = cash_rate.dataset.table_of_revised_values(cash_rate.table).period
    known = Context([cash_rate.dataset], AFTER_EVERY_BAR).series(cash_rate.table, values=(cash_rate.value,), subjects=[cash_rate.subject])
    stated = known.filter(pl.col(cash_rate.value).is_not_null()).sort(period)
    starts = moments_that_serve_days(stated[period].to_list(), START_OF_THE_DAY_IT_TAKES_EFFECT, sessions)
    as_stated = (stated[cash_rate.value] / 100.0).to_list()
    days = cash_rate.discount_on_a_bill_of_days
    earned = as_stated if days is None else [rate_a_bill_at_a_discount_earns(discount, days) for discount in as_stated]
    rates = pl.DataFrame({"start": starts, "rate": earned}, schema={"start": pl.Int64, "rate": pl.Float64})
    return rates.drop_nulls("start").unique("start", keep="last", maintain_order=True).sort("start").rows()


# What a replay gives: each fill, with units bought above nought and units sold below, its kind and fee; the account's
# cash and worth at each official close, the worth empty where it holds something no price is stated for; the units it
# held of each security then; the orders that traded nothing; what was handed out that is no security of the dataset and
# has no price stated, for which nothing is paid; each bar that could not tell which exit came first, with the
# outcomes it allowed, the one taken and how it was settled; each payment of an event's cash whose record states no pay
# date, paid as its day starts; and each fill that breaks the time rule, with its order and why (§7.9, D107): checked on
# every fill, it informs and never stops the run, and on a sound engine it is empty. Beside them, each change an event
# made to the account (units added or taken away, cash paid as it was paid), and each close where the account does not
# balance with what the run recorded (§7.9, accounting): it too informs, and is empty on a sound engine. And the
# interest paid on the cash, as each day starts.
@dataclass(frozen=True)
class ReplayedAccount:
    fills: pl.DataFrame
    at_each_close: pl.DataFrame
    units_held: pl.DataFrame
    orders_that_traded_nothing: pl.DataFrame
    handed_out_with_no_price: pl.DataFrame
    cases_that_cannot_be_told: pl.DataFrame
    cash_paid_with_no_pay_date: pl.DataFrame
    time_rule_broken: pl.DataFrame
    changes_by_events: pl.DataFrame
    account_does_not_balance: pl.DataFrame
    interest_paid: pl.DataFrame


# The orders of a decision as the core takes them, by name: each order's security by its place, what it states, and a
# number of its own; the order that holds each name, and the orders cancelled. An order until the end of the day waits
# until the end of the regular session of the day the broker has it in, or of the next one where it has it after that
# day's session: the core finds that end, since only the broker's ways say when it has the order.
class OrdersByNumber:
    def __init__(self, dataset, place_of_each_security, it_can_fill_a_limit_or_a_stop, why_not):
        self.dataset, self.place_of_each_security = dataset, place_of_each_security
        self.it_can_fill_a_limit_or_a_stop, self.why_not = it_can_fill_a_limit_or_a_stop, why_not
        self.number_of_each_name, self.name_of_each_number, self.cancelled = {}, {}, set()

    # The names of the orders of a decision that another order still holds: one not cancelled that waits, or has exits
    # waiting, among the orders the core holds at the decision; or another order of the same decision.
    def names_still_held(self, orders, waiting):
        names = [order.name for order in orders if order.name is not None]
        if not names:
            return []
        live = set(waiting) - self.cancelled
        return sorted({name for name in names if self.number_of_each_name.get(name) in live or names.count(name) > 1})

    def number_of(self, name):
        number = len(self.name_of_each_number) + 1
        self.name_of_each_number[number] = name
        if name is not None:
            self.number_of_each_name[name] = number
        return number

    def as_the_core_takes_it(self, order):
        if order.security not in self.place_of_each_security:
            raise ValueError(f"an order names {order.security}, which the run was not told it may hold")
        order_type, parameters, it_waits_for_a_level = order.type_in_full
        if (it_waits_for_a_level or order.stop_loss is not None or order.take_profit is not None) and not self.it_can_fill_a_limit_or_a_stop:
            raise ValueError(self.why_not)
        if order.expires == AT_THE_END_OF_THE_DAY and self.dataset.sessions is None:
            raise ValueError(f"{self.dataset.name} states no sessions, so an order cannot wait until the end of the day")
        return {
            "security": self.place_of_each_security[order.security], "units": order.units, "money": order.money, "sells_every_unit": False, "order_type": order_type,
            "parameters": parameters, "expires": order.expires, "after_bars": order.after_bars, "before": None, "stop_loss": order.stop_loss, "take_profit": order.take_profit,
            "number": self.number_of(order.name),
        }


# The decisions of a strategy as the core asks for them. The core hands over the moment and the account as known then,
# by name: the strategy is given a Context of that moment with the account in it, and what it wants goes back to the
# core, by name, each security by its place in the run.
class DecisionsAsTheRunGoes:
    def __init__(self, datasets, decided, securities, orders, delays):
        self.datasets, self.decided, self.securities, self.orders, self.delays = datasets, decided, securities, orders, delays
        self.names = pl.Series("security", securities, dtype=pl.String)
        self.place_of_each_security = {security: place for place, security in enumerate(securities)}
        self.fills_so_far, self.state = {column: [] for column in FILLS}, {}

    def decided_at(self, *, moment, cash, receivable, units, worth_of_each_holding, fills_since_the_decision_before, orders_not_yet_filled):
        for column, values in fills_since_the_decision_before.items():
            self.fills_so_far[column].extend(values)
        portfolio = Portfolio(cash, units, worth_of_each_holding, self.fills_so_far, orders_not_yet_filled, self.names, self.orders.name_of_each_number, receivable)
        wanted = self.decided.decide(Context(self.datasets, moment, universe=self.decided.universe, portfolio=portfolio, state=self.state, delays=self.delays))
        decided = wanted if isinstance(wanted, Decided) else Decided(shares=wanted)
        shares = decided.shares or {}
        when = pl.Series([moment], dtype=pl.Int64).cast(MOMENT).item()
        not_of_the_run = sorted(security for security in shares if security not in self.place_of_each_security)
        if not_of_the_run:
            raise ValueError(f"the decision of {when} names {', '.join(not_of_the_run)}, which the run was not told it may hold")
        no_share_of_an_account = {security: share for security, share in shares.items() if not 0.0 <= share <= 1.0}
        if no_share_of_an_account:
            raise ValueError(f"the decision of {when} wants {no_share_of_an_account}: a share of the account lies between nought and one")
        not_placed = sorted(set(decided.cancel) - set(self.orders.number_of_each_name))
        if not_placed:
            raise ValueError(f"the decision of {when} cancels {', '.join(not_placed)}, which no order was named")
        cancelled = [self.orders.number_of_each_name[name] for name in decided.cancel]
        self.orders.cancelled.update(cancelled)
        held = self.orders.names_still_held(decided.orders, orders_not_yet_filled["number"])
        if held:
            raise ValueError(f"the decision of {when} gives {', '.join(held)} to an order while another order holds it: a name is held by one order at a time, so the decision cancels that order or gives another name")
        return {
            "shares": {self.place_of_each_security[security]: float(share) for security, share in shares.items()},
            "orders": [self.orders.as_the_core_takes_it(order) for order in decided.orders],
            "cancelled": cancelled,
        }


def rows_of_each_security(rows, table, dataset, securities):
    rows_of_each_code = dict(rows.select(pl.col(table.subject).alias(SUBJECT)).group_by(SUBJECT).len().rows())
    return [rows_of_each_code.get(dataset.code_of_each_subject[security], 0) for security in securities]


def moment_each_bar_ends(rows, table):
    if table.end is not None:
        return rows[table.end]
    return (rows[table.start].dt.epoch("ns") + nanoseconds_of(table.length)).cast(MOMENT)


# The securities a run holds bars for: those it may name, those an event can hand to a holder of one of them, and so on
# from those, in the dataset's order.
def securities_a_run_can_come_to_hold(dataset, everything, named):
    held, to_look_at = set(named), sorted(named)
    while to_look_at:
        handed = set()
        for table in dataset.declaration.events:
            if table.holder_gets is None or table.holder_gets.other is None:
                continue
            events = everything.rows_known(dataset, table, (table.holder_gets.other,), to_look_at, None, None, None)
            if events is not None:
                handed |= set(events[table.holder_gets.other].drop_nulls().to_list())
        to_look_at = sorted(security for security in handed - held if security in dataset.code_of_each_subject)
        held |= set(to_look_at)
    return [security for security in dataset.name_of_each_code if security in held]


# What each event of a table gives the holder of one unit, in columns the package names itself: the units that unit
# becomes; the cash, with the moment the event became known, which it is not paid before; the units of something
# else, with the price of one, the subject it is where it is one of the dataset's, and the moment that price is known
# from. A column the table does not state gives nothing. A price never served is empty in the rows read, and counts as
# none. What cannot be taken is marked: units or cash the dataset leaves empty.
def what_each_event_gives(table, events):
    gets = table.holder_gets
    units, cash, units_of_another = pl.lit(1.0), pl.lit(0.0), pl.lit(0.0)
    price_of_one, other, price_known_from = pl.lit(None, dtype=pl.Float64), pl.lit(None, dtype=pl.String), pl.lit(BEFORE_EVERY_BAR)
    paid_on = pl.lit(None, dtype=pl.Date)
    if gets.units_for_each_held is not None:
        units = units * pl.col(gets.units_for_each_held)
    if gets.units_added_to_each_held is not None:
        units = units * (1 + pl.col(gets.units_added_to_each_held))
    if gets.cash is not None:
        cash = pl.col(gets.cash)
    if gets.units_of_another is not None:
        known_with = [known for known in table.known_times if gets.price_of_one_of_them in known.values][0]
        units_of_another, price_of_one = pl.col(gets.units_of_another), pl.col(gets.price_of_one_of_them)
        price_known_from = pl.col(column_served_from(known_with)).dt.epoch("ns").fill_null(BEFORE_EVERY_BAR)
    if gets.other is not None:
        other = pl.col(gets.other)
    if gets.paid_on is not None:
        paid_on = pl.col(gets.paid_on)
    event_is_known_from = pl.col(table.served_from).dt.epoch("ns").fill_null(BEFORE_EVERY_BAR)
    given = events.select(
        pl.col(table.subject).alias(SUBJECT), pl.col(table.takes_effect).alias(TAKES_EFFECT), units.alias(UNITS), cash.alias(CASH), event_is_known_from.alias(CASH_KNOWN_FROM),
        units_of_another.alias(UNITS_OF_ANOTHER),
        price_of_one.alias(PRICE_OF_ONE), other.alias(OTHER), price_known_from.alias(PRICE_KNOWN_FROM), paid_on.alias(PAID_ON),
    )
    cannot_be_taken = pl.col(UNITS).is_null() | pl.col(CASH).is_null() | pl.col(UNITS_OF_ANOTHER).is_null()
    return given.with_columns(cannot_be_taken.alias(CANNOT_BE_TAKEN), pl.col(UNITS).fill_null(1.0), pl.col(CASH, UNITS_OF_ANOTHER).fill_null(0.0), pl.col(PRICE_OF_ONE).fill_null(float("nan")))


# What the events of a dataset give the holders of the run's securities, whether or not anybody knew of them, each as
# the day it takes effect starts. One that takes effect as the replay ends or later does not count, nor one on a day
# after the dataset's last session.
def what_events_give(dataset, everything, securities, replay_ends):
    place_of_each_code = {dataset.code_of_each_subject[security]: place for place, security in enumerate(securities)}
    place_of_each_security = {security: place for place, security in enumerate(securities)}
    given = []
    for table in dataset.declaration.events:
        gets = table.holder_gets
        if gets is None:
            continue
        stated = tuple(dict.fromkeys(column for column in (*gets.columns, gets.other) if column is not None)) or table.values[:1]
        events = everything.rows_known(dataset, table, stated, securities, None, None, None)
        if events is None:
            continue
        of_this_table = what_each_event_gives(table, events)
        moments = dataset.moment_each_day_stands_for(of_this_table[TAKES_EFFECT]).dt.epoch("ns")
        paid_from = dataset.moment_each_day_stands_for(of_this_table[PAID_ON]).dt.epoch("ns")
        as_its_day_starts = of_this_table.with_columns(moments.alias(TAKES_EFFECT), paid_from.alias(PAID_ON)).filter(pl.col(TAKES_EFFECT) < replay_ends)
        for event in as_its_day_starts.iter_rows(named=True):
            given.append({
                "moment": event[TAKES_EFFECT], "security": place_of_each_code[event[SUBJECT]], "units_for_each_held": event[UNITS], "cash_for_each_held": event[CASH],
                "cash_known_from": event[CASH_KNOWN_FROM], "unit_is_given_up": gets.unit_is_given_up, "units_of_another": event[UNITS_OF_ANOTHER],
                "other": place_of_each_security.get(event[OTHER]), "price_of_one_of_them": event[PRICE_OF_ONE], "price_known_from": event[PRICE_KNOWN_FROM],
                "account_cannot_take_it": event[CANNOT_BE_TAKEN], "cash_paid_on": event[PAID_ON],
            })
    return given


# The known time of one value of a table of bars, as its dataset states it.
def known_time_of(table, value):
    return [known for known in table.known_times if value in known.values][0]


# When one value of the bars is known, as the core takes it: the column of moments it is known from, or None where that
# is the bar's own start; the step added to it; and whether a value with no moment of its own counts from the end of its
# day's hours.
def known_as_the_core_takes_it(known, bars, table):
    its_bar_s_own_start = known.served_from is None and known.column == table.start
    return None if its_bar_s_own_start else bars[column_served_from(known)], nanoseconds_of(known.step), known.when_empty == END_OF_THE_DAY_S_HOURS


# When the prices of the bars orders fill on are known, as the core takes it: a bar's first price, and its other
# prices. The core is handed a bar's other prices together, so a table that states its highest or its lowest price as
# known at another moment than its last is refused.
def when_the_bars_are_known(bars, table, it_states_its_high_and_low):
    first_price, last_price = known_time_of(table, table.price_at_its_start), known_time_of(table, table.price_at_its_end)
    if it_states_its_high_and_low and (known_time_of(table, table.price_at_its_highest) != last_price or known_time_of(table, table.price_at_its_lowest) != last_price):
        raise ValueError(f"{table.name} states its highest or its lowest price as known at another moment than its last: the model hands a bar's other prices over together")
    stated = {}
    for name, known in (("first_price", first_price), ("other_prices", last_price)):
        stated[f"{name}_from"], stated[f"{name}_step"], stated[f"{name}_absent_by_the_end_of_the_day_s_hours"] = known_as_the_core_takes_it(known, bars, table)
    return stated


# The finer bars of one bar's time, for a bar that cannot tell which exit came first: the bars of the finer table that
# start in it, as the core takes them. None where the dataset holds none.
class FinerBarsOfABar:
    def __init__(self, dataset, everything, table, securities):
        self.dataset, self.everything, self.table, self.securities = dataset, everything, table, securities

    def __call__(self, *, security, start, end):
        table = self.table
        values = {"open": table.price_at_its_start, "high": table.price_at_its_highest, "low": table.price_at_its_lowest, "close": table.price_at_its_end}
        rows = self.everything.rows_known(self.dataset, table, tuple(dict.fromkeys(values.values())), [self.securities[security]], None, start, end)
        if rows is None:
            return None
        return {"start": rows[table.start].dt.epoch("ns").to_list(), "length": nanoseconds_of(table.length), **{name: rows[value].to_list() for name, value in values.items()}}


# One account replayed over a dataset's bars. Its decisions are a table made beforehand (a moment, a security and the
# share of the account's worth wanted in it), or are made as the run goes (DecidedInTheRun), where a strategy may also
# place market, limit and stop orders, with exits, and cancel them. A share becomes a market order stated in money. The
# broker is a profile (broker/profiles.py): its ways, one for each concept of the broker (§26); each order names its own
# type, a way of the broker's order types. The orders fill on the bars of `filled_on`, with the costs of the broker's ways; a bar that cannot tell which exit came
# first is settled by the bars of `finer` where they are given, then by the ways' resolver. An order still waiting as
# an event changes its security's units is cancelled, and so are the exits of a position held then. The account is
# valued at the official price, the one the bars of `valued_on` name as the price at their end. The broker's bars and
# what events give are the dataset's whole record, not what was known: they are what happened to the account, and no
# order fills before the broker has it. The replay reads the bars that can fill its first order and those after, up to
# `until` where one is given.
def account_replayed(dataset, decisions, profile, starting_cash, filled_on, valued_on, until=None, finer=None, cash_rate=None):
    filled, valued = dataset.table_of_bars(filled_on), dataset.table_of_priced_bars(valued_on)
    if filled is None or filled.price_at_its_start is None or filled.price_at_its_end is None or (filled.end is None and filled.length is None):
        raise ValueError(f"{dataset.name} states no bars of {filled_on} with their open, their close and when a bar ends, so no order fills on them")
    if valued is None or (valued.end is None and valued.length is None):
        raise ValueError(f"{dataset.name} states no bars of {valued_on} with the price at their end and when a bar ends, so no account is valued on them")
    finer_table = None if finer is None else dataset.table_of_bars(finer)
    if finer is not None and (finer_table is None or finer_table.length is None or None in (finer_table.price_at_its_start, finer_table.price_at_its_highest, finer_table.price_at_its_lowest, finer_table.price_at_its_end)):
        raise ValueError(f"{dataset.name} states no bars of {finer} with their open, high, low and close and their length, so no bar is settled on them")
    decided_in_the_run = isinstance(decisions, DecidedInTheRun)
    if decided_in_the_run:
        named, moments_of_decision = set(decisions.securities), [nanoseconds_since_1970(moment) for moment in decisions.at]
    else:
        if decisions.schema != DECISIONS_MADE_BEFOREHAND:
            raise ValueError(f"decisions are a moment in UTC to the nanosecond, a security and a share, in that order: these are {dict(decisions.schema)}")
        if decisions.filter(~pl.col("share").is_between(0.0, 1.0)).height > 0:
            raise ValueError("a share of the account lies between nought and one: selling short and borrowing are not built")
        named, moments_of_decision = set(decisions["security"].to_list()), decisions["moment"].dt.epoch("ns").to_list()
    if not moments_of_decision:
        raise ValueError("a replay needs a decision, and none is given")
    not_of_the_dataset = sorted(named - set(dataset.code_of_each_subject))
    if not_of_the_dataset:
        raise KeyError(f"{dataset.name} lists no {', '.join(not_of_the_dataset)}")

    everything = Context([dataset], AFTER_EVERY_BAR)
    replay_ends = AFTER_EVERY_BAR if until is None else dataset.moment_a_limit_stands_for(until)
    securities = securities_a_run_can_come_to_hold(dataset, everything, named)
    place_of_each_security = {security: place for place, security in enumerate(securities)}
    no_bar_ends_after_it_that_starts_before = None if filled.length is None else min(moments_of_decision) - nanoseconds_of(filled.length)
    it_states_its_high_and_low = filled.price_at_its_highest is not None and filled.price_at_its_lowest is not None
    its_prices = (filled.price_at_its_start, filled.price_at_its_highest, filled.price_at_its_lowest, filled.price_at_its_end) if it_states_its_high_and_low else (filled.price_at_its_start, filled.price_at_its_end)
    bars = everything.rows_known(dataset, filled, tuple(dict.fromkeys(its_prices)), securities, None, no_bar_ends_after_it_that_starts_before, until)
    official = everything.rows_known(dataset, valued, (valued.price_at_its_end,), securities, None, None, until)
    if bars is None or official is None:
        raise ValueError(f"{dataset.name} holds no bar of {filled_on} or of {valued_on} for {', '.join(securities)}")
    known = [known for known in valued.known_times if valued.price_at_its_end in known.values][0]
    known_from = column_served_from(known)
    goes_back = (pl.col(known_from) < pl.col(known_from).shift(1)) & (pl.col(valued.subject) == pl.col(valued.subject).shift(1))
    if official.filter(goes_back).height > 0:
        raise ValueError(f"{valued.name} holds prices of one security known before the prices of earlier bars: an account is not valued on them yet")

    if cash_rate is not None and dataset.sessions is None:
        raise ValueError(f"{dataset.name} states no sessions, so no day's rate of cash is in effect from a moment")
    rates = [] if cash_rate is None else rates_in_effect(cash_rate, dataset.sessions)
    sessions = None
    if dataset.sessions is not None:
        sessions = {moment: dataset.sessions[moment].dt.epoch("ns").to_list() for moment in (PRE_MARKET_START, SESSION_START, SESSION_END, AFTER_HOURS_END)}
    made_beforehand, decide = [], None
    why_not = f"{dataset.name} states no highest and lowest prices of its bars of {filled_on}, so no order that waits for a level, such as a limit or a stop, or has exits, fills on them"
    orders = OrdersByNumber(dataset, place_of_each_security, it_states_its_high_and_low, why_not)
    if decided_in_the_run:
        read = [dataset, *decisions.also_reads]
        delays = dict(zip([each.name for each in read], _core.data_delays_of(list(profile.ways_as_the_core_takes_them()), [each.name for each in read])))
        decide = DecisionsAsTheRunGoes(read, decisions, securities, orders, {name: delay for name, delay in delays.items() if delay > 0}).decided_at
    else:
        made_beforehand = decisions.select(pl.col("moment").dt.epoch("ns"), pl.col("security").replace_strict(place_of_each_security, return_dtype=pl.UInt32), "share").to_dicts()
    bars_handed_over = {
        "start": bars[filled.start], "end": None if filled.end is None else bars[filled.end], "length": 0 if filled.length is None else nanoseconds_of(filled.length),
        "open": bars[filled.price_at_its_start], "high": bars[filled.price_at_its_highest] if it_states_its_high_and_low else None,
        "low": bars[filled.price_at_its_lowest] if it_states_its_high_and_low else None, "close": bars[filled.price_at_its_end],
        "of_each_security": rows_of_each_security(bars, filled, dataset, securities),
    }
    official_prices = {
        "end": moment_each_bar_ends(official, valued), "known_from": official[known_from], "known_step": nanoseconds_of(known.step), "price": official[valued.price_at_its_end],
        "of_each_security": rows_of_each_security(official, valued, dataset, securities),
    }
    try:
        gives = _core.account_replayed(
            bars=bars_handed_over, official_prices=official_prices, events=what_events_give(dataset, everything, securities, replay_ends), decisions=made_beforehand,
            moments_of_decision=moments_of_decision if decided_in_the_run else [], decide=decide,
            finer=None if finer is None else FinerBarsOfABar(dataset, everything, finer_table, securities), sessions=sessions, starting_cash=float(starting_cash),
            fills_in=profile.fills_in, ticks=list(dataset.declaration.ticks), ways=list(profile.ways_as_the_core_takes_them()), cash_rate=rates,
            when_bars_are_known=when_the_bars_are_known(bars, filled, it_states_its_high_and_low),
        )
    except ValueError as stopped:
        if len(stopped.args) != 3:
            raise
        what, place, moment = stopped.args
        when = pl.Series([moment], dtype=pl.Int64).cast(MOMENT).item()
        if what == "given what the account cannot take":
            raise ValueError(f"{securities[place]} is given something at {when} the account cannot take: units or cash its dataset leaves empty") from None
        if what == "filled before the broker had it":
            raise ValueError(f"an order for {securities[place]} decided at {when} would fill before the broker had it") from None
        raise ValueError(f"{securities[place]} at {when}: the broker's ways ask for {what}") from None

    names = pl.Series("security", securities, dtype=pl.String)
    does_not_balance = where_the_account_does_not_balance(
        pl.DataFrame(gives["fills"], schema=FILLS), pl.DataFrame(gives["changes_by_events"], schema=CHANGES_BY_EVENTS), pl.DataFrame(gives["interest_paid"], schema=INTEREST_PAID),
        pl.DataFrame(gives["at_each_close"], schema=AT_EACH_CLOSE),
        pl.DataFrame(gives["units_held"], schema=UNITS_HELD), float(starting_cash),
    )
    return ReplayedAccount(
        fills=fills_as_a_table(gives["fills"], names, orders.name_of_each_number),
        at_each_close=run_table(gives["at_each_close"], AT_EACH_CLOSE, names).with_columns(pl.col("worth").fill_nan(None)),
        units_held=run_table(gives["units_held"], UNITS_HELD, names),
        orders_that_traded_nothing=run_table(gives["orders_that_traded_nothing"], ORDERS_THAT_TRADED_NOTHING, names),
        handed_out_with_no_price=run_table(gives["handed_out_with_no_price"], AT_A_MOMENT, names),
        cases_that_cannot_be_told=run_table(gives["cases_that_cannot_be_told"], CASES_THAT_CANNOT_BE_TOLD, names),
        cash_paid_with_no_pay_date=run_table(gives["cash_paid_with_no_pay_date"], AT_A_MOMENT, names),
        time_rule_broken=as_named(pl.DataFrame(gives["time_rule_broken"], schema=TIME_RULE_BROKEN).with_columns(pl.col("moment").cast(MOMENT)), names, orders.name_of_each_number),
        changes_by_events=run_table(gives["changes_by_events"], CHANGES_BY_EVENTS, names),
        account_does_not_balance=run_table(does_not_balance.to_dict(as_series=False), DOES_NOT_BALANCE, names),
        interest_paid=run_table(gives["interest_paid"], INTEREST_PAID, names),
    )

from dataclasses import dataclass, field
from operator import itemgetter

import polars as pl

from dokimos import _core
from dokimos.broker.account import (
    BORROW_FEES_PAID, CHANGES_BY_EVENTS, DOES_NOT_BALANCE, INTEREST_PAID, Portfolio, fills_as_a_table, fills_with_their_place_in_their_instant, where_the_account_does_not_balance,
)
from dokimos.broker.profiles import MARKET, is_a_currency, model_named
from dokimos.core.moments import MOMENT
from dokimos.core.sessions import AFTER_HOURS_END, ALWAYS_OPEN, PRE_MARKET_START, SESSION_END, SESSION_START
from dokimos.data.declarations import END_OF_THE_DAY_S_HOURS, START_OF_THE_DAY_IT_TAKES_EFFECT
from dokimos.information.context import AFTER_EVERY_BAR, BEFORE_EVERY_BAR, SUBJECT, TAKES_EFFECT, UNITS, Context, column_served_from, nanoseconds_of
from dokimos.information.working_copy import moments_that_serve_days

CASH, CASH_KNOWN_FROM, UNITS_OF_ANOTHER, PRICE_OF_ONE, OTHER, PRICE_KNOWN_FROM, CANNOT_BE_TAKEN = "cash", "cash_known_from", "units_of_another", "price_of_one", "other", "price_known_from", "cannot_be_taken"
PAID_ON = "paid_on"
WHEN_CANCELLED, AT_THE_END_OF_THE_DAY, AFTER_BARS = "when cancelled", "at the end of the day", "after bars"


# A moment in nanoseconds; a security by its place in the run.
AT_EACH_CLOSE = {"moment": pl.Int64, "cash": pl.Float64, "worth": pl.Float64}
UNITS_HELD = {"moment": pl.Int64, "security": pl.UInt32, "units": pl.Float64}
ENDINGS = {"order": pl.UInt64, "security": pl.UInt32, "decided_at": pl.Int64, "ending": pl.String, "traded": pl.Boolean}
AT_A_MOMENT = {"moment": pl.Int64, "security": pl.UInt32}
TIME_RULE_BROKEN = {"moment": pl.Int64, "security": pl.UInt32, "order": pl.UInt64, "why": pl.String}
LATE = {"moment": pl.Int64, "security": pl.UInt32, "made_at": pl.Int64, "part": pl.String}
CASES_THAT_CANNOT_BE_TOLD = {
    "moment": pl.Int64, "security": pl.UInt32, "nothing": pl.Boolean, "stop": pl.Boolean, "target": pl.Boolean, "taken": pl.String, "settled_by": pl.String,
}


def in_words(moment):
    return pl.Series([moment], dtype=pl.Int64).cast(MOMENT).item()


def run_table(columns, schema, names):
    table = pl.DataFrame(columns, schema=schema)
    moments = [column for column in ("moment", "decided_at", "made_at") if column in schema]
    named = [names.gather(table["security"])] if "security" in schema else []
    return table.with_columns(pl.col(moments).cast(MOMENT), *named)


# The closing orders of `lot`, stated again: a stop-loss, a take-profit, both, or neither, which removes them. With
# `units`, those units are split off as a lot of their own, which takes them.
@dataclass(frozen=True)
class ClosingOrders:
    lot: int
    stop_loss: float = None
    take_profit: float = None
    units: float = None


# Opens a lot of its own in `security`, or closes units of `lot`: one of them. `units` or `money` is above nought to
# buy, below to sell; a close states its units, or every unit of its lot. "at the end of the day" means the end of the
# regular session, and `after_bars` counts only bars the order can fill in. `fractions`: a purchase in thousandths of
# a unit, where the broker trades them. A purchase has its stop-loss below its take-profit, a short sale above it.
@dataclass(frozen=True)
class Order:
    security: str = None
    lot: int = None
    units: float = None
    money: float = None
    every_unit: bool = False
    order_type: object = MARKET
    expires: str = WHEN_CANCELLED
    after_bars: int = None
    stop_loss: float = None
    take_profit: float = None
    fractions: bool = False
    # (model's name, each setting's value, whether it waits for a level)
    type_in_full: tuple = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        if (self.security is None) == (self.lot is None):
            raise ValueError("an order names the security it opens a lot in, or the lot it closes: one of them")
        of = self.security if self.lot is None else f"lot {self.lot}"
        if [self.units is not None, self.money is not None, self.every_unit].count(True) != 1 or 0 in (self.units, self.money):
            raise ValueError(f"an order for {of} states its units, its money, or every unit of its lot: one of them, and not nought")
        try:
            object.__setattr__(self, "type_in_full", _core.order_type_in_full(*model_named("order_type", self.order_type)))
        except ValueError as refused:
            raise ValueError(f"an order for {of}: {refused}") from None
        if self.expires not in (WHEN_CANCELLED, AT_THE_END_OF_THE_DAY, AFTER_BARS) or (self.expires == AFTER_BARS) != (self.after_bars is not None):
            raise ValueError(f"an order for {of} expires {WHEN_CANCELLED}, {AT_THE_END_OF_THE_DAY}, or {AFTER_BARS} with their number")
        if self.after_bars is not None and self.after_bars < 1:
            raise ValueError(f"an order for {of} waits for one bar or more, not {self.after_bars}")
        if self.stop_loss is not None and self.take_profit is not None:
            sells = (self.units or self.money or 0) < 0
            if self.stop_loss <= self.take_profit if sells else self.stop_loss >= self.take_profit:
                raise ValueError(f"an order for {of} {'sells short with' if sells else 'has'} a stop-loss of {self.stop_loss}, at or {'below' if sells else 'above'} its take-profit of {self.take_profit}")


# The value is a percentage a year, and its dataset must say so: `units_table` and `units_column` name where it states
# each series' unit, and `percentage_stated_as` the word it uses. The rate is accounting, not information: each
# period's latest value, whenever it became known, holds from the start of the period's day. A rate quoted as a
# discount off a bill's face value is less than what the bill earns: give the bill's days (91 for the 3-month T-bill,
# DTB3).
@dataclass(frozen=True)
class CashRate:
    dataset: object
    subject: str
    table: str = "observations"
    value: str = "value"
    discount_on_a_bill_of_days: int = None
    units_table: str = "series"
    units_column: str = "units"
    percentage_stated_as: str = "Percent"

    def __post_init__(self):
        days = self.discount_on_a_bill_of_days
        if days is not None and (not isinstance(days, int) or days < 1):
            raise ValueError(f"a bill a discount is quoted on lasts a whole number of days, one or more: {days}")


# A bill of `days` at a discount, a part a year, costs its face value less discount * days / 360. Returned: the rate,
# over a year of 360 days and paid each day, that grows that cost to the face value.
def rate_a_bill_at_a_discount_earns(discount, days):
    return 360.0 * ((1.0 - discount * days / 360.0) ** (-1.0 / days) - 1.0)


def refuse_a_rate_its_dataset_does_not_state_as_a_percentage(cash_rate):
    dataset, subject = cash_rate.dataset, cash_rate.subject
    stating_units = dataset.table_with_no_time(cash_rate.units_table)
    if stating_units is None or cash_rate.units_column not in stating_units.values:
        raise ValueError(f"a rate of cash is a percentage a year, and {dataset.name} has no table {cash_rate.units_table} that states the {cash_rate.units_column} of {subject}")
    stated = Context([dataset], AFTER_EVERY_BAR).undated(cash_rate.units_table, values=(cash_rate.units_column,), subjects=[subject])[cash_rate.units_column].to_list()
    if stated != [cash_rate.percentage_stated_as]:
        raise ValueError(f"a rate of cash is a percentage a year, stated as {cash_rate.percentage_stated_as}: {dataset.name} states {subject} in {stated[0] if stated else 'no unit'}")


# Each (moment from which it holds, rate as a part a year). Periods before the dataset's first session count from its
# start, so the last of them holds there; periods after its last session are dropped.
def rates_in_effect(cash_rate, sessions):
    refuse_a_rate_its_dataset_does_not_state_as_a_percentage(cash_rate)
    period = cash_rate.dataset.table_of_revised_values(cash_rate.table).period
    known = Context([cash_rate.dataset], AFTER_EVERY_BAR).series(cash_rate.table, values=(cash_rate.value,), subjects=[cash_rate.subject])
    stated = known.filter(pl.col(cash_rate.value).is_not_null()).sort(period)
    starts = moments_that_serve_days(stated[period].to_list(), START_OF_THE_DAY_IT_TAKES_EFFECT, sessions)
    as_stated = (stated[cash_rate.value] / 100.0).to_list()
    days = cash_rate.discount_on_a_bill_of_days
    earned = as_stated if days is None else [rate_a_bill_at_a_discount_earns(discount, days) for discount in as_stated]
    rates = pl.DataFrame({"start": starts, "rate": earned}, schema={"start": pl.Int64, "rate": pl.Float64})
    return rates.drop_nulls("start").unique("start", keep="last", maintain_order=True).sort("start").rows()


# A worth is empty where the account holds something with no price stated. Nothing is paid for what is
# `handed_out_with_no_price`. Each order ends once, in `endings`.
@dataclass(frozen=True)
class ReplayedAccount:
    fills: pl.DataFrame
    at_each_close: pl.DataFrame
    units_held: pl.DataFrame
    endings: pl.DataFrame
    handed_out_with_no_price: pl.DataFrame
    cases_that_cannot_be_told: pl.DataFrame
    cash_paid_with_no_pay_date: pl.DataFrame
    time_rule_broken: pl.DataFrame
    changes_by_events: pl.DataFrame
    account_does_not_balance: pl.DataFrame
    interest_paid: pl.DataFrame
    borrow_fees_paid: pl.DataFrame
    late: pl.DataFrame


def rows_of_each_security(rows, table, dataset, securities):
    rows_of_each_code = dict(rows.select(pl.col(table.subject).alias(SUBJECT)).group_by(SUBJECT).len().rows())
    return [rows_of_each_code.get(dataset.code_of_each_subject[security], 0) for security in securities]


def moment_each_bar_ends(rows, table):
    if table.end is not None:
        return rows[table.end]
    return (rows[table.start].dt.epoch("ns") + nanoseconds_of(table.length)).cast(MOMENT)


# The moment each row's `value` is known, as its table states it.
def moments_stated_as_known(rows, table, value):
    known = table.known_time_of(value)
    return (rows[column_served_from(known)].dt.epoch("ns") + nanoseconds_of(known.step)).cast(MOMENT)


def known_at_each(moments):
    return {"after_its_start": None, "after_its_end": None, "at_each": moments}


# By when each slot's bar is known at the latest, as the core takes it.
def deadline_of_its_slots(dataset, table, interval):
    if table.known_by is None:
        raise ValueError(f"{dataset.name} states no moment by which its bars of {interval} are known at the latest, so no order fills on them")
    if table.known_by == END_OF_THE_DAY_S_HOURS:
        if dataset.sessions is None:
            raise ValueError(f"{dataset.name} states its bars of {interval} as known by {END_OF_THE_DAY_S_HOURS}, and has no trading days")
        return {"after_its_end": None, "at_the_end_of_its_days_hours": True}
    return {"after_its_end": nanoseconds_of(table.known_by), "at_the_end_of_its_days_hours": False}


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


# A price never served is empty in the rows read.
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


# Every event counts, known or not: it is what happened to the account. In the order of their moments.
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
    return sorted(given, key=itemgetter("moment"))


def finer_bars_handed_over(dataset, everything, finer, securities, reading_starts, until):
    values = (finer.price_at_its_start, finer.price_at_its_highest, finer.price_at_its_lowest, finer.price_at_its_end)
    rows = everything.rows_known(dataset, finer, tuple(dict.fromkeys(values)), securities, None, reading_starts, until)
    if rows is None:
        return None
    return {
        "start": rows[finer.start], "length": nanoseconds_of(finer.length), "open": rows[finer.price_at_its_start], "high": rows[finer.price_at_its_highest],
        "low": rows[finer.price_at_its_lowest], "close": rows[finer.price_at_its_end], "of_each_security": rows_of_each_security(rows, finer, dataset, securities),
    }


def official_prices_handed_over(rows, table, dataset, securities):
    return {
        "made_at": moment_each_bar_ends(rows, table), "known": known_at_each(moments_stated_as_known(rows, table, table.price_at_its_end)),
        "price": rows[table.price_at_its_end], "of_each_security": rows_of_each_security(rows, table, dataset, securities),
    }


# Where the account is valued on a bar for each session, the price each session ends with is its official close, the
# price of its closing auction: a price orders fill at, from the moment its table states it known. A close whose moment
# the table does not state is of a day with no closing auction: it values the account, and no order fills at it.
def closing_auctions_of(official, valued, valued_on, dataset, securities):
    if dataset.sessions is None or valued.length is not None:
        return None
    known = valued.known_time_of(valued.price_at_its_end)
    held = official.clear() if known.column is None else official.filter(pl.col(known.column).is_not_null())
    return {"prices": official_prices_handed_over(held, valued, dataset, securities), "known_by": deadline_of_its_slots(dataset, valued, valued_on)}


# A run of the core over a dataset, which its holder moves forward from one decision of its strategy to the next. It
# holds the securities `named`, and those an event can hand to their holders. The bars it fills on and what events give
# are the dataset's whole record, not what was known: they are what happened to the account, and the run's clock hands
# out each price only once it is known: at the moment its table states, which is handed over with each bar.
class RunOfADataset:
    def __init__(self, dataset, named, moments_of_decision, profile, starting_cash, currency, filled_on, valued_on, until=None, finer=None, cash_rate=None):
        if not dataset.states_sessions:
            raise ValueError(f"{dataset.name} states no sessions, so no order fills on its bars")
        if not is_a_currency(currency):
            raise ValueError(f"an account is in a currency, stated by its code of three capital letters, as USD: not {currency!r}")
        if profile.currency != currency:
            raise ValueError(f"the account is in {currency}, and {profile.name} charges its fees in {profile.currency}")
        if not dataset.states_currencies:
            raise ValueError(f"{dataset.name} states no currency for what it holds, so no account in {currency} holds it")
        filled, valued = dataset.table_of_bars(filled_on), dataset.table_of_priced_bars(valued_on)
        if filled is None or filled.price_at_its_start is None or filled.price_at_its_end is None or (filled.end is None and filled.length is None):
            raise ValueError(f"{dataset.name} states no bars of {filled_on} with their open, their close and when a bar ends, so no order fills on them")
        known_with_the_last_price = filled.known_time_of(filled.price_at_its_end)
        known_apart = [price for price in (filled.price_at_its_highest, filled.price_at_its_lowest) if price is not None and filled.known_time_of(price) is not known_with_the_last_price]
        if known_apart:
            raise ValueError(f"{dataset.name} states {' and '.join(known_apart)} of its bars of {filled_on} as known apart from their last price, so no order fills on them")
        if valued is None or (valued.end is None and valued.length is None):
            raise ValueError(f"{dataset.name} states no bars of {valued_on} with the price at their end and when a bar ends, so no account is valued on them")
        finer_table = None if finer is None else dataset.table_of_bars(finer)
        if finer is not None and (finer_table is None or finer_table.length is None or None in (finer_table.price_at_its_start, finer_table.price_at_its_highest, finer_table.price_at_its_lowest, finer_table.price_at_its_end)):
            raise ValueError(f"{dataset.name} states no bars of {finer} with their open, high, low and close and their length, so no bar is settled on them")
        if not moments_of_decision:
            raise ValueError("a replay needs a decision, and none is given")
        not_of_the_dataset = sorted(set(named) - set(dataset.code_of_each_subject))
        if not_of_the_dataset:
            raise KeyError(f"{dataset.name} lists no {', '.join(not_of_the_dataset)}")
        if cash_rate is not None and dataset.sessions is None:
            raise ValueError(f"{dataset.name} has no trading days, so no day's rate of cash is in effect from a moment")

        everything = Context([dataset], AFTER_EVERY_BAR)
        replay_ends = AFTER_EVERY_BAR if until is None else dataset.moment_a_limit_stands_for(until)
        self.dataset, self.securities = dataset, securities_a_run_can_come_to_hold(dataset, everything, named)
        in_another = [(security, dataset.currency_of_each_subject[security]) for security in self.securities if dataset.currency_of_each_subject[security] != currency]
        if in_another:
            each = [f"{security} {'states no currency' if its_own is None else f'is in {its_own}'}" for security, its_own in in_another]
            raise ValueError(f"the account is in {currency}, and what it may come to hold is not: {', '.join(each)}")
        self.place_of_each_security = {security: place for place, security in enumerate(self.securities)}
        self.names = pl.Series("security", self.securities, dtype=pl.String)
        reading_starts = None if filled.length is None else min(moments_of_decision) - nanoseconds_of(filled.length)
        self.it_states_its_high_and_low = filled.price_at_its_highest is not None and filled.price_at_its_lowest is not None
        its_prices = (filled.price_at_its_start, filled.price_at_its_highest, filled.price_at_its_lowest, filled.price_at_its_end) if self.it_states_its_high_and_low else (filled.price_at_its_start, filled.price_at_its_end)
        bars = everything.rows_known(dataset, filled, tuple(dict.fromkeys(its_prices)), self.securities, None, reading_starts, until)
        official = everything.rows_known(dataset, valued, (valued.price_at_its_end,), self.securities, None, None, until)
        if bars is None or official is None:
            raise ValueError(f"{dataset.name} holds no bar of {filled_on} or of {valued_on} for {', '.join(self.securities)}")
        known_from = column_served_from(valued.known_time_of(valued.price_at_its_end))
        goes_back = (pl.col(known_from) < pl.col(known_from).shift(1)) & (pl.col(valued.subject) == pl.col(valued.subject).shift(1))
        if official.filter(goes_back).height > 0:
            raise ValueError(f"{valued.name} holds prices of one security known before the prices of earlier bars: an account is not valued on them yet")
        self.why_not = f"{dataset.name} states no highest and lowest prices of its bars of {filled_on}, so no order that waits for a level, such as a limit or a stop, or has closing orders, fills on them"

        sessions = ALWAYS_OPEN
        if not dataset.always_open:
            sessions = {moment: dataset.sessions[moment].dt.epoch("ns").to_list() for moment in (PRE_MARKET_START, SESSION_START, SESSION_END, AFTER_HOURS_END)}
        bars_handed_over = {
            "start": bars[filled.start], "end": None if filled.end is None else bars[filled.end], "length": 0 if filled.length is None else nanoseconds_of(filled.length),
            "open": bars[filled.price_at_its_start], "high": bars[filled.price_at_its_highest] if self.it_states_its_high_and_low else None,
            "low": bars[filled.price_at_its_lowest] if self.it_states_its_high_and_low else None, "close": bars[filled.price_at_its_end],
            "first_price_known": known_at_each(moments_stated_as_known(bars, filled, filled.price_at_its_start)),
            "other_prices_known": known_at_each(moments_stated_as_known(bars, filled, filled.price_at_its_end)),
            "of_each_security": rows_of_each_security(bars, filled, dataset, self.securities),
        }
        self.run = _core.Run(
            bars=bars_handed_over, official_prices=official_prices_handed_over(official, valued, dataset, self.securities),
            finer=None if finer_table is None else finer_bars_handed_over(dataset, everything, finer_table, self.securities, reading_starts, until),
            slot_length=bars_handed_over["length"], deadline=deadline_of_its_slots(dataset, filled, filled_on),
            events=what_events_give(dataset, everything, self.securities, replay_ends), moments_of_decision=list(moments_of_decision), sessions=sessions,
            starting_cash=float(starting_cash), fills_in=profile.fills_in, ticks=list(dataset.declaration.ticks), models=list(profile.models_as_the_core_takes_them()),
            cash_rate=[] if cash_rate is None else rates_in_effect(cash_rate, dataset.sessions), closing_auctions=closing_auctions_of(official, valued, valued_on, dataset, self.securities),
        )
        self.starting_cash, self.portfolio = float(starting_cash), Portfolio(self.run, self.names)

    # Returned: the moment of the strategy's next decision, in nanoseconds, or None once the run is over.
    def forward_to_the_next_decision(self):
        try:
            return self.run.forward_to_the_next_decision()
        except ValueError as stopped:
            if len(stopped.args) != 3:
                raise
            what, place, moment = stopped.args
        when, security = in_words(moment), self.securities[place]
        if what == "given what the account cannot take":
            raise ValueError(f"{security} is given something at {when} the account cannot take: units or cash its dataset leaves empty")
        if what == "filled before the broker had it":
            raise ValueError(f"an order for {security} filled at {when}, before the broker had it")
        raise ValueError(f"{security} at {when}: the broker's models ask for {what}")

    def as_the_core_takes_it(self, order, moment):
        if order.security is not None and order.security not in self.place_of_each_security:
            raise ValueError(f"the decision of {in_words(moment)} names {order.security}, which the run was not told it may hold")
        order_type, settings, it_waits_for_a_level = order.type_in_full
        if (it_waits_for_a_level or order.stop_loss is not None or order.take_profit is not None) and not self.it_states_its_high_and_low:
            raise ValueError(self.why_not)
        if order.expires == AT_THE_END_OF_THE_DAY and self.dataset.always_open:
            raise ValueError(f"{self.dataset.name} is always open, so an order cannot wait until the end of the day")
        return {
            "security": self.place_of_each_security.get(order.security), "lot": order.lot, "units": order.units, "money": order.money, "every_unit": order.every_unit,
            "order_type": order_type, "settings": settings, "expires": order.expires, "after_bars": order.after_bars, "before": None, "stop_loss": order.stop_loss,
            "take_profit": order.take_profit, "fractions": order.fractions,
        }

    # Returned: the id given to each order, in their order.
    def decided(self, orders, cancel, moment, closing_orders=()):
        stated = [self.as_the_core_takes_it(order, moment) for order in orders]
        of_each_lot = []
        for of_a_lot in closing_orders:
            if (of_a_lot.stop_loss is not None or of_a_lot.take_profit is not None) and not self.it_states_its_high_and_low:
                raise ValueError(self.why_not)
            of_each_lot.append({"lot": of_a_lot.lot, "stop_loss": of_a_lot.stop_loss, "take_profit": of_a_lot.take_profit, "units": of_a_lot.units})
        try:
            return self.run.decided(orders=stated, cancelled=list(cancel), closing_orders=of_each_lot)
        except ValueError as refused:
            raise ValueError(f"the decision of {in_words(moment)}: {refused}") from None

    def replayed(self):
        gives, names = self.run.replayed(), self.names
        does_not_balance = where_the_account_does_not_balance(
            fills_with_their_place_in_their_instant(gives), pl.DataFrame(gives["changes_by_events"], schema=CHANGES_BY_EVENTS), pl.DataFrame(gives["interest_paid"], schema=INTEREST_PAID),
            pl.DataFrame(gives["borrow_fees_paid"], schema=BORROW_FEES_PAID), pl.DataFrame(gives["at_each_close"], schema=AT_EACH_CLOSE), pl.DataFrame(gives["units_held"], schema=UNITS_HELD), self.starting_cash,
        )
        return ReplayedAccount(
            fills=fills_as_a_table(gives["fills"], names),
            at_each_close=run_table(gives["at_each_close"], AT_EACH_CLOSE, names).with_columns(pl.col("worth").fill_nan(None)),
            units_held=run_table(gives["units_held"], UNITS_HELD, names),
            endings=run_table(gives["endings"], ENDINGS, names),
            handed_out_with_no_price=run_table(gives["handed_out_with_no_price"], AT_A_MOMENT, names),
            cases_that_cannot_be_told=run_table(gives["cases_that_cannot_be_told"], CASES_THAT_CANNOT_BE_TOLD, names),
            cash_paid_with_no_pay_date=run_table(gives["cash_paid_with_no_pay_date"], AT_A_MOMENT, names),
            time_rule_broken=run_table(gives["time_rule_broken"], TIME_RULE_BROKEN, names),
            changes_by_events=run_table(gives["changes_by_events"], CHANGES_BY_EVENTS, names),
            account_does_not_balance=run_table(does_not_balance.to_dict(as_series=False), DOES_NOT_BALANCE, names),
            interest_paid=run_table(gives["interest_paid"], INTEREST_PAID, names),
            borrow_fees_paid=run_table(gives["borrow_fees_paid"], BORROW_FEES_PAID, names),
            late=run_table(gives["late"], LATE, names),
        )

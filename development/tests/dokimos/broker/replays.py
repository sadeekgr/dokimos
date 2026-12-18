from dataclasses import dataclass
from datetime import datetime, timezone

import polars as pl

from dokimos import _core
from dokimos.core.sessions import ALWAYS_OPEN
from dokimos.broker.account import BORROW_FEES_PAID, CHANGES_BY_EVENTS, INTEREST_PAID, fills_with_their_place_in_their_instant, where_the_account_does_not_balance
from dokimos.engine.run import AT_EACH_CLOSE, UNITS_HELD

MOMENT = pl.Datetime("ns", "UTC")
ONE_HOUR, ONE_MINUTE = 3_600_000_000_000, 60_000_000_000
NO_NUMBER = float("nan")
CENT = [(0.0, 0.01)]
EVERY_ORDER_TYPE = ["market", "limit", "stop"]
IN_THE_REGULAR_SESSION = {"regular": EVERY_ORDER_TYPE}
WHERE_IT_IS_ALWAYS_OPEN = {ALWAYS_OPEN: EVERY_ORDER_TYPE}
BEFORE_A_MOMENT = "before a moment"
AFTER_ITS_START = {"after_its_start": 0, "after_its_end": None, "at_each": None}
AFTER_ITS_END = {"after_its_start": None, "after_its_end": 0, "at_each": None}
AS_ITS_SLOT_ENDS = {"after_its_end": 0, "at_the_end_of_its_days_hours": False}


def at(hour, minute=0, day=22):
    return pl.Series([datetime(2021, 11, day, hour, minute, tzinfo=timezone.utc)], dtype=MOMENT).dt.epoch("ns").item()


def moments(*nanoseconds):
    return pl.Series(nanoseconds, dtype=pl.Int64).cast(MOMENT)


def prices(*values):
    return pl.Series(values, dtype=pl.Float64)


SESSIONS = {
    "pre_market_start": [at(7), at(7, day=23)], "session_start": [at(8), at(8, day=23)], "session_end": [at(16), at(16, day=23)], "after_hours_end": [at(17), at(17, day=23)],
}


# An order opens a lot in `security`, or closes `lot`.
def core_order(
    security=0, *, lot=None, units=None, money=None, every_unit=False, limit=None, stop=None, order_type=None, settings=None, expires="when cancelled", after_bars=None, before=None,
    stop_loss=None, take_profit=None, fractions=False,
):
    if order_type is None:
        order_type, settings = ("limit", [("price", limit)]) if limit is not None else ("stop", [("price", stop)]) if stop is not None else ("market", [])
    return {
        "security": security if lot is None else None, "lot": lot, "units": units, "money": money, "every_unit": every_unit, "order_type": order_type, "settings": settings or [],
        "expires": expires, "after_bars": after_bars, "before": before, "stop_loss": stop_loss, "take_profit": take_profit, "fractions": fractions,
    }


def event(
    moment, security=0, *, units_for_each_held=1.0, cash_for_each_held=0.0, cash_known_from=0, unit_is_given_up=False, units_of_another=0.0, other=None,
    price_of_one_of_them=NO_NUMBER, price_known_from=0, account_cannot_take_it=False, cash_paid_on=None,
):
    return {
        "moment": moment, "security": security, "units_for_each_held": units_for_each_held, "cash_for_each_held": cash_for_each_held, "cash_known_from": cash_known_from,
        "unit_is_given_up": unit_is_given_up, "units_of_another": units_of_another, "other": other, "price_of_one_of_them": price_of_one_of_them,
        "price_known_from": price_known_from, "account_cannot_take_it": account_cannot_take_it, "cash_paid_on": cash_paid_on,
    }


def rows(table):
    return list(zip(*table.values()))


# Bars by the hour of one security, each (start, open, high, low, close): the first price known as the bar starts, the
# others as it ends.
def bars_by_the_hour(bars):
    columns = list(zip(*bars))
    return {
        "start": moments(*columns[0]), "end": None, "length": ONE_HOUR, "open": prices(*columns[1]), "high": prices(*columns[2]), "low": prices(*columns[3]),
        "close": prices(*columns[4]), "first_price_known": AFTER_ITS_START, "other_prices_known": AFTER_ITS_END, "of_each_security": [len(bars)],
    }


# Official prices of one security, each (moment it is made, price), known as it is made.
def official_prices(made):
    columns = list(zip(*made)) if made else [[], []]
    return {"made_at": moments(*columns[0]), "known": AFTER_ITS_END, "price": prices(*columns[1]), "of_each_security": [len(made)]}


# Finer bars by the minute of one security, each (open, high, low, close), from `start`.
def minutes_from(start, each_minute):
    columns = list(zip(*each_minute)) if each_minute else [[], [], [], []]
    starts = [start + minute * ONE_MINUTE for minute in range(len(each_minute))]
    return {
        "start": moments(*starts), "length": ONE_MINUTE, "open": prices(*columns[0]), "high": prices(*columns[1]), "low": prices(*columns[2]), "close": prices(*columns[3]),
        "of_each_security": [len(each_minute)],
    }


# Orders placed, and orders cancelled by their ids, at the moments named; asked at `also_at` too.
class Placer:
    def __init__(self, orders_at_each_moment, cancelled_at_each_moment=None, also_at=()):
        self.orders_at_each_moment, self.cancelled_at_each_moment = orders_at_each_moment, cancelled_at_each_moment or {}
        self.moments = sorted(set(self.orders_at_each_moment) | set(self.cancelled_at_each_moment) | set(also_at))

    def __call__(self, moment, shown, run):
        return self.orders_at_each_moment.get(moment, []), self.cancelled_at_each_moment.get(moment, [])


# The account as the run says it stands, each value under its name; of its fills, those made since the first
# `fills_seen_before` of them.
def account_as_it_stands(run, fills_seen_before=0):
    fills = {column: values[fills_seen_before:] for column, values in run.fills().items()}
    return {
        "moment": run.now(), "cash": run.cash(), "receivable": run.receivable(), "prices": run.prices(), "lots": run.lots(), "fills": fills, "orders": run.orders(),
        "what it carries": run.what_it_carries(), "loans have cost": run.loans_have_cost(), "shorts have cost": run.shorts_have_cost(),
    }


# What a replay gives, each table as its rows; `shown`, what each decision was shown.
@dataclass(frozen=True)
class Replay:
    fills: list
    valued_at: list
    cash: list
    worth: list
    units_held: list
    endings: list
    handed_out_with_no_price: list
    cases_that_cannot_be_told: list
    cash_paid_with_no_pay_date: list
    interest_paid: list
    borrow_fees_paid: list
    late: list
    shown: list


# Each decision is asked `decide(moment, shown, run)`, and answers with its orders and the ids it cancels: `shown` is
# the account as it stands then, with the fills made since the decision before. A replay keeps the time rule and its
# account balances, or it says where not.
def replayed(run, decide, starting_cash):
    shown, fills_seen = [], 0
    while (moment := run.forward_to_the_next_decision()) is not None:
        seen = account_as_it_stands(run, fills_seen)
        fills_seen += len(seen["fills"]["order"])
        shown.append(seen)
        orders, cancelled = decide(moment, seen, run)
        run.decided(orders=orders, cancelled=cancelled)
    gives = run.replayed()
    assert not gives["time_rule_broken"]["moment"], rows(gives["time_rule_broken"])
    does_not_balance = where_the_account_does_not_balance(
        fills_with_their_place_in_their_instant(gives), pl.DataFrame(gives["changes_by_events"], schema=CHANGES_BY_EVENTS), pl.DataFrame(gives["interest_paid"], schema=INTEREST_PAID), pl.DataFrame(gives["borrow_fees_paid"], schema=BORROW_FEES_PAID),
        pl.DataFrame(gives["at_each_close"], schema=AT_EACH_CLOSE), pl.DataFrame(gives["units_held"], schema=UNITS_HELD), starting_cash,
    )
    assert does_not_balance.height == 0, does_not_balance
    at_each_close = gives["at_each_close"]
    return Replay(
        fills=rows(gives["fills"]), valued_at=at_each_close["moment"], cash=at_each_close["cash"], worth=at_each_close["worth"], units_held=rows(gives["units_held"]),
        endings=rows(gives["endings"]), handed_out_with_no_price=rows(gives["handed_out_with_no_price"]), cases_that_cannot_be_told=rows(gives["cases_that_cannot_be_told"]),
        cash_paid_with_no_pay_date=rows(gives["cash_paid_with_no_pay_date"]), interest_paid=rows(gives["interest_paid"]), borrow_fees_paid=rows(gives["borrow_fees_paid"]), late=rows(gives["late"]), shown=shown,
    )


# Each official price, unless stated, is a bar's close, made as the bar ends.
def replayed_on_hourly_bars(
    bars, decide, moments_of_decision, models=(), cash=10_000.0, sessions=SESSIONS, fills_in=IN_THE_REGULAR_SESSION, ticks=CENT, events=(), finer=None, cash_rate=(), official=None,
):
    official = [(bar[0] + ONE_HOUR, bar[4]) for bar in bars] if official is None else official
    run = _core.Run(
        bars=bars_by_the_hour(bars), official_prices=official_prices(official), finer=finer, slot_length=ONE_HOUR, deadline=AS_ITS_SLOT_ENDS, events=list(events),
        moments_of_decision=list(moments_of_decision), sessions=sessions, starting_cash=cash, fills_in=fills_in, ticks=list(ticks), models=list(models), cash_rate=list(cash_rate),
    )
    return replayed(run, decide, cash)

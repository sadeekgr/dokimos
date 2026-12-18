"""What the broker's tests hand the core and read back: one account replayed by the core, each piece by name."""

from datetime import datetime, timezone

import polars as pl

from dokimos import _core
from dokimos.broker.account import CHANGES_BY_EVENTS, FILLS, INTEREST_PAID, where_the_account_does_not_balance

MOMENT = pl.Datetime("ns", "UTC")
ONE_HOUR = 3_600_000_000_000
NO_NUMBER = float("nan")
CENT = [(0.0, 0.01)]
EVERY_ORDER_TYPE = ["market", "limit", "stop"]
IN_THE_REGULAR_SESSION = {"regular": EVERY_ORDER_TYPE}
BEFORE_A_MOMENT = "before a moment"


def at(hour, minute=0, day=22):
    return pl.Series([datetime(2021, 11, day, hour, minute, tzinfo=timezone.utc)], dtype=MOMENT).dt.epoch("ns").item()


def moments(*nanoseconds):
    return pl.Series(nanoseconds, dtype=pl.Int64).cast(MOMENT)


# A session runs from eight to four, with an hour before and after, on Monday the 22nd and Tuesday the 23rd.
SESSIONS = {
    "pre_market_start": [at(7), at(7, day=23)], "session_start": [at(8), at(8, day=23)], "session_end": [at(16), at(16, day=23)], "after_hours_end": [at(17), at(17, day=23)],
}


# An order as the core takes it: the units it trades or the money, or that it sells every unit held; its type, by the
# name of its way and the values of its parameters, written short as `limit=` or `stop=` with the price, and at the
# market where neither is given; how long it waits; its exits; and its number. Its security is the run's first unless
# named.
def core_order(
    security=0, *, units=None, money=None, sells_every_unit=False, limit=None, stop=None, order_type=None, parameters=None, expires="when cancelled", after_bars=None, before=None,
    stop_loss=None, take_profit=None, number=1,
):
    if order_type is None:
        order_type, parameters = ("limit", [("price", limit)]) if limit is not None else ("stop", [("price", stop)]) if stop is not None else ("market", [])
    return {
        "security": security, "units": units, "money": money, "sells_every_unit": sells_every_unit, "order_type": order_type, "parameters": parameters or [], "expires": expires,
        "after_bars": after_bars, "before": before, "stop_loss": stop_loss, "take_profit": take_profit, "number": number,
    }


# What an event gives the holder of one unit, as the core takes it: by default it changes nothing, is known at once, and
# states no pay date.
def event(
    moment, security=0, *, units_for_each_held=1.0, cash_for_each_held=0.0, cash_known_from=0, unit_is_given_up=False, units_of_another=0.0, other=None,
    price_of_one_of_them=NO_NUMBER, price_known_from=0, account_cannot_take_it=False, cash_paid_on=None,
):
    return {
        "moment": moment, "security": security, "units_for_each_held": units_for_each_held, "cash_for_each_held": cash_for_each_held, "cash_known_from": cash_known_from,
        "unit_is_given_up": unit_is_given_up, "units_of_another": units_of_another, "other": other, "price_of_one_of_them": price_of_one_of_them,
        "price_known_from": price_known_from, "account_cannot_take_it": account_cannot_take_it, "cash_paid_on": cash_paid_on,
    }


# The rows of one of the core's tables, each in the order of its columns.
def rows(table):
    return list(zip(*table.values()))


# What a replay gives, each table as rows: the fills; the moments the account was valued at, with its cash and its worth
# then; the units held; the orders that traded nothing; what was handed out with no price; the bars that could not
# tell; and the cash paid whose record states no pay date. Every replay of the broker's tests keeps the time rule, and
# its account balances with what it recorded, from the cash it started with.
def as_rows(gives, starting_cash):
    assert not gives["time_rule_broken"]["moment"], rows(gives["time_rule_broken"])
    does_not_balance = where_the_account_does_not_balance(
        pl.DataFrame(gives["fills"], schema=FILLS), pl.DataFrame(gives["changes_by_events"], schema=CHANGES_BY_EVENTS), pl.DataFrame(gives["interest_paid"], schema=INTEREST_PAID),
        pl.DataFrame(gives["at_each_close"], schema={"moment": pl.Int64, "cash": pl.Float64, "worth": pl.Float64}),
        pl.DataFrame(gives["units_held"], schema={"moment": pl.Int64, "security": pl.UInt32, "units": pl.Float64}), starting_cash,
    )
    assert does_not_balance.height == 0, does_not_balance
    at_each_close = gives["at_each_close"]
    return (
        rows(gives["fills"]), at_each_close["moment"], at_each_close["cash"], at_each_close["worth"], rows(gives["units_held"]), rows(gives["orders_that_traded_nothing"]),
        rows(gives["handed_out_with_no_price"]), rows(gives["cases_that_cannot_be_told"]), rows(gives["cash_paid_with_no_pay_date"]),
    )


# One security's bars by the hour, each (start, open, high, low, close), with an official price at each bar's end, the
# bar's close, unless the official prices are given, each (end, price); its orders placed by `decide`, a callable given
# the account by name at each of `moments_of_decision`; its cash earning each rate of `cash_rate` (from a moment on, a
# share a year). It gives what the replay gives, as rows, and last the interest paid on its cash.
def replayed_on_hourly_bars(
    bars, decide, moments_of_decision, ways=(), cash=10_000.0, sessions=SESSIONS, fills_in=IN_THE_REGULAR_SESSION, ticks=CENT, events=(), finer=None, cash_rate=(), official=None,
):
    opens, highs, lows, closes = [pl.Series([bar[place] for bar in bars], dtype=pl.Float64) for place in (1, 2, 3, 4)]
    official = [(bar[0] + ONE_HOUR, bar[4]) for bar in bars] if official is None else official
    ends = moments(*[end for end, price in official])
    gives = _core.account_replayed(
        bars={"start": moments(*[bar[0] for bar in bars]), "end": None, "length": ONE_HOUR, "open": opens, "high": highs, "low": lows, "close": closes, "of_each_security": [len(bars)]},
        official_prices={
            "end": ends, "known_from": ends, "known_step": 0, "price": pl.Series([price for end, price in official], dtype=pl.Float64), "of_each_security": [len(official)],
        },
        events=list(events), decisions=[], moments_of_decision=list(moments_of_decision), decide=decide, finer=finer, sessions=sessions, starting_cash=cash, fills_in=fills_in,
        ticks=list(ticks), ways=list(ways), cash_rate=list(cash_rate),
    )
    return (*as_rows(gives, cash), rows(gives["interest_paid"]))

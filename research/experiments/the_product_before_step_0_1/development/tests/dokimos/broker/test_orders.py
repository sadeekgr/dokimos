import dataclasses
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from dokimos.broker.profiles import BrokerProfile
from dokimos.data.declarations import Dataset, KnownTime, SeriesTable, dataset_declared_in
from dokimos.engine.run import AFTER_BARS, AT_THE_END_OF_THE_DAY, Order, Decided, DecidedInTheRun, account_replayed
from dokimos.information.context import ServedDataset
from dokimos.information.working_copy import WorkingCopy
from replays import BEFORE_A_MOMENT, IN_THE_REGULAR_SESSION, NO_NUMBER, SESSIONS, event, core_order, at, replayed_on_hourly_bars, rows

DATA = Path(__file__).resolve().parents[4] / "archive" / "data"
REFINED_SET = DATA / "refined" / "sp500"
CONFIGS = Path(__file__).resolve().parents[3] / "configs"
MOMENT = pl.Datetime("ns", "UTC")
ONE_MINUTE = 60_000_000_000
MARKET, LIMIT, STOP, STOP_LOSS, TAKE_PROFIT = "market", "limit", "stop", "stop loss", "take profit"
NOTHING, STOP_TAKEN, TARGET_TAKEN = "nothing", "the stop", "the target"
BY_FINER_BARS, BY_THE_RULE, BY_FINER_BARS_THEN_THE_RULE = "finer bars", "the rule", "finer bars, then the rule"
NO_COSTS = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)


# Orders placed at the moments given: each moment's orders, and the numbers of the orders cancelled then. It keeps the
# orders not yet filled, each a row with no number as None, and the worth of each holding it is shown; and the account
# it is shown: its cash, the units held, and each fill since the decision before, as (kind, units, moment).
class Placer:
    def __init__(self, orders_at_each_moment, cancelled_at_each_moment=None):
        self.orders_at_each_moment, self.cancelled_at_each_moment, self.seen, self.worth_seen = orders_at_each_moment, cancelled_at_each_moment or {}, [], []
        self.also_at, self.shown = (), []

    def __call__(self, *, moment, cash, receivable, units, worth_of_each_holding, fills_since_the_decision_before, orders_not_yet_filled):
        self.seen.append((moment, [tuple(None if value != value else value for value in order) for order in rows(orders_not_yet_filled)]))
        self.worth_seen.append(worth_of_each_holding)
        self.shown.append((cash, list(units), [(fill[6], fill[2], fill[0]) for fill in rows(fills_since_the_decision_before)]))
        return {"shares": {}, "orders": self.orders_at_each_moment.get(moment, []), "cancelled": self.cancelled_at_each_moment.get(moment, [])}


# The broker's ways a replay here is given: its costs, as (a fee for each order, for each unit, the least fee, a share of
# the trade, half the spread, the slippage of a market order and of a stop); its penetration; its rule for a bar that
# cannot tell; whole units or fractions; and its latency, in seconds.
def ways_with(costs, penetration, cautious, whole_units, latency=0.0):
    per_order, per_unit, least, share_of_the_trade, half_spread, market, stop = costs
    return [
        ("latency", "fixed", [("seconds", latency)]),
        ("units", "whole" if whole_units else "fractional", []),
        ("fees", "by_parts", [("per_order", per_order), ("per_unit", per_unit), ("least", least), ("share_of_the_trade", share_of_the_trade)]),
        ("spread", "fixed", [("half_spread", half_spread)]),
        ("slippage", "by_order_kind", [("market", market), ("stop", stop)]),
        ("penetration", "distance", [("price", penetration)]),
        ("resolver", "cautious" if cautious else "optimistic", []),
    ]


# One security's bars by the hour, each (start, open, high, low, close), and an official price at each bar's end, with
# the orders of a placer, decided at each moment it places or cancels at or is asked to look.
def replayed(
    bars, placer, finer=None, costs=NO_COSTS, penetration=0.0, cautious=True, cash=10_000.0, whole_units=False, fills_in=IN_THE_REGULAR_SESSION, given=(), latency=0.0, sessions=SESSIONS,
):
    moments_of_decision = sorted(set(placer.orders_at_each_moment) | set(placer.cancelled_at_each_moment) | set(placer.also_at))
    ways = ways_with(costs, penetration, cautious, whole_units, latency)
    return replayed_on_hourly_bars(bars, placer, moments_of_decision, ways, cash=cash, sessions=sessions, fills_in=fills_in, events=given, finer=finer)


def what_filled(result):
    return [(what, units, price, moment) for moment, security, units, price, decided_at, received_at, what, fee, shown, number, in_its_bar in result[0]]


def bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102():
    return Placer({at(7, 30): [core_order(limit=98.0, units=10.0, stop_loss=96.0, take_profit=102.0)]})


# §7.6's table: open 100; a buy limit at 98 placed before the bar; once it fills, a stop at 96 and a target at 102.
PLAN_S_TABLE = {
    "no entry": (99.0, 101.0, 100.0),
    "bought at 98, still held": (97.0, 101.0, 99.0),
    "bought at 98, stopped at 96": (95.0, 101.0, 97.0),
    "bought at 98, sold at 102": (97.0, 104.0, 103.0),
    "bought at 98; target unknown": (97.0, 103.0, 100.0),
    "bought at 98; stop or target": (95.0, 103.0, 100.0),
}


def test_the_plan_s_table_of_what_one_bar_tells_of_an_entry_and_its_two_exits():
    outcomes = {}
    for row, (low, high, close) in PLAN_S_TABLE.items():
        for cautious in (True, False):
            result = replayed([(at(8), 100.0, high, low, close)], bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), cautious=cautious)
            outcomes[row, cautious] = (what_filled(result), [case[2:] for case in result[7]])
    bought, as_the_bar_ends = (LIMIT, 10.0, 98.0, at(9)), at(9)
    stopped, sold_at_the_target = (STOP_LOSS, -10.0, 96.0, as_the_bar_ends), (TAKE_PROFIT, -10.0, 102.0, as_the_bar_ends)
    for cautious in (True, False):
        assert outcomes["no entry", cautious] == ([], [])
        assert outcomes["bought at 98, still held", cautious] == ([bought], [])
        assert outcomes["bought at 98, stopped at 96", cautious] == ([bought, stopped], [])
        assert outcomes["bought at 98, sold at 102", cautious] == ([bought, sold_at_the_target], [])
    target_or_nothing, stop_or_the_target = (True, False, True), (False, True, True)
    cautious_rule_takes_what_is_worth_less_at_the_close = (
        outcomes["bought at 98; target unknown", True] == ([bought], [(*target_or_nothing, NOTHING, BY_THE_RULE)])
        and outcomes["bought at 98; stop or target", True] == ([bought, stopped], [(*stop_or_the_target, STOP_TAKEN, BY_THE_RULE)])
    )
    optimistic_rule_what_is_worth_more = (
        outcomes["bought at 98; target unknown", False] == ([bought, sold_at_the_target], [(*target_or_nothing, TARGET_TAKEN, BY_THE_RULE)])
        and outcomes["bought at 98; stop or target", False] == ([bought, sold_at_the_target], [(*stop_or_the_target, TARGET_TAKEN, BY_THE_RULE)])
    )
    assert cautious_rule_takes_what_is_worth_less_at_the_close and optimistic_rule_what_is_worth_more


# Finer bars by the minute, each (open, high, low, close), from the start of the bar asked for.
class FinerBars:
    def __init__(self, each_minute):
        self.each_minute, self.asked = each_minute, []

    def __call__(self, *, security, start, end):
        self.asked.append((security, start, end))
        if not self.each_minute:
            return None
        starts = [start + minute * ONE_MINUTE for minute in range(len(self.each_minute))]
        return {"start": starts, "length": ONE_MINUTE, **{price: [prices[place] for prices in self.each_minute] for place, price in enumerate(("open", "high", "low", "close"))}}


def test_a_bar_that_cannot_tell_is_settled_by_its_finer_bars_then_by_the_rule():
    one_bar = [(at(8), 100.0, 103.0, 95.0, 100.0)]
    entry_then_the_target_then_a_fall = FinerBars([(100.0, 100.0, 98.0, 98.5), (98.5, 103.0, 98.5, 102.5), (102.5, 102.5, 95.0, 96.0), (96.0, 100.0, 96.0, 100.0)])
    settled = replayed(one_bar, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), finer=entry_then_the_target_then_a_fall)
    sold_at_the_target_its_minute_shows_and_recorded_as_the_hour_ends = (TAKE_PROFIT, -10.0, 102.0, at(9))
    assert what_filled(settled) == [(LIMIT, 10.0, 98.0, at(9)), sold_at_the_target_its_minute_shows_and_recorded_as_the_hour_ends] and entry_then_the_target_then_a_fall.asked == [(0, at(8), at(9))]
    assert [case[2:] for case in settled[7]] == [(False, True, True, TARGET_TAKEN, BY_FINER_BARS)]
    entry_and_both_exits_in_one_minute = FinerBars([(100.0, 103.0, 95.0, 100.0)])
    settled = replayed(one_bar, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), finer=entry_and_both_exits_in_one_minute)
    assert what_filled(settled)[1] == (STOP_LOSS, -10.0, 96.0, at(9)) and [case[5:] for case in settled[7]] == [(STOP_TAKEN, BY_FINER_BARS_THEN_THE_RULE)]
    neither_in_its_minutes = replayed(one_bar, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), finer=FinerBars([(100.0, 100.0, 98.0, 99.0), (99.0, 101.0, 97.0, 100.0)]))
    finer_bars_are_taken_as_they_are = what_filled(neither_in_its_minutes) == [(LIMIT, 10.0, 98.0, at(9))] and [case[5:] for case in neither_in_its_minutes[7]] == [(NOTHING, BY_FINER_BARS)]
    assert finer_bars_are_taken_as_they_are
    no_finer_bars = replayed(one_bar, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), finer=FinerBars([]))
    assert [case[5:] for case in no_finer_bars[7]] == [(STOP_TAKEN, BY_THE_RULE)]
    finer_bars_that_never_reach_the_entry = FinerBars([(100.0, 103.0, 99.0, 100.0)])
    left_to_the_rule = replayed(one_bar, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), finer=finer_bars_that_never_reach_the_entry)
    assert what_filled(left_to_the_rule)[1:] == [(STOP_LOSS, -10.0, 96.0, at(9))] and [case[2:] for case in left_to_the_rule[7]] == [(False, True, True, STOP_TAKEN, BY_THE_RULE)]
    held_then_both_reached_in_the_next_bar = [(at(8), 100.0, 101.0, 97.0, 99.0), (at(9), 99.0, 103.0, 95.0, 99.0)]
    target_first_in_its_minutes = FinerBars([(99.0, 103.0, 99.0, 102.0), (102.0, 102.0, 95.0, 99.0)])
    from_the_open_of_a_later_bar = replayed(held_then_both_reached_in_the_next_bar, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), finer=target_first_in_its_minutes)
    sold_at_the_target_of_its_first_minute_as_the_later_hour_ends = (TAKE_PROFIT, -10.0, 102.0, at(10))
    assert what_filled(from_the_open_of_a_later_bar)[1] == sold_at_the_target_of_its_first_minute_as_the_later_hour_ends and target_first_in_its_minutes.asked == [(0, at(9), at(10))]
    target_before_the_entry_counts_for_nothing = FinerBars([(100.0, 102.5, 99.0, 101.0), (101.0, 101.0, 97.0, 97.5), (97.5, 97.5, 95.0, 96.0)])
    found_again = replayed([(at(8), 100.0, 102.5, 95.0, 96.0)], bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), finer=target_before_the_entry_counts_for_nothing)
    assert what_filled(found_again)[1] == (STOP_LOSS, -10.0, 96.0, at(9)) and [case[5:] for case in found_again[7]] == [(STOP_TAKEN, BY_FINER_BARS)]
    from_the_minute_after_the_entry_the_whole_minute_counts = FinerBars([(100.0, 100.0, 98.0, 98.5), (98.5, 103.0, 98.5, 100.0), (100.0, 100.0, 95.0, 96.0)])
    reached_in_a_later_minute = replayed(one_bar, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), finer=from_the_minute_after_the_entry_the_whole_minute_counts)
    assert what_filled(reached_in_a_later_minute)[1] == (TAKE_PROFIT, -10.0, 102.0, at(9))
    target_in_the_entry_s_minute_may_come_before_it = FinerBars([(100.0, 102.5, 97.5, 98.5), (98.5, 98.5, 95.0, 96.0)])
    found_in_its_minute = replayed([(at(8), 100.0, 102.5, 95.0, 96.0)], bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), finer=target_in_the_entry_s_minute_may_come_before_it)
    assert what_filled(found_in_its_minute)[1] == (STOP_LOSS, -10.0, 96.0, at(9)) and [case[5:] for case in found_in_its_minute[7]] == [(STOP_TAKEN, BY_FINER_BARS_THEN_THE_RULE)]
    with pytest.raises(RuntimeError, match="no finer bars"):
        replayed(one_bar, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), finer=failing_to_hand_over_finer_bars)


def failing_to_hand_over_finer_bars(*, security, start, end):
    raise RuntimeError("no finer bars")


# Two hours that agree up to half past nine: in both the target is reached in the first minute after nine; in one the
# price falls to the stop at ten to ten. A decision at half past nine is shown the same in both.
def test_a_decision_inside_a_bar_is_shown_nothing_of_what_the_bar_does_after_it():
    bought_at_98_in_the_hour_from_eight = (at(8), 100.0, 101.0, 97.0, 99.0)
    then_the_target_and_at_ten_to_ten_the_stop = [bought_at_98_in_the_hour_from_eight, (at(9), 99.0, 103.0, 95.0, 99.0)]
    then_the_target_and_no_fall = [bought_at_98_in_the_hour_from_eight, (at(9), 99.0, 103.0, 98.0, 99.0)]
    minutes_of_the_first = FinerBars([(99.0, 103.0, 99.0, 102.0)] + [(102.0, 102.0, 99.0, 100.0)] * 49 + [(100.0, 100.0, 95.0, 96.0)] + [(96.0, 99.0, 96.0, 99.0)] * 9)
    shown, waiting, filled = [], [], []
    for bars in (then_the_target_and_at_ten_to_ten_the_stop, then_the_target_and_no_fall):
        placer = bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102()
        placer.also_at = (at(9, 30),)
        filled.append(what_filled(replayed(bars, placer, finer=minutes_of_the_first)))
        shown.append(placer.shown[-1])
        waiting.append(placer.seen[-1])
    assert minutes_of_the_first.asked == [(0, at(9), at(10))]
    held_with_its_exits_waiting = (10_000.0 - 980.0, [10.0], [(LIMIT, 10.0, at(9))])
    assert shown == [held_with_its_exits_waiting] * 2 and waiting[0] == waiting[1] and len(waiting[0][1]) == 2
    assert filled == [[(LIMIT, 10.0, 98.0, at(9)), (TAKE_PROFIT, -10.0, 102.0, at(10))]] * 2


BAR, NEXT_BAR = (at(8), 100.0, 104.0, 96.0, 101.0), (at(9), 101.0, 102.0, 99.0, 100.0)


def fills_of(orders, bars=(BAR, NEXT_BAR), decided_at=at(7, 30), **settings):
    return what_filled(replayed(list(bars), Placer({decided_at: orders}), **settings))


def test_a_limit_or_a_stop_fills_at_a_gapped_open_or_at_its_price_and_only_on_the_close_where_it_arrives_inside_a_bar():
    next_bar = NEXT_BAR
    assert fills_of([core_order(limit=101.0, units=1.0)]) == [(LIMIT, 1.0, 100.0, at(8))]
    assert fills_of([core_order(limit=97.0, units=1.0)]) == [(LIMIT, 1.0, 97.0, at(9))]
    assert fills_of([core_order(stop=99.0, units=1.0)]) == [(STOP, 1.0, 100.0, at(8))]
    assert fills_of([core_order(stop=103.0, units=1.0)]) == [(STOP, 1.0, 103.0, at(9))]
    assert fills_of([core_order(limit=95.0, units=1.0)]) == []
    received_inside_the_bar_only_its_close_counts = fills_of([core_order(limit=101.0, units=1.0)], decided_at=at(8, 30)) == [(LIMIT, 1.0, 101.0, at(9))]
    assert received_inside_the_bar_only_its_close_counts
    assert fills_of([core_order(limit=100.5, units=1.0)], decided_at=at(8, 30)) == [(LIMIT, 1.0, 100.5, at(10))]
    touch_does_not_fill_where_the_limit_must_be_gone_through = fills_of([core_order(limit=96.0, units=1.0)], penetration=0.25) == []
    assert touch_does_not_fill_where_the_limit_must_be_gone_through and fills_of([core_order(limit=96.25, units=1.0)], penetration=0.25) == [(LIMIT, 1.0, 96.25, at(9))]
    waits_one_bar = core_order(limit=99.5, units=1.0, expires=AFTER_BARS, after_bars=1)
    assert fills_of([waits_one_bar], bars=[(at(8), 100.0, 104.0, 99.8, 101.0), next_bar]) == [] and fills_of([waits_one_bar]) == [(LIMIT, 1.0, 99.5, at(9))]
    for_the_bars_that_start_before_nine = core_order(limit=99.5, units=1.0, expires=BEFORE_A_MOMENT, before=at(9))
    assert fills_of([for_the_bars_that_start_before_nine], bars=[(at(8), 100.0, 104.0, 99.8, 101.0), next_bar]) == []
    before_ten = core_order(limit=99.5, units=1.0, expires=BEFORE_A_MOMENT, before=at(10))
    assert fills_of([before_ten], bars=[(at(8), 100.0, 104.0, 99.8, 101.0), next_bar]) == [(LIMIT, 1.0, 99.5, at(10))]
    no_more_than_the_cash_buys = fills_of([core_order(units=20.0)], cash=1000.0)
    assert no_more_than_the_cash_buys == [(MARKET, 10.0, 100.0, at(8))]
    exits_sell_what_their_order_bought = fills_of([
        core_order(units=5.0), core_order(limit=98.0, units=10.0, stop_loss=97.0, number=2),
    ])
    assert exits_sell_what_their_order_bought == [(MARKET, 5.0, 100.0, at(8)), (LIMIT, 10.0, 98.0, at(9)), (STOP_LOSS, -10.0, 97.0, at(9))]
    sale_sells_what_is_held = fills_of([core_order(units=2.0), core_order(limit=103.0, units=-5.0, number=2)])
    assert sale_sells_what_is_held == [(MARKET, 2.0, 100.0, at(8)), (LIMIT, -2.0, 103.0, at(9))]
    only_the_session_types_its_kind_fills_in = fills_of([core_order(limit=101.0, units=1.0)], fills_in={"regular": ["market", "stop"]})
    assert only_the_session_types_its_kind_fills_in == []
    stop_fires_where_the_entry_is_at_or_below_it = fills_of([core_order(limit=98.0, units=1.0, stop_loss=99.0)])
    assert stop_fires_where_the_entry_is_at_or_below_it == [(LIMIT, 1.0, 98.0, at(9)), (STOP_LOSS, -1.0, 98.0, at(9))]
    assert fills_of([core_order(limit=98.0, units=1.0, stop_loss=98.0)])[1] == (STOP_LOSS, -1.0, 98.0, at(9))


def test_exits_after_an_entry_at_a_stop_a_close_and_an_open_and_exits_that_gap():
    entered_by_a_buy_stop_at_102 = [(at(8), 100.0, 104.0, 99.5, 103.0)]
    target_surely_comes_after_the_entry = replayed(entered_by_a_buy_stop_at_102, Placer({at(7, 30): [core_order(stop=102.0, units=10.0, stop_loss=99.0, take_profit=102.5)]}))
    assert what_filled(target_surely_comes_after_the_entry) == [(STOP, 10.0, 102.0, at(9)), (TAKE_PROFIT, -10.0, 102.5, at(9))] and target_surely_comes_after_the_entry[7] == []
    stop_perhaps_after_it = replayed([(at(8), 100.0, 104.0, 97.0, 103.0)], Placer({at(7, 30): [core_order(stop=102.0, units=10.0, stop_loss=98.0, take_profit=110.0)]}))
    cautious_rule_takes_the_stop_over_holding_at_a_higher_close = what_filled(stop_perhaps_after_it)[1] == (STOP_LOSS, -10.0, 98.0, at(9))
    assert cautious_rule_takes_the_stop_over_holding_at_a_higher_close and [case[2:] for case in stop_perhaps_after_it[7]] == [(True, True, False, STOP_TAKEN, BY_THE_RULE)]
    from_102_the_price_falls_to_a_close_of_99 = replayed([(at(8), 100.0, 104.0, 97.0, 99.0)], Placer({at(7, 30): [core_order(stop=102.0, units=10.0, stop_loss=100.0, take_profit=110.0)]}))
    stop_between_the_entry_and_the_close_is_surely_reached = what_filled(from_102_the_price_falls_to_a_close_of_99)[1] == (STOP_LOSS, -10.0, 100.0, at(9))
    assert stop_between_the_entry_and_the_close_is_surely_reached and from_102_the_price_falls_to_a_close_of_99[7] == []
    with_only_a_target = replayed([(at(8), 100.0, 102.0, 99.0, 101.5)], Placer({at(7, 30): [core_order(units=10.0, take_profit=101.0)]}))
    assert what_filled(with_only_a_target) == [(MARKET, 10.0, 100.0, at(8)), (TAKE_PROFIT, -10.0, 101.0, at(9))]
    where_no_stop_fills = replayed([(at(8), 100.0, 101.0, 95.0, 97.0)], bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), fills_in={"regular": ["market", "limit"]})
    assert what_filled(where_no_stop_fills) == [(LIMIT, 10.0, 98.0, at(9))]
    bought_at_the_close_its_exits_wait_for_the_next_bar = what_filled(replayed([BAR, NEXT_BAR], Placer({at(8, 30): [core_order(units=10.0, stop_loss=97.0)]})))
    assert bought_at_the_close_its_exits_wait_for_the_next_bar == [(MARKET, 10.0, 101.0, at(9))]
    held_into_a_bar_that_opens_above_the_target = [(at(8), 100.0, 101.0, 97.0, 99.0), (at(9), 103.0, 104.0, 102.5, 103.5)]
    at_its_open = what_filled(replayed(held_into_a_bar_that_opens_above_the_target, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102()))
    assert at_its_open == [(LIMIT, 10.0, 98.0, at(9)), (TAKE_PROFIT, -10.0, 103.0, at(9))]
    held_into_a_bar_that_opens_below_the_stop = [(at(8), 100.0, 101.0, 97.0, 99.0), (at(9), 95.0, 96.5, 94.0, 96.0)]
    assert what_filled(replayed(held_into_a_bar_that_opens_below_the_stop, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102()))[1] == (STOP_LOSS, -10.0, 95.0, at(9))
    target_that_must_be_gone_through = replayed([(at(8), 100.0, 102.0, 97.0, 101.0)], bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), penetration=0.25)
    assert what_filled(target_that_must_be_gone_through) == [(LIMIT, 10.0, 98.0, at(9))] and target_that_must_be_gone_through[7] == []


# A split of four for one as Tuesday starts.
SPLIT_AS_TUESDAY_STARTS = event(at(6, day=23), units_for_each_held=4.0, cash_known_from=at(6, day=23), price_known_from=at(6, day=23))
MONDAY_AND_TUESDAY = [(at(8), 100.0, 101.0, 99.0, 100.0), (at(8, day=23), 25.0, 26.0, 24.0, 25.0)]


def seen_at_noon_each_day(placer):
    placer.also_at = (at(12), at(12, day=23))
    return placer


def test_orders_waiting_as_the_units_change_are_cancelled_and_so_are_the_exits_of_a_position_held():
    limit_order = [core_order(limit=98.0, units=10.0)]
    assert what_filled(replayed(MONDAY_AND_TUESDAY, seen_at_noon_each_day(Placer({at(7, 30): limit_order})))) == [(LIMIT, 10.0, 25.0, at(8, day=23))]
    placer = seen_at_noon_each_day(Placer({at(7, 30): limit_order}))
    split = replayed(MONDAY_AND_TUESDAY, placer, given=[SPLIT_AS_TUESDAY_STARTS])
    limit_waits_on_monday_and_is_gone_on_tuesday = [len(orders) for moment, orders in placer.seen] == [0, 1, 0]
    assert limit_waits_on_monday_and_is_gone_on_tuesday and what_filled(split) == [] and split[5] == [(at(7, 30), 0)]
    bracket_order = [core_order(units=10.0, stop_loss=96.0, take_profit=104.0)]
    unsplit = what_filled(replayed(MONDAY_AND_TUESDAY, seen_at_noon_each_day(Placer({at(7, 30): bracket_order}))))
    assert unsplit == [(MARKET, 10.0, 100.0, at(8)), (STOP_LOSS, -10.0, 25.0, at(8, day=23))]
    placer = seen_at_noon_each_day(Placer({at(7, 30): bracket_order}))
    split = replayed(MONDAY_AND_TUESDAY, placer, given=[SPLIT_AS_TUESDAY_STARTS])
    its_exits_wait_on_monday_and_are_gone_on_tuesday = [len(orders) for moment, orders in placer.seen] == [0, 2, 0]
    assert its_exits_wait_on_monday_and_are_gone_on_tuesday and what_filled(split) == [(MARKET, 10.0, 100.0, at(8))] and split[4][-1][2] == 40.0
    placed_as_the_split_takes_effect_it_is_not_cancelled = replayed(MONDAY_AND_TUESDAY, Placer({at(6, day=23): limit_order}), given=[SPLIT_AS_TUESDAY_STARTS])
    assert what_filled(placed_as_the_split_takes_effect_it_is_not_cancelled) == [(LIMIT, 10.0, 25.0, at(8, day=23))]
    until_tuesday_evening = [core_order(limit=98.0, units=10.0, expires=BEFORE_A_MOMENT, before=at(17, day=23))]
    assert what_filled(replayed(MONDAY_AND_TUESDAY, Placer({at(7, 30): until_tuesday_evening}), given=[SPLIT_AS_TUESDAY_STARTS])) == []
    unit_given_up_for_30 = event(at(6, day=23), cash_for_each_held=30.0, cash_known_from=at(6, day=23), unit_is_given_up=True, price_known_from=at(6, day=23))
    assert what_filled(replayed(MONDAY_AND_TUESDAY, Placer({at(7, 30): limit_order}), given=[unit_given_up_for_30])) == []
    split_in_two_at_nine_on_monday = [(at(8), 100.0, 101.0, 99.0, 100.0), (at(9), 50.0, 50.5, 49.5, 50.0)]
    two_splits_given_the_later_first = [
        event(at(9, day=23), units_for_each_held=2.0, cash_known_from=at(9, day=23), price_known_from=at(9, day=23)),
        event(at(9), units_for_each_held=2.0, cash_known_from=at(9), price_known_from=at(9)),
    ]
    assert what_filled(replayed(split_in_two_at_nine_on_monday, Placer({at(7, 30): limit_order}), given=two_splits_given_the_later_first)) == []


# Sessions whose hours after the close run until the next day's hours before the open, as in a market open round the
# clock: Monday's evening ends at seven on Tuesday morning, as Tuesday's day starts.
SESSIONS_THAT_TOUCH = {**SESSIONS, "after_hours_end": [at(7, day=23), at(7, day=24)]}
ROUND_THE_CLOCK = {"regular": ["market", "limit", "stop"], "after-hours": ["market", "limit", "stop"]}


def test_what_ends_at_a_moment_comes_before_what_starts_at_it():
    split_as_tuesday_starts = event(at(7, day=23), units_for_each_held=4.0, cash_known_from=at(7, day=23), price_known_from=at(7, day=23))
    monday_s_last_hour_then_tuesday_s_first = [(at(6, day=23), 100.0, 100.5, 99.5, 100.0), (at(7, day=23), 25.0, 25.2, 24.8, 25.0)]
    bought_inside_monday_s_last_hour = Placer({at(6, 30, day=23): [core_order(units=10.0)]})
    result = replayed(monday_s_last_hour_then_tuesday_s_first, bought_inside_monday_s_last_hour, fills_in=ROUND_THE_CLOCK, sessions=SESSIONS_THAT_TOUCH, given=[split_as_tuesday_starts])
    bought_at_its_close_then_split = what_filled(result) == [(MARKET, 10.0, 100.0, at(7, day=23))] and result[4][-1][2] == 40.0
    assert bought_at_its_close_then_split and result[3][-1] == 10_000.0 - 1_000.0 + 40.0 * 25.0


# An order's type is checked as the order is made, so an order cannot be changed once made.
def test_an_order_cannot_be_changed_once_made():
    order = Order(security=FUND, units=1.0, order_type={"limit": {"price": 370.0}})
    with pytest.raises(dataclasses.FrozenInstanceError):
        order.order_type = {"stop": {"price": 380.0}}


def test_the_core_refuses_an_order_it_cannot_read():
    for order, refusal in (
        (core_order(units=1.0, order_type="trailing"), "order_type has no way trailing: its ways are market, limit and stop"),
        (core_order(units=1.0, order_type="limit"), "order_type limit needs its price"),
        (core_order(units=1.0, order_type="limit", parameters=[("price", 98.0), ("offset", 1.0)]), "order_type limit has no parameter offset: its parameters are price"),
        (core_order(units=1.0, stop_loss=-1.0), "an order's stop-loss, an order of the type stop: order_type stop: price is -1, and must be a number of 0 or more"),
        (core_order(units=None), "an order states the units it trades, the money, or that it sells every unit held: one of them"),
        (core_order(units=1.0, money=100.0), "an order states the units it trades, the money, or that it sells every unit held: one of them"),
        (core_order(units=1.0, expires="tomorrow"), 'an order expires "when cancelled", "at the end of the day", "after bars" with after_bars, or "before a moment" with before; not "tomorrow"'),
        (core_order(units=1.0, expires=AFTER_BARS), 'an order expires "when cancelled"'),
        (core_order(limit=98.0, units=1.0, expires=AFTER_BARS, after_bars=0), "an order waits for one bar or more, not 0"),
        (core_order(limit=105.0, units=-1.0, stop_loss=96.0), "an order that sells has no exits: selling short is not built"),
    ):
        with pytest.raises(ValueError, match=re.escape(refusal)):
            replayed([BAR], Placer({at(7, 30): [order]}))


def test_at_one_instant_sales_fill_first_and_a_sale_that_needs_units_bought_then_waits_for_those_purchases():
    all_the_cash_and_a_limit_below = Placer({at(7, 30): [
        core_order(units=10.0, stop_loss=96.0), core_order(limit=95.5, money=950.0, number=2),
    ]})
    opens_below_the_stop_and_the_limit = [(at(8), 100.0, 101.0, 99.0, 100.0), (at(9), 95.0, 96.0, 94.0, 95.0)]
    both_at_the_open = what_filled(replayed(opens_below_the_stop_and_the_limit, all_the_cash_and_a_limit_below, cash=1000.0))
    assert both_at_the_open == [(MARKET, 10.0, 100.0, at(8)), (STOP_LOSS, -10.0, 95.0, at(9)), (LIMIT, 10.0, 95.0, at(9))]
    one_hour = [(at(8), 100.0, 101.0, 99.0, 100.0)]
    bought_and_sold = [(MARKET, 10.0, 100.0, at(8)), (MARKET, -10.0, 100.0, at(8))]
    nothing_held_ten_sold_and_ten_bought_at_one_open = what_filled(replayed(one_hour, Placer({at(7, 30): [core_order(units=-10.0, number=1), core_order(units=10.0, number=2)]})))
    every_unit_sold_as_ten_are_bought = what_filled(replayed(one_hour, Placer({at(7, 30): [core_order(sells_every_unit=True, number=1), core_order(units=10.0, number=2)]})))
    assert nothing_held_ten_sold_and_ten_bought_at_one_open == bought_and_sold and every_unit_sold_as_ten_are_bought == bought_and_sold


def test_a_strategy_sees_its_orders_and_their_exits_waiting_and_can_cancel_them():
    held_then_stopped_in_the_next_bar = [(at(8), 100.0, 101.0, 97.0, 99.0), (at(9), 99.0, 100.0, 95.0, 96.0)]
    placer = bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102()
    placer.also_at = (at(8, 30), at(9, 30), at(10, 30))
    result = replayed(held_then_stopped_in_the_next_bar, placer)
    entry_waits = [(1, at(7, 30), 0, LIMIT, 98.0, None, 10.0, False)]
    then_its_two_exits = [(1, at(7, 30), 0, STOP_LOSS, 96.0, None, -10.0, False), (1, at(7, 30), 0, TAKE_PROFIT, 102.0, None, -10.0, False)]
    assert placer.seen == [(at(7, 30), []), (at(8, 30), entry_waits), (at(9, 30), then_its_two_exits), (at(10, 30), [])]
    assert what_filled(result) == [(LIMIT, 10.0, 98.0, at(9)), (STOP_LOSS, -10.0, 96.0, at(10))]
    cancelling = bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102()
    cancelling.cancelled_at_each_moment = {at(9): [1]}
    cancelling.also_at = (at(10, 30),)
    cancelled = replayed(held_then_stopped_in_the_next_bar, cancelling)
    its_exits_are_cancelled_with_it_as_the_next_bar_starts = what_filled(cancelled) == [(LIMIT, 10.0, 98.0, at(9))] and cancelling.seen[-1] == (at(10, 30), [])
    assert its_exits_are_cancelled_with_it_as_the_next_bar_starts
    too_late = bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102()
    too_late.cancelled_at_each_moment = {at(9, 30): [1]}
    a_cancel_inside_the_bar_the_stop_is_reached_in_does_not_undo_it = what_filled(replayed(held_then_stopped_in_the_next_bar, too_late)) == [(LIMIT, 10.0, 98.0, at(9)), (STOP_LOSS, -10.0, 96.0, at(10))]
    assert a_cancel_inside_the_bar_the_stop_is_reached_in_does_not_undo_it
    before_it_fills = bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102()
    before_it_fills.cancelled_at_each_moment = {at(7, 45): [1]}
    assert what_filled(replayed(held_then_stopped_in_the_next_bar, before_it_fills)) == []
    lapsed = Placer({at(7, 30): [core_order(limit=50.0, units=1.0, expires=AFTER_BARS, after_bars=1)]})
    lapsed.also_at = (at(8, 30), at(9, 30))
    traded_nothing = replayed(held_then_stopped_in_the_next_bar, lapsed)[5]
    order_that_lapses_is_listed_and_seen_until_it_lapses = [seen for moment, seen in lapsed.seen] == [[], [(1, at(7, 30), 0, LIMIT, 50.0, None, 1.0, False)], []]
    assert order_that_lapses_is_listed_and_seen_until_it_lapses and traded_nothing == [(at(7, 30), 0)]


# What a limit to buy ten units at 97, placed at half past seven and cancelled at the moment given, fills on hourly
# bars under a latency in seconds, and the orders that traded nothing.
def limit_at_97_cancelled_at(moment, bars, latency=0.0):
    result = replayed(bars, Placer({at(7, 30): [core_order(limit=97.0, units=10.0)]}, {moment: [1]}), latency=latency)
    return what_filled(result), result[5]


def test_a_cancel_reaches_the_broker_as_an_order_does_and_a_bar_under_way_keeps_what_it_did():
    reaches_97_from_eight = [(at(8), 100.0, 101.0, 95.0, 99.0), (at(9), 99.0, 100.0, 98.0, 99.0)]
    filled_at_97, cancelled = ([(LIMIT, 10.0, 97.0, at(9))], []), ([], [(at(7, 30), 0)])
    assert limit_at_97_cancelled_at(at(8, 59), reaches_97_from_eight) == filled_at_97
    assert limit_at_97_cancelled_at(at(8), reaches_97_from_eight) == cancelled and limit_at_97_cancelled_at(at(7, 58), reaches_97_from_eight) == cancelled
    five_minutes = 300.0
    reaching_the_broker_inside_the_hour_it_fills_in = limit_at_97_cancelled_at(at(7, 58), reaches_97_from_eight, latency=five_minutes)
    assert reaching_the_broker_inside_the_hour_it_fills_in == filled_at_97
    reaches_97_from_nine = [(at(8), 100.0, 101.0, 98.0, 99.0), (at(9), 99.0, 100.0, 95.0, 99.0)]
    acting_as_the_hour_it_reached_the_broker_in_ends = limit_at_97_cancelled_at(at(8, 30), reaches_97_from_nine)
    assert acting_as_the_hour_it_reached_the_broker_in_ends == cancelled


def test_costs_are_paid_on_each_fill_half_the_spread_and_the_slippage_only_where_an_order_trades_at_the_market():
    bar, next_bar = (at(8), 100.0, 104.0, 96.0, 101.0), (at(9), 101.0, 102.0, 98.0, 100.0)
    costs = (0.0, 0.01, 1.0, 0.0, 0.001, 0.001, 0.002)
    all_the_cash = Placer({at(7, 30): [core_order(money=1000.0)]})
    fills, valued_at, cash, *rest = replayed([bar], all_the_cash, costs=costs, cash=1000.0)
    moment, security, units, price, decided_at, received_at, what, fee, shown, number, in_its_bar = fills[0]
    paid = 100.0 * (1.0 + (0.001 + 0.001))
    bought_at_the_open_moved_by_half_the_spread_and_the_slippage = (price, shown) == (paid, 100.0)
    least_fee_paid_from_the_sum = fee == 1.0 and abs(units - (1000.0 - 1.0) / paid) < 1e-12 and cash == [0.0]
    assert bought_at_the_open_moved_by_half_the_spread_and_the_slippage and least_fee_paid_from_the_sum
    fills, valued_at, cash, *rest = replayed([bar], all_the_cash, costs=costs, cash=1000.0, whole_units=True)
    assert fills[0][2] == 9.0 and fills[0][7] == 1.0 and abs(cash[0] - (1000.0 - 9.0 * paid - 1.0)) < 1e-9
    fee_per_unit_above_the_least = (0.0, 0.01, 1.0, 0.0, 0.0, 0.0, 0.0)
    fills = replayed([bar], Placer({at(7, 30): [core_order(units=500.0)]}), costs=fee_per_unit_above_the_least, cash=100_000.0)[0]
    assert fills[0][7] == 5.0
    fee_for_each_order_and_a_share_of_the_trade = (2.0, 0.0, 0.0, 0.001, 0.0, 0.0, 0.0)
    fills = replayed([bar], Placer({at(7, 30): [core_order(units=10.0)]}), costs=fee_for_each_order_and_a_share_of_the_trade)[0]
    assert fills[0][7] == 2.0 + 0.001 * 10.0 * 100.0
    fills, valued_at, cash, *rest = replayed([bar], all_the_cash, costs=fee_for_each_order_and_a_share_of_the_trade, cash=1000.0)
    assert fills[0][2] == (1000.0 - 2.0) / (100.0 + 0.0 + 0.001 * 100.0) and cash == [0.0]
    fee_above_what_the_target_gains = (25.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    target_unknown = replayed([(at(8), 100.0, 103.0, 97.0, 100.0)], bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), costs=fee_above_what_the_target_gains)
    sold_at_102_less_its_fee_is_worth_less_than_held_at_a_close_of_100 = [case[5] for case in target_unknown[7]] == [TARGET_TAKEN]
    assert sold_at_102_less_its_fee_is_worth_less_than_held_at_a_close_of_100
    fills, valued_at, cash, *rest = replayed([bar], Placer({at(7, 30): [core_order(money=100_000.0)]}), costs=fee_per_unit_above_the_least, cash=100_000.0)
    sum_buys_the_units_whose_price_and_fee_make_it = fills[0][2] == 100_000.0 / 100.01 and fills[0][7] == 0.01 * (100_000.0 / 100.01) and cash == [0.0]
    assert sum_buys_the_units_whose_price_and_fee_make_it
    bracket = Placer({at(7, 30): [core_order(units=10.0, stop_loss=99.0, take_profit=103.0)]})
    stopped = replayed([bar, next_bar], bracket, costs=costs, cash=10_000.0)
    exit_fill = stopped[0][1]
    cautious_takes_the_stop = exit_fill[6] == STOP_LOSS
    entry_fill = stopped[0][0]
    sale_s_fee_is_paid_from_its_proceeds = abs(stopped[2][-1] - (10_000.0 - 10.0 * entry_fill[3] - 1.0 + 10.0 * exit_fill[3] - 1.0)) < 1e-9
    assert sale_s_fee_is_paid_from_its_proceeds
    stop_pays_half_the_spread_and_its_slippage = exit_fill[3] == 99.0 * (1.0 - (0.001 + 0.002)) and exit_fill[8] == 99.0 and exit_fill[7] == 1.0
    assert cautious_takes_the_stop and stop_pays_half_the_spread_and_its_slippage
    target = replayed([bar, next_bar], bracket, costs=costs, cash=10_000.0, cautious=False)[0][1]
    limit_pays_neither = target[6] == TAKE_PROFIT and target[3] == 103.0 == target[8] and target[7] == 1.0
    assert limit_pays_neither
    seeing_its_worth = Placer({at(7, 30): [core_order(units=10.0)]})
    seeing_its_worth.also_at = (at(8, 30),)
    replayed([bar], seeing_its_worth, costs=costs)
    before_its_close_a_holding_is_worth_its_units_at_the_price_shown_at_its_fill = seeing_its_worth.worth_seen[-1] == [10.0 * 100.0]
    assert before_its_close_a_holding_is_worth_its_units_at_the_price_shown_at_its_fill


# One unit bought at 100 at eight and sold for half a dollar at nine, each with the least fee of a dollar, from the cash
# given: the fills, the cash at each official close, and the orders that traded nothing.
def one_unit_bought_at_100_and_sold_for_half_a_dollar(cash):
    placer = Placer({at(7, 30): [core_order(units=1.0)], at(9): [core_order(units=-1.0, number=2)]})
    result = replayed([(at(8), 100.0, 100.0, 100.0, 100.0), (at(9), 0.5, 0.5, 0.5, 0.5)], placer, costs=(0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0), cash=cash)
    return what_filled(result), result[2], result[5]


def test_no_fill_leaves_the_cash_below_nought():
    bought = (MARKET, 1.0, 100.0, at(8))
    fee_more_than_the_sale_and_the_cash_pay = one_unit_bought_at_100_and_sold_for_half_a_dollar(101.0)
    assert fee_more_than_the_sale_and_the_cash_pay == ([bought], [0.0, 0.0], [(at(9), 0)])
    paid_to_the_last_cent = one_unit_bought_at_100_and_sold_for_half_a_dollar(101.5)
    assert paid_to_the_last_cent == ([bought, (MARKET, -1.0, 0.5, at(9))], [0.5, 0.0], [])


def in_new_york(*moment):
    return datetime(*moment, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)


FUND, NVIDIA = "US:SPY@2021-01-04", "US:NVDA@2021-01-04"
WHOLE_UNITS = BrokerProfile(name="whole_units", fills_in={"regular": ["market", "limit", "stop"]}, ways={"penetration": {"distance": {"price": 0.0}}})


@pytest.fixture(scope="module")
def real_set():
    if not (REFINED_SET / "sessions.parquet").exists():
        pytest.skip(f"the refined set is not on this machine: {REFINED_SET}")
    with WorkingCopy(DATA) as working_copy:
        yield ServedDataset(dataset_declared_in(CONFIGS / "datasets" / "sp500.json"), REFINED_SET, working_copy)


# One share of the fund each day, with a limit at 99% of its last close known at 16:15 New York time, waiting for one
# bar.
def share_a_day_at_a_hundredth_below_its_last_close(context):
    close = context.bars("1day", values=("close",), subjects=[FUND], lookback=1)["close"][-1]
    return Decided(orders=(Order(security=FUND, units=1.0, order_type={"limit": {"price": round(close * 0.99, 2)}}, expires=AFTER_BARS, after_bars=1),))


# A limit must be gone through by a dollar under this profile.
DOLLAR_THROUGH = BrokerProfile(name="dollar_through", fills_in={"regular": ["market", "limit", "stop"]}, ways={"penetration": {"distance": {"price": 1.0}}})


# The value of each parameter of each concept, as a profile has them in full.
def values_of(profile):
    return {concept: dict(values) for concept, way, values in profile.ways_in_full()}


# How far, in price, a limit at a price must be gone through under a profile: its distance, or its count of the
# set's ticks, a cent from a dollar up and a hundredth of a cent below.
def penetration_of(profile, price):
    penetration = values_of(profile)["penetration"]
    return penetration["price"] if "price" in penetration else penetration["count"] * (0.01 if price >= 1.0 else 0.0001)


ONE_TICK = BrokerProfile(name="one_tick", fills_in={"regular": ["market", "limit", "stop"]}, ways={"units": "whole"})


def test_on_the_real_set_a_limit_a_day_fills_where_plain_python_says_it_does(real_set):
    days_of_2021 = [day for day in real_set.days if day.year == 2021]
    at_16_15 = [in_new_york(day.year, day.month, day.day, 16, 15) for day in days_of_2021]
    sessions = pl.read_parquet(REFINED_SET / "sessions.parquet").select("day", pl.col("after_hours_end").dt.epoch("ns"))
    bars = pl.read_parquet(REFINED_SET / "bars_1day" / "year=2021.parquet").filter(pl.col("security") == FUND).sort("day").join(sessions, on="day")
    bars = bars.with_columns(pl.coalesce(pl.col("close_known_at").dt.epoch("ns"), "after_hours_end").alias("known"))
    days, opens, lows, closes, known = (bars[column].to_list() for column in ("day", "open", "low", "close", "known"))
    fills_of_each = []
    for profile in (WHOLE_UNITS, DOLLAR_THROUGH, ONE_TICK):
        inside = account_replayed(real_set, DecidedInTheRun(decide=share_a_day_at_a_hundredth_below_its_last_close, at=at_16_15, securities=(FUND,)), profile, 1_000_000, filled_on="1day", valued_on="1day")
        expected = []
        for number, moment in enumerate(at_16_15[:-1]):
            decided_at = pl.Series([moment], dtype=MOMENT).dt.epoch("ns").item()
            last_close = [close for close, its_known in zip(closes, known) if its_known <= decided_at][-1]
            limit = round(last_close * 0.99, 2)
            if opens[number + 1] <= limit - penetration_of(profile, limit):
                expected.append((days[number + 1], opens[number + 1]))
            elif lows[number + 1] <= limit - penetration_of(profile, limit):
                expected.append((days[number + 1], limit))
        of_the_engine = inside.fills.select(pl.col("moment").dt.convert_time_zone("America/New_York").dt.date(), "price").rows()
        assert of_the_engine == expected and len(expected) > 3 and inside.fills["kind"].unique().to_list() == ["limit"]
        assert inside.orders_that_traded_nothing.height == len(at_16_15) - len(expected)
        fills_of_each.append(of_the_engine)
    assert len(fills_of_each[1]) < len(fills_of_each[0])
    d74_s_one_tick_leaves_out_the_day_the_low_only_touched_the_limit = (len(fills_of_each[0]), len(fills_of_each[2])) == (43, 42)
    assert d74_s_one_tick_leaves_out_the_day_the_low_only_touched_the_limit and date(2021, 3, 23) in {day for day, price in fills_of_each[0]} - {day for day, price in fills_of_each[2]}


# Ten shares of the fund bought at the market before each session, at nine o'clock New York time, with a stop half a
# percent under the last close known and a target half a percent above it.
def bracket_each_day(context):
    close = context.bars("1day", values=("close",), subjects=[FUND], lookback=1)["close"][-1]
    stop_loss, take_profit = round(close * 0.995, 2), round(close * 1.005, 2)
    return Decided(orders=(Order(security=FUND, units=10.0, stop_loss=stop_loss, take_profit=take_profit, name=f"bracket of {context.now}"),))


def test_on_the_real_set_brackets_settled_on_daily_bars_with_the_minute_bars_are_those_run_on_the_minute_bars(real_set):
    days_of_may_2022 = real_set.sessions.sort("day").filter((pl.col("day").dt.year() == 2022) & (pl.col("day").dt.month() == 5))["day"].to_list()
    at_nine = [in_new_york(day.year, day.month, day.day, 9, 0) for day in days_of_may_2022]
    each_day = DecidedInTheRun(decide=bracket_each_day, at=at_nine, securities=(FUND,))
    until = in_new_york(2022, 6, 1, 0, 0)
    by_the_rule = account_replayed(real_set, each_day, WHOLE_UNITS, 1_000_000, filled_on="1day", valued_on="1day", until=until)
    by_the_minutes = account_replayed(real_set, each_day, WHOLE_UNITS, 1_000_000, filled_on="1day", valued_on="1day", until=until, finer="1min")
    on_the_minute_bars = account_replayed(real_set, each_day, WHOLE_UNITS, 1_000_000, filled_on="1min", valued_on="1day", until=until)
    the_time_rule_holds_on_every_fill = all(replayed.time_rule_broken.height == 0 for replayed in (by_the_rule, by_the_minutes, on_the_minute_bars))
    assert all(replayed.account_does_not_balance.height == 0 for replayed in (by_the_rule, by_the_minutes, on_the_minute_bars))
    assert the_time_rule_holds_on_every_fill
    cases = by_the_minutes.cases_that_cannot_be_told
    assert cases.height >= 5 and cases.height == by_the_rule.cases_that_cannot_be_told.height and set(cases["settled_by"].to_list()) <= {"finer bars", "finer bars, then the rule"}
    assert set(by_the_rule.cases_that_cannot_be_told["settled_by"].to_list()) == {"the rule"} and on_the_minute_bars.cases_that_cannot_be_told.height == 0
    exits = ("stop loss", "take profit")
    exit_and_its_day = [pl.col("order"), pl.col("kind"), pl.col("moment").dt.convert_time_zone("America/New_York").dt.date().alias("day")]
    exits_by_the_minutes = by_the_minutes.fills.filter(pl.col("kind").is_in(exits)).select(*exit_and_its_day).sort("order").rows()
    exits_on_the_minute_bars = on_the_minute_bars.fills.filter(pl.col("kind").is_in(exits)).select(*exit_and_its_day).sort("order").rows()
    assert exits_by_the_minutes == exits_on_the_minute_bars and len(exits_by_the_minutes) == len(at_nine)
    not_at_an_open = pl.col("moment").dt.convert_time_zone("America/New_York").dt.time() != datetime(2021, 1, 1, 9, 30).time()
    priced_inside_a_bar = [fills.filter(pl.col("kind").is_in(exits) & not_at_an_open).select("order", "price_shown").sort("order").rows() for fills in (by_the_minutes.fills, on_the_minute_bars.fills)]
    assert priced_inside_a_bar[0] == priced_inside_a_bar[1]
    cautious_rule_never_takes_the_target = by_the_rule.cases_that_cannot_be_told.filter(pl.col("taken") == "the target").height == 0
    assert cautious_rule_never_takes_the_target
    hopeful = BrokerProfile(name="hopeful", fills_in={"regular": ["market", "limit", "stop"]}, ways={"resolver": "optimistic", "penetration": {"distance": {"price": 0.0}}})
    by_hope = account_replayed(real_set, each_day, hopeful, 1_000_000, filled_on="1day", valued_on="1day", until=until).cases_that_cannot_be_told
    optimistic_rule_takes_the_target_wherever_it_may_come = by_hope["taken"].to_list() == ["the target" if target else "nothing" for target in by_hope["target"].to_list()]
    assert optimistic_rule_takes_the_target_wherever_it_may_come and "the target" in by_hope["taken"].to_list()
    entries = by_the_minutes.fills.filter(pl.col("kind") == "market").select("order", pl.col("price_shown").alias("entered_at"))
    with_their_entry = by_the_minutes.fills.filter(pl.col("kind").is_in(exits)).join(entries, on="order")
    at_or_below = (pl.col("kind") == "stop loss") & (pl.col("price_shown") <= pl.col("entered_at"))
    at_or_above = (pl.col("kind") == "take profit") & (pl.col("price_shown") >= pl.col("entered_at"))
    stop_loss_sells_below_the_entry_and_a_take_profit_above = with_their_entry.select((at_or_below | at_or_above).all()).item()
    assert stop_loss_sells_below_the_entry_and_a_take_profit_above and with_their_entry.height == len(at_nine)


# D73's half spread of one basis point and slippage of two, and a fee for each order. D73 states no amount for the fee,
# so its dollar is the test's own.
def test_on_the_real_set_a_purchase_with_costs_pays_them_as_plain_arithmetic_says(real_set):
    with_costs = BrokerProfile(name="with_costs", fills_in={"regular": ["market"]}, ways={"fees": {"by_parts": {"per_order": 1.0}}, "spread": {"fixed": {"half_spread": 0.0001}}, "slippage": {"by_order_kind": {"market": 0.0002}}})
    decided = pl.DataFrame({"moment": [in_new_york(2021, 1, 4, 9, 0)], "security": [FUND], "share": [1.0]}, schema={"moment": MOMENT, "security": pl.String, "share": pl.Float64})
    bought = account_replayed(real_set, decided, with_costs, 10_000, filled_on="1day", valued_on="1day", until=in_new_york(2021, 2, 1, 0, 0))
    first_day = pl.read_parquet(REFINED_SET / "bars_1day" / "year=2021.parquet").filter(pl.col("security") == FUND).sort("day")
    opening_price = first_day["open"][0]
    paid = opening_price * (1.0 + (0.0001 + 0.0002))
    units = (10_000.0 - 1.0) // paid
    assert bought.fills.select("units", "price", "price_shown", "fee").rows() == [(units, paid, opening_price, 1.0)]
    last_close = first_day.filter(pl.col("day") == date(2021, 1, 29))["close"].item()
    assert abs(bought.at_each_close["worth"][-1] - (10_000.0 - units * paid - 1.0 + units * last_close)) < 1e-9


# A stop to buy one share 1% above the last close, waiting for one bar; at the first decision, half the account in the fund
# at the market; and an order named "lowest", replaced at the second decision by one of the same name, which the third
# cancels by its name.
class StopsAndAShareAndACancelling:
    def __init__(self):
        self.decisions = 0

    def __call__(self, context):
        self.decisions += 1
        close = context.bars("1day", values=("close",), subjects=[FUND], lookback=1)["close"][-1]
        stop_order = Order(security=FUND, units=1.0, order_type={"stop": {"price": round(close * 1.01, 2)}}, expires=AFTER_BARS, after_bars=1)
        named = Order(security=FUND, units=1.0, order_type={"limit": {"price": 1.0}}, name="lowest")
        if self.decisions == 1:
            return Decided(shares={FUND: 0.5}, orders=(stop_order, named))
        if self.decisions == 2:
            return Decided(orders=(stop_order, named), cancel=("lowest",))
        return Decided(orders=(stop_order,), cancel=("lowest",)) if self.decisions == 3 else Decided(orders=(stop_order,))


# An order named "lowest" at each decision, the earlier one never cancelled.
def lowest_at_each_decision(context):
    return Decided(orders=(Order(security=FUND, units=1.0, order_type={"limit": {"price": 1.0}}, name="lowest"),))


class OrdersItSaw:
    def __init__(self, strategy):
        self.strategy, self.seen = strategy, []

    def __call__(self, context):
        self.seen.append(context.portfolio.orders_not_yet_filled.select("order", "kind", "price", "money", "units").rows())
        return self.strategy(context)


def test_on_the_real_set_stops_shares_names_and_the_end_of_the_day_are_taken_as_they_are_stated(real_set):
    days_of_2021 = [day for day in real_set.days if day.year == 2021][:40]
    at_16_15 = [in_new_york(day.year, day.month, day.day, 16, 15) for day in days_of_2021]
    seeing = OrdersItSaw(StopsAndAShareAndACancelling())
    inside = account_replayed(real_set, DecidedInTheRun(decide=seeing, at=at_16_15, securities=(FUND,)), WHOLE_UNITS, 1_000_000, filled_on="1day", valued_on="1day")
    bars = pl.read_parquet(REFINED_SET / "bars_1day" / "year=2021.parquet").filter(pl.col("security") == FUND).sort("day").head(41)
    days, opens, highs, closes = (bars[column].to_list() for column in ("day", "open", "high", "close"))
    expected = []
    for number in range(len(at_16_15) - 1):
        stop = round(closes[number] * 1.01, 2)
        if opens[number + 1] >= stop:
            expected.append((days[number + 1], opens[number + 1]))
        elif highs[number + 1] >= stop:
            expected.append((days[number + 1], stop))
    stops = inside.fills.filter(pl.col("kind") == "stop").select(pl.col("moment").dt.convert_time_zone("America/New_York").dt.date(), "price_shown").rows()
    assert stops == expected and len(expected) > 3
    share_wanted_is_a_market_order_at_the_next_open = inside.fills.filter(pl.col("kind") == "market").select("units", "price").rows() == [((500_000.0 // opens[1]), opens[1])]
    assert share_wanted_is_a_market_order_at_the_next_open
    lowest = [[row for row in seen if row[0] == "lowest"] for seen in seeing.seen[1:4]]
    replaced_by_one_of_its_name_then_cancelled_by_it = lowest == [[("lowest", "limit", 1.0, None, 1.0)]] * 2 + [[]]
    assert replaced_by_one_of_its_name_then_cancelled_by_it
    name_still_held = DecidedInTheRun(decide=lowest_at_each_decision, at=at_16_15[:2], securities=(FUND,))
    with pytest.raises(ValueError, match="gives lowest to an order while another order holds it"):
        account_replayed(real_set, name_still_held, WHOLE_UNITS, 1_000_000, filled_on="1day", valued_on="1day")
    until_the_end_of_the_day = DecidedInTheRun(decide=two_stops_until_the_end_of_the_day, at=[in_new_york(2021, 1, 4, 16, 15)], securities=(FUND,))
    next_session_s_end = account_replayed(real_set, until_the_end_of_the_day, WHOLE_UNITS, 1_000_000, filled_on="1day", valued_on="1day", until=in_new_york(2021, 1, 9, 0, 0))
    fills_on_the_next_day_and_not_the_one_after = next_session_s_end.fills.select(pl.col("moment").dt.convert_time_zone("America/New_York").dt.date(), "price").rows() == [(days[1], 372.0)]
    assert fills_on_the_next_day_and_not_the_one_after and opens[1] < 372.0 <= highs[1] < 374.0 <= highs[2]
    two_minutes_late = BrokerProfile(name="two_minutes_late", fills_in={"regular": ["market", "limit", "stop"]}, ways={"latency": {"fixed": {"seconds": 120}}})
    minute_before_the_close = DecidedInTheRun(decide=two_stops_until_the_end_of_the_day, at=[in_new_york(2021, 1, 4, 15, 59)], securities=(FUND,))
    reaching_the_broker_after_it = account_replayed(real_set, minute_before_the_close, two_minutes_late, 1_000_000, filled_on="1day", valued_on="1day", until=in_new_york(2021, 1, 9, 0, 0))
    its_day_is_the_next = reaching_the_broker_after_it.fills.select(pl.col("moment").dt.convert_time_zone("America/New_York").dt.date(), "price").rows() == [(days[1], 372.0)]
    assert its_day_is_the_next


# Two stops to buy, placed after the close of 2021-01-04, each waiting until the end of the next day's session: one at
# 372, which the next day's high reaches; one at 374, which only the day after's does.
def two_stops_until_the_end_of_the_day(context):
    return Decided(orders=(
        Order(security=FUND, units=1.0, order_type={"stop": {"price": 372.0}}, expires=AT_THE_END_OF_THE_DAY), Order(security=FUND, units=1.0, order_type={"stop": {"price": 374.0}}, expires=AT_THE_END_OF_THE_DAY),
    ))


# Ten NVIDIA shares at the market before the session of 2024-06-03, with a stop-loss at 1,000 and a take-profit at
# 1,300, and a limit to buy ten more at 1,100. On 2024-06-10 its shares split ten for one.
class TenNvidiaSharesWithTheirExitsAndALimit:
    def __init__(self):
        self.decisions = 0

    def __call__(self, context):
        self.decisions += 1
        if self.decisions > 1:
            return Decided()
        return Decided(orders=(Order(security=NVIDIA, units=10.0, stop_loss=1000.0, take_profit=1300.0), Order(security=NVIDIA, units=10.0, order_type={"limit": {"price": 1100.0}})))


def test_on_the_real_set_nvidia_s_split_cancels_the_orders_waiting_and_the_exits_of_the_shares_held(real_set):
    seeing = OrdersItSaw(TenNvidiaSharesWithTheirExitsAndALimit())
    at_nine = [in_new_york(2024, 6, day, 9, 0) for day in (3, 7, 10)]
    split = account_replayed(real_set, DecidedInTheRun(decide=seeing, at=at_nine, securities=(NVIDIA,)), WHOLE_UNITS, 100_000, filled_on="1day", valued_on="1day", until=in_new_york(2024, 6, 15, 0, 0))
    bars = pl.read_parquet(REFINED_SET / "bars_1day" / "year=2024.parquet").filter(pl.col("security") == NVIDIA).sort("day").filter(pl.col("day").is_between(date(2024, 6, 3), date(2024, 6, 7)))
    nothing_reaches_the_orders_before_the_split = bars["low"].min() > 1100.0 and bars["high"].max() < 1300.0
    assert nothing_reaches_the_orders_before_the_split and split.fills.select("kind", "units", "price").rows() == [("market", 10.0, bars["open"][0])]
    assert [len(rows) for rows in seeing.seen] == [0, 3, 0] and split.units_held["units"][-1] == 100.0 and split.orders_that_traded_nothing.height == 1


COSTCO = "US:COST@2021-01-04"


# One Costco share bought before the session of 2025-03-31, with a take-profit at $960. That day's official high is
# $995.00, from a trade off the exchange's book, and no minute of the session traded above $948.56.
def costco_share_with_a_target_at_960(context):
    return Decided(orders=(Order(security=COSTCO, units=1.0, take_profit=960.0),))


def test_on_the_real_set_a_run_fills_on_the_bars_it_names_as_the_set_states_them(real_set):
    at_nine = DecidedInTheRun(decide=costco_share_with_a_target_at_960, at=[in_new_york(2025, 3, 31, 9, 0)], securities=(COSTCO,))
    until = in_new_york(2025, 4, 1, 0, 0)
    on_the_daily_bars = account_replayed(real_set, at_nine, WHOLE_UNITS, 10_000, filled_on="1day", valued_on="1day", until=until)
    on_the_minute_bars = account_replayed(real_set, at_nine, WHOLE_UNITS, 10_000, filled_on="1min", valued_on="1day", until=until)
    sold_at_the_target_the_daily_high_reached = on_the_daily_bars.fills.select("kind", "price").rows() == [("market", 922.36), ("take profit", 960.0)]
    held_where_no_minute_reached_it = on_the_minute_bars.fills["kind"].to_list() == ["market"]
    assert sold_at_the_target_the_daily_high_reached and held_where_no_minute_reached_it
    assert on_the_daily_bars.time_rule_broken.height == 0 and on_the_minute_bars.time_rule_broken.height == 0


def test_orders_are_refused_where_they_cannot_be_placed(tmp_path, real_set):
    with pytest.raises(ValueError, match="states the units it trades or the money"):
        Order(security=FUND)
    with pytest.raises(ValueError, match="states the units it trades or the money, one of them and not nought"):
        Order(security=FUND, units=0.0)
    with pytest.raises(ValueError, match=re.escape("an order for US:SPY@2021-01-04: order_type has no way trailing: its ways are market, limit and stop")):
        Order(security=FUND, units=1.0, order_type="trailing")
    with pytest.raises(ValueError, match=re.escape("an order for US:SPY@2021-01-04: order_type stop needs its price")):
        Order(security=FUND, units=1.0, order_type={"stop": {}})
    with pytest.raises(ValueError, match="expires when cancelled, at the end of the day, or after bars with their number"):
        Order(security=FUND, units=1.0, expires=AFTER_BARS)
    with pytest.raises(ValueError, match="waits for one bar or more, not 0"):
        Order(security=FUND, units=1.0, expires=AFTER_BARS, after_bars=0)
    with pytest.raises(ValueError, match="that sells has no exits"):
        Order(security=FUND, units=-1.0, stop_loss=1.0)
    with pytest.raises(ValueError, match="has a stop-loss of 2.0, at or above its take-profit of 1.0"):
        Order(security=FUND, units=1.0, stop_loss=2.0, take_profit=1.0)
    with pytest.raises(ValueError, match="sp500 states no bars of 1hour with their open, high, low and close and their length"):
        account_replayed(real_set, DecidedInTheRun(decide=bracket_each_day, at=[in_new_york(2022, 1, 3, 9, 0)], securities=(FUND,)), WHOLE_UNITS, 1000, filled_on="1day", valued_on="1day", finer="1hour")
    folder = tmp_path / "refined" / "funds"
    folder.mkdir(parents=True)
    pl.DataFrame({"fund": ["F1"]}).write_parquet(folder / "funds.parquet")
    values = [("F1", datetime(2021, 11, 22, 8, tzinfo=timezone.utc), 10.0, datetime(2021, 11, 22, 16, tzinfo=timezone.utc))]
    pl.DataFrame(values, schema={"fund": pl.String, "opens_at": MOMENT, "value": pl.Float64, "published_at": MOMENT}, orient="row").write_parquet(folder / "values.parquet")
    with_no_high_or_low = SeriesTable(
        name="values", subject="fund", time="opens_at", start="opens_at", interval="1day", price_at_its_start="value", price_at_its_end="value", length=timedelta(hours=8),
        known_times=(KnownTime(("value",), column="published_at"),),
    )
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(Dataset(name="funds", subjects_table="funds", subjects_column="fund", series=(with_no_high_or_low,)), folder, working_copy)
        limit_order = DecidedInTheRun(decide=limit_on_the_fund_f1, at=[datetime(2021, 11, 22, 7, tzinfo=timezone.utc)], securities=("F1",))
        with pytest.raises(ValueError, match="funds states no highest and lowest prices of its bars of 1day, so no order that waits for a level, such as a limit or a stop, or has exits, fills on them"):
            account_replayed(funds, limit_order, WHOLE_UNITS, 1000, filled_on="1day", valued_on="1day")
        until_the_end_of_the_day = DecidedInTheRun(decide=market_order_until_the_end_of_the_day, at=[datetime(2021, 11, 22, 7, tzinfo=timezone.utc)], securities=("F1",))
        with pytest.raises(ValueError, match="funds states no sessions, so an order cannot wait until the end of the day"):
            account_replayed(funds, until_the_end_of_the_day, WHOLE_UNITS, 1000, filled_on="1day", valued_on="1day")
        cancelling_what_was_never_named = DecidedInTheRun(decide=cancelling_an_order_never_named, at=[datetime(2021, 11, 22, 7, tzinfo=timezone.utc)], securities=("F1",))
        with pytest.raises(ValueError, match="cancels nameless, which no order was named"):
            account_replayed(funds, cancelling_what_was_never_named, WHOLE_UNITS, 1000, filled_on="1day", valued_on="1day")
        naming_another = DecidedInTheRun(decide=order_for_another_fund, at=[datetime(2021, 11, 22, 7, tzinfo=timezone.utc)], securities=("F1",))
        with pytest.raises(ValueError, match="an order names F2, which the run was not told it may hold"):
            account_replayed(funds, naming_another, WHOLE_UNITS, 1000, filled_on="1day", valued_on="1day")


def limit_on_the_fund_f1(context):
    return Decided(orders=(Order(security="F1", units=1.0, order_type={"limit": {"price": 9.0}}),))


def market_order_until_the_end_of_the_day(context):
    return Decided(orders=(Order(security="F1", units=1.0, expires=AT_THE_END_OF_THE_DAY),))


def cancelling_an_order_never_named(context):
    return Decided(cancel=("nameless",))


def order_for_another_fund(context):
    return Decided(orders=(Order(security="F2", units=1.0),))

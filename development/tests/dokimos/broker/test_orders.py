import dataclasses
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from dokimos.broker.profiles import BrokerProfile
from dokimos.core.sessions import ALWAYS_OPEN
from dokimos.data.declarations import Dataset, KnownTime, SeriesTable, dataset_declared_in
from dokimos.decision.runner import Decided, DecidedInTheRun, account_replayed
from dokimos.engine.run import AFTER_BARS, AT_THE_END_OF_THE_DAY, ClosingOrders, Order
from dokimos.information.context import ServedDataset
from dokimos.information.working_copy import WorkingCopy
from replays import BEFORE_A_MOMENT, IN_THE_REGULAR_SESSION, SESSIONS, Placer, at, core_order, event, minutes_from, replayed_on_hourly_bars

DATA = Path(__file__).resolve().parents[4] / "archive" / "data"
REFINED_SET = DATA / "refined" / "sp500"
CONFIGS = Path(__file__).resolve().parents[3] / "configs"
MOMENT = pl.Datetime("ns", "UTC")
MARKET, LIMIT, STOP, STOP_LOSS, TAKE_PROFIT = "market", "limit", "stop", "stop loss", "take profit"
NOTHING, STOP_TAKEN, TARGET_TAKEN = "nothing", "the stop", "the target"
BY_FINER_BARS, BY_THE_RULE, BY_FINER_BARS_THEN_THE_RULE = "finer bars", "the rule", "finer bars, then the rule"
FILLED, THE_REST_DROPPED, TRADED_NOTHING, LAPSED, CANCELLED = "filled", "filled in part, the rest dropped", "traded nothing", "lapsed", "cancelled"
THE_STOP_LOSS_FILLED, CANCELLED_AS_ITS_UNITS_CHANGED = "the stop-loss filled", "cancelled as its security's units changed"
REFUSED_FOR_CASH = "refused: the cash does not pay for it"
NO_COSTS = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)


SELLS_SHORT_AND_LOANS_COST_NOTHING = [("short_selling", "always", []), ("loan_interest", "nothing", [])]


# `latency` in seconds.
def models_with(costs, penetration, cautious, whole_units, latency=0.0, trims_what_the_cash_does_not_pay=False, sells_short=False):
    per_order, per_unit, least, percentage_of_value_traded, half_spread_percentage_of_price, market_percentage_of_price, stop_percentage_of_price = costs
    return [
        *(SELLS_SHORT_AND_LOANS_COST_NOTHING if sells_short else []),
        ("latency", "fixed", [("seconds", latency)]),
        ("units", "whole" if whole_units else "fractional", []),
        ("fees", "by_parts", [("per_order", per_order), ("per_unit", per_unit), ("least", least), ("percentage_of_value_traded", percentage_of_value_traded)]),
        ("spread", "fixed", [("half_spread_percentage_of_price", half_spread_percentage_of_price)]),
        ("slippage", "by_order_kind", [("market_percentage_of_price", market_percentage_of_price), ("stop_percentage_of_price", stop_percentage_of_price)]),
        ("penetration", "distance", [("price", penetration)]),
        ("resolver", "cautious" if cautious else "optimistic", []),
        ("not_enough_cash", "trimmed" if trims_what_the_cash_does_not_pay else "refused", []),
    ]


# Bars by the hour, each (start, open, high, low, close).
def replayed(
    bars, placer, finer=None, costs=NO_COSTS, penetration=0.0, cautious=True, cash=10_000.0, whole_units=False, fills_in=IN_THE_REGULAR_SESSION, given=(), latency=0.0, sessions=SESSIONS,
    trims_what_the_cash_does_not_pay=False, sells_short=False,
):
    models = models_with(costs, penetration, cautious, whole_units, latency, trims_what_the_cash_does_not_pay, sells_short)
    return replayed_on_hourly_bars(bars, placer, placer.moments, models, cash=cash, sessions=sessions, fills_in=fills_in, events=given, finer=finer)


def what_filled(replay):
    return [(kind, units, price, moment) for moment, security, units, price, decided_at, received_at, kind, fee, shown, order, in_its_bar in replay.fills]


def no_number_as_none(row):
    return tuple(None if value != value else value for value in row)


# Each (order, decided_at, security, kind, price, money, units, every_unit, lot, at_the_broker).
def orders_shown(shown):
    return [no_number_as_none(row) for row in zip(*shown["orders"].values())]


# Each (lot, security, units, step, over_whole_steps, stop_loss, take_profit).
def lots_shown(shown):
    return [no_number_as_none(row) for row in zip(*shown["lots"].values())]


# Each (kind, units, moment).
def fills_shown(shown):
    fills = shown["fills"]
    return list(zip(fills["kind"], fills["units"], fills["moment"]))


def bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(also_at=(), cancelled_at_each_moment=None):
    return Placer({at(7, 30): [core_order(limit=98.0, units=10.0, stop_loss=96.0, take_profit=102.0)]}, cancelled_at_each_moment, also_at)


# What one bar tells, each row (lowest, highest, last): open 100; a buy limit at 98 placed before the bar; once it
# fills, a stop at 96 and a target at 102.
WHAT_ONE_BAR_TELLS = {
    "no entry": (99.0, 101.0, 100.0),
    "bought at 98, still held": (97.0, 101.0, 99.0),
    "bought at 98, stopped at 96": (95.0, 101.0, 97.0),
    "bought at 98, sold at 102": (97.0, 104.0, 103.0),
    "bought at 98; target unknown": (97.0, 103.0, 100.0),
    "bought at 98; stop or target": (95.0, 103.0, 100.0),
}


def test_what_one_bar_tells_of_an_entry_and_its_two_closing_orders():
    outcomes = {}
    for row, (low, high, close) in WHAT_ONE_BAR_TELLS.items():
        for cautious in (True, False):
            result = replayed([(at(8), 100.0, high, low, close)], bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), cautious=cautious)
            outcomes[row, cautious] = (what_filled(result), [case[2:] for case in result.cases_that_cannot_be_told])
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


# Finer bars by the minute, each (open, high, low, close), from the start of the hour they settle.
def test_a_bar_that_cannot_tell_is_settled_by_its_finer_bars_then_by_the_rule():
    one_bar = [(at(8), 100.0, 103.0, 95.0, 100.0)]
    entry_then_the_target_then_a_fall = minutes_from(at(8), [(100.0, 100.0, 98.0, 98.5), (98.5, 103.0, 98.5, 102.5), (102.5, 102.5, 95.0, 96.0), (96.0, 100.0, 96.0, 100.0)])
    settled = replayed(one_bar, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), finer=entry_then_the_target_then_a_fall)
    sold_at_the_target_its_minute_shows_and_recorded_as_the_hour_ends = (TAKE_PROFIT, -10.0, 102.0, at(9))
    assert what_filled(settled) == [(LIMIT, 10.0, 98.0, at(9)), sold_at_the_target_its_minute_shows_and_recorded_as_the_hour_ends]
    assert [case[2:] for case in settled.cases_that_cannot_be_told] == [(False, True, True, TARGET_TAKEN, BY_FINER_BARS)]
    entry_and_both_closing_orders_in_one_minute = minutes_from(at(8), [(100.0, 103.0, 95.0, 100.0)])
    settled = replayed(one_bar, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), finer=entry_and_both_closing_orders_in_one_minute)
    assert what_filled(settled)[1] == (STOP_LOSS, -10.0, 96.0, at(9)) and [case[5:] for case in settled.cases_that_cannot_be_told] == [(STOP_TAKEN, BY_FINER_BARS_THEN_THE_RULE)]
    neither_in_its_minutes = replayed(one_bar, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), finer=minutes_from(at(8), [(100.0, 100.0, 98.0, 99.0), (99.0, 101.0, 97.0, 100.0)]))
    finer_bars_are_taken_as_they_are = what_filled(neither_in_its_minutes) == [(LIMIT, 10.0, 98.0, at(9))] and [case[5:] for case in neither_in_its_minutes.cases_that_cannot_be_told] == [(NOTHING, BY_FINER_BARS)]
    assert finer_bars_are_taken_as_they_are
    no_finer_bars_of_the_hour = replayed(one_bar, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), finer=minutes_from(at(8), []))
    assert [case[5:] for case in no_finer_bars_of_the_hour.cases_that_cannot_be_told] == [(STOP_TAKEN, BY_THE_RULE)]
    finer_bars_that_never_reach_the_entry = minutes_from(at(8), [(100.0, 103.0, 99.0, 100.0)])
    left_to_the_rule = replayed(one_bar, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), finer=finer_bars_that_never_reach_the_entry)
    assert what_filled(left_to_the_rule)[1:] == [(STOP_LOSS, -10.0, 96.0, at(9))] and [case[2:] for case in left_to_the_rule.cases_that_cannot_be_told] == [(False, True, True, STOP_TAKEN, BY_THE_RULE)]
    held_then_both_reached_in_the_next_bar = [(at(8), 100.0, 101.0, 97.0, 99.0), (at(9), 99.0, 103.0, 95.0, 99.0)]
    target_first_in_its_minutes = minutes_from(at(9), [(99.0, 103.0, 99.0, 102.0), (102.0, 102.0, 95.0, 99.0)])
    from_the_open_of_a_later_bar = replayed(held_then_both_reached_in_the_next_bar, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), finer=target_first_in_its_minutes)
    sold_at_the_target_of_its_first_minute_as_the_later_hour_ends = (TAKE_PROFIT, -10.0, 102.0, at(10))
    assert what_filled(from_the_open_of_a_later_bar)[1] == sold_at_the_target_of_its_first_minute_as_the_later_hour_ends
    target_before_the_entry_counts_for_nothing = minutes_from(at(8), [(100.0, 102.5, 99.0, 101.0), (101.0, 101.0, 97.0, 97.5), (97.5, 97.5, 95.0, 96.0)])
    found_again = replayed([(at(8), 100.0, 102.5, 95.0, 96.0)], bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), finer=target_before_the_entry_counts_for_nothing)
    assert what_filled(found_again)[1] == (STOP_LOSS, -10.0, 96.0, at(9)) and [case[5:] for case in found_again.cases_that_cannot_be_told] == [(STOP_TAKEN, BY_FINER_BARS)]
    from_the_minute_after_the_entry_the_whole_minute_counts = minutes_from(at(8), [(100.0, 100.0, 98.0, 98.5), (98.5, 103.0, 98.5, 100.0), (100.0, 100.0, 95.0, 96.0)])
    reached_in_a_later_minute = replayed(one_bar, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), finer=from_the_minute_after_the_entry_the_whole_minute_counts)
    assert what_filled(reached_in_a_later_minute)[1] == (TAKE_PROFIT, -10.0, 102.0, at(9))
    target_in_the_entry_s_minute_may_come_before_it = minutes_from(at(8), [(100.0, 102.5, 97.5, 98.5), (98.5, 98.5, 95.0, 96.0)])
    found_in_its_minute = replayed([(at(8), 100.0, 102.5, 95.0, 96.0)], bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), finer=target_in_the_entry_s_minute_may_come_before_it)
    assert what_filled(found_in_its_minute)[1] == (STOP_LOSS, -10.0, 96.0, at(9)) and [case[5:] for case in found_in_its_minute.cases_that_cannot_be_told] == [(STOP_TAKEN, BY_FINER_BARS_THEN_THE_RULE)]


# Two hours that agree up to half past nine: in both the target is reached in the first minute after nine; in one the
# price falls to the stop at ten to ten. A decision at half past nine is shown the same in both: the lot bought at 98,
# with its stop and target, and the fill of nine o'clock.
def test_a_decision_inside_a_bar_is_shown_nothing_of_what_the_bar_does_after_it():
    bought_at_98_in_the_hour_from_eight = (at(8), 100.0, 101.0, 97.0, 99.0)
    then_the_target_and_at_ten_to_ten_the_stop = [bought_at_98_in_the_hour_from_eight, (at(9), 99.0, 103.0, 95.0, 99.0)]
    then_the_target_and_no_fall = [bought_at_98_in_the_hour_from_eight, (at(9), 99.0, 103.0, 98.0, 99.0)]
    minutes_of_the_first = minutes_from(at(9), [(99.0, 103.0, 99.0, 102.0)] + [(102.0, 102.0, 99.0, 100.0)] * 49 + [(100.0, 100.0, 95.0, 96.0)] + [(96.0, 99.0, 96.0, 99.0)] * 9)
    shown, filled = [], []
    for bars in (then_the_target_and_at_ten_to_ten_the_stop, then_the_target_and_no_fall):
        result = replayed(bars, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(also_at=(at(9, 30),)), finer=minutes_of_the_first)
        filled.append(what_filled(result))
        at_half_past_nine = result.shown[-1]
        shown.append((at_half_past_nine["cash"], lots_shown(at_half_past_nine), fills_shown(at_half_past_nine), orders_shown(at_half_past_nine)))
    held_with_its_closing_orders = (10_000.0 - 980.0, [(1, 0, 10.0, 1.0, 0.0, 96.0, 102.0)], [(LIMIT, 10.0, at(9))], [])
    assert shown == [held_with_its_closing_orders] * 2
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
    more_than_the_cash_buys = replayed([BAR, NEXT_BAR], Placer({at(7, 30): [core_order(units=20.0)]}), cash=1000.0)
    assert what_filled(more_than_the_cash_buys) == [] and more_than_the_cash_buys.endings == [(1, 0, at(7, 30), REFUSED_FOR_CASH, False)]
    no_more_than_the_cash_buys = replayed([BAR, NEXT_BAR], Placer({at(7, 30): [core_order(units=20.0)]}), cash=1000.0, trims_what_the_cash_does_not_pay=True)
    assert what_filled(no_more_than_the_cash_buys) == [(MARKET, 10.0, 100.0, at(8))] and no_more_than_the_cash_buys.endings == [(1, 0, at(7, 30), THE_REST_DROPPED, True)]
    closing_orders_sell_what_their_order_bought = fills_of([core_order(units=5.0), core_order(limit=98.0, units=10.0, stop_loss=97.0)])
    assert closing_orders_sell_what_their_order_bought == [(MARKET, 5.0, 100.0, at(8)), (LIMIT, 10.0, 98.0, at(9)), (STOP_LOSS, -10.0, 97.0, at(9))]
    two_bought_then_five_of_their_lot_closed = replayed([BAR, NEXT_BAR], Placer({at(7, 30): [core_order(units=2.0)], at(7, 45): [core_order(lot=1, limit=103.0, units=-5.0)]}))
    close_sells_no_more_than_its_lot_holds = what_filled(two_bought_then_five_of_their_lot_closed) == [(MARKET, 2.0, 100.0, at(8)), (LIMIT, -2.0, 103.0, at(9))]
    assert close_sells_no_more_than_its_lot_holds and two_bought_then_five_of_their_lot_closed.endings[1] == (2, 0, at(7, 45), THE_REST_DROPPED, True)
    only_the_session_types_its_kind_fills_in = fills_of([core_order(limit=101.0, units=1.0)], fills_in={"regular": ["market", "stop"]})
    assert only_the_session_types_its_kind_fills_in == []
    stop_fires_where_the_entry_is_at_or_below_it = fills_of([core_order(limit=98.0, units=1.0, stop_loss=99.0)])
    assert stop_fires_where_the_entry_is_at_or_below_it == [(LIMIT, 1.0, 98.0, at(9)), (STOP_LOSS, -1.0, 98.0, at(9))]
    assert fills_of([core_order(limit=98.0, units=1.0, stop_loss=98.0)])[1] == (STOP_LOSS, -1.0, 98.0, at(9))


def test_closing_orders_after_an_entry_at_a_stop_a_close_and_an_open_and_closing_orders_that_gap():
    entered_by_a_buy_stop_at_102 = [(at(8), 100.0, 104.0, 99.5, 103.0)]
    target_surely_comes_after_the_entry = replayed(entered_by_a_buy_stop_at_102, Placer({at(7, 30): [core_order(stop=102.0, units=10.0, stop_loss=99.0, take_profit=102.5)]}))
    assert what_filled(target_surely_comes_after_the_entry) == [(STOP, 10.0, 102.0, at(9)), (TAKE_PROFIT, -10.0, 102.5, at(9))] and target_surely_comes_after_the_entry.cases_that_cannot_be_told == []
    stop_perhaps_after_it = replayed([(at(8), 100.0, 104.0, 97.0, 103.0)], Placer({at(7, 30): [core_order(stop=102.0, units=10.0, stop_loss=98.0, take_profit=110.0)]}))
    cautious_rule_takes_the_stop_over_holding_at_a_higher_close = what_filled(stop_perhaps_after_it)[1] == (STOP_LOSS, -10.0, 98.0, at(9))
    assert cautious_rule_takes_the_stop_over_holding_at_a_higher_close and [case[2:] for case in stop_perhaps_after_it.cases_that_cannot_be_told] == [(True, True, False, STOP_TAKEN, BY_THE_RULE)]
    from_102_the_price_falls_to_a_close_of_99 = replayed([(at(8), 100.0, 104.0, 97.0, 99.0)], Placer({at(7, 30): [core_order(stop=102.0, units=10.0, stop_loss=100.0, take_profit=110.0)]}))
    stop_between_the_entry_and_the_close_is_surely_reached = what_filled(from_102_the_price_falls_to_a_close_of_99)[1] == (STOP_LOSS, -10.0, 100.0, at(9))
    assert stop_between_the_entry_and_the_close_is_surely_reached and from_102_the_price_falls_to_a_close_of_99.cases_that_cannot_be_told == []
    with_only_a_target = replayed([(at(8), 100.0, 102.0, 99.0, 101.5)], Placer({at(7, 30): [core_order(units=10.0, take_profit=101.0)]}))
    assert what_filled(with_only_a_target) == [(MARKET, 10.0, 100.0, at(8)), (TAKE_PROFIT, -10.0, 101.0, at(9))]
    where_no_stop_fills = replayed([(at(8), 100.0, 101.0, 95.0, 97.0)], bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), fills_in={"regular": ["market", "limit"]})
    assert what_filled(where_no_stop_fills) == [(LIMIT, 10.0, 98.0, at(9))]
    bought_at_the_close_its_closing_orders_wait_for_the_next_bar = what_filled(replayed([BAR, NEXT_BAR], Placer({at(8, 30): [core_order(units=10.0, stop_loss=97.0)]})))
    assert bought_at_the_close_its_closing_orders_wait_for_the_next_bar == [(MARKET, 10.0, 101.0, at(9))]
    held_into_a_bar_that_opens_above_the_target = [(at(8), 100.0, 101.0, 97.0, 99.0), (at(9), 103.0, 104.0, 102.5, 103.5)]
    at_its_open = what_filled(replayed(held_into_a_bar_that_opens_above_the_target, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102()))
    assert at_its_open == [(LIMIT, 10.0, 98.0, at(9)), (TAKE_PROFIT, -10.0, 103.0, at(9))]
    held_into_a_bar_that_opens_below_the_stop = [(at(8), 100.0, 101.0, 97.0, 99.0), (at(9), 95.0, 96.5, 94.0, 96.0)]
    assert what_filled(replayed(held_into_a_bar_that_opens_below_the_stop, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102()))[1] == (STOP_LOSS, -10.0, 95.0, at(9))
    target_that_must_be_gone_through = replayed([(at(8), 100.0, 102.0, 97.0, 101.0)], bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), penetration=0.25)
    assert what_filled(target_that_must_be_gone_through) == [(LIMIT, 10.0, 98.0, at(9))] and target_that_must_be_gone_through.cases_that_cannot_be_told == []


def bracket_of_10_units_sold_short_at_102_with_a_stop_at_104_and_a_target_at_98(also_at=()):
    return Placer({at(7, 30): [core_order(limit=102.0, units=-10.0, stop_loss=104.0, take_profit=98.0)]}, also_at=also_at)


def sold_short(bars, placer=None, **settings):
    return replayed(bars, placer or bracket_of_10_units_sold_short_at_102_with_a_stop_at_104_and_a_target_at_98(), sells_short=True, **settings)


# What one bar tells of a short sale, each row (lowest, highest, last): open 100; a limit to sell short at 102 placed
# before the bar; once it fills, a stop at 104 and a target at 98. Each row is a row of the table for a purchase, with
# every price as far above 100 as it was below.
WHAT_ONE_BAR_TELLS_OF_A_SHORT_SALE = {
    "no sale": (99.0, 101.0, 100.0),
    "sold at 102, still short": (99.0, 103.0, 101.0),
    "sold at 102, stopped at 104": (99.0, 105.0, 103.0),
    "sold at 102, bought back at 98": (96.0, 103.0, 97.0),
    "sold at 102; target unknown": (97.0, 103.0, 100.0),
    "sold at 102; stop or target": (97.0, 105.0, 100.0),
}


# Bought back at 104, the 10 units cost 1,040; at 98, 980; still short at a last price of 100, they are worth 1,000 owed.
# The cautious rule takes what costs the account most, the optimistic one what costs it least.
def test_what_one_bar_tells_of_a_short_sale_and_its_two_closing_orders():
    outcomes = {}
    for row, (low, high, close) in WHAT_ONE_BAR_TELLS_OF_A_SHORT_SALE.items():
        for cautious in (True, False):
            result = sold_short([(at(8), 100.0, high, low, close)], cautious=cautious)
            outcomes[row, cautious] = (what_filled(result), [case[2:] for case in result.cases_that_cannot_be_told], result.cash[-1])
    sold, as_the_bar_ends = (LIMIT, -10.0, 102.0, at(9)), at(9)
    stopped, bought_back_at_the_target = (STOP_LOSS, 10.0, 104.0, as_the_bar_ends), (TAKE_PROFIT, 10.0, 98.0, as_the_bar_ends)
    still_short, lost_20, gained_40 = 10_000.0 + 1_020.0, 10_000.0 - 20.0, 10_000.0 + 40.0
    for cautious in (True, False):
        assert outcomes["no sale", cautious] == ([], [], 10_000.0)
        assert outcomes["sold at 102, still short", cautious] == ([sold], [], still_short)
        assert outcomes["sold at 102, stopped at 104", cautious] == ([sold, stopped], [], lost_20)
        assert outcomes["sold at 102, bought back at 98", cautious] == ([sold, bought_back_at_the_target], [], gained_40)
    target_or_nothing, stop_or_the_target = (True, False, True), (False, True, True)
    cautious_rule_takes_what_is_worth_less_at_the_close = (
        outcomes["sold at 102; target unknown", True] == ([sold], [(*target_or_nothing, NOTHING, BY_THE_RULE)], still_short)
        and outcomes["sold at 102; stop or target", True] == ([sold, stopped], [(*stop_or_the_target, STOP_TAKEN, BY_THE_RULE)], lost_20)
    )
    optimistic_rule_what_is_worth_more = (
        outcomes["sold at 102; target unknown", False] == ([sold, bought_back_at_the_target], [(*target_or_nothing, TARGET_TAKEN, BY_THE_RULE)], gained_40)
        and outcomes["sold at 102; stop or target", False] == ([sold, bought_back_at_the_target], [(*stop_or_the_target, TARGET_TAKEN, BY_THE_RULE)], gained_40)
    )
    assert cautious_rule_takes_what_is_worth_less_at_the_close and optimistic_rule_what_is_worth_more


# Finer bars by the minute, each (open, high, low, close), from the start of the hour they settle: an hour that opens
# at 100, goes up to 105 and down to 97, and ends at 100.
def test_a_bar_that_cannot_tell_a_short_sale_is_settled_by_its_finer_bars_then_by_the_rule():
    one_bar = [(at(8), 100.0, 105.0, 97.0, 100.0)]
    sale_then_the_target_then_a_rise = minutes_from(at(8), [(100.0, 102.0, 100.0, 101.5), (101.5, 101.5, 97.0, 97.5), (97.5, 105.0, 97.5, 104.0), (104.0, 104.0, 100.0, 100.0)])
    settled = sold_short(one_bar, finer=sale_then_the_target_then_a_rise)
    assert what_filled(settled) == [(LIMIT, -10.0, 102.0, at(9)), (TAKE_PROFIT, 10.0, 98.0, at(9))]
    assert [case[2:] for case in settled.cases_that_cannot_be_told] == [(False, True, True, TARGET_TAKEN, BY_FINER_BARS)]
    sale_and_both_closing_orders_in_one_minute = minutes_from(at(8), [(100.0, 105.0, 97.0, 100.0)])
    settled = sold_short(one_bar, finer=sale_and_both_closing_orders_in_one_minute)
    assert what_filled(settled)[1] == (STOP_LOSS, 10.0, 104.0, at(9)) and [case[5:] for case in settled.cases_that_cannot_be_told] == [(STOP_TAKEN, BY_FINER_BARS_THEN_THE_RULE)]
    finer_bars_that_never_reach_the_sale = minutes_from(at(8), [(100.0, 101.0, 97.0, 100.0)])
    left_to_the_rule = sold_short(one_bar, finer=finer_bars_that_never_reach_the_sale)
    assert what_filled(left_to_the_rule)[1:] == [(STOP_LOSS, 10.0, 104.0, at(9))] and [case[2:] for case in left_to_the_rule.cases_that_cannot_be_told] == [(False, True, True, STOP_TAKEN, BY_THE_RULE)]
    target_before_the_sale_counts_for_nothing = minutes_from(at(8), [(100.0, 101.0, 97.5, 99.0), (99.0, 103.0, 99.0, 102.5), (102.5, 105.0, 102.5, 104.0)])
    found_again = sold_short([(at(8), 100.0, 105.0, 97.5, 104.0)], finer=target_before_the_sale_counts_for_nothing)
    assert what_filled(found_again)[1] == (STOP_LOSS, 10.0, 104.0, at(9)) and [case[5:] for case in found_again.cases_that_cannot_be_told] == [(STOP_TAKEN, BY_FINER_BARS)]
    still_short_then_both_reached_in_the_next_bar = [(at(8), 100.0, 103.0, 99.0, 101.0), (at(9), 101.0, 105.0, 97.0, 101.0)]
    target_first_in_its_minutes = minutes_from(at(9), [(101.0, 101.0, 97.0, 98.0), (98.0, 105.0, 98.0, 101.0)])
    from_the_open_of_a_later_bar = sold_short(still_short_then_both_reached_in_the_next_bar, finer=target_first_in_its_minutes)
    assert what_filled(from_the_open_of_a_later_bar)[1] == (TAKE_PROFIT, 10.0, 98.0, at(10))


# Each case is one of a purchase's, with every price as far on the other side of 100.
def test_the_closing_orders_of_a_short_after_a_sale_at_a_stop_and_an_open_and_closing_orders_that_gap():
    sold_by_a_stop_at_98 = [(at(8), 100.0, 100.5, 96.0, 97.0)]
    target_surely_comes_after_the_sale = sold_short(sold_by_a_stop_at_98, Placer({at(7, 30): [core_order(stop=98.0, units=-10.0, stop_loss=101.0, take_profit=97.5)]}))
    assert what_filled(target_surely_comes_after_the_sale) == [(STOP, -10.0, 98.0, at(9)), (TAKE_PROFIT, 10.0, 97.5, at(9))] and target_surely_comes_after_the_sale.cases_that_cannot_be_told == []
    stop_perhaps_after_it = sold_short([(at(8), 100.0, 103.0, 96.0, 97.0)], Placer({at(7, 30): [core_order(stop=98.0, units=-10.0, stop_loss=102.0, take_profit=90.0)]}))
    cautious_rule_takes_the_stop_over_staying_short_at_a_lower_close = what_filled(stop_perhaps_after_it)[1] == (STOP_LOSS, 10.0, 102.0, at(9))
    assert cautious_rule_takes_the_stop_over_staying_short_at_a_lower_close and [case[2:] for case in stop_perhaps_after_it.cases_that_cannot_be_told] == [(True, True, False, STOP_TAKEN, BY_THE_RULE)]
    from_98_the_price_rises_to_a_close_of_101 = sold_short([(at(8), 100.0, 103.0, 96.0, 101.0)], Placer({at(7, 30): [core_order(stop=98.0, units=-10.0, stop_loss=100.0, take_profit=90.0)]}))
    stop_between_the_sale_and_the_close_is_surely_reached = what_filled(from_98_the_price_rises_to_a_close_of_101)[1] == (STOP_LOSS, 10.0, 100.0, at(9))
    assert stop_between_the_sale_and_the_close_is_surely_reached and from_98_the_price_rises_to_a_close_of_101.cases_that_cannot_be_told == []
    with_only_a_target = sold_short([(at(8), 100.0, 101.0, 98.0, 98.5)], Placer({at(7, 30): [core_order(units=-10.0, take_profit=99.0)]}))
    assert what_filled(with_only_a_target) == [(MARKET, -10.0, 100.0, at(8)), (TAKE_PROFIT, 10.0, 99.0, at(9))]
    for_a_sum_of_money = sold_short([(at(8), 100.0, 101.0, 98.0, 98.5)], Placer({at(7, 30): [core_order(money=-1_000.0, take_profit=99.0)]}))
    assert what_filled(for_a_sum_of_money) == [(MARKET, -10.0, 100.0, at(8)), (TAKE_PROFIT, 10.0, 99.0, at(9))]
    where_no_stop_fills = sold_short([(at(8), 100.0, 105.0, 99.0, 103.0)], fills_in={"regular": ["market", "limit"]})
    assert what_filled(where_no_stop_fills) == [(LIMIT, -10.0, 102.0, at(9))]
    still_short_into_a_bar_that_opens_below_the_target = [(at(8), 100.0, 103.0, 99.0, 101.0), (at(9), 97.0, 97.5, 96.0, 96.5)]
    assert what_filled(sold_short(still_short_into_a_bar_that_opens_below_the_target)) == [(LIMIT, -10.0, 102.0, at(9)), (TAKE_PROFIT, 10.0, 97.0, at(9))]
    still_short_into_a_bar_that_opens_above_the_stop = [(at(8), 100.0, 103.0, 99.0, 101.0), (at(9), 105.0, 106.0, 103.5, 104.0)]
    assert what_filled(sold_short(still_short_into_a_bar_that_opens_above_the_stop))[1] == (STOP_LOSS, 10.0, 105.0, at(9))
    target_that_must_be_gone_through = sold_short([(at(8), 100.0, 103.0, 98.0, 99.0)], penetration=0.25)
    assert what_filled(target_that_must_be_gone_through) == [(LIMIT, -10.0, 102.0, at(9))] and target_that_must_be_gone_through.cases_that_cannot_be_told == []
    stop_fires_where_the_sale_is_at_or_above_it = sold_short([(at(8), 100.0, 104.0, 96.0, 101.0)], Placer({at(7, 30): [core_order(limit=102.0, units=-1.0, stop_loss=101.0)]}))
    assert what_filled(stop_fires_where_the_sale_is_at_or_above_it) == [(LIMIT, -1.0, 102.0, at(9)), (STOP_LOSS, 1.0, 102.0, at(9))]


# Held from the hour from eight, short of 10 with a stop at 104 and a target at 98; the hour from nine goes up to 105.
def test_a_strategy_sees_a_lot_sold_short_with_its_closing_orders():
    still_short_then_stopped_in_the_next_bar = [(at(8), 100.0, 103.0, 99.0, 101.0), (at(9), 101.0, 105.0, 100.0, 104.0)]
    result = sold_short(still_short_then_stopped_in_the_next_bar, bracket_of_10_units_sold_short_at_102_with_a_stop_at_104_and_a_target_at_98(also_at=(at(8, 30), at(9, 30), at(10, 30))))
    sale_waits = [(1, at(7, 30), 0, LIMIT, 102.0, None, -10.0, False, None, True)]
    then_its_lot_with_its_stop_and_target = [(1, 0, -10.0, 1.0, 0.0, 104.0, 98.0)]
    assert [orders_shown(shown) for shown in result.shown] == [[], sale_waits, [], []]
    assert [lots_shown(shown) for shown in result.shown] == [[], [], then_its_lot_with_its_stop_and_target, []]
    assert what_filled(result) == [(LIMIT, -10.0, 102.0, at(9)), (STOP_LOSS, 10.0, 104.0, at(10))]
    assert result.endings == [(1, 0, at(7, 30), FILLED, True), (1, 0, at(7, 30), THE_STOP_LOSS_FILLED, True)]


# Half a spread and a slippage of a tenth of a percent each at the market, a stop's slippage of a fifth, and a least fee
# of a dollar. 10 units sold short at 100 less two tenths of a percent, 99.80. The stop-loss at 101 buys them back at 101
# and three tenths of a percent, 101.303; the take-profit at 97, a limit, at 97.
def test_the_stop_loss_of_a_short_pays_half_the_spread_and_its_slippage_and_its_take_profit_neither():
    bar, next_bar = (at(8), 100.0, 104.0, 96.0, 101.0), (at(9), 101.0, 102.0, 98.0, 100.0)
    costs = (0.0, 0.01, 1.0, 0.0, 0.1, 0.1, 0.2)
    bracket = Placer({at(7, 30): [core_order(units=-10.0, stop_loss=101.0, take_profit=97.0)]})
    stopped = sold_short([bar, next_bar], bracket, costs=costs)
    sale, closing_order_fill = stopped.fills[0], stopped.fills[1]
    sold_at_the_open_moved_against_it = sale[3] == 100.0 * (1.0 - (0.001 + 0.001)) and sale[8] == 100.0
    cautious_takes_the_stop = closing_order_fill[6] == STOP_LOSS and closing_order_fill[2] == 10.0
    stop_pays_half_the_spread_and_its_slippage = closing_order_fill[3] == 101.0 * (1.0 + (0.001 + 0.002)) and closing_order_fill[8] == 101.0 and closing_order_fill[7] == 1.0
    assert sold_at_the_open_moved_against_it and cautious_takes_the_stop and stop_pays_half_the_spread_and_its_slippage
    assert abs(stopped.cash[-1] - (10_000.0 + 998.0 - 1.0 - 1_013.03 - 1.0)) < 1e-9
    target = sold_short([bar, next_bar], bracket, costs=costs, cautious=False).fills[1]
    limit_pays_neither = target[6] == TAKE_PROFIT and target[3] == 97.0 == target[8] and target[7] == 1.0
    assert limit_pays_neither


SPLIT_AS_TUESDAY_STARTS = event(at(6, day=23), units_for_each_held=4.0, cash_known_from=at(6, day=23), price_known_from=at(6, day=23))
MONDAY_AND_TUESDAY = [(at(8), 100.0, 101.0, 99.0, 100.0), (at(8, day=23), 25.0, 26.0, 24.0, 25.0)]
AT_NOON_EACH_DAY = (at(12), at(12, day=23))


# Each lot's stop and target, at noon on Monday and on Tuesday.
def closing_orders_at_noon(result):
    return [[(stop, target) for lot, security, units, step, over, stop, target in lots_shown(shown)] for shown in result.shown[1:]]


# A lot of 10 bought at Monday's open at 100, with a stop at 96 and a target at 104, and a limit to buy 10 more at 98
# that Monday's low of 99 does not reach: without the split, the stop fills at Tuesday's open of 25 and the limit with it.
def test_orders_waiting_as_the_units_change_are_cancelled_and_so_are_the_closing_orders_of_a_lot_held():
    lot_and_a_limit = [core_order(units=10.0, stop_loss=96.0, take_profit=104.0), core_order(limit=98.0, units=10.0)]
    unsplit = replayed(MONDAY_AND_TUESDAY, Placer({at(7, 30): lot_and_a_limit}, also_at=AT_NOON_EACH_DAY))
    assert what_filled(unsplit) == [(MARKET, 10.0, 100.0, at(8)), (STOP_LOSS, -10.0, 25.0, at(8, day=23)), (LIMIT, 10.0, 25.0, at(8, day=23))]
    split = replayed(MONDAY_AND_TUESDAY, Placer({at(7, 30): lot_and_a_limit}, also_at=AT_NOON_EACH_DAY), given=[SPLIT_AS_TUESDAY_STARTS])
    limit_waits_on_monday_and_is_gone_on_tuesday = [[row[0] for row in orders_shown(shown)] for shown in split.shown[1:]] == [[2], []]
    closing_orders_on_monday_and_gone_on_tuesday = closing_orders_at_noon(split) == [[(96.0, 104.0)], [(None, None)]]
    assert limit_waits_on_monday_and_is_gone_on_tuesday and closing_orders_on_monday_and_gone_on_tuesday
    assert what_filled(split) == [(MARKET, 10.0, 100.0, at(8))] and split.units_held[-1][2] == 40.0
    each_told_as_traded_nothing = sorted(ending for ending in split.endings if not ending[4]) == [
        (1, 0, at(7, 30), CANCELLED_AS_ITS_UNITS_CHANGED, False), (2, 0, at(7, 30), CANCELLED_AS_ITS_UNITS_CHANGED, False),
    ]
    assert each_told_as_traded_nothing
    placed_as_the_split_takes_effect_it_is_not_cancelled = replayed(MONDAY_AND_TUESDAY, Placer({at(6, day=23): [core_order(limit=98.0, units=10.0)]}), given=[SPLIT_AS_TUESDAY_STARTS])
    assert what_filled(placed_as_the_split_takes_effect_it_is_not_cancelled) == [(LIMIT, 10.0, 25.0, at(8, day=23))]


# A lot of 10 sold short at Monday's open at 100, with a stop at 104 and a target at 96, which Monday does not reach:
# without the split, the target buys the 10 back at Tuesday's open of 25. The split cancels both, and the account is
# short of 40.
def test_the_closing_orders_of_a_lot_sold_short_are_cancelled_as_its_units_change():
    short_with_its_closing_orders = Placer({at(7, 30): [core_order(units=-10.0, stop_loss=104.0, take_profit=96.0)]}, also_at=AT_NOON_EACH_DAY)
    unsplit = sold_short(MONDAY_AND_TUESDAY, short_with_its_closing_orders)
    assert what_filled(unsplit) == [(MARKET, -10.0, 100.0, at(8)), (TAKE_PROFIT, 10.0, 25.0, at(8, day=23))]
    split = sold_short(MONDAY_AND_TUESDAY, short_with_its_closing_orders, given=[SPLIT_AS_TUESDAY_STARTS])
    closing_orders_on_monday_and_gone_on_tuesday = closing_orders_at_noon(split) == [[(104.0, 96.0)], [(None, None)]]
    assert closing_orders_on_monday_and_gone_on_tuesday and what_filled(split) == [(MARKET, -10.0, 100.0, at(8))] and split.units_held[-1][2] == -40.0
    assert [ending for ending in split.endings if not ending[4]] == [(1, 0, at(7, 30), CANCELLED_AS_ITS_UNITS_CHANGED, False)]


# Nothing of the security is held as its units change. Each limit to buy 10 at 98 waits through Monday, whose low is 99;
# left standing, it would buy the new units at Tuesday's open of 25.
def test_an_order_waiting_as_its_security_s_units_change_is_cancelled_where_none_of_it_is_held():
    limit_order = [core_order(limit=98.0, units=10.0)]
    assert what_filled(replayed(MONDAY_AND_TUESDAY, Placer({at(7, 30): limit_order}))) == [(LIMIT, 10.0, 25.0, at(8, day=23))]
    split = replayed(MONDAY_AND_TUESDAY, Placer({at(7, 30): limit_order}, also_at=AT_NOON_EACH_DAY), given=[SPLIT_AS_TUESDAY_STARTS])
    limit_waits_on_monday_and_is_gone_on_tuesday = [len(orders_shown(shown)) for shown in split.shown] == [0, 1, 0]
    assert limit_waits_on_monday_and_is_gone_on_tuesday and what_filled(split) == [] and split.endings == [(1, 0, at(7, 30), CANCELLED_AS_ITS_UNITS_CHANGED, False)]
    until_tuesday_evening = [core_order(limit=98.0, units=10.0, expires=BEFORE_A_MOMENT, before=at(17, day=23))]
    assert what_filled(replayed(MONDAY_AND_TUESDAY, Placer({at(7, 30): until_tuesday_evening}), given=[SPLIT_AS_TUESDAY_STARTS])) == []
    unit_given_up_for_30 = event(at(6, day=23), cash_for_each_held=30.0, cash_known_from=at(6, day=23), unit_is_given_up=True, price_known_from=at(6, day=23))
    assert what_filled(replayed(MONDAY_AND_TUESDAY, Placer({at(7, 30): limit_order}), given=[unit_given_up_for_30])) == []
    split_in_two_at_nine_on_monday = [(at(8), 100.0, 101.0, 99.0, 100.0), (at(9), 50.0, 50.5, 49.5, 50.0)]
    two_splits = [
        event(at(9), units_for_each_held=2.0, cash_known_from=at(9), price_known_from=at(9)),
        event(at(9, day=23), units_for_each_held=2.0, cash_known_from=at(9, day=23), price_known_from=at(9, day=23)),
    ]
    assert what_filled(replayed(split_in_two_at_nine_on_monday, Placer({at(7, 30): limit_order}), given=two_splits)) == []
    with pytest.raises(ValueError, match="the events are given in the order of their moments"):
        replayed(split_in_two_at_nine_on_monday, Placer({at(7, 30): limit_order}), given=two_splits[::-1])


# As in a market open round the clock: Monday's evening ends at seven on Tuesday morning, as Tuesday's day starts.
SESSIONS_THAT_TOUCH = {**SESSIONS, "after_hours_end": [at(7, day=23), at(7, day=24)]}
ROUND_THE_CLOCK = {"regular": ["market", "limit", "stop"], "after-hours": ["market", "limit", "stop"]}


# Monday's last hour, from six on Tuesday morning, opens at 100 and goes down to 99.50; a limit to buy 10 at 99.75 waits
# from half past five. That hour's other prices and Tuesday's split, four units for one, both come at seven: the limit
# fills first, at 99.75, and its 10 units become 40. Had the split come first, it would have cancelled the limit.
def test_what_ends_at_a_moment_comes_before_what_starts_at_it():
    split_as_tuesday_starts = event(at(7, day=23), units_for_each_held=4.0, cash_known_from=at(7, day=23), price_known_from=at(7, day=23))
    monday_s_last_hour_then_tuesday_s_first = [(at(6, day=23), 100.0, 100.5, 99.5, 100.0), (at(7, day=23), 25.0, 25.2, 24.8, 25.0)]
    limit_that_waits_from_before_monday_s_last_hour = Placer({at(5, 30, day=23): [core_order(units=10.0, limit=99.75)]})
    result = replayed(
        monday_s_last_hour_then_tuesday_s_first, limit_that_waits_from_before_monday_s_last_hour, fills_in=ROUND_THE_CLOCK, sessions=SESSIONS_THAT_TOUCH, given=[split_as_tuesday_starts],
    )
    bought_as_that_hour_ends_then_split = what_filled(result) == [(LIMIT, 10.0, 99.75, at(7, day=23))] and result.units_held[-1][2] == 40.0
    assert bought_as_that_hour_ends_then_split and result.worth[-1] == 10_000.0 - 997.5 + 40.0 * 25.0


def test_an_order_cannot_be_changed_once_made():
    order = Order(security=FUND, units=1.0, order_type={"limit": {"price": 370.0}})
    with pytest.raises(dataclasses.FrozenInstanceError):
        order.order_type = {"stop": {"price": 380.0}}


EVERY_UNIT_OF_ITS_LOT = "an order states its units, its money, or every unit of its lot: one of them"


# A close is decided at half past seven, after a purchase of 2 units at seven opened lot 1.
def test_the_core_refuses_an_order_it_cannot_read():
    for order, refusal in (
        (core_order(units=1.0, order_type="trailing"), "order_type has no model trailing: its models are market, limit and stop"),
        (core_order(units=1.0, order_type="limit"), "order_type limit needs its price"),
        (core_order(units=1.0, order_type="limit", settings=[("price", 98.0), ("offset", 1.0)]), "order_type limit has no setting offset: its settings are price"),
        (core_order(units=1.0, order_type="limit", settings=[("price", "high")]), "order_type limit: price takes a number, not the text high"),
        (core_order(units=1.0, stop_loss=-1.0), "an order's stop-loss, an order of the type stop: order_type stop: price is -1, and must be a number of 0 or more"),
        (core_order(units=None), EVERY_UNIT_OF_ITS_LOT),
        (core_order(units=1.0, money=100.0), EVERY_UNIT_OF_ITS_LOT),
        (core_order(units=1.0, expires="tomorrow"), 'an order expires "when cancelled", "at the end of the day", "after bars" with after_bars, or "before a moment" with before; not "tomorrow"'),
        (core_order(units=1.0, expires=AFTER_BARS), 'an order expires "when cancelled"'),
        (core_order(limit=98.0, units=1.0, expires=AFTER_BARS, after_bars=0), "an order waits for one bar or more, not 0"),
        (core_order(units=0.0), "order 1 asks for nothing"),
        (core_order(limit=105.0, units=-1.0), "order 1 sells and names no lot: this broker does not sell its security short"),
        (core_order(lot=1, units=-1.0), "order 1 closes lot 1, which is not held"),
        ({**core_order(lot=1, units=-1.0), "security": 0}, "an order names the security it opens a lot in, or the lot it closes: one of them"),
    ):
        with pytest.raises(ValueError, match=re.escape(refusal)):
            replayed([BAR], Placer({at(7, 30): [order]}))
    for close, refusal in (
        (core_order(lot=1, limit=105.0, units=-1.0, stop_loss=96.0), "order 2 closes a lot and states closing orders: only an order that opens a lot states them"),
        (core_order(lot=1, money=-100.0), "order 2 closes a lot for a sum of money: a close states a number of units"),
        (core_order(lot=1, units=-1.0, fractions=True), "order 2 closes a lot and trades in fractions: a close trades in what its lot trades in"),
        (core_order(lot=1, units=1.0), "order 2 buys and names a lot held: a purchase opens a lot of its own"),
        (core_order(lot=1, units=-0.0005), "order 2 asks for 0.0005 units: units are counted to a thousandth"),
    ):
        with pytest.raises(ValueError, match=re.escape(refusal)):
            replayed([BAR], Placer({at(7): [core_order(units=2.0)], at(7, 30): [close]}))


def test_at_one_instant_sales_fill_first_and_a_sale_that_needs_units_bought_then_waits_for_those_purchases():
    all_the_cash_and_a_limit_below = Placer({at(7, 30): [core_order(units=10.0, stop_loss=96.0), core_order(limit=95.5, money=950.0)]})
    opens_below_the_stop_and_the_limit = [(at(8), 100.0, 101.0, 99.0, 100.0), (at(9), 95.0, 96.0, 94.0, 95.0)]
    both_at_the_open = what_filled(replayed(opens_below_the_stop_and_the_limit, all_the_cash_and_a_limit_below, cash=1000.0))
    assert both_at_the_open == [(MARKET, 10.0, 100.0, at(8)), (STOP_LOSS, -10.0, 95.0, at(9)), (LIMIT, 10.0, 95.0, at(9))]
    one_hour = [(at(8), 100.0, 101.0, 99.0, 100.0)]
    bought_and_sold = [(MARKET, 10.0, 100.0, at(8)), (MARKET, -10.0, 100.0, at(8))]
    ten_bought_and_ten_of_their_lot_closed_at_one_open = what_filled(replayed(one_hour, Placer({at(7, 30): [core_order(units=10.0)], at(7, 45): [core_order(lot=1, units=-10.0)]})))
    every_unit_closed_as_ten_are_bought = what_filled(replayed(one_hour, Placer({at(7, 30): [core_order(units=10.0)], at(7, 45): [core_order(lot=1, every_unit=True)]})))
    assert ten_bought_and_ten_of_their_lot_closed_at_one_open == bought_and_sold and every_unit_closed_as_ten_are_bought == bought_and_sold


def test_a_strategy_sees_its_orders_and_the_closing_orders_of_its_lots_and_can_cancel_an_order_still_waiting():
    held_then_stopped_in_the_next_bar = [(at(8), 100.0, 101.0, 97.0, 99.0), (at(9), 99.0, 100.0, 95.0, 96.0)]
    result = replayed(held_then_stopped_in_the_next_bar, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(also_at=(at(8, 30), at(9, 30), at(10, 30))))
    entry_waits = [(1, at(7, 30), 0, LIMIT, 98.0, None, 10.0, False, None, True)]
    then_its_lot_with_its_stop_and_target = [(1, 0, 10.0, 1.0, 0.0, 96.0, 102.0)]
    assert [orders_shown(shown) for shown in result.shown] == [[], entry_waits, [], []]
    assert [lots_shown(shown) for shown in result.shown] == [[], [], then_its_lot_with_its_stop_and_target, []]
    stopped_at_ten = [(LIMIT, 10.0, 98.0, at(9)), (STOP_LOSS, -10.0, 96.0, at(10))]
    assert what_filled(result) == stopped_at_ten and result.endings == [(1, 0, at(7, 30), FILLED, True), (1, 0, at(7, 30), THE_STOP_LOSS_FILLED, True)]
    for cancelled_at in (at(9), at(9, 30)):
        cancel_of_an_order_filled = replayed(held_then_stopped_in_the_next_bar, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(cancelled_at_each_moment={cancelled_at: [1]}))
        cancel_is_void_and_the_closing_orders_stay = what_filled(cancel_of_an_order_filled) == stopped_at_ten and cancel_of_an_order_filled.endings == result.endings
        assert cancel_is_void_and_the_closing_orders_stay
    lapsed = replayed(held_then_stopped_in_the_next_bar, Placer({at(7, 30): [core_order(limit=50.0, units=1.0, expires=AFTER_BARS, after_bars=1)]}, also_at=(at(8, 30), at(9, 30))))
    order_that_lapses_is_seen_until_it_lapses = [orders_shown(shown) for shown in lapsed.shown] == [[], [(1, at(7, 30), 0, LIMIT, 50.0, None, 1.0, False, None, True)], []]
    assert order_that_lapses_is_seen_until_it_lapses and lapsed.endings == [(1, 0, at(7, 30), LAPSED, False)]


def limit_at_97_cancelled_at(moment, bars, latency=0.0):
    result = replayed(bars, Placer({at(7, 30): [core_order(limit=97.0, units=10.0)]}, {moment: [1]}), latency=latency)
    return what_filled(result), result.endings


# A cancel decided before nine acts once the limit has met its first price, the open of eight, which does not reach
# 97; one that reaches the broker inside the hour from eight leaves that hour what it does.
def test_a_cancel_reaches_the_broker_as_an_order_does_and_a_bar_under_way_keeps_what_it_did():
    reaches_97_from_eight = [(at(8), 100.0, 101.0, 95.0, 99.0), (at(9), 99.0, 100.0, 98.0, 99.0)]
    filled_at_97, cancelled = ([(LIMIT, 10.0, 97.0, at(9))], [(1, 0, at(7, 30), FILLED, True)]), ([], [(1, 0, at(7, 30), CANCELLED, False)])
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
    costs = (0.0, 0.01, 1.0, 0.0, 0.1, 0.1, 0.2)
    all_the_cash_in_thousandths = Placer({at(7, 30): [core_order(money=1000.0, fractions=True)]})
    result = replayed([bar], all_the_cash_in_thousandths, costs=costs, cash=1000.0)
    moment, security, units, price, decided_at, received_at, what, fee, shown, number, in_its_bar = result.fills[0]
    paid = 100.0 * (1.0 + (0.001 + 0.001))
    bought_at_the_open_moved_by_half_the_spread_and_the_slippage = (price, shown) == (paid, 100.0)
    # 9.970 units cost 998.994, and the least fee of 1 makes 999.994; 9.971 would cost 1000.0942.
    least_fee_paid_from_the_sum = fee == 1.0 and units == 9.97 and abs(result.cash[0] - (1000.0 - 9.97 * paid - 1.0)) < 1e-9
    assert bought_at_the_open_moved_by_half_the_spread_and_the_slippage and least_fee_paid_from_the_sum
    in_whole_units = replayed([bar], Placer({at(7, 30): [core_order(money=1000.0)]}), costs=costs, cash=1000.0)
    assert in_whole_units.fills[0][2] == 9.0 and in_whole_units.fills[0][7] == 1.0 and abs(in_whole_units.cash[0] - (1000.0 - 9.0 * paid - 1.0)) < 1e-9
    fee_per_unit_above_the_least = (0.0, 0.01, 1.0, 0.0, 0.0, 0.0, 0.0)
    fills = replayed([bar], Placer({at(7, 30): [core_order(units=500.0)]}), costs=fee_per_unit_above_the_least, cash=100_000.0).fills
    assert fills[0][7] == 5.0
    fee_for_each_order_and_a_tenth_of_a_percent_of_the_value_traded = (2.0, 0.0, 0.0, 0.1, 0.0, 0.0, 0.0)
    fills = replayed([bar], Placer({at(7, 30): [core_order(units=10.0)]}), costs=fee_for_each_order_and_a_tenth_of_a_percent_of_the_value_traded).fills
    assert fills[0][7] == 2.0 + 0.001 * 10.0 * 100.0
    # 9.970 units cost 997, with a fee of 2 + 0.997; 9.971 would cost 997.1 + 2.9971 = 1000.0971.
    result = replayed([bar], all_the_cash_in_thousandths, costs=fee_for_each_order_and_a_tenth_of_a_percent_of_the_value_traded, cash=1000.0)
    assert result.fills[0][2] == 9.97 and abs(result.cash[0] - (1000.0 - 997.0 - 2.997)) < 1e-9
    fee_above_what_the_target_gains = (25.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    target_unknown = replayed([(at(8), 100.0, 103.0, 97.0, 100.0)], bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), costs=fee_above_what_the_target_gains)
    sold_at_102_less_its_fee_is_worth_less_than_held_at_a_close_of_100 = [case[5] for case in target_unknown.cases_that_cannot_be_told] == [TARGET_TAKEN]
    assert sold_at_102_less_its_fee_is_worth_less_than_held_at_a_close_of_100
    # 999.900 units cost 99,990, with a fee of 9.999; 999.901 would cost more than 100,000 with theirs.
    result = replayed([bar], Placer({at(7, 30): [core_order(money=100_000.0, fractions=True)]}), costs=fee_per_unit_above_the_least, cash=100_000.0)
    sum_buys_the_units_whose_price_and_fee_make_it = result.fills[0][2] == 999.9 and abs(result.fills[0][7] - 9.999) < 1e-9 and abs(result.cash[0] - (100_000.0 - 99_990.0 - 9.999)) < 1e-9
    assert sum_buys_the_units_whose_price_and_fee_make_it
    bracket = Placer({at(7, 30): [core_order(units=10.0, stop_loss=99.0, take_profit=103.0)]})
    stopped = replayed([bar, next_bar], bracket, costs=costs, cash=10_000.0)
    entry_fill, closing_order_fill = stopped.fills[0], stopped.fills[1]
    cautious_takes_the_stop = closing_order_fill[6] == STOP_LOSS
    sale_s_fee_is_paid_from_its_proceeds = abs(stopped.cash[-1] - (10_000.0 - 10.0 * entry_fill[3] - 1.0 + 10.0 * closing_order_fill[3] - 1.0)) < 1e-9
    assert sale_s_fee_is_paid_from_its_proceeds
    stop_pays_half_the_spread_and_its_slippage = closing_order_fill[3] == 99.0 * (1.0 - (0.001 + 0.002)) and closing_order_fill[8] == 99.0 and closing_order_fill[7] == 1.0
    assert cautious_takes_the_stop and stop_pays_half_the_spread_and_its_slippage
    target = replayed([bar, next_bar], bracket, costs=costs, cash=10_000.0, cautious=False).fills[1]
    limit_pays_neither = target[6] == TAKE_PROFIT and target[3] == 103.0 == target[8] and target[7] == 1.0
    assert limit_pays_neither
    seeing_its_worth = replayed([bar], Placer({at(7, 30): [core_order(units=10.0)]}, also_at=(at(8, 30),)), costs=costs)
    at_half_past_eight = seeing_its_worth.shown[-1]
    before_its_close_a_holding_is_shown_at_the_price_its_fill_was_shown = at_half_past_eight["prices"] == [100.0] and lots_shown(at_half_past_eight)[0][2] == 10.0
    assert before_its_close_a_holding_is_shown_at_the_price_its_fill_was_shown


# Each trade pays the least fee, a dollar.
def one_unit_bought_at_100_and_sold_for_half_a_dollar(cash):
    placer = Placer({at(7, 30): [core_order(units=1.0)], at(9): [core_order(lot=1, units=-1.0)]})
    result = replayed([(at(8), 100.0, 100.0, 100.0, 100.0), (at(9), 0.5, 0.5, 0.5, 0.5)], placer, costs=(0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0), cash=cash)
    return what_filled(result), result.cash, [ending for ending in result.endings if not ending[4]]


def test_no_fill_leaves_the_cash_below_nought():
    bought = (MARKET, 1.0, 100.0, at(8))
    fee_more_than_the_sale_and_the_cash_pay = one_unit_bought_at_100_and_sold_for_half_a_dollar(101.0)
    assert fee_more_than_the_sale_and_the_cash_pay == ([bought], [0.0, 0.0], [(2, 0, at(9), TRADED_NOTHING, False)])
    paid_to_the_last_cent = one_unit_bought_at_100_and_sold_for_half_a_dollar(101.5)
    assert paid_to_the_last_cent == ([bought, (MARKET, -1.0, 0.5, at(9))], [0.5, 0.0], [])


def in_new_york(*moment):
    return datetime(*moment, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)


FUND, NVIDIA = "US:SPY@2021-01-04", "US:NVDA@2021-01-04"
WHOLE_UNITS = BrokerProfile(name="whole_units", currency="USD", fills_in={"regular": ["market", "limit", "stop"]}, models={"penetration": {"distance": {"price": 0.0}}})


@pytest.fixture(scope="module")
def real_set():
    if not (REFINED_SET / "sessions.parquet").exists():
        pytest.skip(f"the refined set is not on this machine: {REFINED_SET}")
    with WorkingCopy(DATA) as working_copy:
        yield ServedDataset(dataset_declared_in(CONFIGS / "datasets" / "sp500.json"), REFINED_SET, working_copy)


def share_a_day_at_a_hundredth_below_its_last_close(context):
    close = context.bars("1day", values=("close",), subjects=[FUND], lookback=1)["close"][-1]
    return Decided(orders=(Order(security=FUND, units=1.0, order_type={"limit": {"price": round(close * 0.99, 2)}}, expires=AFTER_BARS, after_bars=1),))


DOLLAR_THROUGH = BrokerProfile(name="dollar_through", currency="USD", fills_in={"regular": ["market", "limit", "stop"]}, models={"penetration": {"distance": {"price": 1.0}}})


def values_of(profile):
    return {question: dict(values) for question, model, values in profile.models_in_full()}


# The refined set's ticks: a cent from a dollar up, a hundredth of a cent below.
def penetration_of(profile, price):
    penetration = values_of(profile)["penetration"]
    return penetration["price"] if "price" in penetration else penetration["count"] * (0.01 if price >= 1.0 else 0.0001)


ONE_TICK = BrokerProfile(name="one_tick", currency="USD", fills_in={"regular": ["market", "limit", "stop"]}, models={"units": "whole"})


def test_on_the_real_set_a_limit_a_day_fills_where_plain_python_says_it_does(real_set):
    days_of_2021 = [day for day in real_set.days if day.year == 2021]
    at_16_15 = [in_new_york(day.year, day.month, day.day, 16, 15) for day in days_of_2021]
    sessions = pl.read_parquet(REFINED_SET / "sessions.parquet").select("day", pl.col("after_hours_end").dt.epoch("ns"))
    bars = pl.read_parquet(REFINED_SET / "bars_1day" / "year=2021.parquet").filter(pl.col("security") == FUND).sort("day").join(sessions, on="day")
    bars = bars.with_columns(pl.coalesce(pl.col("close_known_at").dt.epoch("ns"), "after_hours_end").alias("known"))
    days, opens, lows, closes, known = (bars[column].to_list() for column in ("day", "open", "low", "close", "known"))
    fills_of_each = []
    for profile in (WHOLE_UNITS, DOLLAR_THROUGH, ONE_TICK):
        inside = account_replayed(real_set, DecidedInTheRun(decide=share_a_day_at_a_hundredth_below_its_last_close, at=at_16_15, securities=(FUND,)), profile, 1_000_000, "USD", filled_on="1day", valued_on="1day")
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
        assert inside.endings.filter(~pl.col("traded")).height == len(at_16_15) - len(expected)
        fills_of_each.append(of_the_engine)
    assert len(fills_of_each[1]) < len(fills_of_each[0])
    d74_s_one_tick_leaves_out_the_day_the_low_only_touched_the_limit = (len(fills_of_each[0]), len(fills_of_each[2])) == (43, 42)
    assert d74_s_one_tick_leaves_out_the_day_the_low_only_touched_the_limit and date(2021, 3, 23) in {day for day, price in fills_of_each[0]} - {day for day, price in fills_of_each[2]}


def bracket_each_day(context):
    close = context.bars("1day", values=("close",), subjects=[FUND], lookback=1)["close"][-1]
    stop_loss, take_profit = round(close * 0.995, 2), round(close * 1.005, 2)
    return Decided(orders=(Order(security=FUND, units=10.0, stop_loss=stop_loss, take_profit=take_profit),))


def test_on_the_real_set_brackets_settled_on_daily_bars_with_the_minute_bars_are_those_run_on_the_minute_bars(real_set):
    days_of_may_2022 = real_set.sessions.sort("day").filter((pl.col("day").dt.year() == 2022) & (pl.col("day").dt.month() == 5))["day"].to_list()
    at_nine = [in_new_york(day.year, day.month, day.day, 9, 0) for day in days_of_may_2022]
    each_day = DecidedInTheRun(decide=bracket_each_day, at=at_nine, securities=(FUND,))
    until = in_new_york(2022, 6, 1, 0, 0)
    by_the_rule = account_replayed(real_set, each_day, WHOLE_UNITS, 1_000_000, "USD", filled_on="1day", valued_on="1day", until=until)
    by_the_minutes = account_replayed(real_set, each_day, WHOLE_UNITS, 1_000_000, "USD", filled_on="1day", valued_on="1day", until=until, finer="1min")
    on_the_minute_bars = account_replayed(real_set, each_day, WHOLE_UNITS, 1_000_000, "USD", filled_on="1min", valued_on="1day", until=until)
    the_time_rule_holds_on_every_fill = all(replayed.time_rule_broken.height == 0 for replayed in (by_the_rule, by_the_minutes, on_the_minute_bars))
    assert all(replayed.account_does_not_balance.height == 0 for replayed in (by_the_rule, by_the_minutes, on_the_minute_bars))
    assert the_time_rule_holds_on_every_fill
    cases = by_the_minutes.cases_that_cannot_be_told
    assert cases.height >= 5 and cases.height == by_the_rule.cases_that_cannot_be_told.height and set(cases["settled_by"].to_list()) <= {"finer bars", "finer bars, then the rule"}
    assert set(by_the_rule.cases_that_cannot_be_told["settled_by"].to_list()) == {"the rule"} and on_the_minute_bars.cases_that_cannot_be_told.height == 0
    closing_orders = ("stop loss", "take profit")
    closing_order_and_its_day = [pl.col("order"), pl.col("kind"), pl.col("moment").dt.convert_time_zone("America/New_York").dt.date().alias("day")]
    closing_orders_by_the_minutes = by_the_minutes.fills.filter(pl.col("kind").is_in(closing_orders)).select(*closing_order_and_its_day).sort("order").rows()
    closing_orders_on_the_minute_bars = on_the_minute_bars.fills.filter(pl.col("kind").is_in(closing_orders)).select(*closing_order_and_its_day).sort("order").rows()
    assert closing_orders_by_the_minutes == closing_orders_on_the_minute_bars and len(closing_orders_by_the_minutes) == len(at_nine)
    # The day's first price is known at 9:31, on the daily bars and on the minute bars alike: the daily bar's is the
    # opening auction's, the first minute's is its first trade's, so the two can differ.
    at_the_day_s_first_price = (pl.col("in_its_bar") == "open") & (pl.col("moment").dt.convert_time_zone("America/New_York").dt.time() == datetime(2021, 1, 1, 9, 31).time())
    priced_inside_a_bar = [fills.filter(pl.col("kind").is_in(closing_orders) & ~at_the_day_s_first_price).select("order", "price_shown").sort("order").rows() for fills in (by_the_minutes.fills, on_the_minute_bars.fills)]
    assert priced_inside_a_bar[0] == priced_inside_a_bar[1]
    cautious_rule_never_takes_the_target = by_the_rule.cases_that_cannot_be_told.filter(pl.col("taken") == "the target").height == 0
    assert cautious_rule_never_takes_the_target
    hopeful = BrokerProfile(name="hopeful", currency="USD", fills_in={"regular": ["market", "limit", "stop"]}, models={"resolver": "optimistic", "penetration": {"distance": {"price": 0.0}}})
    by_hope = account_replayed(real_set, each_day, hopeful, 1_000_000, "USD", filled_on="1day", valued_on="1day", until=until).cases_that_cannot_be_told
    optimistic_rule_takes_the_target_wherever_it_may_come = by_hope["taken"].to_list() == ["the target" if target else "nothing" for target in by_hope["target"].to_list()]
    assert optimistic_rule_takes_the_target_wherever_it_may_come and "the target" in by_hope["taken"].to_list()
    entries = by_the_minutes.fills.filter(pl.col("kind") == "market").select("order", pl.col("price_shown").alias("entered_at"))
    with_their_entry = by_the_minutes.fills.filter(pl.col("kind").is_in(closing_orders)).join(entries, on="order")
    at_or_below = (pl.col("kind") == "stop loss") & (pl.col("price_shown") <= pl.col("entered_at"))
    at_or_above = (pl.col("kind") == "take profit") & (pl.col("price_shown") >= pl.col("entered_at"))
    stop_loss_sells_below_the_entry_and_a_take_profit_above = with_their_entry.select((at_or_below | at_or_above).all()).item()
    assert stop_loss_sells_below_the_entry_and_a_take_profit_above and with_their_entry.height == len(at_nine)


def short_bracket_each_day(context):
    close = context.bars("1day", values=("close",), subjects=[FUND], lookback=1)["close"][-1]
    stop_loss, take_profit = round(close * 1.005, 2), round(close * 0.995, 2)
    return Decided(orders=(Order(security=FUND, units=-10.0, stop_loss=stop_loss, take_profit=take_profit),))


SELLS_SHORT = BrokerProfile(
    name="sells_short", currency="USD", fills_in={"regular": ["market", "limit", "stop"]},
    models={"penetration": {"distance": {"price": 0.0}}, "short_selling": "always", "loan_interest": "nothing"},
)


# Ten shares of the fund sold short each morning of May 2022, with a stop-loss half a percent above the last close and a
# take-profit half a percent below it.
def test_on_the_real_set_short_brackets_settled_on_daily_bars_with_the_minute_bars_are_those_run_on_the_minute_bars(real_set):
    days_of_may_2022 = real_set.sessions.sort("day").filter((pl.col("day").dt.year() == 2022) & (pl.col("day").dt.month() == 5))["day"].to_list()
    at_nine = [in_new_york(day.year, day.month, day.day, 9, 0) for day in days_of_may_2022]
    each_day = DecidedInTheRun(decide=short_bracket_each_day, at=at_nine, securities=(FUND,))
    until = in_new_york(2022, 6, 1, 0, 0)
    by_the_rule = account_replayed(real_set, each_day, SELLS_SHORT, 1_000_000, "USD", filled_on="1day", valued_on="1day", until=until)
    by_the_minutes = account_replayed(real_set, each_day, SELLS_SHORT, 1_000_000, "USD", filled_on="1day", valued_on="1day", until=until, finer="1min")
    on_the_minute_bars = account_replayed(real_set, each_day, SELLS_SHORT, 1_000_000, "USD", filled_on="1min", valued_on="1day", until=until)
    the_time_rule_holds_on_every_fill = all(replayed.time_rule_broken.height == 0 for replayed in (by_the_rule, by_the_minutes, on_the_minute_bars))
    assert all(replayed.account_does_not_balance.height == 0 for replayed in (by_the_rule, by_the_minutes, on_the_minute_bars))
    assert the_time_rule_holds_on_every_fill
    cases = by_the_minutes.cases_that_cannot_be_told
    assert cases.height >= 5 and cases.height == by_the_rule.cases_that_cannot_be_told.height and set(cases["settled_by"].to_list()) <= {"finer bars", "finer bars, then the rule"}
    assert set(by_the_rule.cases_that_cannot_be_told["settled_by"].to_list()) == {"the rule"} and on_the_minute_bars.cases_that_cannot_be_told.height == 0
    closing_orders = ("stop loss", "take profit")
    closing_order_and_its_day = [pl.col("order"), pl.col("kind"), pl.col("moment").dt.convert_time_zone("America/New_York").dt.date().alias("day")]
    closing_orders_by_the_minutes = by_the_minutes.fills.filter(pl.col("kind").is_in(closing_orders)).select(*closing_order_and_its_day).sort("order").rows()
    closing_orders_on_the_minute_bars = on_the_minute_bars.fills.filter(pl.col("kind").is_in(closing_orders)).select(*closing_order_and_its_day).sort("order").rows()
    assert closing_orders_by_the_minutes == closing_orders_on_the_minute_bars and len(closing_orders_by_the_minutes) == len(at_nine)
    at_the_day_s_first_price = (pl.col("in_its_bar") == "open") & (pl.col("moment").dt.convert_time_zone("America/New_York").dt.time() == datetime(2021, 1, 1, 9, 31).time())
    priced_inside_a_bar = [fills.filter(pl.col("kind").is_in(closing_orders) & ~at_the_day_s_first_price).select("order", "price_shown").sort("order").rows() for fills in (by_the_minutes.fills, on_the_minute_bars.fills)]
    assert priced_inside_a_bar[0] == priced_inside_a_bar[1]
    cautious_rule_never_takes_the_target = by_the_rule.cases_that_cannot_be_told.filter(pl.col("taken") == "the target").height == 0
    assert cautious_rule_never_takes_the_target
    every_closing_order_buys_its_ten_back = by_the_minutes.fills.filter(pl.col("kind").is_in(closing_orders))["units"].to_list() == [10.0] * len(at_nine)
    assert every_closing_order_buys_its_ten_back and by_the_minutes.fills.filter(pl.col("kind") == "market")["units"].to_list() == [-10.0] * len(at_nine)
    sales = by_the_minutes.fills.filter(pl.col("kind") == "market").select("order", pl.col("price_shown").alias("sold_at"))
    with_their_sale = by_the_minutes.fills.filter(pl.col("kind").is_in(closing_orders)).join(sales, on="order")
    at_or_above = (pl.col("kind") == "stop loss") & (pl.col("price_shown") >= pl.col("sold_at"))
    at_or_below = (pl.col("kind") == "take profit") & (pl.col("price_shown") <= pl.col("sold_at"))
    stop_loss_buys_above_the_sale_and_a_take_profit_below = with_their_sale.select((at_or_above | at_or_below).all()).item()
    assert stop_loss_buys_above_the_sale_and_a_take_profit_below and with_their_sale.height == len(at_nine)
    both_kinds = set(with_their_sale["kind"].to_list()) == set(closing_orders)
    assert both_kinds


def all_the_cash_in_the_fund(context):
    return Decided(orders=(Order(security=FUND, money=context.portfolio.cash),))


def test_on_the_real_set_a_purchase_with_costs_pays_them_as_plain_arithmetic_says(real_set):
    with_costs = BrokerProfile(name="with_costs", currency="USD", fills_in={"regular": ["market"]}, models={"fees": {"by_parts": {"per_order": 1.0}}, "spread": {"fixed": {"half_spread_percentage_of_price": 0.01}}, "slippage": {"by_order_kind": {"market_percentage_of_price": 0.02}}})
    all_the_cash = DecidedInTheRun(decide=all_the_cash_in_the_fund, at=[in_new_york(2021, 1, 4, 9, 0)], securities=(FUND,))
    bought = account_replayed(real_set, all_the_cash, with_costs, 10_000, "USD", filled_on="1day", valued_on="1day", until=in_new_york(2021, 2, 1, 0, 0))
    first_day = pl.read_parquet(REFINED_SET / "bars_1day" / "year=2021.parquet").filter(pl.col("security") == FUND).sort("day")
    opening_price = first_day["open"][0]
    paid = opening_price * (1.0 + (0.0001 + 0.0002))
    units = (10_000.0 - 1.0) // paid
    assert bought.fills.select("units", "price", "price_shown", "fee").rows() == [(units, paid, opening_price, 1.0)]
    last_close = first_day.filter(pl.col("day") == date(2021, 1, 29))["close"].item()
    assert abs(bought.at_each_close["worth"][-1] - (10_000.0 - units * paid - 1.0 + units * last_close)) < 1e-9


# The first decision puts half its cash in the fund; each places a stop for the next day; the first two each place a
# limit at a dollar, which never fills, and the second and third cancel the one they are shown waiting.
class StopsHalfTheCashAndCancels:
    def __init__(self):
        self.decisions = 0

    def __call__(self, context):
        self.decisions += 1
        close = context.bars("1day", values=("close",), subjects=[FUND], lookback=1)["close"][-1]
        stop_order = Order(security=FUND, units=1.0, order_type={"stop": {"price": round(close * 1.01, 2)}}, expires=AFTER_BARS, after_bars=1)
        at_a_dollar = Order(security=FUND, units=1.0, order_type={"limit": {"price": 1.0}})
        waiting_at_a_dollar = tuple(order.order for order in context.portfolio.orders_waiting if order.price == 1.0)
        if self.decisions == 1:
            return Decided(orders=(Order(security=FUND, money=0.5 * context.portfolio.cash), stop_order, at_a_dollar))
        if self.decisions == 2:
            return Decided(orders=(stop_order, at_a_dollar), cancel=waiting_at_a_dollar)
        return Decided(orders=(stop_order,), cancel=waiting_at_a_dollar)


class OrdersItSaw:
    def __init__(self, strategy):
        self.strategy, self.seen, self.lots_seen = strategy, [], []

    def __call__(self, context):
        self.seen.append([(order.order, order.kind, order.price, order.money, order.units) for order in context.portfolio.orders_waiting])
        self.lots_seen.append([(lot.lot, lot.units, lot.stop_loss, lot.take_profit) for lot in context.portfolio.lots])
        return self.strategy(context)


def test_on_the_real_set_stops_a_sum_cancels_and_the_end_of_the_day_are_taken_as_they_are_stated(real_set):
    days_of_2021 = [day for day in real_set.days if day.year == 2021][:40]
    at_16_15 = [in_new_york(day.year, day.month, day.day, 16, 15) for day in days_of_2021]
    seeing = OrdersItSaw(StopsHalfTheCashAndCancels())
    inside = account_replayed(real_set, DecidedInTheRun(decide=seeing, at=at_16_15, securities=(FUND,)), WHOLE_UNITS, 1_000_000, "USD", filled_on="1day", valued_on="1day")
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
    half_the_cash_is_a_market_order_at_the_next_open = inside.fills.filter(pl.col("kind") == "market").select("units", "price").rows() == [((500_000.0 // opens[1]), opens[1])]
    assert half_the_cash_is_a_market_order_at_the_next_open
    # The first decision's orders take ids 1 to 3: the market order of half its cash, the stop and the limit at a dollar;
    # the second's, 4 and 5.
    at_a_dollar = [[row for row in seen if row[2] == 1.0] for seen in seeing.seen[1:4]]
    each_cancelled_by_the_decision_that_sees_it = at_a_dollar == [[(3, "limit", 1.0, None, 1.0)], [(5, "limit", 1.0, None, 1.0)], []]
    assert each_cancelled_by_the_decision_that_sees_it
    assert inside.endings.filter(pl.col("order").is_in([3, 5])).select("order", "ending").rows() == [(3, "cancelled"), (5, "cancelled")]
    until_the_end_of_the_day = DecidedInTheRun(decide=two_stops_until_the_end_of_the_day, at=[in_new_york(2021, 1, 4, 16, 15)], securities=(FUND,))
    next_session_s_end = account_replayed(real_set, until_the_end_of_the_day, WHOLE_UNITS, 1_000_000, "USD", filled_on="1day", valued_on="1day", until=in_new_york(2021, 1, 9, 0, 0))
    fills_on_the_next_day_and_not_the_one_after = next_session_s_end.fills.select(pl.col("moment").dt.convert_time_zone("America/New_York").dt.date(), "price").rows() == [(days[1], 372.0)]
    assert fills_on_the_next_day_and_not_the_one_after and opens[1] < 372.0 <= highs[1] < 374.0 <= highs[2]
    two_minutes_late = BrokerProfile(name="two_minutes_late", currency="USD", fills_in={"regular": ["market", "limit", "stop"]}, models={"latency": {"fixed": {"seconds": 120}}})
    minute_before_the_close = DecidedInTheRun(decide=two_stops_until_the_end_of_the_day, at=[in_new_york(2021, 1, 4, 15, 59)], securities=(FUND,))
    reaching_the_broker_after_it = account_replayed(real_set, minute_before_the_close, two_minutes_late, 1_000_000, "USD", filled_on="1day", valued_on="1day", until=in_new_york(2021, 1, 9, 0, 0))
    its_day_is_the_next = reaching_the_broker_after_it.fills.select(pl.col("moment").dt.convert_time_zone("America/New_York").dt.date(), "price").rows() == [(days[1], 372.0)]
    assert its_day_is_the_next


def two_stops_until_the_end_of_the_day(context):
    return Decided(orders=(
        Order(security=FUND, units=1.0, order_type={"stop": {"price": 372.0}}, expires=AT_THE_END_OF_THE_DAY), Order(security=FUND, units=1.0, order_type={"stop": {"price": 374.0}}, expires=AT_THE_END_OF_THE_DAY),
    ))


# NVIDIA's shares split ten for one on 2024-06-10.
class TenNvidiaSharesWithTheirClosingOrdersAndALimit:
    def __init__(self):
        self.decisions = 0

    def __call__(self, context):
        self.decisions += 1
        if self.decisions > 1:
            return Decided()
        return Decided(orders=(Order(security=NVIDIA, units=10.0, stop_loss=1000.0, take_profit=1300.0), Order(security=NVIDIA, units=10.0, order_type={"limit": {"price": 1100.0}})))


def test_on_the_real_set_nvidia_s_split_cancels_the_orders_waiting_and_the_closing_orders_of_the_lot_held(real_set):
    seeing = OrdersItSaw(TenNvidiaSharesWithTheirClosingOrdersAndALimit())
    at_nine = [in_new_york(2024, 6, day, 9, 0) for day in (3, 7, 10)]
    split = account_replayed(real_set, DecidedInTheRun(decide=seeing, at=at_nine, securities=(NVIDIA,)), WHOLE_UNITS, 100_000, "USD", filled_on="1day", valued_on="1day", until=in_new_york(2024, 6, 15, 0, 0))
    bars = pl.read_parquet(REFINED_SET / "bars_1day" / "year=2024.parquet").filter(pl.col("security") == NVIDIA).sort("day").filter(pl.col("day").is_between(date(2024, 6, 3), date(2024, 6, 7)))
    nothing_reaches_the_orders_before_the_split = bars["low"].min() > 1100.0 and bars["high"].max() < 1300.0
    assert nothing_reaches_the_orders_before_the_split and split.fills.select("kind", "units", "price").rows() == [("market", 10.0, bars["open"][0])]
    limit_waits_before_the_split_and_is_gone_after = [[row[0] for row in seen] for seen in seeing.seen] == [[], [2], []]
    lot_s_closing_orders_before_the_split_and_none_after = seeing.lots_seen == [[], [(1, 10.0, 1000.0, 1300.0)], [(1, 100.0, None, None)]]
    assert limit_waits_before_the_split_and_is_gone_after and lot_s_closing_orders_before_the_split_and_none_after and split.units_held["units"][-1] == 100.0
    assert split.endings.filter(~pl.col("traded")).select("order", "ending").sort("order").rows() == [(1, "cancelled as its security's units changed"), (2, "cancelled as its security's units changed")]


# The split cancels the closing orders of the lot held. At its third decision, on the morning of the split, the strategy
# states them again in the new shares: a tenth of each price.
class ClosingOrdersStatedAgainAfterTheSplit:
    def __init__(self):
        self.decisions = 0

    def __call__(self, context):
        self.decisions += 1
        if self.decisions == 1:
            return Decided(orders=(Order(security=NVIDIA, units=10.0, stop_loss=1000.0, take_profit=1300.0),))
        if self.decisions == 3:
            return Decided(closing_orders=(ClosingOrders(lot=1, stop_loss=100.0, take_profit=130.0),))
        return Decided()


# After the split NVIDIA's daily highs are 123.10, 122.87, 126.88 and 129.80, and on 2024-06-14 it opens at 129.96 and
# goes up to 132.84: the take-profit stated again sells the 100 shares at 130 that day.
def test_on_the_real_set_closing_orders_stated_again_after_nvidia_s_split_close_the_lot(real_set):
    at_nine = [in_new_york(2024, 6, day, 9, 0) for day in (3, 7, 10)]
    stated_again = account_replayed(
        real_set, DecidedInTheRun(decide=ClosingOrdersStatedAgainAfterTheSplit(), at=at_nine, securities=(NVIDIA,)), WHOLE_UNITS, 100_000, "USD", filled_on="1day", valued_on="1day",
        until=in_new_york(2024, 6, 15, 0, 0),
    )
    bars = pl.read_parquet(REFINED_SET / "bars_1day" / "year=2024.parquet").filter(pl.col("security") == NVIDIA).sort("day")
    after_the_split = bars.filter(pl.col("day").is_between(date(2024, 6, 10), date(2024, 6, 14)))
    first_day_that_reaches_130 = after_the_split.filter(pl.col("high") >= 130.0).row(0, named=True)
    it_opens_below_and_never_falls_to_100 = first_day_that_reaches_130["open"] < 130.0 and after_the_split["low"].min() > 100.0
    assert first_day_that_reaches_130["day"] == date(2024, 6, 14) and it_opens_below_and_never_falls_to_100
    bought_at = bars.filter(pl.col("day") == date(2024, 6, 3))["open"][0]
    assert stated_again.fills.select("kind", "units", "price").rows() == [("market", 10.0, bought_at), ("take profit", -100.0, 130.0)]
    assert stated_again.fills["moment"].dt.convert_time_zone("America/New_York").dt.date().to_list() == [date(2024, 6, 3), date(2024, 6, 14)]
    the_broker_had_them_as_they_were_decided = stated_again.fills.select("decided_at", "received_at").row(1) == (at_nine[2], at_nine[2])
    assert the_broker_had_them_as_they_were_decided
    assert stated_again.endings.select("order", "ending", "traded").rows() == [
        (1, "filled", True), (1, "cancelled as its security's units changed", False), (2, "closing orders stated", False), (1, "the take-profit filled", True),
    ]
    assert stated_again.units_held.filter(pl.col("moment") == stated_again.units_held["moment"].max())["units"].to_list() in ([], [0.0])


COSTCO = "US:COST@2021-01-04"


# On 2025-03-31 the official high, $995.00, is from a trade off the exchange's book; no minute of the session traded
# above $948.56.
def costco_share_with_a_target_at_960(context):
    return Decided(orders=(Order(security=COSTCO, units=1.0, take_profit=960.0),))


def test_on_the_real_set_a_run_fills_on_the_bars_it_names_as_the_set_states_them(real_set):
    at_nine = DecidedInTheRun(decide=costco_share_with_a_target_at_960, at=[in_new_york(2025, 3, 31, 9, 0)], securities=(COSTCO,))
    until = in_new_york(2025, 4, 1, 0, 0)
    on_the_daily_bars = account_replayed(real_set, at_nine, WHOLE_UNITS, 10_000, "USD", filled_on="1day", valued_on="1day", until=until)
    on_the_minute_bars = account_replayed(real_set, at_nine, WHOLE_UNITS, 10_000, "USD", filled_on="1min", valued_on="1day", until=until)
    sold_at_the_target_the_daily_high_reached = on_the_daily_bars.fills.select("kind", "price").rows() == [("market", 922.36), ("take profit", 960.0)]
    held_where_no_minute_reached_it = on_the_minute_bars.fills["kind"].to_list() == ["market"]
    assert sold_at_the_target_the_daily_high_reached and held_where_no_minute_reached_it
    assert on_the_daily_bars.time_rule_broken.height == 0 and on_the_minute_bars.time_rule_broken.height == 0


def test_orders_are_refused_where_they_cannot_be_placed(tmp_path, real_set):
    with pytest.raises(ValueError, match="states its units, its money, or every unit of its lot: one of them, and not nought"):
        Order(security=FUND)
    with pytest.raises(ValueError, match="states its units, its money, or every unit of its lot: one of them, and not nought"):
        Order(security=FUND, units=0.0)
    with pytest.raises(ValueError, match="names the security it opens a lot in, or the lot it closes: one of them"):
        Order(security=FUND, lot=1, units=-1.0)
    with pytest.raises(ValueError, match=re.escape("an order for US:SPY@2021-01-04: order_type has no model trailing: its models are market, limit and stop")):
        Order(security=FUND, units=1.0, order_type="trailing")
    with pytest.raises(ValueError, match=re.escape("an order for US:SPY@2021-01-04: order_type stop needs its price")):
        Order(security=FUND, units=1.0, order_type={"stop": {}})
    with pytest.raises(ValueError, match="expires when cancelled, at the end of the day, or after bars with their number"):
        Order(security=FUND, units=1.0, expires=AFTER_BARS)
    with pytest.raises(ValueError, match="waits for one bar or more, not 0"):
        Order(security=FUND, units=1.0, expires=AFTER_BARS, after_bars=0)
    with pytest.raises(ValueError, match="has a stop-loss of 2.0, at or above its take-profit of 1.0"):
        Order(security=FUND, units=1.0, stop_loss=2.0, take_profit=1.0)
    for sold_short in ({"units": -1.0}, {"money": -100.0}):
        with pytest.raises(ValueError, match="sells short with a stop-loss of 1.0, at or below its take-profit of 2.0"):
            Order(security=FUND, stop_loss=1.0, take_profit=2.0, **sold_short)
        with pytest.raises(ValueError, match="sells short with a stop-loss of 2.0, at or below its take-profit of 2.0"):
            Order(security=FUND, stop_loss=2.0, take_profit=2.0, **sold_short)
        assert Order(security=FUND, stop_loss=2.0, take_profit=1.0, **sold_short).stop_loss == 2.0
    selling_what_no_lot_holds = DecidedInTheRun(decide=sale_of_the_fund, at=[in_new_york(2022, 1, 3, 9, 0)], securities=(FUND,))
    with pytest.raises(ValueError, match="order 1 sells and names no lot: this broker does not sell its security short"):
        account_replayed(real_set, selling_what_no_lot_holds, WHOLE_UNITS, 1000, "USD", filled_on="1day", valued_on="1day", until=in_new_york(2022, 1, 5, 0, 0))
    stating_them_for_no_lot = DecidedInTheRun(decide=closing_orders_for_a_lot_not_held, at=[in_new_york(2022, 1, 3, 9, 0)], securities=(FUND,))
    with pytest.raises(ValueError, match="closing orders 1 are stated for lot 9, which is not held"):
        account_replayed(real_set, stating_them_for_no_lot, WHOLE_UNITS, 1000, "USD", filled_on="1day", valued_on="1day", until=in_new_york(2022, 1, 5, 0, 0))
    with pytest.raises(ValueError, match="sp500 states no bars of 1hour with their open, high, low and close and their length"):
        account_replayed(real_set, DecidedInTheRun(decide=bracket_each_day, at=[in_new_york(2022, 1, 3, 9, 0)], securities=(FUND,)), WHOLE_UNITS, 1000, "USD", filled_on="1day", valued_on="1day", finer="1hour")
    folder = tmp_path / "refined" / "funds"
    folder.mkdir(parents=True)
    pl.DataFrame({"fund": ["F1"], "currency": ["USD"]}).write_parquet(folder / "funds.parquet")
    values = [("F1", datetime(2021, 11, 22, 8, tzinfo=timezone.utc), 10.0, datetime(2021, 11, 22, 16, tzinfo=timezone.utc))]
    pl.DataFrame(values, schema={"fund": pl.String, "opens_at": MOMENT, "value": pl.Float64, "published_at": MOMENT}, orient="row").write_parquet(folder / "values.parquet")
    with_no_high_or_low = SeriesTable(
        name="values", subject="fund", time="opens_at", start="opens_at", interval="1day", price_at_its_start="value", price_at_its_end="value", length=timedelta(hours=8),
        known_times=(KnownTime(("value",), column="published_at"),), known_by=timedelta(0),
    )
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(Dataset(name="funds", subjects_table="funds", subjects_column="fund", currency_column="currency", sessions=ALWAYS_OPEN, series=(with_no_high_or_low,)), folder, working_copy)
        limit_order = DecidedInTheRun(decide=limit_on_the_fund_f1, at=[datetime(2021, 11, 22, 7, tzinfo=timezone.utc)], securities=("F1",))
        with pytest.raises(ValueError, match="funds states no highest and lowest prices of its bars of 1day, so no order that waits for a level, such as a limit or a stop, or has closing orders, fills on them"):
            account_replayed(funds, limit_order, WHOLE_UNITS, 1000, "USD", filled_on="1day", valued_on="1day")
        until_the_end_of_the_day = DecidedInTheRun(decide=market_order_until_the_end_of_the_day, at=[datetime(2021, 11, 22, 7, tzinfo=timezone.utc)], securities=("F1",))
        with pytest.raises(ValueError, match="funds is always open, so an order cannot wait until the end of the day"):
            account_replayed(funds, until_the_end_of_the_day, WHOLE_UNITS, 1000, "USD", filled_on="1day", valued_on="1day")
        cancelling_what_was_never_placed = DecidedInTheRun(decide=cancelling_an_order_never_placed, at=[datetime(2021, 11, 22, 7, tzinfo=timezone.utc)], securities=("F1",))
        with pytest.raises(ValueError, match="no order 7 was placed before this decision"):
            account_replayed(funds, cancelling_what_was_never_placed, WHOLE_UNITS, 1000, "USD", filled_on="1day", valued_on="1day")
        for_a_lot_not_held = DecidedInTheRun(decide=closing_orders_for_a_lot_not_held, at=[datetime(2021, 11, 22, 7, tzinfo=timezone.utc)], securities=("F1",))
        with pytest.raises(ValueError, match="funds states no highest and lowest prices of its bars of 1day, so no order that waits for a level, such as a limit or a stop, or has closing orders, fills on them"):
            account_replayed(funds, for_a_lot_not_held, WHOLE_UNITS, 1000, "USD", filled_on="1day", valued_on="1day")
        naming_another = DecidedInTheRun(decide=order_for_another_fund, at=[datetime(2021, 11, 22, 7, tzinfo=timezone.utc)], securities=("F1",))
        with pytest.raises(ValueError, match="names F2, which the run was not told it may hold"):
            account_replayed(funds, naming_another, WHOLE_UNITS, 1000, "USD", filled_on="1day", valued_on="1day")


def sale_of_the_fund(context):
    return Decided(orders=(Order(security=FUND, units=-1.0),))


def limit_on_the_fund_f1(context):
    return Decided(orders=(Order(security="F1", units=1.0, order_type={"limit": {"price": 9.0}}),))


def market_order_until_the_end_of_the_day(context):
    return Decided(orders=(Order(security="F1", units=1.0, expires=AT_THE_END_OF_THE_DAY),))


def cancelling_an_order_never_placed(context):
    return Decided(cancel=(7,))


def closing_orders_for_a_lot_not_held(context):
    return Decided(closing_orders=(ClosingOrders(lot=9, stop_loss=5.0),))


def order_for_another_fund(context):
    return Decided(orders=(Order(security="F2", units=1.0),))

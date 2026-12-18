import math
import re

import pytest

from dokimos import _core
from dokimos.broker.profiles import every_way
from replays import CENT, ONE_HOUR, SESSIONS, core_order, at, replayed_on_hourly_bars
from test_orders import STOP, Placer, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102, replayed

INFINITE = math.inf
BAR, NEXT_BAR = (at(8), 100.0, 104.0, 96.0, 101.0), (at(9), 101.0, 102.0, 98.0, 100.0)
US_TICKS = [(0.0, 0.0001), (1.0, 0.01)]


# One security's hourly bars, each (start, open, high, low, close), replayed by the ways given: (concept, way,
# parameters), each concept left out at its default.
def replayed_by(ways, bars, placer, cash=100_000.0, sessions=SESSIONS, ticks=CENT):
    decided = sorted(set(placer.orders_at_each_moment) | set(placer.cancelled_at_each_moment) | set(placer.also_at))
    return replayed_on_hourly_bars(bars, placer, decided, ways, cash=cash, sessions=sessions, ticks=ticks)


def buy_limit(price):
    return Placer({at(7, 30): [core_order(limit=price, units=1.0)]})


def prices_filled(ways, bars, placer, ticks=CENT):
    return [fill[3] for fill in replayed_by(ways, bars, placer, ticks=ticks)[0]]


def test_a_limit_must_go_through_by_one_tick_by_default_and_a_level_with_a_floating_point_remainder_meets_its_price():
    touched_at_98, through_by_a_cent = [(at(8), 100.0, 101.0, 98.0, 100.0)], [(at(8), 100.0, 101.0, 97.99, 100.0)]
    bare_touch_fills_no_buy_limit_by_default = prices_filled((), touched_at_98, buy_limit(98.0)) == []
    assert bare_touch_fills_no_buy_limit_by_default and prices_filled((), through_by_a_cent, buy_limit(98.0)) == [98.0]
    no_penetration = [("penetration", "distance", [("price", 0.0)])]
    assert prices_filled(no_penetration, touched_at_98, buy_limit(98.0)) == [98.0]
    under_a_dollar_a_tick_is_a_hundredth_of_a_cent = [(at(8), 0.60, 0.61, 0.5799, 0.60)]
    assert prices_filled((), under_a_dollar_a_tick_is_a_hundredth_of_a_cent, buy_limit(0.58), ticks=US_TICKS) == [0.58]
    assert prices_filled((), [(at(8), 0.60, 0.61, 0.58, 0.60)], buy_limit(0.58), ticks=US_TICKS) == []
    worked_out_with_a_remainder = 94.82000000000001
    assert worked_out_with_a_remainder != 94.82 and prices_filled(no_penetration, [(at(8), 95.0, 96.0, 94.82, 95.5)], buy_limit(worked_out_with_a_remainder)) == [worked_out_with_a_remainder]


def test_a_limit_is_refused_where_the_penetration_counts_ticks_and_the_dataset_states_none_and_tick_sizes_must_rise():
    touched_below = [(at(8), 100.0, 101.0, 97.0, 100.0)]
    with pytest.raises(ValueError, match="the profile's penetration counts the dataset's ticks, and the dataset states no tick sizes"):
        replayed_by((), touched_below, buy_limit(98.0), ticks=[])
    market_order_needs_no_tick = prices_filled((), touched_below, Placer({at(7, 30): [core_order(units=1.0)]}), ticks=[])
    by_distance_a_limit_needs_none = prices_filled([("penetration", "distance", [("price", 0.0)])], touched_below, buy_limit(98.0), ticks=[])
    assert market_order_needs_no_tick == [100.0] and by_distance_a_limit_needs_none == [98.0]
    for wrong in ([(1.0, 0.01), (0.0, 0.0001)], [(0.0, 0.0)], [(0.0, float("nan"))]):
        with pytest.raises(ValueError, match=re.escape("the tick sizes are (the lowest price of a band, its tick), the bands rising and each tick above nought")):
            replayed_by((), touched_below, buy_limit(98.0), ticks=wrong)


# Whether the account's worth at each moment it was valued is its cash and the units it held at the official price,
# here the close of the bar that ends then (§7.9, accounting).
def accounts_balance(replayed, bars):
    fills, valued_at, cash, worth, units_held = replayed[:5]
    close_at_each_end = {start + ONE_HOUR: close for start, opened, high, low, close in bars}
    held_at_each_moment = {}
    for moment, security, units in units_held:
        held_at_each_moment[moment] = held_at_each_moment.get(moment, 0.0) + units * close_at_each_end[moment]
    return all(abs(each - (in_cash + held_at_each_moment.get(moment, 0.0))) < 1e-6 for moment, in_cash, each in zip(valued_at, cash, worth))


def test_every_way_of_every_concept_runs_at_its_defaults_and_the_accounts_balance_with_it():
    bracket_and_a_limit = Placer({at(7, 30): [core_order(units=10.0, stop_loss=97.0, take_profit=103.0), core_order(limit=98.0, units=5.0, number=2)]})
    for concept, ways in every_way().items():
        for way in ways:
            replayed = replayed_by([(concept, way, [])], [BAR, NEXT_BAR], bracket_and_a_limit)
            assert replayed[0], f"{concept} {way} filled nothing"
            assert accounts_balance(replayed, [BAR, NEXT_BAR]), f"{concept} {way}: the accounts do not balance"


def test_every_way_keeps_its_concept_s_contract():
    told = _core.contracts_of_the_ways()
    asked_of_each = {(concept, way): asked for concept, way, asked, problems in told}
    every_way_of_every_concept = {(concept, way) for concept, ways in every_way().items() for way in ways} | {("order_type", name) for name, parameters in _core.order_types()}
    assert set(asked_of_each) == every_way_of_every_concept and min(asked_of_each.values()) > 0
    assert [problem for concept, way, asked, problems in told for problem in problems] == []


def test_a_concept_a_profile_leaves_out_takes_its_default_and_every_way_is_listed_with_its_parameters():
    assert _core.ways_in_full([]) == [
        ("latency", "fixed", [("seconds", 0.0)]),
        ("units", "whole", []),
        ("fees", "by_parts", [("per_order", 0.0), ("per_unit", 0.0), ("least", 0.0), ("share_of_the_trade", 0.0)]),
        ("spread", "fixed", [("half_spread", 0.0)]),
        ("slippage", "by_order_kind", [("market", 0.0), ("stop", 0.0)]),
        ("penetration", "ticks", [("count", 1.0)]),
        ("fill_probability", "always", []),
        ("resolver", "cautious", []),
        ("data_delay", "fixed", [("seconds", 0.0)]),
        ("settlement", "at_once", []),
        ("not_enough_cash", "trimmed", []),
        ("orders_when_units_change", "cancelled", []),
        ("event_cash", "on_the_pay_date", []),
        ("fractions_after_events", "kept", []),
        ("exits_with_no_payout", "stop_the_run", []),
        ("cash_interest", "at_the_rate", [("less", 0.0)]),
    ]
    bars = [(at(8), 100.0, 103.0, 95.0, 100.0), (at(9), 100.0, 101.0, 99.0, 100.5)]
    by_default = replayed_by((), bars, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), cash=10_000.0)
    with_the_defaults_named = replayed(bars, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), whole_units=True)
    assert by_default == with_the_defaults_named and len(by_default[0]) == 2
    nought_or_more = (0.0, 0.0, INFINITE, False)
    assert every_way() == {
        "latency": {"fixed": [("seconds", *nought_or_more)]},
        "units": {"whole": [], "fractional": []},
        "fees": {"by_parts": [(name, *nought_or_more) for name in ("per_order", "per_unit", "least", "share_of_the_trade")]},
        "spread": {"fixed": [("half_spread", *nought_or_more)]},
        "slippage": {"by_order_kind": [("market", *nought_or_more), ("stop", *nought_or_more)]},
        "penetration": {"ticks": [("count", 1.0, 0.0, INFINITE, True)], "distance": [("price", *nought_or_more)]},
        "fill_probability": {"always": []},
        "resolver": {"cautious": [], "optimistic": []},
        "data_delay": {"fixed": [("seconds", *nought_or_more)]},
        "settlement": {"at_once": []},
        "not_enough_cash": {"trimmed": []},
        "orders_when_units_change": {"cancelled": []},
        "event_cash": {"on_the_pay_date": [], "as_the_day_starts": []},
        "fractions_after_events": {"kept": []},
        "exits_with_no_payout": {"stop_the_run": []},
        "cash_interest": {"at_the_rate": [("less", 0.0, 0.0, float("inf"), False)], "nothing": []},
    }


# A decision that places nothing and counts the times it is asked: at half past seven and half past nine.
class DecisionThatCounts:
    def __init__(self):
        self.asked = 0
        self.orders_at_each_moment, self.cancelled_at_each_moment, self.also_at = {}, {}, (at(7, 30), at(9, 30))

    def __call__(self, *, moment, cash, receivable, units, worth_of_each_holding, fills_since_the_decision_before, orders_not_yet_filled):
        self.asked += 1
        return {"shares": {}, "orders": [], "cancelled": []}


REFUSED = (
    ([("fees", "flat", [])], "fees has no way flat: its ways are by_parts"),
    ([("units", "in_lots", [])], "units has no way in_lots: its ways are whole and fractional"),
    (
        [("costs", "by_parts", [])],
        "a profile names the concept costs, and the concepts, with their ways, are latency: fixed; units: whole and fractional; fees: by_parts; spread: fixed; "
        "slippage: by_order_kind; penetration: ticks and distance; fill_probability: always; resolver: cautious and optimistic; data_delay: fixed; settlement: at_once; not_enough_cash: trimmed; orders_when_units_change: cancelled; event_cash: on_the_pay_date and as_the_day_starts; fractions_after_events: kept; exits_with_no_payout: stop_the_run",
    ),
    ([("fees", "by_parts", [("minimum", 1.0)])], "fees by_parts has no parameter minimum: its parameters are per_order, per_unit, least and share_of_the_trade"),
    ([("units", "whole", [("lot", 100.0)])], "units whole has no parameter lot: it has none"),
    ([("penetration", "distance", [("price", -0.01)])], "penetration distance: price is -0.01, and must be a number of 0 or more"),
    ([("spread", "fixed", [("half_spread", float("nan"))])], "spread fixed: half_spread is NaN, and must be a number of 0 or more"),
    ([("latency", "fixed", [("seconds", -60.0)])], "latency fixed: seconds is -60, and must be a number of 0 or more"),
    ([("resolver", "cautious", []), ("resolver", "optimistic", [])], "the profile names resolver twice"),
    ([("slippage", "by_order_kind", [("stop", 0.001), ("stop", 0.002)])], "the profile gives slippage by_order_kind its stop twice"),
)


def test_ways_are_refused_before_anything_is_replayed_where_they_name_what_does_not_exist_or_a_value_outside_its_range():
    bars = [(at(8), 100.0, 103.0, 95.0, 100.0)]
    good_ways_are_asked_twice = DecisionThatCounts()
    replayed_by((), bars, good_ways_are_asked_twice)
    assert good_ways_are_asked_twice.asked == 2
    for ways, refusal in REFUSED:
        counting = DecisionThatCounts()
        with pytest.raises(ValueError, match=re.escape(refusal)):
            replayed_by(ways, bars, counting)
        assert counting.asked == 0
        with pytest.raises(ValueError, match=re.escape(refusal)):
            _core.ways_in_full(ways)


# A stop to buy one unit at 103, until the end of the day, decided a minute before Monday's session ends at four. Only
# Tuesday's bar reaches 103.
def stop_until_the_end_of_the_day():
    return Placer({at(15, 59): [core_order(stop=103.0, units=1.0, expires="at the end of the day")]})


def test_the_core_finds_the_end_of_the_day_from_the_moment_the_broker_has_the_order():
    bars = [(at(15), 100.0, 101.0, 99.0, 100.0), (at(8, day=23), 100.0, 105.0, 99.0, 104.0)]
    with_no_latency = replayed_by((), bars, stop_until_the_end_of_the_day())
    it_lapses_as_monday_s_session_ends = with_no_latency[0] == [] and with_no_latency[5] == [(at(15, 59), 0)]
    assert it_lapses_as_monday_s_session_ends
    two_minutes_late = replayed_by([("latency", "fixed", [("seconds", 120.0)])], bars, stop_until_the_end_of_the_day())
    had_after_monday_s_session_it_waits_for_tuesday_s = [(fill[0], fill[3], fill[5], fill[6]) for fill in two_minutes_late[0]] == [(at(9, day=23), 103.0, at(16, 1), STOP)]
    assert had_after_monday_s_session_it_waits_for_tuesday_s and two_minutes_late[5] == []
    with pytest.raises(ValueError, match="an order waits until the end of the day only where the dataset states its sessions"):
        replayed_by((), bars, stop_until_the_end_of_the_day(), sessions=None)
    with pytest.raises(ValueError, match=re.escape('an order expires "when cancelled", "at the end of the day", "after bars" with after_bars, or "before a moment" with before; not "at noon"')):
        replayed_by((), bars, Placer({at(7, 30): [core_order(limit=98.0, units=1.0, expires="at noon")]}))


# Cash of 10,000 decided on at half past seven on Monday and held, the rate stated from Monday's midnight: interest is
# paid as Tuesday's pre-market starts at seven, for the 23 and a half hours since, a year's rate over 360 days.
def interest_paid(rates, ways=()):
    bars = [(at(8), 100.0, 101.0, 99.0, 100.0), (at(8, day=23), 100.0, 101.0, 99.0, 100.0)]
    replayed = replayed_on_hourly_bars(bars, Placer({at(7, 30): []}), [at(7, 30)], list(ways), cash=10_000.0, cash_rate=rates)
    return [(moment, round(cash, 9)) for moment, cash in replayed[-1]], replayed[2]


def test_cash_earns_the_rate_in_effect_as_each_day_starts_less_what_the_broker_keeps():
    monday = at(0)
    at_five_percent, cash_at_each_close = interest_paid([(monday, 0.05)])
    assert at_five_percent == [(at(7, day=23), round(10_000.0 * 0.05 * 23.5 / (360 * 24), 9))] and round(cash_at_each_close[-1] - 10_000.0, 9) == at_five_percent[0][1]
    five_then_three_from_half_past_seven_in_the_evening = interest_paid([(monday, 0.05), (at(19, 30), 0.03)])[0]
    assert five_then_three_from_half_past_seven_in_the_evening == [(at(7, day=23), round(10_000.0 * (0.05 * 12 + 0.03 * 11.5) / (360 * 24), 9))]
    a_point_kept = interest_paid([(monday, 0.05)], [("cash_interest", "at_the_rate", [("less", 0.01)])])[0]
    assert a_point_kept == [(at(7, day=23), round(10_000.0 * 0.04 * 23.5 / (360 * 24), 9))]
    assert interest_paid([(monday, 0.05)], [("cash_interest", "nothing", [])])[0] == [] and interest_paid([])[0] == []
    no_rate_before_the_first_stated = interest_paid([(at(19, 30), 0.03)])[0] == [(at(7, day=23), round(10_000.0 * 0.03 * 11.5 / (360 * 24), 9))]
    assert no_rate_before_the_first_stated

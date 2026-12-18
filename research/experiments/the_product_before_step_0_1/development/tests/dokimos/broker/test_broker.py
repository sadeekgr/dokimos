import json
from pathlib import Path

import polars as pl
import pytest

from dokimos import _core
from dokimos.broker.profiles import BrokerProfile, broker_profile_declared_in, profiles_of
from replays import CENT, EVERY_ORDER_TYPE, IN_THE_REGULAR_SESSION, MOMENT, ONE_HOUR, SESSIONS, event, as_rows, at, moments, rows

CONFIGS = Path(__file__).resolve().parents[3] / "configs"
ONLY_THE_REGULAR_SESSION, EVERY_SESSION_TYPE = (False, True, False), (True, True, True)
FRACTIONS = [("units", "fractional", [])]


# One security, with bars by the hour on Monday the 22nd of November 2021 and one on Tuesday: before the session, three
# in it, one after it, and the next day's first. A session runs from eight to four, with an hour before and after.
BARS = [(at(7), 98.0, 99.0), (at(8), 100.0, 103.0), (at(9), 103.0, 104.0), (at(15), 109.0, 110.0), (at(16), 110.0, 111.0), (at(8, day=23), 120.0, 122.0)]
OFFICIAL = [(at(16), at(16, 5), 110.0), (at(16, day=23), at(16, 5, day=23), 121.0)]


NO_PRICE = float("nan")


# What an event gives, as the core takes it, from the tests' short forms: (moment, security, units one unit becomes,
# cash, whether the account cannot take it), known at once; or in full, (moment, security, units one unit becomes,
# cash, the cash's known time, whether the unit is given up, units of another, the other, the price of one of them,
# its known time, whether the account cannot take it). Neither states a pay date.
def as_the_core_takes_it(given):
    if len(given) == 5:
        moment, security, units_for_each_held, cash_for_each_held, cannot_be_taken = given
        return event(moment, security, units_for_each_held=units_for_each_held, cash_for_each_held=cash_for_each_held, account_cannot_take_it=cannot_be_taken)
    moment, security, units_for_each_held, cash_for_each_held, cash_known_from, given_up, units_of_another, other, price_of_one, price_known_from, cannot_be_taken = given
    return event(
        moment, security, units_for_each_held=units_for_each_held, cash_for_each_held=cash_for_each_held, cash_known_from=cash_known_from, unit_is_given_up=given_up,
        units_of_another=units_of_another, other=other, price_of_one_of_them=price_of_one, price_known_from=price_known_from, account_cannot_take_it=cannot_be_taken,
    )


# The order types fill in each session type a profile lets them: whether in the pre-market, the regular session and
# after hours.
def fills_in(session_types):
    return {session_type: EVERY_ORDER_TYPE for session_type, it_fills in zip(("pre-market", "regular", "after-hours"), session_types) if it_fills}


# The fills of one account that wants all its worth in the security at each of the moments given, or the shares stated.
# A second security of the run can be given its own bars and official prices: an event can hand units of it out. With
# `decide`, the decisions are made as the run goes, by it, at the moments given.
def replayed(
    decided_at, shares=None, sessions=SESSIONS, types_that_fill=ONLY_THE_REGULAR_SESSION, cash=1000.0, latency=0, whole_units=False, given=(), bars=BARS, ends_in_a_column=False,
    known_a_step_after_the_end=False, bars_of_the_other=(), official_of_the_other=(), decide=None,
):
    of_both = [*bars, *bars_of_the_other]
    starts = moments(*[start for start, opened, closed in of_both])
    ends = moments(*[start + ONE_HOUR for start, opened, closed in of_both]) if ends_in_a_column else None
    opens, closes = pl.Series([opened for start, opened, closed in of_both], dtype=pl.Float64), pl.Series([closed for start, opened, closed in of_both], dtype=pl.Float64)
    official_of_both = [*OFFICIAL, *official_of_the_other]
    official_ends, official_known = moments(*[end for end, known, price in official_of_both]), moments(*[known for end, known, price in official_of_both])
    five_minutes = 5 * 60_000_000_000
    official_known, known_step = (official_ends, five_minutes) if known_a_step_after_the_end else (official_known, 0)
    official_prices = pl.Series([price for end, known, price in official_of_both], dtype=pl.Float64)
    decisions = [] if decide is not None else [{"moment": moment, "security": 0, "share": 1.0 if shares is None else shares[number]} for number, moment in enumerate(decided_at)]
    gives = _core.account_replayed(
        bars={
            "start": starts, "end": ends, "length": 0 if ends_in_a_column else ONE_HOUR, "open": opens, "high": None, "low": None, "close": closes,
            "of_each_security": [len(bars), len(bars_of_the_other)],
        },
        official_prices={"end": official_ends, "known_from": official_known, "known_step": known_step, "price": official_prices, "of_each_security": [len(OFFICIAL), len(official_of_the_other)]},
        events=[as_the_core_takes_it(each) for each in given], decisions=decisions, moments_of_decision=list(decided_at) if decide is not None else [], decide=decide, finer=None,
        sessions=sessions, starting_cash=cash, fills_in=fills_in(types_that_fill), ticks=CENT,
        ways=[("latency", "fixed", [("seconds", latency / 1e9)]), ("units", "whole" if whole_units else "fractional", [])],
    )
    fills, valued_at, cash, worth, units_held, traded_nothing, with_no_price, cases, with_no_pay_date = as_rows(gives, cash)
    what_each_market_order_did = [fill[:6] for fill in fills]
    return what_each_market_order_did, valued_at, cash, worth, units_held, traded_nothing, with_no_price


def where_it_fills(decided_at, **settings):
    fills, valued_at, cash, worth, units_held, traded_nothing, with_no_price = replayed([decided_at], **settings)
    return [(moment, price) for moment, security, units, price, decided, received in fills]


def test_a_market_order_fills_at_the_first_open_at_or_after_the_broker_has_it_or_the_first_close_after_it():
    one_nanosecond = 1
    assert where_it_fills(at(9)) == [(at(9), 103.0)]
    inside_a_bar_it_fills_at_that_bar_s_close = where_it_fills(at(9) + one_nanosecond) == [(at(10), 104.0)] and where_it_fills(at(10) - one_nanosecond) == [(at(10), 104.0)]
    assert inside_a_bar_it_fills_at_that_bar_s_close
    decided_as_a_bar_ends_it_fills_at_the_next_open_not_at_the_close_it_has_just_seen = where_it_fills(at(10)) == [(at(15), 109.0)]
    assert decided_as_a_bar_ends_it_fills_at_the_next_open_not_at_the_close_it_has_just_seen
    assert where_it_fills(at(12, 30)) == [(at(15), 109.0)]
    for ends_in_a_column in (False, True):
        assert where_it_fills(at(8, 30), ends_in_a_column=ends_in_a_column) == [(at(9), 103.0)] and where_it_fills(at(9), ends_in_a_column=ends_in_a_column) == [(at(9), 103.0)]
        assert where_it_fills(at(10), ends_in_a_column=ends_in_a_column) == [(at(15), 109.0)] and where_it_fills(at(10) - one_nanosecond, ends_in_a_column=ends_in_a_column) == [(at(10), 104.0)]
    fills, valued_at, cash, worth, units_held, traded_nothing, with_no_price = replayed([at(8, 59)], latency=2 * 60_000_000_000)
    broker_has_it_a_latency_after_it_is_decided = fills == [(at(10), 0, 1000.0 / 104.0, 104.0, at(8, 59), at(9, 1))]
    assert broker_has_it_a_latency_after_it_is_decided
    assert where_it_fills(at(8, 59), latency=60_000_000_000) == [(at(9), 103.0)]
    after_the_last_bar_nothing_is_left_to_fill_on = replayed([at(9, day=23)])
    assert after_the_last_bar_nothing_is_left_to_fill_on[0] == [] and after_the_last_bar_nothing_is_left_to_fill_on[5] == [(at(9, day=23), 0)]
    assert where_it_fills(at(8, 30, day=23)) == [(at(9, day=23), 122.0)]


def test_an_order_waits_for_a_session_type_the_profile_lets_it_fill_in():
    before_the_session = at(7, 30)
    assert where_it_fills(before_the_session) == [(at(8), 100.0)] and where_it_fills(before_the_session, types_that_fill=EVERY_SESSION_TYPE) == [(at(8), 99.0)]
    assert where_it_fills(at(6)) == [(at(8), 100.0)] and where_it_fills(at(6), types_that_fill=EVERY_SESSION_TYPE) == [(at(7), 98.0)]
    after_the_session = at(16, 30)
    assert where_it_fills(after_the_session) == [(at(8, day=23), 120.0)] and where_it_fills(after_the_session, types_that_fill=EVERY_SESSION_TYPE) == [(at(17), 111.0)]
    assert where_it_fills(at(16)) == [(at(8, day=23), 120.0)] and where_it_fills(at(16), types_that_fill=(False, True, True)) == [(at(16), 110.0)]
    only_before_the_session = where_it_fills(at(9), types_that_fill=(True, False, False))
    assert only_before_the_session == [] and where_it_fills(at(6), types_that_fill=(True, False, False)) == [(at(7), 98.0)]
    dataset_that_states_no_sessions_lets_every_bar_fill = where_it_fills(before_the_session, sessions=None) == [(at(8), 99.0)]
    assert dataset_that_states_no_sessions_lets_every_bar_fill
    bar_outside_every_session_s_hours_fills_nothing = where_it_fills(at(12), bars=[(at(20), 1.0, 2.0), (at(8, day=23), 120.0, 122.0)]) == [(at(8, day=23), 120.0)]
    assert bar_outside_every_session_s_hours_fills_nothing
    bar_before_the_first_session_fills_nothing = where_it_fills(at(1), bars=[(at(5), 1.0, 2.0), (at(8), 100.0, 103.0)]) == [(at(8), 100.0)]
    assert bar_before_the_first_session_fills_nothing
    as_the_hour_after_the_session_ends = [(at(17), 1.0, 2.0), (at(8, day=23), 120.0, 122.0)]
    bar_that_starts_as_a_day_s_hours_end_is_outside_them = where_it_fills(at(12), bars=as_the_hour_after_the_session_ends, types_that_fill=EVERY_SESSION_TYPE) == [(at(8, day=23), 120.0)]
    assert bar_that_starts_as_a_day_s_hours_end_is_outside_them


def test_a_purchase_spends_the_money_asked_or_the_cash_there_is_and_a_sale_sells_no_more_than_is_held():
    fills, valued_at, cash, worth, units_held, traded_nothing, with_no_price = replayed([at(8)])
    all_the_cash_at_the_open = fills == [(at(8), 0, 10.0, 100.0, at(8), at(8))]
    assert all_the_cash_at_the_open and valued_at == [at(16), at(16, day=23)] and cash == [0.0, 0.0] and worth == [10.0 * 110.0, 10.0 * 121.0]
    assert units_held == [(at(16), 0, 10.0), (at(16, day=23), 0, 10.0)] and traded_nothing == []
    half_of_it = replayed([at(8)], shares=[0.5])
    assert half_of_it[0] == [(at(8), 0, 5.0, 100.0, at(8), at(8))] and half_of_it[2] == [500.0, 500.0] and half_of_it[3] == [500.0 + 5.0 * 110.0, 500.0 + 5.0 * 121.0]
    with_a_seventh_left_over = replayed([at(8)], cash=1070.0, whole_units=True)
    whole_units_are_rounded_down = with_a_seventh_left_over[0] == [(at(8), 0, 10.0, 100.0, at(8), at(8))] and with_a_seventh_left_over[2] == [70.0, 70.0]
    assert whole_units_are_rounded_down
    too_little_for_one_unit = replayed([at(8)], cash=99.0, whole_units=True)
    assert too_little_for_one_unit[0] == [] and too_little_for_one_unit[5] == [(at(8), 0)] and too_little_for_one_unit[3] == [99.0, 99.0]

    sold_down_to_half = replayed([at(8), at(16, 5)], shares=[1.0, 0.5])
    sized_at_the_official_price_known_then_and_sold_at_the_fill_s = sold_down_to_half[0][1] == (at(8, day=23), 0, -(0.5 * 10.0 * 110.0) / 120.0, 120.0, at(16, 5), at(16, 5))
    assert sized_at_the_official_price_known_then_and_sold_at_the_fill_s
    assert sold_down_to_half[2] == [0.0, 550.0] and sold_down_to_half[3] == [1100.0, 550.0 + (10.0 - 550.0 / 120.0) * 121.0]
    before_the_official_price_is_known = replayed([at(8), at(16, 4)], shares=[1.0, 0.5])
    it_is_sized_at_the_price_of_its_last_fill = before_the_official_price_is_known[0][1][2] == -(0.5 * 10.0 * 100.0) / 120.0
    assert it_is_sized_at_the_price_of_its_last_fill
    for decided_at, price_it_is_sized_at in ((at(16, 5), 110.0), (at(16, 4), 100.0)):
        known_a_step_after_its_bar_ends = replayed([at(8), decided_at], shares=[1.0, 0.5], known_a_step_after_the_end=True)
        assert known_a_step_after_its_bar_ends[0][1][2] == -(0.5 * 10.0 * price_it_is_sized_at) / 120.0
    whole = replayed([at(8), at(16, 5)], shares=[1.0, 0.5], whole_units=True)
    assert whole[0][1][2] == -4.0 and whole[2] == [0.0, 480.0]
    share_of_nought_sells_every_unit = replayed([at(8), at(16, 5)], shares=[1.0, 0.0])
    assert share_of_nought_sells_every_unit[0][1] == (at(8, day=23), 0, -10.0, 120.0, at(16, 5), at(16, 5)) and share_of_nought_sells_every_unit[2] == [0.0, 1200.0]
    held_then_sold_off = [(at(16), 0, 10.0), (at(16, day=23), 0, 0.0)]
    assert share_of_nought_sells_every_unit[4] == held_then_sold_off and share_of_nought_sells_every_unit[3] == [1100.0, 1200.0]
    fall_before_the_fill = [(at(8), 100.0, 103.0), (at(8, day=23), 40.0, 44.0)]
    asked_to_sell_more_units_than_it_holds = replayed([at(8), at(16, 5)], shares=[1.0, 0.1], bars=fall_before_the_fill)
    assert asked_to_sell_more_units_than_it_holds[0][1][2] == -10.0 and asked_to_sell_more_units_than_it_holds[2] == [0.0, 400.0]
    wanting_what_it_already_holds_is_no_order = replayed([at(8), at(9), at(16, 5)], shares=[1.0, 1.0, 1.0])
    assert len(wanting_what_it_already_holds_is_no_order[0]) == 1 and wanting_what_it_already_holds_is_no_order[5] == []
    wanting_nothing_of_what_it_does_not_hold_is_no_order = replayed([at(8)], shares=[0.0])
    assert wanting_nothing_of_what_it_does_not_hold_is_no_order[0] == [] and wanting_nothing_of_what_it_does_not_hold_is_no_order[5] == []


# A share wanted again before the order of the share before it has filled. Decided inside the hour from eight, that
# order fills at the hour's close, before a cancel could act; decided before the hour, a cancel stops it.
def test_a_share_is_a_target_that_counts_the_orders_of_earlier_shares_a_cancel_can_no_longer_stop():
    bought_with_half_at_the_close = (at(9), 0, 500.0 / 103.0, 103.0)
    half_twice_inside_the_hour = replayed([at(8, 10), at(8, 20)], shares=[0.5, 0.5])
    assert [fill[:4] for fill in half_twice_inside_the_hour[0]] == [bought_with_half_at_the_close] and half_twice_inside_the_hour[5] == []
    half_then_nought_inside_the_hour = replayed([at(8, 10), at(8, 20)], shares=[0.5, 0.0])
    bought_then_every_unit_sold_at_one_close = [bought_with_half_at_the_close, (at(9), 0, -500.0 / 103.0, 103.0)]
    assert [fill[:4] for fill in half_then_nought_inside_the_hour[0]] == bought_then_every_unit_sold_at_one_close and half_then_nought_inside_the_hour[4] == []
    half_twice_before_the_hour = replayed([at(7, 30), at(7, 45)], shares=[0.5, 0.5])
    the_earlier_order_is_cancelled_and_the_later_fills = half_twice_before_the_hour[0] == [(at(8), 0, 5.0, 100.0, at(7, 45), at(7, 45))]
    assert the_earlier_order_is_cancelled_and_the_later_fills and half_twice_before_the_hour[5] == [(at(7, 30), 0)]
    half_then_nought_before_the_hour = replayed([at(7, 30), at(7, 45)], shares=[0.5, 0.0])
    assert half_then_nought_before_the_hour[0] == [] and half_then_nought_before_the_hour[5] == [(at(7, 30), 0)]


def test_what_an_event_gives_is_paid_as_its_day_starts_and_stops_the_run_where_the_account_cannot_take_it():
    as_tuesday_starts = at(7, day=23)
    two_a_unit_and_two_units_for_one = [(as_tuesday_starts, 0, 2.0, 2.0, False)]
    fills, valued_at, cash, worth, units_held, traded_nothing, with_no_price = replayed([at(8)], given=two_a_unit_and_two_units_for_one)
    cash_is_for_the_units_held_before = cash == [0.0, 20.0] and units_held == [(at(16), 0, 10.0), (at(16, day=23), 0, 20.0)]
    assert cash_is_for_the_units_held_before and worth == [1100.0, 20.0 + 20.0 * 121.0]
    put_back_in_at_the_next_open = replayed([at(8), as_tuesday_starts], given=[(as_tuesday_starts, 0, 1.0, 2.0, False)])
    it_is_paid_before_the_decisions_of_that_moment = put_back_in_at_the_next_open[0][1] == (at(8, day=23), 0, 20.0 / 120.0, 120.0, as_tuesday_starts, as_tuesday_starts)
    assert it_is_paid_before_the_decisions_of_that_moment and put_back_in_at_the_next_open[2] == [0.0, 0.0]
    two_units_for_one = [(as_tuesday_starts, 0, 2.0, 0.0, False)]
    sized_after_it_on_the_official_price_from_before_it = replayed([at(8), at(7, 30, day=23)], shares=[1.0, 0.5], given=two_units_for_one)
    price_from_before_the_units_changed_is_halved_with_them = sized_after_it_on_the_official_price_from_before_it[0][1][2] == -(0.5 * 20.0 * (110.0 / 2.0)) / 120.0
    assert price_from_before_the_units_changed_is_halved_with_them
    assert sized_after_it_on_the_official_price_from_before_it[3][1] == 550.0 + (20.0 - 550.0 / 120.0) * 121.0
    at_noon_on_monday = [(at(12), 0, 2.0, 0.0, False)]
    sized_on_the_price_of_its_last_fill = replayed([at(8), at(13)], shares=[1.0, 0.5], given=at_noon_on_monday)
    assert sized_on_the_price_of_its_last_fill[0][1] == (at(15), 0, -(0.5 * 20.0 * (100.0 / 2.0)) / 109.0, 109.0, at(13), at(13))
    as_the_fill_is_made = [(at(8), 0, 2.0, 0.0, False)]
    bought_as_the_units_change = replayed([at(8), at(13)], shares=[1.0, 0.5], given=as_the_fill_is_made)
    price_made_once_the_units_have_changed_is_left_as_it_is = bought_as_the_units_change[0][1] == (at(15), 0, -(0.5 * 10.0 * 100.0) / 109.0, 109.0, at(13), at(13))
    assert price_made_once_the_units_have_changed_is_left_as_it_is
    with pytest.raises(ValueError) as stopped:
        replayed([at(8)], given=[(as_tuesday_starts, 0, 1.0, 0.0, True)])
    assert stopped.value.args == ("given what the account cannot take", 0, as_tuesday_starts)
    not_held_it_is_given_nothing = replayed([at(8, 30, day=23)], given=[(as_tuesday_starts, 0, 1.0, 0.0, True)])
    assert not_held_it_is_given_nothing[0] == [(at(9, day=23), 0, 1000.0 / 122.0, 122.0, at(8, 30, day=23), at(8, 30, day=23))]


def test_what_an_event_hands_out_is_held_where_it_is_a_security_of_the_run_and_paid_in_cash_at_its_price_where_it_is_not():
    as_tuesday_starts, at_five_on_tuesday = at(7, day=23), at(17, day=23)
    half_a_unit_of_the_other = (as_tuesday_starts, 0, 1.0, 0.0, 0, False, 0.5, 1, 19.0, at_five_on_tuesday, False)
    its_bar_on_tuesday, its_official_price = [(at(8, day=23), 20.0, 21.0)], [(at(16, day=23), at(16, 5, day=23), 21.0)]
    fills, valued_at, cash, worth, units_held, traded_nothing, with_no_price = replayed([at(8)], given=[half_a_unit_of_the_other], bars_of_the_other=its_bar_on_tuesday, official_of_the_other=its_official_price)
    account_holds_it_from_then = units_held == [(at(16), 0, 10.0), (at(16, day=23), 0, 10.0), (at(16, day=23), 1, 5.0)]
    assert account_holds_it_from_then and cash == [0.0, 0.0] and worth == [1100.0, 10.0 * 121.0 + 5.0 * 21.0] and with_no_price == []
    with_no_bar_of_its_own = replayed([at(8), at(7, 30, day=23)], shares=[1.0, 0.5], given=[half_a_unit_of_the_other])
    account_s_worth_takes_the_price_stated_for_it = with_no_bar_of_its_own[3][1] == 550.0 + (10.0 - 550.0 / 120.0) * 121.0 + 5.0 * 19.0
    decision_counts_it_as_nought_while_no_price_of_it_is_known = with_no_bar_of_its_own[0][1][2] == -(0.5 * 10.0 * 110.0) / 120.0
    assert account_s_worth_takes_the_price_stated_for_it and decision_counts_it_as_nought_while_no_price_of_it_is_known
    with_no_price_stated = replayed([at(8)], given=[(as_tuesday_starts, 0, 1.0, 0.0, 0, False, 0.5, 1, NO_PRICE, 0, False)])
    its_worth_is_no_number_then = with_no_price_stated[3][0] == 1100.0 and with_no_price_stated[3][1] != with_no_price_stated[3][1]
    assert its_worth_is_no_number_then and with_no_price_stated[4][2] == (at(16, day=23), 1, 5.0)

    at_noon = at(12, day=23)
    no_security_of_the_run = (as_tuesday_starts, 0, 1.0, 0.0, 0, False, 0.5, None, 8.0, at_noon, False)
    paid_at_noon = replayed([at(8)], given=[no_security_of_the_run])
    assert paid_at_noon[2] == [0.0, 40.0] and paid_at_noon[3] == [1100.0, 40.0 + 10.0 * 121.0] and paid_at_noon[4] == [(at(16), 0, 10.0), (at(16, day=23), 0, 10.0)]
    its_price_known_after_the_last_close = replayed([at(8)], given=[(as_tuesday_starts, 0, 1.0, 0.0, 0, False, 0.5, None, 8.0, at_five_on_tuesday, False)])
    what_is_owed_counts_in_the_worth_and_the_cash_comes_when_the_price_is_known = its_price_known_after_the_last_close[2] == [0.0, 0.0, 40.0] and its_price_known_after_the_last_close[3] == [1100.0, 1250.0, 1250.0]
    assert what_is_owed_counts_in_the_worth_and_the_cash_comes_when_the_price_is_known
    account_as_the_replay_ends_is_its_last_row = its_price_known_after_the_last_close[1] == [at(16), at(16, day=23), at_five_on_tuesday]
    assert account_as_the_replay_ends_is_its_last_row and its_price_known_after_the_last_close[4][-1] == (at_five_on_tuesday, 0, 10.0)
    its_price_known_before_it = replayed([at(8), as_tuesday_starts], given=[(as_tuesday_starts, 0, 1.0, 0.0, 0, False, 0.5, None, 8.0, at(9), False)])
    paid_as_it_is_handed_out_and_spent_by_the_decision_of_that_moment = its_price_known_before_it[0][1] == (at(8, day=23), 0, 40.0 / 120.0, 120.0, as_tuesday_starts, as_tuesday_starts)
    assert paid_as_it_is_handed_out_and_spent_by_the_decision_of_that_moment
    nothing_is_paid_for_what_has_no_price = replayed([at(8)], given=[(as_tuesday_starts, 0, 1.0, 0.0, 0, False, 0.5, None, NO_PRICE, 0, False)])
    assert nothing_is_paid_for_what_has_no_price[6] == [(as_tuesday_starts, 0)] and nothing_is_paid_for_what_has_no_price[2] == [0.0, 0.0] and nothing_is_paid_for_what_has_no_price[3] == [1100.0, 1210.0]
    not_held_it_is_handed_nothing = replayed([at(8, 30, day=23)], given=[no_security_of_the_run, (as_tuesday_starts, 0, 1.0, 0.0, 0, False, 0.5, None, NO_PRICE, 0, False)])
    assert not_held_it_is_handed_nothing[2] == [0.0] and not_held_it_is_handed_nothing[6] == []

    given_up_for_cash_and_units_of_the_other = (as_tuesday_starts, 0, 1.0, 3.0, 0, True, 0.25, 1, 19.0, at_five_on_tuesday, False)
    fills, valued_at, cash, worth, units_held, traded_nothing, with_no_price = replayed([at(8)], given=[given_up_for_cash_and_units_of_the_other], bars_of_the_other=its_bar_on_tuesday, official_of_the_other=its_official_price)
    unit_is_gone_and_what_it_was_given_up_for_is_held = units_held == [(at(16), 0, 10.0), (at(16, day=23), 0, 0.0), (at(16, day=23), 1, 2.5)]
    assert unit_is_gone_and_what_it_was_given_up_for_is_held and cash == [0.0, 30.0] and worth == [1100.0, 30.0 + 2.5 * 21.0]
    given_up_after_the_last_close = replayed([at(8)], given=[(at(18, day=23), 0, 1.0, 3.0, 0, True, 0.0, None, NO_PRICE, 0, False)])
    assert given_up_after_the_last_close[1] == [at(16), at(16, day=23), at(18, day=23)] and given_up_after_the_last_close[2] == [0.0, 0.0, 30.0] and given_up_after_the_last_close[3] == [1100.0, 1210.0, 30.0]
    assert given_up_after_the_last_close[4] == [(at(16), 0, 10.0), (at(16, day=23), 0, 10.0), (at(18, day=23), 0, 0.0)]
    half_in_each = DeciderThatRemembers({at(8): [(0, 0.5), (1, 0.5)]})
    both_bars, both_prices = [(at(8), 20.0, 21.0), (at(8, day=23), 20.0, 21.0)], [(at(16), at(16, 5), 21.0), (at(16, day=23), at(16, 5, day=23), 21.0)]
    already_held = replayed([at(8)], decide=half_in_each.shares_wanted, given=[half_a_unit_of_the_other], bars_of_the_other=both_bars, official_of_the_other=both_prices)
    units_handed_out_are_added_to_those_held = already_held[4][-2:] == [(at(16, day=23), 0, 5.0), (at(16, day=23), 1, 25.0 + 2.5)]
    assert units_handed_out_are_added_to_those_held


def test_the_cash_an_event_pays_reaches_the_account_once_the_event_is_known_and_counts_in_its_worth_till_then():
    as_tuesday_starts, known_at_half_past_seven, at_eight_on_wednesday = at(7, day=23), at(7, 30, day=23), at(8, day=24)
    paid_once_known = (as_tuesday_starts, 0, 1.0, 2.0, known_at_half_past_seven, False, 0.0, None, NO_PRICE, 0, False)
    before_and_after = replayed([at(8), at(7, 15, day=23), at(7, 45, day=23)], shares=[1.0, 1.0, 1.0], given=[paid_once_known])
    fills, valued_at, cash, worth, units_held, traded_nothing, with_no_price = before_and_after
    decision_before_it_is_known_has_no_cash_to_spend = len(fills) == 2 and traded_nothing == []
    and_the_one_after_spends_it = fills[1] == (at(8, day=23), 0, 20.0 / 120.0, 120.0, at(7, 45, day=23), at(7, 45, day=23))
    assert decision_before_it_is_known_has_no_cash_to_spend and and_the_one_after_spends_it
    assert cash == [0.0, 0.0] and worth == [1100.0, (10.0 + 20.0 / 120.0) * 121.0]
    known_after_the_last_close = replayed([at(8)], given=[(as_tuesday_starts, 0, 1.0, 2.0, at_eight_on_wednesday, False, 0.0, None, NO_PRICE, 0, False)])
    fills, valued_at, cash, worth, units_held, traded_nothing, with_no_price = known_after_the_last_close
    owed_till_it_is_known_and_paid_then = valued_at == [at(16), at(16, day=23), at_eight_on_wednesday] and cash == [0.0, 0.0, 20.0] and worth == [1100.0, 1230.0, 1230.0]
    assert owed_till_it_is_known_and_paid_then
    units_change_as_the_day_starts_whenever_the_event_is_known = replayed([at(8)], given=[(as_tuesday_starts, 0, 2.0, 0.0, at_eight_on_wednesday, False, 0.0, None, NO_PRICE, 0, False)])[4]
    assert units_change_as_the_day_starts_whenever_the_event_is_known == [(at(16), 0, 10.0), (at(16, day=23), 0, 20.0)]


# A decider that hands back the shares it was told to want at each moment, and keeps what the core showed it: each
# fill as a market order's, and each order not yet filled with no number as None.
class DeciderThatRemembers:
    def __init__(self, wanted_at_each_moment):
        self.wanted_at_each_moment, self.shown = wanted_at_each_moment, []

    def shares_wanted(self, *, moment, cash, receivable, units, worth_of_each_holding, fills_since_the_decision_before, orders_not_yet_filled):
        fills = [fill[:6] for fill in rows(fills_since_the_decision_before)]
        orders = [tuple(None if value != value else value for value in order) for order in rows(orders_not_yet_filled)]
        self.shown.append((moment, cash, units, worth_of_each_holding, fills, orders))
        return {"shares": dict(self.wanted_at_each_moment.get(moment, [])), "orders": [], "cancelled": []}


def failing(**account_as_known):
    raise RuntimeError(f"no decision at {account_as_known['moment']}")


def answering_with_a_word(**account_as_known):
    return "everything"


def test_decisions_made_as_the_run_goes_are_shown_the_account_as_known_at_their_moment():
    as_tuesday_opens = at(8, day=23)
    decider = DeciderThatRemembers({at(8): [(0, 1.0)], at(16, 5): [(0, 0.5)], at(9, day=23): [(0, 0.0)]})
    fills, valued_at, cash, worth, units_held, traded_nothing, with_no_price = replayed([at(8), at(8, 30), at(9), at(16, 5), as_tuesday_opens, at(9, day=23), at(10, day=23)], decide=decider.shares_wanted)
    bought_at_eight = (at(8), 0, 10.0, 100.0, at(8), at(8))
    sold_half_as_tuesday_opens = (as_tuesday_opens, 0, -(550.0 / 120.0), 120.0, at(16, 5), at(16, 5))
    assert fills[:2] == [bought_at_eight, sold_half_as_tuesday_opens] and len(fills) == 2 and traded_nothing == [(at(9, day=23), 0)]
    before_anything = (at(8), 1000.0, [0.0, 0.0], [0.0, 0.0], [], [])
    fill_at_an_open_is_seen_by_the_decision_after = (at(8, 30), 0.0, [10.0, 0.0], [10.0 * 100.0, 0.0], [bought_at_eight], [])
    fill_is_shown_once = (at(9), 0.0, [10.0, 0.0], [1000.0, 0.0], [], [])
    valued_at_the_official_price_once_it_is_known = (at(16, 5), 0.0, [10.0, 0.0], [10.0 * 110.0, 0.0], [], [])
    order_made_and_not_yet_filled = (as_tuesday_opens, 0.0, [10.0, 0.0], [1100.0, 0.0], [], [(0, at(16, 5), 0, "market", None, -550.0, None, False)])
    held_after_the_sale = 10.0 - 550.0 / 120.0
    then_its_fill = (at(9, day=23), 550.0 / 120.0 * 120.0, [held_after_the_sale, 0.0], [held_after_the_sale * 110.0, 0.0], [sold_half_as_tuesday_opens], [])
    still_waiting_though_no_bar_comes = [(0, at(9, day=23), 0, "market", None, None, None, True)]
    order_to_sell_every_unit_with_no_bar_left = (at(10, day=23), 550.0 / 120.0 * 120.0, [held_after_the_sale, 0.0], [held_after_the_sale * 110.0, 0.0], [], still_waiting_though_no_bar_comes)
    assert decider.shown == [
        before_anything, fill_at_an_open_is_seen_by_the_decision_after, fill_is_shown_once, valued_at_the_official_price_once_it_is_known, order_made_and_not_yet_filled, then_its_fill,
        order_to_sell_every_unit_with_no_bar_left,
    ]
    sells_all = DeciderThatRemembers({at(8): [(0, 1.0)], at(16, 5): [(0, 0.0)]})
    replayed([at(8), at(16, 5), at(17)], decide=sells_all.shares_wanted)
    assert sells_all.shown[2][5] == [(0, at(16, 5), 0, "market", None, None, None, True)]
    handed_what_has_no_price = DeciderThatRemembers({at(8): [(0, 1.0)]})
    replayed([at(8), at(9, day=23)], decide=handed_what_has_no_price.shares_wanted, given=[(at(7, day=23), 0, 1.0, 0.0, 0, False, 0.5, 1, NO_PRICE, 0, False)])
    units, worth_of_each_holding = handed_what_has_no_price.shown[1][2], handed_what_has_no_price.shown[1][3]
    what_no_price_is_known_of_has_no_worth = units == [10.0, 5.0] and worth_of_each_holding[0] == 1100.0 and worth_of_each_holding[1] != worth_of_each_holding[1]
    assert what_no_price_is_known_of_has_no_worth
    same_as_decided_beforehand = replayed([at(8), at(16, 5)], shares=[1.0, 0.5]) == replayed([at(8), at(16, 5)], decide=DeciderThatRemembers({at(8): [(0, 1.0)], at(16, 5): [(0, 0.5)]}).shares_wanted)
    assert same_as_decided_beforehand
    with pytest.raises(RuntimeError, match=f"no decision at {at(8)}"):
        replayed([at(8)], decide=failing)
    with pytest.raises(TypeError):
        replayed([at(8)], decide=answering_with_a_word)


# One bar and one official price of one security, handed to the core with what is changed, bought at the open.
# A piece of the bars left out is refused: each is named, None where the dataset states none.
def one_bar_handed_over(bars=None, official_prices=None, fills_in_each=IN_THE_REGULAR_SESSION, left_out=()):
    one_bar = {"start": moments(at(8)), "end": None, "length": ONE_HOUR, "open": pl.Series([100.0]), "high": None, "low": None, "close": pl.Series([103.0]), "of_each_security": [1]}
    one_bar = {name: value for name, value in one_bar.items() if name not in left_out}
    official = {"end": moments(at(16)), "known_from": moments(at(16, 5)), "known_step": 0, "price": pl.Series([110.0]), "of_each_security": [1]}
    return _core.account_replayed(
        bars={**one_bar, **(bars or {})}, official_prices={**official, **(official_prices or {})}, events=[], decisions=[{"moment": at(8), "security": 0, "share": 1.0}],
        moments_of_decision=[], decide=None, finer=None, sessions=None, starting_cash=1000.0, fills_in=fills_in_each, ticks=CENT, ways=FRACTIONS,
    )


def test_the_core_refuses_columns_that_are_not_moments_or_prices_or_hold_an_empty_value():
    cases = {
        "the bars' open holds an empty value": {"open": pl.Series([None], dtype=pl.Float64)},
        "the bars' close holds Int64, not prices": {"close": pl.Series([103])},
        "the bars' start holds Int64, not moments to the nanosecond": {"start": pl.Series([at(8)])},
        "the bars' end holds an empty value": {"end": pl.Series([None], dtype=MOMENT)},
    }
    for message, changed in cases.items():
        with pytest.raises(ValueError, match=message):
            one_bar_handed_over(bars=changed)
    with pytest.raises(ValueError, match="the bars handed over are 1, and their numbers by security make more"):
        one_bar_handed_over(bars={"of_each_security": [2]})
    with pytest.raises(ValueError, match="the official prices handed over are 1, and their numbers by security make more"):
        one_bar_handed_over(official_prices={"of_each_security": [3]})
    with pytest.raises(ValueError, match="1 securities have bars handed over, and 2 have official prices"):
        one_bar_handed_over(official_prices={"of_each_security": [1, 0]})
    with pytest.raises(ValueError, match='orders fill in the session types pre-market, regular and after-hours, not "overnight"'):
        one_bar_handed_over(fills_in_each={"overnight": ["market"]})
    with pytest.raises(ValueError, match='the order types are market, limit and stop, not "trailing"'):
        one_bar_handed_over(fills_in_each={"regular": ["trailing"]})
    with pytest.raises(KeyError, match="end") as left_out:
        one_bar_handed_over(left_out=("end",))
    assert "while processing 'bars'" in str(left_out.value.__notes__)
    columns_in_several_pieces_are_read_as_one = pl.concat([moments(at(8)), moments(at(9))], rechunk=False)
    assert columns_in_several_pieces_are_read_as_one.n_chunks() == 2
    gives = _core.account_replayed(
        bars={
            "start": columns_in_several_pieces_are_read_as_one, "end": None, "length": ONE_HOUR, "open": pl.concat([pl.Series([100.0]), pl.Series([103.0])], rechunk=False), "high": None,
            "low": None, "close": pl.Series([103.0, 104.0]), "of_each_security": [2],
        },
        official_prices={"end": moments(at(16)), "known_from": moments(at(16, 5)), "known_step": 0, "price": pl.Series([110.0]), "of_each_security": [1]},
        events=[], decisions=[{"moment": at(8, 30), "security": 0, "share": 1.0}, {"moment": at(9), "security": 0, "share": 0.0}], moments_of_decision=[], decide=None, finer=None,
        sessions=None, starting_cash=1000.0, fills_in=IN_THE_REGULAR_SESSION, ticks=CENT, ways=FRACTIONS,
    )
    fills = [fill[:6] for fill in rows(gives["fills"])]
    bought_at_a_close_and_sold_at_the_open_of_the_bar_that_starts_at_that_moment = [(at(9), 0, 1000.0 / 103.0, 103.0, at(8, 30), at(8, 30)), (at(9), 0, -(1000.0 / 103.0), 103.0, at(9), at(9))]
    assert fills == bought_at_a_close_and_sold_at_the_open_of_the_bar_that_starts_at_that_moment


# Each concept of a profile in full, with its way and the value of each parameter.
def in_full(profile):
    return {concept: (way, dict(values)) for concept, way, values in profile.ways_in_full()}


def test_a_broker_profile_is_read_from_its_file_and_states_its_ways_and_which_session_types_each_order_type_fills_in(tmp_path):
    first_profile = broker_profile_declared_in(CONFIGS / "brokers" / "regular_session.json")
    assert first_profile == BrokerProfile(name="regular_session", fills_in={"pre-market": [], "regular": ["market", "limit", "stop"], "after-hours": []})
    every_default = [(concept, way) for concept, (way, values) in in_full(first_profile).items()]
    assert every_default == [("latency", "fixed"), ("units", "whole"), ("fees", "by_parts"), ("spread", "fixed"), ("slippage", "by_order_kind"), ("penetration", "ticks"), ("fill_probability", "always"), ("resolver", "cautious"), ("data_delay", "fixed"), ("settlement", "at_once"), ("not_enough_cash", "trimmed"), ("orders_when_units_change", "cancelled"), ("event_cash", "on_the_pay_date"), ("fractions_after_events", "kept"), ("exits_with_no_payout", "stop_the_run"), ("cash_interest", "at_the_rate")]
    every_value = {(concept, name): value for concept, (way, values) in in_full(first_profile).items() for name, value in values.items()}
    assert every_value == {**{key: 0.0 for key in every_value if key != ("penetration", "count")}, ("penetration", "count"): 1.0}
    written = {"name": "slow_and_early", "fills_in": {"pre-market": ["market"], "regular": ["limit", "market"]}, "latency": {"fixed": {"seconds": 2.5}}, "units": "fractional"}
    (tmp_path / "slow_and_early.json").write_text(json.dumps(written), encoding="utf-8")
    slow_and_early = broker_profile_declared_in(tmp_path / "slow_and_early.json")
    assert in_full(slow_and_early)["latency"] == ("fixed", {"seconds": 2.5}) and in_full(slow_and_early)["units"] == ("fractional", {})
    assert slow_and_early.fills_in == {"pre-market": ["market"], "regular": ["limit", "market"]}
    priced = {
        **written, "fees": {"by_parts": {"per_order": 1.0}}, "spread": {"fixed": {"half_spread": 0.0001}}, "slippage": {"by_order_kind": {"stop": 0.0005}},
        "penetration": {"distance": {"price": 0.01}}, "resolver": "optimistic",
    }
    (tmp_path / "priced.json").write_text(json.dumps(priced), encoding="utf-8")
    with_costs = in_full(broker_profile_declared_in(tmp_path / "priced.json"))
    assert with_costs["fees"] == ("by_parts", {"per_order": 1.0, "per_unit": 0.0, "least": 0.0, "share_of_the_trade": 0.0}) and with_costs["spread"] == ("fixed", {"half_spread": 0.0001})
    assert with_costs["slippage"] == ("by_order_kind", {"market": 0.0, "stop": 0.0005}) and with_costs["penetration"] == ("distance", {"price": 0.01}) and with_costs["resolver"] == ("optimistic", {})
    swept = profiles_of({"name": "costs", "fills_in": {"regular": ["market"]}, "slippage": {"by_order_kind": {"market": [0, 0.0002, 0.0005]}}, "resolver": ["cautious", "optimistic"]})
    one_profile_for_each_combination_the_last_concept_changing_fastest = [(in_full(each)["slippage"][1]["market"], in_full(each)["resolver"][0]) for each in swept] == [
        (0.0, "cautious"), (0.0, "optimistic"), (0.0002, "cautious"), (0.0002, "optimistic"), (0.0005, "cautious"), (0.0005, "optimistic"),
    ]
    assert one_profile_for_each_combination_the_last_concept_changing_fastest and [each.name for each in swept] == [f"costs {number} of 6" for number in range(1, 7)]
    (tmp_path / "swept.json").write_text(json.dumps({"name": "costs", "fills_in": {}, "resolver": ["cautious", "optimistic"], "units": ["whole", "fractional", "whole"]}), encoding="utf-8")
    with pytest.raises(ValueError, match="declares 6 profiles, and a profile is one"):
        broker_profile_declared_in(tmp_path / "swept.json")
    with pytest.raises(ValueError, match="odd lets trailing fill: the order types are market, limit, stop"):
        BrokerProfile(name="odd", fills_in={"regular": ["market", "trailing"]})
    with pytest.raises(ValueError, match="at_night lets orders fill in closed: the session types are pre-market, regular, after-hours"):
        BrokerProfile(name="at_night", fills_in={"closed": ["market"]})
    with pytest.raises(ValueError, match="loose: penetration distance: price is -0.01, and must be a number of 0 or more"):
        BrokerProfile(name="loose", fills_in={}, ways={"penetration": {"distance": {"price": -0.01}}})
    with pytest.raises(ValueError, match="hopeful: resolver has no way hope: its ways are cautious and optimistic"):
        BrokerProfile(name="hopeful", fills_in={}, ways={"resolver": "hope"})
    with pytest.raises(ValueError, match="early: latency fixed: seconds is -1, and must be a number of 0 or more"):
        BrokerProfile(name="early", fills_in={}, ways={"latency": {"fixed": {"seconds": -1}}})
    with pytest.raises(ValueError, match="units whole has no parameter lots: it has none"):
        BrokerProfile(name="lots", fills_in={}, ways={"units": {"whole": {"lots": 100}}})
    with pytest.raises(ValueError, match="fees by_parts: per_order is 'one', not a number"):
        BrokerProfile(name="worded", fills_in={}, ways={"fees": {"by_parts": {"per_order": "one"}}})
    (tmp_path / "misspelt.json").write_text(json.dumps({**written, "fils_in": {}}), encoding="utf-8")
    with pytest.raises(ValueError, match="a broker profile names fils_in: besides its name and its fills_in, it names the broker's concepts, latency, units, fees"):
        broker_profile_declared_in(tmp_path / "misspelt.json")
    with pytest.raises(ValueError, match="a profile names the concept slipage, and the concepts, with their ways, are latency: fixed; units: whole and fractional"):
        BrokerProfile(name="misspelt", fills_in={}, ways={"slipage": "by_order_kind"})

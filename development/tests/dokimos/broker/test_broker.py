import json
from pathlib import Path

import polars as pl
import pytest

from dokimos import _core
from dokimos.core.sessions import ALWAYS_OPEN
from dokimos.broker.profiles import BrokerProfile, broker_profile_declared_in, profiles_of
from replays import (
    AFTER_ITS_END, AFTER_ITS_START, AS_ITS_SLOT_ENDS, CENT, EVERY_ORDER_TYPE, IN_THE_REGULAR_SESSION, MOMENT, ONE_HOUR, SESSIONS, WHERE_IT_IS_ALWAYS_OPEN, Placer, at, core_order,
    event, moments, prices, replayed as replayed_by, replayed_on_hourly_bars, rows,
)

CONFIGS = Path(__file__).resolve().parents[3] / "configs"
ONLY_THE_REGULAR_SESSION, EVERY_SESSION_TYPE = (False, True, False), (True, True, True)
FRACTIONS = [("units", "fractional", [])]
NO_PRICE = float("nan")


BY_THE_END_OF_THE_DAY_S_HOURS = {"after_its_end": None, "at_the_end_of_its_days_hours": True}


# Bars by the hour, each (start, open, close). Official prices, each (made at, known at, price): the closes of the
# sessions, made by their closing auctions, each due by the end of its day's hours.
BARS = [(at(7), 98.0, 99.0), (at(8), 100.0, 103.0), (at(9), 103.0, 104.0), (at(15), 109.0, 110.0), (at(16), 110.0, 111.0), (at(8, day=23), 120.0, 122.0)]
OFFICIAL = [(at(16), at(16, 5), 110.0), (at(16, day=23), at(16, 5, day=23), 121.0)]


def as_the_core_takes_it(given):
    if len(given) == 5:
        moment, security, units_for_each_held, cash_for_each_held, cannot_be_taken = given
        return event(moment, security, units_for_each_held=units_for_each_held, cash_for_each_held=cash_for_each_held, account_cannot_take_it=cannot_be_taken)
    moment, security, units_for_each_held, cash_for_each_held, cash_known_from, given_up, units_of_another, other, price_of_one, price_known_from, cannot_be_taken = given
    return event(
        moment, security, units_for_each_held=units_for_each_held, cash_for_each_held=cash_for_each_held, cash_known_from=cash_known_from, unit_is_given_up=given_up,
        units_of_another=units_of_another, other=other, price_of_one_of_them=price_of_one, price_known_from=price_known_from, account_cannot_take_it=cannot_be_taken,
    )


def fills_in(session_types):
    return {session_type: EVERY_ORDER_TYPE for session_type, it_fills in zip(("pre-market", "regular", "after-hours", ALWAYS_OPEN), session_types) if it_fills}


# The second security is there for an event to hand out. `latency` in nanoseconds.
def replayed(
    placer, sessions=SESSIONS, types_that_fill=ONLY_THE_REGULAR_SESSION, cash=1000.0, latency=0, whole_units=False, given=(), bars=BARS, ends_in_a_column=False, bars_of_the_other=(),
    official_of_the_other=(), trims_what_the_cash_does_not_pay=False,
):
    of_both = [*bars, *bars_of_the_other]
    ends = moments(*[start + ONE_HOUR for start, opened, closed in of_both]) if ends_in_a_column else None
    official_of_both = [*OFFICIAL, *official_of_the_other]
    official_prices = {
        "made_at": moments(*[made for made, known, price in official_of_both]),
        "known": {"after_its_start": None, "after_its_end": None, "at_each": moments(*[known for made, known, price in official_of_both])},
        "price": prices(*[price for made, known, price in official_of_both]), "of_each_security": [len(OFFICIAL), len(official_of_the_other)],
    }
    closing_auctions = None if sessions == ALWAYS_OPEN else {"prices": official_prices, "known_by": BY_THE_END_OF_THE_DAY_S_HOURS}
    run = _core.Run(
        bars={
            "start": moments(*[start for start, opened, closed in of_both]), "end": ends, "length": 0 if ends_in_a_column else ONE_HOUR,
            "open": prices(*[opened for start, opened, closed in of_both]), "high": None, "low": None, "close": prices(*[closed for start, opened, closed in of_both]),
            "first_price_known": AFTER_ITS_START, "other_prices_known": AFTER_ITS_END, "of_each_security": [len(bars), len(bars_of_the_other)],
        },
        official_prices=official_prices,
        finer=None, slot_length=ONE_HOUR, deadline=AS_ITS_SLOT_ENDS, events=[as_the_core_takes_it(each) for each in given], moments_of_decision=placer.moments, sessions=sessions,
        closing_auctions=closing_auctions, starting_cash=cash, fills_in=fills_in(types_that_fill), ticks=CENT,
        models=[("latency", "fixed", [("seconds", latency / 1e9)]), ("units", "whole" if whole_units else "fractional", []), ("not_enough_cash", "trimmed" if trims_what_the_cash_does_not_pay else "refused", [])],
    )
    return replayed_by(run, placer, cash)


def first_six(fills):
    return [fill[:6] for fill in fills]


def where_a_unit_bought_fills(decided_at, **settings):
    fills = replayed(Placer({decided_at: [core_order(units=1.0)]}), **settings).fills
    return [(moment, price) for moment, security, units, price, *rest in fills]


# The bars are Monday's hours from 7, 8, 9, 15 and 16 and Tuesday's from 8; the session runs from 8 to 16, and ends with
# an official close of 110 on Monday and of 121 on Tuesday, each known at 16:05.
def test_a_market_order_gets_the_first_price_made_after_the_broker_has_it():
    one_nanosecond = 1
    assert where_a_unit_bought_fills(at(9)) == [(at(9), 103.0)]
    inside_a_bar_it_gets_nothing_of_it = where_a_unit_bought_fills(at(9) + one_nanosecond) == [(at(15), 109.0)] and where_a_unit_bought_fills(at(10) - one_nanosecond) == [(at(15), 109.0)]
    assert inside_a_bar_it_gets_nothing_of_it
    decided_as_a_bar_ends_it_fills_at_the_next_open_not_at_the_close_it_has_just_seen = where_a_unit_bought_fills(at(10)) == [(at(15), 109.0)]
    assert decided_as_a_bar_ends_it_fills_at_the_next_open_not_at_the_close_it_has_just_seen
    assert where_a_unit_bought_fills(at(12, 30)) == [(at(15), 109.0)] and where_a_unit_bought_fills(at(8, 30)) == [(at(9), 103.0)]
    with_the_bars_end_in_a_column = [where_a_unit_bought_fills(moment, ends_in_a_column=True) for moment in (at(8, 30), at(9), at(10) - one_nanosecond, at(10))]
    assert with_the_bars_end_in_a_column == [[(at(9), 103.0)], [(at(9), 103.0)], [(at(15), 109.0)], [(at(15), 109.0)]]
    two_minutes_late = replayed(Placer({at(8, 59): [core_order(units=5.0)]}), latency=2 * 60_000_000_000).fills
    broker_has_it_a_latency_after_it_is_decided = first_six(two_minutes_late) == [(at(15), 0, 5.0, 109.0, at(8, 59), at(9, 1))]
    assert broker_has_it_a_latency_after_it_is_decided
    assert where_a_unit_bought_fills(at(8, 59), latency=60_000_000_000) == [(at(9), 103.0)]
    inside_the_session_s_last_bar_it_gets_the_official_close_once_that_is_known = where_a_unit_bought_fills(at(15, 30)) == [(at(16, 5), 110.0)]
    assert inside_the_session_s_last_bar_it_gets_the_official_close_once_that_is_known
    with_no_bar_left_in_its_session_it_gets_the_official_close = [where_a_unit_bought_fills(moment) for moment in (at(8, 30, day=23), at(9, day=23))]
    assert with_no_bar_left_in_its_session_it_gets_the_official_close == [[(at(16, 5, day=23), 121.0)], [(at(16, 5, day=23), 121.0)]]
    as_the_last_session_ends_nothing_is_left_to_fill_at = replayed(Placer({at(16, day=23): [core_order(units=1.0)]}))
    assert as_the_last_session_ends_nothing_is_left_to_fill_at.fills == []
    assert as_the_last_session_ends_nothing_is_left_to_fill_at.endings == [(1, 0, at(16, day=23), "still waiting as the data ends", False)]


def test_an_order_waits_for_a_session_type_the_profile_lets_it_fill_in():
    before_the_session = at(7, 30)
    assert where_a_unit_bought_fills(before_the_session) == [(at(8), 100.0)] and where_a_unit_bought_fills(before_the_session, types_that_fill=EVERY_SESSION_TYPE) == [(at(8), 100.0)]
    assert where_a_unit_bought_fills(at(6)) == [(at(8), 100.0)] and where_a_unit_bought_fills(at(6), types_that_fill=EVERY_SESSION_TYPE) == [(at(7), 98.0)]
    after_the_session = at(16, 30)
    assert where_a_unit_bought_fills(after_the_session) == [(at(8, day=23), 120.0)] and where_a_unit_bought_fills(after_the_session, types_that_fill=EVERY_SESSION_TYPE) == [(at(8, day=23), 120.0)]
    assert where_a_unit_bought_fills(at(16)) == [(at(8, day=23), 120.0)]
    after_hours_bar_waits_for_the_official_close_made_before_it = where_a_unit_bought_fills(at(16), types_that_fill=(False, True, True)) == [(at(16, 5), 110.0)]
    assert after_hours_bar_waits_for_the_official_close_made_before_it
    only_before_the_session = where_a_unit_bought_fills(at(9), types_that_fill=(True, False, False))
    official_close_is_of_the_regular_session_and_fills_only_what_fills_there = only_before_the_session == []
    assert official_close_is_of_the_regular_session_and_fills_only_what_fills_there and where_a_unit_bought_fills(at(6), types_that_fill=(True, False, False)) == [(at(7), 98.0)]
    only_where_always_open = (False, False, False, True)
    always_open_its_every_bar_fills_what_the_profile_names_there = where_a_unit_bought_fills(at(6), sessions=ALWAYS_OPEN, types_that_fill=only_where_always_open) == [(at(7), 98.0)]
    and_nothing_else = where_a_unit_bought_fills(at(6), sessions=ALWAYS_OPEN, types_that_fill=EVERY_SESSION_TYPE) == []
    and_it_has_no_official_close_to_fill_at = where_a_unit_bought_fills(at(15, 30), sessions=ALWAYS_OPEN, types_that_fill=only_where_always_open) == [(at(16), 110.0)]
    assert always_open_its_every_bar_fills_what_the_profile_names_there and and_nothing_else and and_it_has_no_official_close_to_fill_at
    outside_every_day_s_hours, before_the_first_day_s, as_a_day_s_hours_end = at(20), at(5), at(17)
    for start in (outside_every_day_s_hours, before_the_first_day_s, as_a_day_s_hours_end):
        with pytest.raises(ValueError, match="bar 0 of security 0 starts outside the hours its table states"):
            where_a_unit_bought_fills(at(1), bars=[(start, 1.0, 2.0), (at(8, day=23), 120.0, 122.0)], types_that_fill=EVERY_SESSION_TYPE)


# Under a profile that fills after hours. The hour from 15:00 is the session's last; Monday's closing auction trades at
# 110 at 16:00, its price published at 16:05; the hour from 16:00, after the session, opens at 110.50, its first price
# known as it starts. An order that comes at 15:30 gets nothing of the hour from 15:00. The first price made after it is
# the closing auction's, 110, and that hour waits for it: the order gets 110, from 16:05. An order that comes at 16:00,
# as the auction is held, gets the first price of the hour from 16:00, 110.50, from 16:05 too.
def test_under_a_profile_that_fills_after_hours_the_closing_auction_comes_before_the_first_price_after_the_session():
    bars = [(at(7), 98.0, 99.0), (at(8), 100.0, 103.0), (at(9), 103.0, 104.0), (at(15), 109.0, 110.0), (at(16), 110.5, 111.0), (at(8, day=23), 120.0, 122.0)]
    after_hours_too = (False, True, True)
    inside_the_last_hour = replayed(Placer({at(15, 30): [core_order(units=1.0)]}), types_that_fill=after_hours_too, bars=bars).fills
    assert [(fill[0], fill[3], fill[-1]) for fill in inside_the_last_hour] == [(at(16, 5), 110.0, "official close")]
    as_the_auction_is_held = replayed(Placer({at(16): [core_order(units=1.0)]}), types_that_fill=after_hours_too, bars=bars).fills
    assert [(fill[0], fill[3], fill[-1]) for fill in as_the_auction_is_held] == [(at(16, 5), 110.5, "open")]


# Valued as each official price becomes known: Monday's 110 at 16:05, Tuesday's 121 at 16:05. 1,000 of cash pays 10 of
# 12 units at 100, so not all: the order is refused whole. Under the model that trims it, the 10 are bought and the
# other 2 dropped.
def test_a_purchase_buys_what_it_asks_for_as_far_as_the_cash_pays_and_a_close_sells_no_more_than_its_lot_holds():
    all_the_cash = replayed(Placer({at(8): [core_order(money=1000.0, fractions=True)]}))
    assert first_six(all_the_cash.fills) == [(at(8), 0, 10.0, 100.0, at(8), at(8))] and all_the_cash.endings == [(1, 0, at(8), "filled", True)]
    assert all_the_cash.valued_at == [at(16, 5), at(16, 5, day=23)] and all_the_cash.cash == [0.0, 0.0] and all_the_cash.worth == [10.0 * 110.0, 10.0 * 121.0]
    assert all_the_cash.units_held == [(at(16, 5), 0, 10.0), (at(16, 5, day=23), 0, 10.0)]
    half_of_it = replayed(Placer({at(8): [core_order(money=500.0, fractions=True)]}))
    assert first_six(half_of_it.fills) == [(at(8), 0, 5.0, 100.0, at(8), at(8))] and half_of_it.cash == [500.0, 500.0] and half_of_it.worth == [500.0 + 5.0 * 110.0, 500.0 + 5.0 * 121.0]
    with_a_seventh_left_over = replayed(Placer({at(8): [core_order(money=1070.0)]}), cash=1070.0, whole_units=True)
    whole_units_are_rounded_down = first_six(with_a_seventh_left_over.fills) == [(at(8), 0, 10.0, 100.0, at(8), at(8))] and with_a_seventh_left_over.cash == [70.0, 70.0]
    assert whole_units_are_rounded_down and with_a_seventh_left_over.endings == [(1, 0, at(8), "filled", True)]
    too_little_for_one_unit = replayed(Placer({at(8): [core_order(money=99.0)]}), cash=99.0, whole_units=True)
    assert too_little_for_one_unit.fills == [] and too_little_for_one_unit.endings == [(1, 0, at(8), "traded nothing", False)] and too_little_for_one_unit.worth == [99.0, 99.0]
    more_than_the_cash_pays = replayed(Placer({at(8): [core_order(units=12.0)]}))
    assert more_than_the_cash_pays.fills == [] and more_than_the_cash_pays.endings == [(1, 0, at(8), "refused: the cash does not pay for it", False)]
    assert more_than_the_cash_pays.cash == [1000.0, 1000.0] and more_than_the_cash_pays.worth == [1000.0, 1000.0]
    trimmed = replayed(Placer({at(8): [core_order(units=12.0)]}), trims_what_the_cash_does_not_pay=True)
    assert first_six(trimmed.fills) == [(at(8), 0, 10.0, 100.0, at(8), at(8))] and trimmed.endings == [(1, 0, at(8), "filled in part, the rest dropped", True)]

    ten_bought = core_order(units=10.0)
    four_closed = replayed(Placer({at(8): [ten_bought], at(16, 5): [core_order(lot=1, units=-4.0)]}))
    assert first_six(four_closed.fills)[1] == (at(8, day=23), 0, -4.0, 120.0, at(16, 5), at(16, 5)) and four_closed.cash == [0.0, 480.0] and four_closed.worth == [1100.0, 480.0 + 6.0 * 121.0]
    every_unit_closed = replayed(Placer({at(8): [ten_bought], at(16, 5): [core_order(lot=1, every_unit=True)]}))
    assert first_six(every_unit_closed.fills)[1] == (at(8, day=23), 0, -10.0, 120.0, at(16, 5), at(16, 5)) and every_unit_closed.cash == [0.0, 1200.0]
    held_then_sold_off = [(at(16, 5), 0, 10.0), (at(16, 5, day=23), 0, 0.0)]
    assert every_unit_closed.units_held == held_then_sold_off and every_unit_closed.worth == [1100.0, 1200.0]
    more_than_its_lot_holds = replayed(Placer({at(8): [ten_bought], at(16, 5): [core_order(lot=1, units=-12.0)]}))
    assert first_six(more_than_its_lot_holds.fills)[1][2] == -10.0 and more_than_its_lot_holds.endings[1] == (2, 0, at(16, 5), "filled in part, the rest dropped", True)
    part_its_lot_does_not_trade_in = replayed(Placer({at(8): [ten_bought], at(16, 5): [core_order(lot=1, units=-2.5)]}))
    refused = (2, 0, at(16, 5), "refused: lot 1 holds 10 units in steps of 1, so 2.5 of them cannot be closed", False)
    assert len(part_its_lot_does_not_trade_in.fills) == 1 and part_its_lot_does_not_trade_in.endings[1] == refused


def as_seen(shown):
    lots = list(zip(shown["lots"]["lot"], shown["lots"]["security"], shown["lots"]["units"]))
    orders = [
        (order, decided_at, security, kind, None if units != units else units, every_unit, lot, at_the_broker)
        for order, decided_at, security, kind, price, money, units, every_unit, lot, at_the_broker in rows(shown["orders"])
    ]
    return shown["moment"], shown["cash"], [None if price != price else price for price in shown["prices"]], lots, first_six(rows(shown["fills"])), orders


def test_what_an_event_gives_is_paid_as_its_day_starts_and_stops_the_run_where_the_account_cannot_take_it():
    as_tuesday_starts, ten_bought = at(7, day=23), {at(8): [core_order(units=10.0)]}
    two_a_unit_and_two_units_for_one = [(as_tuesday_starts, 0, 2.0, 2.0, False)]
    paid = replayed(Placer(ten_bought, also_at=[as_tuesday_starts]), given=two_a_unit_and_two_units_for_one)
    cash_is_for_the_units_held_before = paid.cash == [0.0, 20.0] and paid.units_held == [(at(16, 5), 0, 10.0), (at(16, 5, day=23), 0, 20.0)]
    assert cash_is_for_the_units_held_before and paid.worth == [1100.0, 20.0 + 20.0 * 121.0]
    it_is_paid_before_the_decisions_of_that_moment = as_seen(paid.shown[1])[:2] == (as_tuesday_starts, 20.0)
    assert it_is_paid_before_the_decisions_of_that_moment and paid.cash_paid_with_no_pay_date == [(as_tuesday_starts, 0)]
    two_units_for_one = [(as_tuesday_starts, 0, 2.0, 0.0, False)]
    after_it = replayed(Placer(ten_bought, also_at=[at(7, 30, day=23)]), given=two_units_for_one)
    official_price_from_before_the_units_changed_is_halved_with_them = as_seen(after_it.shown[1])[2:4] == ([110.0 / 2.0, None], [(1, 0, 20.0)])
    assert official_price_from_before_the_units_changed_is_halved_with_them
    at_noon_on_monday = [(at(12), 0, 2.0, 0.0, False)]
    before_an_official_price_is_known = replayed(Placer(ten_bought, also_at=[at(13)]), given=at_noon_on_monday)
    price_of_its_last_fill_is_halved_too = as_seen(before_an_official_price_is_known.shown[1])[2:4] == ([100.0 / 2.0, None], [(1, 0, 20.0)])
    assert price_of_its_last_fill_is_halved_too
    as_the_fill_is_made = [(at(8), 0, 2.0, 0.0, False)]
    bought_as_the_units_change = replayed(Placer(ten_bought, also_at=[at(13)]), given=as_the_fill_is_made)
    units_bought_after_it_and_their_price_are_left_as_they_are = as_seen(bought_as_the_units_change.shown[1])[2:4] == ([100.0, None], [(1, 0, 10.0)])
    assert units_bought_after_it_and_their_price_are_left_as_they_are
    with pytest.raises(ValueError) as stopped:
        replayed(Placer(ten_bought), given=[(as_tuesday_starts, 0, 1.0, 0.0, True)])
    assert stopped.value.args == ("given what the account cannot take", 0, as_tuesday_starts)
    not_held_it_is_given_nothing = replayed(Placer({at(8, 30, day=23): [core_order(units=1.0)]}), given=[(as_tuesday_starts, 0, 1.0, 0.0, True)])
    assert first_six(not_held_it_is_given_nothing.fills) == [(at(16, 5, day=23), 0, 1.0, 121.0, at(8, 30, day=23), at(8, 30, day=23))]


def units_of_each(shown):
    held = {}
    for security, units in zip(shown["lots"]["security"], shown["lots"]["units"]):
        held[security] = held.get(security, 0.0) + units
    return held


def test_what_an_event_hands_out_is_held_where_it_is_a_security_of_the_run_and_paid_in_cash_at_its_price_where_it_is_not():
    as_tuesday_starts, at_five_on_tuesday, ten_bought = at(7, day=23), at(17, day=23), {at(8): [core_order(units=10.0)]}
    half_a_unit_of_the_other = (as_tuesday_starts, 0, 1.0, 0.0, 0, False, 0.5, 1, 19.0, at_five_on_tuesday, False)
    its_bar_on_tuesday, its_official_price = [(at(8, day=23), 20.0, 21.0)], [(at(16, day=23), at(16, 5, day=23), 21.0)]
    held = replayed(Placer(ten_bought), given=[half_a_unit_of_the_other], bars_of_the_other=its_bar_on_tuesday, official_of_the_other=its_official_price)
    account_holds_it_from_then = held.units_held == [(at(16, 5), 0, 10.0), (at(16, 5, day=23), 0, 10.0), (at(16, 5, day=23), 1, 5.0)]
    assert account_holds_it_from_then and held.cash == [0.0, 0.0] and held.worth == [1100.0, 10.0 * 121.0 + 5.0 * 21.0] and held.handed_out_with_no_price == []
    with_no_bar_of_its_own = replayed(Placer(ten_bought, also_at=[at(7, 30, day=23)]), given=[half_a_unit_of_the_other])
    account_s_worth_takes_the_price_stated_for_it = with_no_bar_of_its_own.worth == [1100.0, 10.0 * 121.0 + 5.0 * 19.0]
    decision_is_shown_no_price_of_it_while_none_is_known = as_seen(with_no_bar_of_its_own.shown[1])[2] == [110.0, None] and units_of_each(with_no_bar_of_its_own.shown[1]) == {0: 10.0, 1: 5.0}
    assert account_s_worth_takes_the_price_stated_for_it and decision_is_shown_no_price_of_it_while_none_is_known
    with_no_price_stated = replayed(Placer(ten_bought), given=[(as_tuesday_starts, 0, 1.0, 0.0, 0, False, 0.5, 1, NO_PRICE, 0, False)])
    its_worth_is_no_number_then = with_no_price_stated.worth[0] == 1100.0 and with_no_price_stated.worth[1] != with_no_price_stated.worth[1]
    assert its_worth_is_no_number_then and with_no_price_stated.units_held[2] == (at(16, 5, day=23), 1, 5.0)

    at_noon = at(12, day=23)
    no_security_of_the_run = (as_tuesday_starts, 0, 1.0, 0.0, 0, False, 0.5, None, 8.0, at_noon, False)
    paid_at_noon = replayed(Placer(ten_bought), given=[no_security_of_the_run])
    assert paid_at_noon.cash == [0.0, 40.0] and paid_at_noon.worth == [1100.0, 40.0 + 10.0 * 121.0] and paid_at_noon.units_held == [(at(16, 5), 0, 10.0), (at(16, 5, day=23), 0, 10.0)]
    its_price_known_after_the_last_close = replayed(Placer(ten_bought), given=[(as_tuesday_starts, 0, 1.0, 0.0, 0, False, 0.5, None, 8.0, at_five_on_tuesday, False)])
    what_is_owed_counts_in_the_worth_and_the_cash_comes_when_the_price_is_known = its_price_known_after_the_last_close.cash == [0.0, 0.0, 40.0] and its_price_known_after_the_last_close.worth == [1100.0, 1250.0, 1250.0]
    assert what_is_owed_counts_in_the_worth_and_the_cash_comes_when_the_price_is_known
    account_as_the_replay_ends_is_its_last_row = its_price_known_after_the_last_close.valued_at == [at(16, 5), at(16, 5, day=23), at_five_on_tuesday]
    assert account_as_the_replay_ends_is_its_last_row and its_price_known_after_the_last_close.units_held[-1] == (at_five_on_tuesday, 0, 10.0)
    its_price_known_before_it = replayed(Placer(ten_bought, also_at=[as_tuesday_starts]), given=[(as_tuesday_starts, 0, 1.0, 0.0, 0, False, 0.5, None, 8.0, at(9), False)])
    paid_as_it_is_handed_out_before_the_decision_of_that_moment = as_seen(its_price_known_before_it.shown[1])[:2] == (as_tuesday_starts, 40.0)
    assert paid_as_it_is_handed_out_before_the_decision_of_that_moment
    nothing_is_paid_for_what_has_no_price = replayed(Placer(ten_bought), given=[(as_tuesday_starts, 0, 1.0, 0.0, 0, False, 0.5, None, NO_PRICE, 0, False)])
    assert nothing_is_paid_for_what_has_no_price.handed_out_with_no_price == [(as_tuesday_starts, 0)]
    assert nothing_is_paid_for_what_has_no_price.cash == [0.0, 0.0] and nothing_is_paid_for_what_has_no_price.worth == [1100.0, 1210.0]
    not_held_it_is_handed_nothing = replayed(
        Placer({at(8, 30, day=23): [core_order(units=1.0)]}), given=[no_security_of_the_run, (as_tuesday_starts, 0, 1.0, 0.0, 0, False, 0.5, None, NO_PRICE, 0, False)],
    )
    assert not_held_it_is_handed_nothing.cash == [1000.0 - 121.0] and not_held_it_is_handed_nothing.handed_out_with_no_price == []

    given_up_for_cash_and_units_of_the_other = (as_tuesday_starts, 0, 1.0, 3.0, 0, True, 0.25, 1, 19.0, at_five_on_tuesday, False)
    given_up = replayed(Placer(ten_bought), given=[given_up_for_cash_and_units_of_the_other], bars_of_the_other=its_bar_on_tuesday, official_of_the_other=its_official_price)
    unit_is_gone_and_what_it_was_given_up_for_is_held = given_up.units_held == [(at(16, 5), 0, 10.0), (at(16, 5, day=23), 0, 0.0), (at(16, 5, day=23), 1, 2.5)]
    assert unit_is_gone_and_what_it_was_given_up_for_is_held and given_up.cash == [0.0, 30.0] and given_up.worth == [1100.0, 30.0 + 2.5 * 21.0]
    given_up_after_the_last_close = replayed(Placer(ten_bought), given=[(at(18, day=23), 0, 1.0, 3.0, 0, True, 0.0, None, NO_PRICE, 0, False)])
    assert given_up_after_the_last_close.valued_at == [at(16, 5), at(16, 5, day=23), at(18, day=23)] and given_up_after_the_last_close.cash == [0.0, 0.0, 30.0]
    assert given_up_after_the_last_close.worth == [1100.0, 1210.0, 30.0]
    assert given_up_after_the_last_close.units_held == [(at(16, 5), 0, 10.0), (at(16, 5, day=23), 0, 10.0), (at(18, day=23), 0, 0.0)]
    five_and_twenty_five = Placer({at(8): [core_order(units=5.0), core_order(1, units=25.0)]})
    both_bars, both_prices = [(at(8), 20.0, 21.0), (at(8, day=23), 20.0, 21.0)], [(at(16), at(16, 5), 21.0), (at(16, day=23), at(16, 5, day=23), 21.0)]
    already_held = replayed(five_and_twenty_five, given=[half_a_unit_of_the_other], bars_of_the_other=both_bars, official_of_the_other=both_prices)
    units_handed_out_are_added_to_those_held = already_held.units_held[-2:] == [(at(16, 5, day=23), 0, 5.0), (at(16, 5, day=23), 1, 25.0 + 2.5)]
    assert units_handed_out_are_added_to_those_held


def test_the_cash_an_event_pays_reaches_the_account_once_the_event_is_known_and_counts_in_its_worth_till_then():
    as_tuesday_starts, known_at_half_past_seven, at_eight_on_wednesday, ten_bought = at(7, day=23), at(7, 30, day=23), at(8, day=24), {at(8): [core_order(units=10.0)]}
    paid_once_known = (as_tuesday_starts, 0, 1.0, 2.0, known_at_half_past_seven, False, 0.0, None, NO_PRICE, 0, False)
    before_and_after = replayed(Placer(ten_bought, also_at=[at(7, 15, day=23), at(7, 45, day=23)]), given=[paid_once_known])
    decision_before_it_is_known_has_no_cash_to_spend = (before_and_after.shown[1]["cash"], before_and_after.shown[1]["receivable"]) == (0.0, 0.0)
    and_the_one_after_has_it = (before_and_after.shown[2]["cash"], before_and_after.shown[2]["receivable"]) == (20.0, 0.0)
    assert decision_before_it_is_known_has_no_cash_to_spend and and_the_one_after_has_it
    assert before_and_after.cash == [0.0, 20.0] and before_and_after.worth == [1100.0, 20.0 + 10.0 * 121.0]
    known_after_the_last_close = replayed(Placer(ten_bought), given=[(as_tuesday_starts, 0, 1.0, 2.0, at_eight_on_wednesday, False, 0.0, None, NO_PRICE, 0, False)])
    owed_till_it_is_known_and_paid_then = known_after_the_last_close.valued_at == [at(16, 5), at(16, 5, day=23), at_eight_on_wednesday]
    assert owed_till_it_is_known_and_paid_then and known_after_the_last_close.cash == [0.0, 0.0, 20.0] and known_after_the_last_close.worth == [1100.0, 1230.0, 1230.0]
    units_change_as_the_day_starts_whenever_the_event_is_known = replayed(
        Placer(ten_bought), given=[(as_tuesday_starts, 0, 2.0, 0.0, at_eight_on_wednesday, False, 0.0, None, NO_PRICE, 0, False)],
    ).units_held
    assert units_change_as_the_day_starts_whenever_the_event_is_known == [(at(16, 5), 0, 10.0), (at(16, 5, day=23), 0, 20.0)]


# 10 units bought at 8:00, which take id 1; at 16:05 four of lot 1 are closed, and at 9:00 on Tuesday every unit left:
# no bar of Tuesday's is left by then, so the six go at its official close, 121, known at 16:05.
def test_decisions_made_as_the_run_goes_are_shown_the_account_as_known_at_their_moment():
    as_tuesday_opens = at(8, day=23)
    placer = Placer(
        {at(8): [core_order(units=10.0)], at(16, 5): [core_order(lot=1, units=-4.0)], at(9, day=23): [core_order(lot=1, every_unit=True)]},
        also_at=[at(8, 30), at(9), as_tuesday_opens, at(10, day=23)],
    )
    shown = replayed(placer)
    bought_at_eight = (at(8), 0, 10.0, 100.0, at(8), at(8))
    four_sold_as_tuesday_opens = (as_tuesday_opens, 0, -4.0, 120.0, at(16, 5), at(16, 5))
    six_sold_at_tuesday_s_official_close = (at(16, 5, day=23), 0, -6.0, 121.0, at(9, day=23), at(9, day=23))
    assert first_six(shown.fills) == [bought_at_eight, four_sold_as_tuesday_opens, six_sold_at_tuesday_s_official_close]
    assert shown.endings == [(1, 0, at(8), "filled", True), (2, 0, at(16, 5), "filled", True), (3, 0, at(9, day=23), "filled", True)]
    before_anything = (at(8), 1000.0, [None, None], [], [], [])
    fill_at_an_open_is_seen_by_the_decision_after_at_its_price = (at(8, 30), 0.0, [100.0, None], [(1, 0, 10.0)], [bought_at_eight], [])
    fill_is_shown_once = (at(9), 0.0, [100.0, None], [(1, 0, 10.0)], [], [])
    the_official_price_once_it_is_known = (at(16, 5), 0.0, [110.0, None], [(1, 0, 10.0)], [], [])
    order_made_and_not_yet_filled = (as_tuesday_opens, 0.0, [110.0, None], [(1, 0, 10.0)], [], [(2, at(16, 5), 0, "market", -4.0, False, 1, True)])
    then_its_fill = (at(9, day=23), 480.0, [110.0, None], [(1, 0, 6.0)], [four_sold_as_tuesday_opens], [])
    still_waiting_for_the_official_close = (at(10, day=23), 480.0, [110.0, None], [(1, 0, 6.0)], [], [(3, at(9, day=23), 0, "market", None, True, 1, True)])
    assert [as_seen(each) for each in shown.shown] == [
        before_anything, fill_at_an_open_is_seen_by_the_decision_after_at_its_price, fill_is_shown_once, the_official_price_once_it_is_known, order_made_and_not_yet_filled,
        then_its_fill, still_waiting_for_the_official_close,
    ]
    handed_what_has_no_price = replayed(Placer({at(8): [core_order(units=10.0)]}, also_at=[at(9, day=23)]), given=[(at(7, day=23), 0, 1.0, 0.0, 0, False, 0.5, 1, NO_PRICE, 0, False)])
    what_no_price_is_known_of_has_no_price_shown = units_of_each(handed_what_has_no_price.shown[1]) == {0: 10.0, 1: 5.0} and as_seen(handed_what_has_no_price.shown[1])[2] == [110.0, None]
    assert what_no_price_is_known_of_has_no_price_shown


def one_bar_handed_over(bars=None, official_prices=None, fills_in_each=IN_THE_REGULAR_SESSION, left_out=(), sessions=ALWAYS_OPEN):
    one_bar = {
        "start": moments(at(8)), "end": None, "length": ONE_HOUR, "open": prices(100.0), "high": None, "low": None, "close": prices(103.0), "first_price_known": AFTER_ITS_START,
        "other_prices_known": AFTER_ITS_END, "of_each_security": [1],
    }
    one_bar = {name: value for name, value in one_bar.items() if name not in left_out}
    official = {"made_at": moments(at(16)), "known": AFTER_ITS_END, "price": prices(110.0), "of_each_security": [1]}
    return _core.Run(
        bars={**one_bar, **(bars or {})}, official_prices={**official, **(official_prices or {})}, finer=None, slot_length=ONE_HOUR, deadline=AS_ITS_SLOT_ENDS, events=[],
        moments_of_decision=[at(8)], sessions=sessions, starting_cash=1000.0, fills_in=fills_in_each, ticks=CENT, models=FRACTIONS,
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
    with pytest.raises(ValueError, match="1 securities have bars, and 2 have official prices"):
        one_bar_handed_over(official_prices={"of_each_security": [1, 0]})
    with pytest.raises(ValueError, match='orders fill in the session types pre-market, regular, after-hours and always open, not "overnight"'):
        one_bar_handed_over(fills_in_each={"overnight": ["market"]})
    with pytest.raises(ValueError, match='the order types are market, limit and stop, not "trailing"'):
        one_bar_handed_over(fills_in_each={"regular": ["trailing"]})
    with pytest.raises(ValueError, match='a market\'s sessions are its days or "always open", not "round the clock"'):
        one_bar_handed_over(sessions="round the clock")
    with pytest.raises(KeyError, match="end") as left_out:
        one_bar_handed_over(left_out=("end",))
    assert "while processing 'bars'" in str(left_out.value.__notes__)
    columns_in_several_pieces_are_read_as_one = pl.concat([moments(at(8)), moments(at(9))], rechunk=False)
    assert columns_in_several_pieces_are_read_as_one.n_chunks() == 2
    run = _core.Run(
        bars={
            "start": columns_in_several_pieces_are_read_as_one, "end": None, "length": ONE_HOUR, "open": pl.concat([prices(100.0), prices(103.0)], rechunk=False), "high": None,
            "low": None, "close": prices(103.0, 104.0), "first_price_known": AFTER_ITS_START, "other_prices_known": AFTER_ITS_END, "of_each_security": [2],
        },
        official_prices={"made_at": moments(at(16)), "known": AFTER_ITS_END, "price": prices(110.0), "of_each_security": [1]}, finer=None, slot_length=ONE_HOUR,
        deadline=AS_ITS_SLOT_ENDS, events=[], moments_of_decision=[at(8, 30), at(9)], sessions=ALWAYS_OPEN, starting_cash=1000.0, fills_in=WHERE_IT_IS_ALWAYS_OPEN, ticks=CENT, models=FRACTIONS,
    )
    fills = replayed_by(run, Placer({at(8, 30): [core_order(units=1.0)], at(9): [core_order(lot=1, every_unit=True)]}), 1000.0).fills
    bought_then_sold_at_the_first_price_of_the_bar_that_starts_as_the_close_is_decided = [(at(9), 0, 1.0, 103.0, at(8, 30), at(8, 30)), (at(9), 0, -1.0, 103.0, at(9), at(9))]
    assert first_six(fills) == bought_then_sold_at_the_first_price_of_the_bar_that_starts_as_the_close_is_decided


def in_full(profile):
    return {question: (model, dict(values)) for question, model, values in profile.models_in_full()}


# Half of a purchase and of a short sale must be the account's own money (Regulation T, 12 CFR 220.12), a quarter of
# what is held and 30% of what is short while it is (FINRA Rule 4210), and an account with less than 2,000 dollars of
# its own neither borrows nor sells short (FINRA Rule 4210). A loan costs the run's rate. With 10,000 it buys 200
# units at 100, on a loan of 10,000, and not 201, or sells 200 short and not 201; with 1,500 it buys 15 and not 16,
# and sells none short.
def test_the_us_rules_are_a_profile_read_from_its_file():
    us_rules = broker_profile_declared_in(CONFIGS / "brokers" / "us_rules.json")
    assert in_full(us_rules)["margin"] == ("by_percentage", {
        "percentage_for_a_purchase": 50.0, "percentage_while_held": 25.0, "least_own_money_to_borrow": 2_000.0,
        "percentage_for_a_short_sale": 50.0, "percentage_while_short": 30.0, "least_own_money_to_sell_short": 2_000.0,
    })
    assert in_full(us_rules)["loan_interest"] == ("at_the_rate", {"added_percentage_a_year": 0.0}) and in_full(us_rules)["short_selling"] == ("always", {}) and us_rules.currency == "USD"
    said = (
        "margin by_percentage: 50% of what is held from its own money as a purchase is made, 25% of what is held from its own money while it is held, 2000 of its own money at the least to borrow, "
        "50% of what is short from its own money as a short sale is made, 30% of what is short from its own money while it is short, 2000 of its own money at the least to sell short"
    )
    assert said in us_rules.in_words()
    monday_at_100, traded_and_cash_left = [(at(8), 100.0, 101.0, 99.0, 100.0)], []
    for cash, units in ((10_000.0, 200.0), (10_000.0, 201.0), (1_500.0, 15.0), (1_500.0, 16.0), (10_000.0, -200.0), (10_000.0, -201.0), (1_500.0, -1.0)):
        ordered = Placer({at(7, 30): [core_order(units=units)]})
        replayed = replayed_on_hourly_bars(monday_at_100, ordered, [at(7, 30)], list(us_rules.models_as_the_core_takes_them()), cash=cash, cash_rate=[(at(0), 0.05)])
        traded_and_cash_left.append(([units for moment, security, units, *rest in replayed.fills], replayed.cash[-1]))
    assert traded_and_cash_left == [([200.0], -10_000.0), ([], 10_000.0), ([15.0], 0.0), ([], 1_500.0), ([-200.0], 30_000.0), ([], 10_000.0), ([], 1_500.0)]


def test_a_broker_profile_is_read_from_its_file_and_states_its_models_and_which_session_types_each_order_type_fills_in(tmp_path):
    first_profile = broker_profile_declared_in(CONFIGS / "brokers" / "regular_session.json")
    assert first_profile == BrokerProfile(name="regular_session", currency="USD", fills_in={"pre-market": [], "regular": ["market", "limit", "stop"], "after-hours": []})
    first_profile_takes_every_default = first_profile.models_in_full() == _core.models_in_full([])
    assert first_profile_takes_every_default
    written = {"name": "slow_and_early", "currency": "USD", "fills_in": {"pre-market": ["market"], "regular": ["limit", "market"]}, "latency": {"fixed": {"seconds": 2.5}}, "units": "fractional"}
    (tmp_path / "slow_and_early.json").write_text(json.dumps(written), encoding="utf-8")
    slow_and_early = broker_profile_declared_in(tmp_path / "slow_and_early.json")
    assert in_full(slow_and_early)["latency"] == ("fixed", {"seconds": 2.5}) and in_full(slow_and_early)["units"] == ("fractional", {})
    assert slow_and_early.fills_in == {"pre-market": ["market"], "regular": ["limit", "market"]}
    priced = {
        **written, "fees": {"by_parts": {"per_order": 1.0}}, "spread": {"fixed": {"half_spread_percentage_of_price": 0.01}}, "slippage": {"by_order_kind": {"stop_percentage_of_price": 0.05}},
        "penetration": {"distance": {"price": 0.01}}, "resolver": "optimistic",
    }
    (tmp_path / "priced.json").write_text(json.dumps(priced), encoding="utf-8")
    with_costs = in_full(broker_profile_declared_in(tmp_path / "priced.json"))
    assert with_costs["fees"] == ("by_parts", {"per_order": 1.0, "per_unit": 0.0, "least": 0.0, "percentage_of_value_traded": 0.0}) and with_costs["spread"] == ("fixed", {"half_spread_percentage_of_price": 0.01})
    assert with_costs["slippage"] == ("by_order_kind", {"market_percentage_of_price": 0.0, "stop_percentage_of_price": 0.05}) and with_costs["penetration"] == ("distance", {"price": 0.01}) and with_costs["resolver"] == ("optimistic", {})
    swept = profiles_of({"name": "costs", "currency": "USD", "fills_in": {"regular": ["market"]}, "slippage": {"by_order_kind": {"market_percentage_of_price": [0, 0.02, 0.05]}}, "resolver": ["cautious", "optimistic"]})
    one_profile_for_each_combination_the_last_question_changing_fastest = [(in_full(each)["slippage"][1]["market_percentage_of_price"], in_full(each)["resolver"][0]) for each in swept] == [
        (0.0, "cautious"), (0.0, "optimistic"), (0.02, "cautious"), (0.02, "optimistic"), (0.05, "cautious"), (0.05, "optimistic"),
    ]
    assert one_profile_for_each_combination_the_last_question_changing_fastest and [each.name for each in swept] == [f"costs {number} of 6" for number in range(1, 7)]
    (tmp_path / "swept.json").write_text(json.dumps({"name": "costs", "currency": "USD", "fills_in": {}, "resolver": ["cautious", "optimistic"], "units": ["whole", "fractional", "whole"]}), encoding="utf-8")
    with pytest.raises(ValueError, match="declares 6 profiles, and a profile is one"):
        broker_profile_declared_in(tmp_path / "swept.json")
    with pytest.raises(ValueError, match="odd lets trailing fill: the order types are market, limit, stop"):
        BrokerProfile(name="odd", currency="USD", fills_in={"regular": ["market", "trailing"]})
    with pytest.raises(ValueError, match="at_night lets orders fill in closed: the session types are pre-market, regular, after-hours"):
        BrokerProfile(name="at_night", currency="USD", fills_in={"closed": ["market"]})
    with pytest.raises(ValueError, match="loose: penetration distance: price is -0.01, and must be a number of 0 or more"):
        BrokerProfile(name="loose", currency="USD", fills_in={}, models={"penetration": {"distance": {"price": -0.01}}})
    with pytest.raises(ValueError, match="in_pounds charges its fees in 'pounds': a currency is its code of three capital letters, as USD"):
        BrokerProfile(name="in_pounds", currency="pounds", fills_in={})
    (tmp_path / "in_no_currency.json").write_text(json.dumps({"name": "in_no_currency", "fills_in": {}}), encoding="utf-8")
    with pytest.raises(ValueError, match="a broker profile states its name, its fills_in, the order types that fill in each session type, and its currency, the one its fees are charged in"):
        broker_profile_declared_in(tmp_path / "in_no_currency.json")
    with pytest.raises(ValueError, match="worded: fees by_parts: per_order takes a number, not the text one"):
        BrokerProfile(name="worded", currency="USD", fills_in={}, models={"fees": {"by_parts": {"per_order": "one"}}})
    with pytest.raises(ValueError, match="fees by_parts: per_order is True, not a number, a text, a model or a list of models"):
        BrokerProfile(name="answered", currency="USD", fills_in={}, models={"fees": {"by_parts": {"per_order": True}}})
    with pytest.raises(ValueError, match="nested: fees by_parts: per_order takes a number, not the model capped"):
        BrokerProfile(name="nested", currency="USD", fills_in={}, models={"fees": {"by_parts": {"per_order": {"capped": {"most": 5, "of": {"by_parts": {"per_unit": 0.01}}}}}}})
    with pytest.raises(ValueError, match="listed: fees by_parts: per_order takes a number, not a list of 2 models"):
        BrokerProfile(name="listed", currency="USD", fills_in={}, models={"fees": {"by_parts": {"per_order": ["flat", {"by_parts": {}}]}}})
    (tmp_path / "misspelt.json").write_text(json.dumps({**written, "fils_in": {}}), encoding="utf-8")
    with pytest.raises(ValueError, match="a broker profile names fils_in: besides its name, its fills_in and its currency, it names the broker's questions, latency, units, fees"):
        broker_profile_declared_in(tmp_path / "misspelt.json")

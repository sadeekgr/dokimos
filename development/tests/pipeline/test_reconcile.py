from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import polars as pl

from pipeline.reconcile.choice_among_sources import rows_chosen_among_sources, times_each_source_stands_apart
from pipeline.reconcile.market.bars_1day import (
    bars_with_later_splits_undone, bars_with_their_shifts_at_spin_offs_undone, bars_with_these_volumes_left_out, daily_bars_checked_against_the_minute_bars,
    daily_bars_with_a_doubt_where_a_volume_was_left_out, daily_bars_with_the_times_their_open_and_close_were_known, daily_values_chosen_among_sources, daily_volumes_below_the_minute_bars,
    session_volume_of_the_minute_bars, shifts_of_a_source_at_spin_offs,
)
from pipeline.reconcile.market.bars_1min import bars_backed_by_other_datasets, bars_chosen_among_sources, bars_without_reports_at_the_closing_price
from pipeline.reconcile.market.corporate_actions import (
    cash_dividends_chosen_among_sources, cash_dividends_with_the_hand_entered_ones, cash_of_each_day, days_each_security_last_traded, dividend_records_filed_under_several_cusips_counted_once,
    dividends_shown_by_an_adjusted_series, exit_records_filed_twice_counted_once, exits_chosen_among_sources, exits_set_against_the_price, exits_with_the_price_of_what_was_received,
    lone_dividends_no_witness_shows, records_of_a_security_that_trades_on, records_of_a_share_given_up, records_that_state_no_spin_off, session_days_of_minute_bars,
    spin_offs_chosen_among_sources, spin_offs_set_against_the_price, spin_offs_with_the_price_of_what_was_received, splits_chosen_among_sources, splits_set_against_the_price,
    stock_dividends_chosen_among_sources, stock_dividends_set_against_the_price, stock_dividends_with_the_hand_entered_ones, what_the_holder_received_in_numbers,
    worth_of_each_exit_at_the_last_close,
)
from pipeline.reconcile.market.membership import (
    member_days_a_source_states_and_the_choice_leaves_out, member_days_chosen_among_sources, member_days_of_a_source, stays_from_member_days,
)
from pipeline.shared.market.bar_tables import DAILY_BARS, FROM_A_LESS_TRUSTED_SOURCE, MINUTE_BARS
from pipeline.shared.market.corporate_action_tables import CASH_DIVIDENDS, EXITS, SPIN_OFFS, SPLITS, STOCK_DIVIDENDS
from pipeline.shared.market.membership_tables import INDEX_MEMBERSHIP, MEMBER_DAYS
from pipeline.shared.market.session_tables import SOURCE_SESSIONS
from pipeline.shared.table import SOURCES_DIFFER, SOURCES_SPLIT
from pipeline.validate.problems import count_problems

SCHW = "US:SCHW@2021-01-04"
SLB = "US:SLB@2021-01-04"


def utc(year, month, day, hour, minute):
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


def sessions_of_a_full_day_in_january_and_of_the_half_day_after_thanksgiving():
    return pl.LazyFrame({
        "day": [date(2021, 11, 26), date(2022, 1, 26)],
        "session_start": [utc(2021, 11, 26, 14, 30), utc(2022, 1, 26, 14, 30)],
        "session_end": [utc(2021, 11, 26, 18, 0), utc(2022, 1, 26, 21, 0)],
    }, schema=SOURCE_SESSIONS.columns)


def test_a_finished_minute_bar_may_lack_its_trade_count_but_not_its_source_and_only_its_three_doubts_have_a_meaning():
    four_o_clock = utc(2022, 1, 26, 21, 0)
    bars = pl.LazyFrame([
        (SCHW, four_o_clock, 90.0, 90.5, 89.9, 90.2, 1000.0, 12, "alpaca", [SOURCES_SPLIT]),
        (SCHW, four_o_clock + timedelta(minutes=1), 90.2, 90.2, 90.2, 90.2, 100.0, None, "hugging_face", [FROM_A_LESS_TRUSTED_SOURCE]),
        (SCHW, four_o_clock + timedelta(minutes=2), 90.2, 90.3, 90.1, 90.3, 500.0, 7, "alpaca", [SOURCES_DIFFER]),
        (SLB, four_o_clock, 35.0, 35.0, 35.0, 35.0, 10.0, 1, None, []),
        (SLB, four_o_clock + timedelta(minutes=1), 35.0, 35.0, 35.0, 35.0, 10.0, 1, "alpaca", ["looks_odd"]),
    ], schema=MINUTE_BARS.columns, orient="row")
    assert count_problems(bars, MINUTE_BARS) == {
        "rows": 5, "same security and start twice": 0, "empty value": 1, "high below low": 0, "open outside low to high": 0, "close outside low to high": 0,
        "price not above zero": 0, "volume below zero": 0, "trade count below zero": 0, "start not on a whole minute": 0, "doubt with no meaning stated": 1,
    }


def bar_at_one_price(security, start, price, trades=None):
    return (security, start, price, price, price, price, 100.0, trades)


def bars_of_a_source(bars):
    columns = {"security": pl.String, "start": pl.Datetime("ns", "UTC"), "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64, "volume": pl.Float64, "trades": pl.Int64}
    return pl.LazyFrame(bars, schema=columns, orient="row")


def test_two_sources_that_agree_within_the_margin_give_the_first_one_s_bar_with_no_doubt_and_two_that_differ_give_it_with_a_doubt():
    four_o_clock = utc(2022, 1, 26, 21, 0)
    alpaca = bars_of_a_source([
        (SCHW, four_o_clock + timedelta(minutes=3), 100.0, 101.0, 99.5, 100.5, 100.0, 5),
        bar_at_one_price(SCHW, four_o_clock, 100.0, trades=5),
        bar_at_one_price(SCHW, four_o_clock + timedelta(minutes=1), 100.0, trades=5),
        bar_at_one_price(SCHW, four_o_clock + timedelta(minutes=2), 1000.0, trades=5),
        bar_at_one_price(SLB, four_o_clock + timedelta(minutes=1), 10.0, trades=5),
        bar_at_one_price(SLB, four_o_clock + timedelta(minutes=3), 35.0, trades=5),
    ])
    same_prices_within_the_margin_and_another_volume = (SCHW, four_o_clock, 100.05, 100.05, 100.05, 100.05, 250.0, None)
    hugging_face = bars_of_a_source([
        same_prices_within_the_margin_and_another_volume,
        bar_at_one_price(SCHW, four_o_clock + timedelta(minutes=1), 100.2),
        bar_at_one_price(SCHW, four_o_clock + timedelta(minutes=2), 1000.5),
        (SCHW, four_o_clock + timedelta(minutes=3), 100.0, 101.0, 99.0, 100.5, 100.0, None),
        bar_at_one_price(SLB, four_o_clock + timedelta(minutes=1), 10.02),
        bar_at_one_price(SLB, four_o_clock + timedelta(minutes=4), 36.0),
    ])
    bars = bars_chosen_among_sources({"alpaca": alpaca, "hugging_face": hugging_face}, MINUTE_BARS, margin=0.001, sources_of_the_same_vendor=())
    assert bars.collect().rows() == [
        (SCHW, four_o_clock, 100.0, 100.0, 100.0, 100.0, 100.0, 5, "alpaca", []),
        (SCHW, four_o_clock + timedelta(minutes=1), 100.0, 100.0, 100.0, 100.0, 100.0, 5, "alpaca", [SOURCES_DIFFER]),
        (SCHW, four_o_clock + timedelta(minutes=2), 1000.0, 1000.0, 1000.0, 1000.0, 100.0, 5, "alpaca", []),
        (SCHW, four_o_clock + timedelta(minutes=3), 100.0, 101.0, 99.5, 100.5, 100.0, 5, "alpaca", [SOURCES_DIFFER]),
        (SLB, four_o_clock + timedelta(minutes=1), 10.0, 10.0, 10.0, 10.0, 100.0, 5, "alpaca", [SOURCES_DIFFER]),
        (SLB, four_o_clock + timedelta(minutes=3), 35.0, 35.0, 35.0, 35.0, 100.0, 5, "alpaca", []),
        (SLB, four_o_clock + timedelta(minutes=4), 36.0, 36.0, 36.0, 36.0, 100.0, None, "hugging_face", [FROM_A_LESS_TRUSTED_SOURCE]),
    ]
    problems = count_problems(bars, MINUTE_BARS)
    assert problems.pop("rows") == 7 and not any(problems.values())


def test_a_minute_a_source_holds_in_two_different_rows_counts_as_not_held_and_the_same_row_twice_counts_once():
    four_o_clock = utc(2022, 1, 26, 21, 0)
    alpaca = bars_of_a_source([
        bar_at_one_price(SCHW, four_o_clock, 90.0, trades=5), bar_at_one_price(SCHW, four_o_clock, 90.5, trades=7),
        bar_at_one_price(SCHW, four_o_clock + timedelta(minutes=1), 90.2, trades=5),
        bar_at_one_price(SCHW, four_o_clock + timedelta(minutes=3), 90.3, trades=5), bar_at_one_price(SCHW, four_o_clock + timedelta(minutes=3), 90.3, trades=5),
    ])
    hugging_face = bars_of_a_source([
        bar_at_one_price(SCHW, four_o_clock, 91.0),
        bar_at_one_price(SCHW, four_o_clock + timedelta(minutes=1), 91.1), bar_at_one_price(SCHW, four_o_clock + timedelta(minutes=1), 91.2),
        bar_at_one_price(SCHW, four_o_clock + timedelta(minutes=2), 91.3), bar_at_one_price(SCHW, four_o_clock + timedelta(minutes=2), 91.4),
    ])
    assert bars_chosen_among_sources({"alpaca": alpaca, "hugging_face": hugging_face}, MINUTE_BARS, margin=0.001, sources_of_the_same_vendor=()).collect().rows() == [
        (SCHW, four_o_clock, 91.0, 91.0, 91.0, 91.0, 100.0, None, "hugging_face", [FROM_A_LESS_TRUSTED_SOURCE]),
        (SCHW, four_o_clock + timedelta(minutes=1), 90.2, 90.2, 90.2, 90.2, 100.0, 5, "alpaca", []),
        (SCHW, four_o_clock + timedelta(minutes=3), 90.3, 90.3, 90.3, 90.3, 100.0, 5, "alpaca", []),
    ]


def test_with_three_sources_the_bar_two_vendors_agree_on_is_taken_and_a_bar_alpaca_lacks_is_marked_only_where_no_other_vendor_confirms_it():
    four_o_clock = utc(2022, 1, 26, 21, 0)
    prices_by_minute = [(100.0, 101.0, 101.0), (100.0, 101.0, 102.0), (None, 100.0, 100.05), (None, 100.0, 101.0), (None, None, 100.0), (100.0, 101.0, 100.05), (100.0, 100.05, 105.0)]
    names = ("alpaca", "hugging_face", "ibkr")
    sources = {name: bars_of_a_source([bar_at_one_price(SCHW, four_o_clock + timedelta(minutes=minute), prices[place]) for minute, prices in enumerate(prices_by_minute) if prices[place] is not None]) for place, name in enumerate(names)}
    bars = bars_chosen_among_sources(sources, MINUTE_BARS, margin=0.001, sources_of_the_same_vendor=())
    assert bars.select("close", "source", "doubts").collect().rows() == [
        (101.0, "hugging_face", []),
        (100.0, "alpaca", [SOURCES_DIFFER]),
        (100.0, "hugging_face", []),
        (100.0, "hugging_face", [SOURCES_DIFFER, FROM_A_LESS_TRUSTED_SOURCE]),
        (100.0, "ibkr", [FROM_A_LESS_TRUSTED_SOURCE]),
        (100.0, "alpaca", []),
        (100.0, "alpaca", []),
    ]
    problems = count_problems(bars, MINUTE_BARS)
    assert problems.pop("rows") == 7 and not any(problems.values())


def test_with_four_sources_the_bar_most_sources_agree_on_is_taken_and_two_groups_that_agree_are_split_and_a_vendor_counts_once():
    four_o_clock = utc(2022, 1, 26, 21, 0)
    prices_by_minute = [(100.0, 105.0, 105.0, 105.0), (100.0, 105.0, 100.0, 105.0), (100.0, 105.0, 105.0, None), (100.0, 100.05, 100.05, None)]
    names = ("alpaca", "hugging_face", "ibkr", "fourth")
    sources = {name: bars_of_a_source([bar_at_one_price(SCHW, four_o_clock + timedelta(minutes=minute), prices[place]) for minute, prices in enumerate(prices_by_minute) if prices[place] is not None]) for place, name in enumerate(names)}
    each_its_own_vendor = bars_chosen_among_sources(sources, MINUTE_BARS, margin=0.001, sources_of_the_same_vendor=())
    assert each_its_own_vendor.select("close", "source", "doubts").collect().rows() == [
        (105.0, "hugging_face", []),
        (100.0, "alpaca", [SOURCES_SPLIT]),
        (105.0, "hugging_face", []),
        (100.05, "hugging_face", []),
    ]
    two_of_one_vendor = bars_chosen_among_sources(sources, MINUTE_BARS, margin=0.001, sources_of_the_same_vendor=[("hugging_face", "ibkr")])
    assert two_of_one_vendor.select("close", "source", "doubts").collect().rows() == [
        (105.0, "hugging_face", []),
        (100.0, "alpaca", [SOURCES_SPLIT]),
        (100.0, "alpaca", [SOURCES_DIFFER]),
        (100.0, "alpaca", []),
    ]


def finished_bars(bars):
    return pl.LazyFrame([(security, start, low, high, low, high, 100.0, None if source != "alpaca" else 5, source, doubts) for security, start, low, high, source, doubts in bars], schema=MINUTE_BARS.columns, orient="row")


def test_a_bar_that_only_repeats_the_day_s_close_after_the_close_is_left_out_but_not_the_first_bar_that_holds_it():
    alone = [FROM_A_LESS_TRUSTED_SOURCE]
    bars = finished_bars([
        (SCHW, utc(2022, 1, 26, 20, 30), 90.0, 90.0, "hugging_face", alone),
        (SCHW, utc(2022, 1, 26, 21, 0), 90.0, 90.0, "hugging_face", alone),
        (SCHW, utc(2022, 1, 26, 21, 10), 90.0, 90.0, "hugging_face", alone),
        (SCHW, utc(2022, 1, 26, 21, 20), 90.0, 90.05, "hugging_face", alone),
        (SCHW, utc(2022, 1, 26, 21, 30), 90.0, 90.0, "alpaca", []),
        (SCHW, utc(2022, 1, 26, 23, 30), 90.004, 90.004, "hugging_face", alone),
        (SCHW, utc(2022, 1, 26, 23, 31), 91.0, 91.0, "hugging_face", alone),
        (SLB, utc(2022, 1, 26, 21, 10), 35.0, 35.0, "hugging_face", alone),
        (SLB, utc(2022, 1, 26, 21, 15), 35.0, 35.0, "hugging_face", alone),
        (SLB, utc(2022, 1, 26, 21, 16), 90.0, 90.0, "hugging_face", alone),
        (SLB, utc(2022, 1, 26, 21, 17), 90.0, 90.0, "hugging_face", alone),
        (SLB, utc(2021, 11, 26, 17, 59), 30.0, 30.2, "alpaca", []),
        (SLB, utc(2021, 11, 26, 18, 0), 30.1, 30.1, "alpaca", []),
        (SLB, utc(2021, 11, 26, 18, 10), 30.1, 30.1, "hugging_face", alone),
        ("US:NO_CLOSE@2021-01-04", utc(2022, 1, 26, 21, 10), 50.0, 50.0, "hugging_face", alone),
        ("US:NO_CLOSE@2021-01-04", utc(2022, 1, 26, 21, 11), 50.0, 50.0, "hugging_face", alone),
    ])
    closes = pl.LazyFrame({"security": [SCHW, SCHW, SLB, SLB], "day": [date(2022, 1, 26), date(2022, 1, 26), date(2022, 1, 26), date(2021, 11, 26)], "close": [90.0, 90.0, 35.0, 30.1]})
    kept = bars_without_reports_at_the_closing_price(bars.reverse(), MINUTE_BARS, closes, sessions_of_a_full_day_in_january_and_of_the_half_day_after_thanksgiving())
    assert kept.select("security", "start").collect().rows() == [
        ("US:NO_CLOSE@2021-01-04", utc(2022, 1, 26, 21, 10)), ("US:NO_CLOSE@2021-01-04", utc(2022, 1, 26, 21, 11)),
        (SCHW, utc(2022, 1, 26, 20, 30)), (SCHW, utc(2022, 1, 26, 21, 0)), (SCHW, utc(2022, 1, 26, 21, 20)), (SCHW, utc(2022, 1, 26, 21, 30)), (SCHW, utc(2022, 1, 26, 23, 30)), (SCHW, utc(2022, 1, 26, 23, 31)),
        (SLB, utc(2021, 11, 26, 17, 59)), (SLB, utc(2021, 11, 26, 18, 0)),
        (SLB, utc(2022, 1, 26, 21, 10)), (SLB, utc(2022, 1, 26, 21, 16)), (SLB, utc(2022, 1, 26, 21, 17)),
    ]
    assert kept.collect_schema() == bars.collect_schema()


def test_a_bar_held_alone_by_a_less_trusted_source_is_kept_only_within_what_the_other_datasets_show_on_its_day_and_the_days_beside():
    alone = [FROM_A_LESS_TRUSTED_SOURCE]
    monday = utc(2022, 1, 24, 15, 0)
    bars = finished_bars([
        (SCHW, monday, 90.0, 95.9, "hugging_face", alone),
        (SCHW, monday + timedelta(minutes=1), 86.92, 90.0, "hugging_face", alone),
        (SCHW, monday + timedelta(minutes=2), 86.9, 90.0, "hugging_face", alone),
        (SCHW, monday + timedelta(minutes=3), 90.0, 96.2, "hugging_face", alone),
        (SCHW, monday + timedelta(minutes=4), 120.0, 120.0, "alpaca", [SOURCES_DIFFER]),
        (SCHW, utc(2022, 1, 25, 15, 0), 200.0, 200.0, "hugging_face", alone),
        (SCHW, utc(2022, 1, 26, 15, 0), 90.0, 90.0, "hugging_face", alone),
        (SCHW, utc(2022, 1, 26, 15, 1), 90.0, 90.0, "alpaca", []),
        (SLB, monday, 38.0, 39.0, "hugging_face", alone),
        ("US:NO_RANGE@2021-01-04", monday, 50.0, 50.0, "hugging_face", alone),
    ])
    ranges = pl.LazyFrame({
        "security": [SCHW, SCHW, SCHW, SCHW, "US:SCI@2021-01-04", SLB, SLB],
        "day": [date(2022, 1, 21), date(2022, 1, 24), date(2022, 1, 24), date(2022, 1, 25), date(2022, 1, 20), date(2022, 1, 24), date(2022, 1, 24)],
        "low": [88.0, 89.0, 89.5, 87.0, 10.0, 34.0, 33.0],
        "high": [96.0, 91.0, 95.0, 92.0, 500.0, 36.0, 40.0],
    })
    kept = bars_backed_by_other_datasets(bars.reverse(), MINUTE_BARS, ranges, margin=0.001)
    assert kept.select("security", "start").collect().rows() == [
        (SCHW, monday), (SCHW, monday + timedelta(minutes=1)), (SCHW, monday + timedelta(minutes=4)), (SCHW, utc(2022, 1, 26, 15, 1)), (SLB, monday),
    ]
    assert kept.collect_schema() == bars.collect_schema()


def daily_bars_of_a_source(bars):
    columns = {"security": pl.String, "day": pl.Date, "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64, "volume": pl.Float64}
    return pl.LazyFrame(bars, schema=columns, orient="row")


MARGINS = {"open": 0.001, "high": 0.001, "low": 0.001, "close": 0.001, "volume": 0.01}


def test_each_value_has_its_own_order_of_sources_and_two_sources_of_the_same_vendor_do_not_back_each_other():
    monday, tuesday, wednesday = date(2022, 1, 24), date(2022, 1, 25), date(2022, 1, 26)
    tiingo = daily_bars_of_a_source([
        (SCHW, monday, 90.0, 91.0, 89.0, 90.5, 100.0),
        (SCHW, tuesday, 90.0, 91.0, 89.0, 90.5, 100.0),
        (SLB, monday, 35.0, 36.0, 34.0, 35.5, 100.0),
    ])
    alpaca = daily_bars_of_a_source([
        (SCHW, monday, 90.0, 92.0, 89.0, 90.5, 300.0),
        (SCHW, tuesday, 90.0, 92.0, 89.0, 90.5, 300.0),
        (SCHW, wednesday, 90.0, 92.0, 89.0, 90.5, 300.0),
        (SLB, monday, 35.4, 37.0, 34.0, 35.5, 300.0),
        (SLB, tuesday, 35.0, 36.0, 34.0, 35.5, 300.0),
    ])
    tradingview = daily_bars_of_a_source([
        (SCHW, monday, 90.0, 93.0, 89.0, 90.5, 300.0),
        (SCHW, tuesday, 90.0, 93.0, 89.0, 90.5, 300.0),
        (SLB, monday, 35.4, 36.0, 34.0, 35.5, 300.0),
    ])
    source_with_another_kind_of_volume = daily_bars_of_a_source([(SCHW, wednesday, 90.0, 95.0, 89.0, 90.5, 1.0)])
    minute_bars = pl.LazyFrame({"security": [SCHW, SCHW, SCHW, SLB, SLB], "day": [monday, tuesday, wednesday, monday, tuesday], "high": [92.0, 93.0, 92.0, 37.0, 36.0], "low": [89.0, 89.0, 80.0, 34.0, 30.0]})
    for_prices, for_the_volume = ("tiingo", "alpaca", "tradingview", "ibkr"), ("tiingo", "tradingview", "alpaca")
    by_trust = {"open": for_prices, "high": for_prices, "low": for_prices, "close": for_prices, "volume": for_the_volume}
    witnesses = {"high": ("minute_bars",), "low": ("minute_bars",)}
    sources = {"minute_bars": minute_bars, "tiingo": tiingo, "alpaca": alpaca, "tradingview": tradingview, "ibkr": source_with_another_kind_of_volume}
    days = daily_values_chosen_among_sources(sources, by_trust, witnesses, MARGINS, sources_of_the_same_vendor=[("alpaca", "minute_bars")])
    assert days.collect().rows() == [
        (SCHW, monday, 90.0, 91.0, 89.0, 90.5, 300.0, "tiingo", "tiingo", "tiingo", "tiingo", "tradingview", ["high_sources_differ"]),
        (SCHW, tuesday, 90.0, 93.0, 89.0, 90.5, 300.0, "tiingo", "tradingview", "tiingo", "tiingo", "tradingview", []),
        (SCHW, wednesday, 90.0, 92.0, 89.0, 90.5, 300.0, "alpaca", "alpaca", "alpaca", "alpaca", "alpaca", ["high_sources_differ", "volume_one_source"]),
        (SLB, monday, 35.4, 36.0, 34.0, 35.5, 300.0, "alpaca", "tiingo", "tiingo", "tiingo", "tradingview", []),
        (SLB, tuesday, 35.0, 36.0, 34.0, 35.5, 300.0, "alpaca", "alpaca", "alpaca", "alpaca", "alpaca", ["open_one_source", "high_one_source", "low_one_source", "close_one_source", "volume_one_source"]),
    ]


def test_the_number_most_sources_agree_on_is_taken_and_trust_decides_only_between_equal_groups():
    monday, tuesday = date(2022, 1, 24), date(2022, 1, 25)
    massive = daily_bars_of_a_source([(SCHW, monday, 10.6, 100.0, None, None, 100.0)])
    tiingo = daily_bars_of_a_source([(SCHW, monday, 40.0, 100.0, None, None, 100.5), (SCHW, tuesday, 20.0, 100.0, 30.0, 25.0, None)])
    alpaca = daily_bars_of_a_source([(SCHW, monday, 10.6, 105.0, 50.0, 158.235, 100.9)])
    tradingview = daily_bars_of_a_source([(SCHW, monday, 40.0, 105.0, 49.0, 158.14, 200.0), (SCHW, tuesday, None, 100.16, None, 25.0, None)])
    ibkr = daily_bars_of_a_source([(SCHW, monday, 40.02, None, 49.0, 158.14, 200.0)])
    minute_bars = pl.LazyFrame({"security": [SCHW, SCHW, SLB], "day": [monday, tuesday, monday], "high": [105.0, 100.08, 36.0], "low": [50.0, 30.0, 34.0]})
    in_order_of_trust = ("massive", "tiingo", "alpaca", "tradingview", "ibkr")
    sources = {"minute_bars": minute_bars, "massive": massive, "tiingo": tiingo, "alpaca": alpaca, "tradingview": tradingview, "ibkr": ibkr}
    witnesses = {"high": ("minute_bars",), "low": ("minute_bars",)}
    days = daily_values_chosen_among_sources(sources, {value: in_order_of_trust for value in MARGINS}, witnesses, MARGINS, sources_of_the_same_vendor=[("alpaca", "minute_bars")])
    assert days.collect().rows() == [
        (SCHW, monday, 40.0, 100.0, 49.0, 158.14, 100.0, "tiingo", "massive", "tradingview", "tradingview", "massive", ["open_sources_split", "high_sources_split", "volume_sources_split"]),
        (SCHW, tuesday, 20.0, 100.0, 30.0, 25.0, None, "tiingo", "tiingo", "tiingo", "tiingo", None, ["open_one_source", "high_sources_split"]),
    ]


def test_a_source_that_restates_its_prices_at_splits_is_put_back_on_the_scale_the_share_traded_at():
    bars = daily_bars_of_a_source([
        (SCHW, date(2022, 1, 24), 10.0, 11.0, 9.0, 10.5, 800.0),
        (SCHW, date(2022, 1, 24), 10.0, 11.0, 9.0, 10.5, 800.0),
        (SCHW, date(2022, 1, 25), 20.0, 22.0, 18.0, 21.0, 400.0),
        (SCHW, date(2022, 1, 27), 80.0, 88.0, 72.0, 84.0, 100.0),
        (SLB, date(2022, 1, 24), 35.0, 36.0, 34.0, 35.5, 100.0),
    ])
    splits = pl.LazyFrame({
        "security": [SCHW, SCHW, SCHW, "US:OTHER@2021-01-04"],
        "ex_date": [date(2022, 1, 25), date(2022, 1, 26), date(2022, 2, 1), date(2022, 1, 25)],
        "new_shares_per_old_share": [2.0, 4.0, 10.0, 3.0],
    })
    assert bars_with_later_splits_undone(bars, splits, prices=["open", "high", "low", "close"], volume="volume").sort("security", "day").collect().rows() == [
        (SCHW, date(2022, 1, 24), 80.0, 88.0, 72.0, 84.0, 100.0),
        (SCHW, date(2022, 1, 24), 80.0, 88.0, 72.0, 84.0, 100.0),
        (SCHW, date(2022, 1, 25), 80.0, 88.0, 72.0, 84.0, 100.0),
        (SCHW, date(2022, 1, 27), 80.0, 88.0, 72.0, 84.0, 100.0),
        (SLB, date(2022, 1, 24), 35.0, 36.0, 34.0, 35.5, 100.0),
    ]


def closes_of_a_source(closes_by_security, days):
    return daily_bars_of_a_source([(security, day, close, close, close, close, 100.0) for security, closes in closes_by_security.items() for day, close in zip(days, closes) if close is not None])


def test_a_source_s_shift_at_a_spin_off_is_read_against_the_most_trusted_source_that_holds_days_on_both_sides():
    days = [date(2024, 2, 5), date(2024, 2, 6), date(2024, 2, 7), date(2024, 2, 8), date(2024, 2, 9), date(2024, 2, 12), date(2024, 2, 13), date(2024, 2, 14), date(2024, 2, 15), date(2024, 2, 16)]
    ex_date = date(2024, 2, 12)
    lowered, not_lowered, only_the_second_holds_both_sides, first_is_lowered_alike, within_the_margin = [f"US:{name}@2021-01-04" for name in ("LOWERED", "NOT", "SECOND", "ALIKE", "MARGIN")]
    held_no_later_than_the_ex_date = "US:LAST@2021-01-04"
    fell_by_a_fifth, flat = [80.0] * 5 + [64.0] * 5, [64.0] * 10
    bad_price_on_the_last_day_before_and_on_the_last_day_of_all = [80.0, 80.0, 80.0, 80.0, 100.0] + [64.0, 64.0, 64.0, 64.0, 96.0]
    source_closes = closes_of_a_source({
        lowered: flat, not_lowered: fell_by_a_fifth, only_the_second_holds_both_sides: flat, first_is_lowered_alike: flat, within_the_margin: [79.96] * 5 + [64.0] * 5, held_no_later_than_the_ex_date: flat,
    }, days)
    most_trusted = closes_of_a_source({
        lowered: bad_price_on_the_last_day_before_and_on_the_last_day_of_all, not_lowered: fell_by_a_fifth, only_the_second_holds_both_sides: [None] * 5 + [64.0] * 5, first_is_lowered_alike: flat,
        within_the_margin: fell_by_a_fifth, held_no_later_than_the_ex_date: [80.0] * 5 + [64.0] + [None] * 4,
    }, days)
    second = closes_of_a_source({lowered: fell_by_a_fifth, only_the_second_holds_both_sides: fell_by_a_fifth, first_is_lowered_alike: fell_by_a_fifth}, days)
    securities = [lowered, not_lowered, only_the_second_holds_both_sides, first_is_lowered_alike, within_the_margin, "US:NO_BARS@2021-01-04", held_no_later_than_the_ex_date]
    spin_offs = pl.LazyFrame({"security": securities + [lowered], "ex_date": [ex_date] * 8, "received_ticker": ["A", "B", "C", "D", "E", "F", "G", "A2"]})
    shifts = shifts_of_a_source_at_spin_offs(source_closes.reverse(), [most_trusted, second], spin_offs, days_on_each_side=5, margin=0.001).sort("security").collect()
    assert shifts.rows() == [(held_no_later_than_the_ex_date, ex_date, 1.25), (lowered, ex_date, 1.25), (only_the_second_holds_both_sides, ex_date, 1.25)]
    read_from_one_day_on_each_side = shifts_of_a_source_at_spin_offs(source_closes.reverse(), [most_trusted.reverse(), second.reverse()], spin_offs, days_on_each_side=1, margin=0.001).collect()
    one_bad_price_then_makes_the_shift = [(lowered, ex_date, 1.5625)]
    assert read_from_one_day_on_each_side.filter(pl.col("security") == lowered).rows() == one_bad_price_then_makes_the_shift
    most_trusted_source_is_set_against_nothing = shifts_of_a_source_at_spin_offs(source_closes, [], spin_offs, days_on_each_side=5, margin=0.001).collect()
    assert most_trusted_source_is_set_against_nothing.height == 0 and most_trusted_source_is_set_against_nothing.columns == shifts.columns
    with_a_wider_margin = shifts_of_a_source_at_spin_offs(source_closes, [most_trusted, second], spin_offs, days_on_each_side=5, margin=0.3).collect()
    assert with_a_wider_margin.height == 0
    against_the_second_source_first = shifts_of_a_source_at_spin_offs(source_closes, [second, most_trusted], spin_offs, days_on_each_side=5, margin=0.001).sort("security").collect()
    assert against_the_second_source_first["security"].to_list() == [first_is_lowered_alike, held_no_later_than_the_ex_date, lowered, only_the_second_holds_both_sides]


def test_every_price_before_a_spin_off_is_multiplied_by_the_shift_and_by_that_of_every_later_spin_off():
    first_ex_date, second_ex_date = date(2024, 9, 30), date(2025, 5, 16)
    bars = daily_bars_of_a_source([
        (SCHW, date(2024, 9, 27), 8.0, 8.5, 7.5, 8.0, 300.0),
        (SCHW, first_ex_date, 10.0, 11.0, 9.0, 10.0, 200.0),
        (SCHW, date(2025, 5, 15), 10.0, 11.0, 9.0, 10.0, 200.0),
        (SCHW, second_ex_date, 20.0, 22.0, 18.0, 20.0, 100.0),
        (SLB, date(2024, 9, 27), 35.0, 36.0, 34.0, 35.5, 100.0),
    ])
    shifts = pl.LazyFrame({"security": [SCHW, SCHW, "US:OTHER@2021-01-04"], "ex_date": [first_ex_date, second_ex_date, first_ex_date], "shift": [1.25, 2.0, 3.0]})
    assert bars_with_their_shifts_at_spin_offs_undone(bars, shifts, prices=["open", "high", "low", "close"]).sort("security", "day").collect().rows() == [
        (SCHW, date(2024, 9, 27), 20.0, 21.25, 18.75, 20.0, 300.0),
        (SCHW, first_ex_date, 20.0, 22.0, 18.0, 20.0, 200.0),
        (SCHW, date(2025, 5, 15), 20.0, 22.0, 18.0, 20.0, 200.0),
        (SCHW, second_ex_date, 20.0, 22.0, 18.0, 20.0, 100.0),
        (SLB, date(2024, 9, 27), 35.0, 36.0, 34.0, 35.5, 100.0),
    ]
    with_no_shift = bars_with_their_shifts_at_spin_offs_undone(bars, shifts.filter(False), prices=["open", "high", "low", "close"]).sort("security", "day").collect()
    assert with_no_shift.rows() == bars.sort("security", "day").collect().rows() and with_no_shift.columns == bars.collect_schema().names()


def chosen_days(days):
    columns = {"security": pl.String, "day": pl.Date, **{value: pl.Float64 for value in MARGINS}, **{f"{value}_source": pl.String for value in MARGINS}, "doubts": pl.List(pl.String)}
    return pl.LazyFrame([(security, day, *values, *["tiingo"] * len(MARGINS), doubts) for security, day, *values, doubts in days], schema=columns, orient="row")


def traded_minutes(minutes):
    return pl.LazyFrame([(security, start, low, high, low, high, volume, 5, "alpaca", []) for security, start, low, high, volume in minutes], schema=MINUTE_BARS.columns, orient="row")


def on_the_full_day(hour, minute):
    return utc(2022, 1, 26, hour, minute)


def on_the_half_day(hour, minute):
    return utc(2021, 11, 26, hour, minute)


def test_the_open_is_known_at_the_first_session_minute_that_holds_it_and_the_close_at_the_busiest_minute_soon_after_the_session_s_close_that_holds_it():
    full_day, half_day = date(2022, 1, 26), date(2021, 11, 26)
    block, far, halt, near, none, thin = [f"US:{name}@2021-01-04" for name in ("BLOCK", "FAR", "HALT", "NEAR", "NONE", "THIN")]
    days = chosen_days([
        (SCHW, full_day, 90.0, 91.0, 89.0, 90.5, 100_000.0, ["close_sources_differ"]),
        (SCHW, date(2022, 1, 29), 90.0, 91.0, 89.0, 90.5, 100_000.0, []),
        (SLB, full_day, 35.0, 36.0, 34.0, 35.0, 100_000.0, []),
        (SLB, half_day, 35.1, 35.3, 34.9, 35.2, None, []),
        (block, full_day, 50.0, 51.0, 49.0, 50.0, 5_000.0, []),
        (far, full_day, 200.0, 201.0, 199.0, 200.0, 50_000.0, []),
        (halt, full_day, 76.5, 77.0, 76.0, 76.06, 50_000.0, []),
        (near, full_day, 100.0, 101.0, 99.0, 100.0, 50_000.0, []),
        (none, full_day, 190.5, 191.0, 190.0, 190.5, 1_000.0, []),
        (thin, full_day, 60.0, 61.0, 59.0, 60.0, 1_000_000.0, []),
    ])
    minutes = traded_minutes([
        (SCHW, on_the_full_day(14, 0), 90.0, 90.0, 500.0),
        (SCHW, on_the_full_day(14, 30), 90.05, 90.3, 800.0),
        (SCHW, on_the_full_day(14, 31), 89.9, 90.1, 700.0),
        (SCHW, on_the_full_day(15, 0), 90.0, 90.0, 100.0),
        (SCHW, on_the_full_day(20, 59), 90.5, 90.5, 99_999.0),
        (SCHW, on_the_full_day(21, 0), 90.4, 90.6, 5_000.0),
        (SCHW, on_the_full_day(21, 5), 90.5, 90.5, 300.0),
        (SCHW, on_the_full_day(21, 10), 90.55, 90.56, 400.0),
        (SLB, on_the_full_day(14, 30), 35.02, 35.2, 100.0),
        (SLB, on_the_full_day(14, 40), 35.01, 35.02, 100.0),
        (SLB, on_the_full_day(21, 0), 35.0, 35.0, 2_000.0),
        (SLB, on_the_full_day(21, 23), 34.9, 35.1, 9_000.0),
        (SLB, on_the_half_day(14, 30), 35.0, 35.2, 1_000.0),
        (SLB, on_the_half_day(18, 0), 35.2, 35.2, 4_000.0),
        (SLB, on_the_half_day(21, 0), 35.2, 35.2, 100.0),
        (block, on_the_full_day(14, 30), 50.0, 50.0, 100.0),
        (block, on_the_full_day(21, 29), 50.0, 50.0, 100.0),
        (block, on_the_full_day(21, 30), 50.0, 50.0, 3_000.0),
        (far, on_the_full_day(13, 0), 200.0, 200.0, 100.0),
        (far, on_the_full_day(14, 30), 190.0, 191.0, 100.0),
        (far, on_the_full_day(21, 0), 190.0, 191.0, 100.0),
        (halt, on_the_full_day(14, 30), 76.4, 76.6, 100.0),
        (halt, on_the_full_day(20, 6), 76.0, 76.06, 200.0),
        (halt, on_the_full_day(22, 25), 76.06, 76.06, 900.0),
        (near, on_the_full_day(14, 30), 100.0, 100.0, 100.0),
        (near, on_the_full_day(21, 2), 100.05, 100.08, 500.0),
        (near, on_the_full_day(21, 10), 99.93, 99.94, 300.0),
        (near, on_the_full_day(21, 15), 100.2, 100.3, 300.0),
        (near, on_the_full_day(21, 20), 99.7, 99.8, 300.0),
        (thin, on_the_full_day(14, 30), 60.0, 60.0, 100.0),
        (thin, on_the_full_day(21, 0), 60.0, 60.0, 500.0),
        (thin, on_the_full_day(21, 4), 60.0, 60.0, 500.0),
    ])
    sessions = sessions_of_a_full_day_in_january_and_of_the_half_day_after_thanksgiving()
    known = daily_bars_with_the_times_their_open_and_close_were_known(days.reverse(), DAILY_BARS, minutes.reverse(), sessions, minutes_after_the_close=30, least_percentage_of_the_volume=1, margin=0.001)
    assert known.select("security", "day", "start", "end", "open_known_at", "close_known_at", "doubts").collect().rows() == [
        (block, full_day, on_the_full_day(14, 30), on_the_full_day(21, 0), on_the_full_day(14, 31), on_the_full_day(21, 30), ["close_minute_uncertain"]),
        (far, full_day, on_the_full_day(14, 30), on_the_full_day(21, 0), None, None, ["open_minute_not_found", "close_minute_not_found"]),
        (halt, full_day, on_the_full_day(14, 30), on_the_full_day(21, 0), on_the_full_day(14, 31), on_the_full_day(21, 0), ["close_minute_approximate"]),
        (near, full_day, on_the_full_day(14, 30), on_the_full_day(21, 0), on_the_full_day(14, 31), on_the_full_day(21, 11), ["close_minute_approximate"]),
        (none, full_day, on_the_full_day(14, 30), on_the_full_day(21, 0), None, None, ["open_minute_not_found", "close_minute_not_found"]),
        (SCHW, full_day, on_the_full_day(14, 30), on_the_full_day(21, 0), on_the_full_day(14, 32), on_the_full_day(21, 1), ["close_sources_differ"]),
        (SLB, half_day, on_the_half_day(14, 30), on_the_half_day(18, 0), on_the_half_day(14, 31), on_the_half_day(18, 1), []),
        (SLB, full_day, on_the_full_day(14, 30), on_the_full_day(21, 0), on_the_full_day(14, 31), on_the_full_day(21, 24), ["open_minute_approximate"]),
        (thin, full_day, on_the_full_day(14, 30), on_the_full_day(21, 0), on_the_full_day(14, 31), on_the_full_day(21, 1), ["close_minute_uncertain"]),
    ]
    assert known.collect_schema() == DAILY_BARS.columns
    problems = count_problems(known, DAILY_BARS)
    assert problems.pop("rows") == 9 and problems.pop("volume or its source empty, and no volume was left out") == 1 and not any(problems.values())


def test_a_daily_high_or_low_the_session_s_minutes_do_not_reach_is_marked_and_so_is_a_minute_that_goes_beyond_them():
    full_day = date(2022, 1, 26)
    beyond, falling, inside, no_minutes, rising, unreached = [f"US:{name}@2021-01-04" for name in ("BEYOND", "FALLING", "INSIDE", "NO_MINUTES", "RISING", "UNREACHED")]
    days = chosen_days([
        (SCHW, full_day, 90.0, 91.0, 89.0, 90.5, 1_000.0, ["close_one_source"]),
        (rising, full_day, 99.0, 102.0, 99.0, 102.0, 1_000.0, []),
        (falling, full_day, 102.0, 102.0, 99.0, 99.0, 1_000.0, []),
        (beyond, full_day, 131.0, 133.19, 130.0, 132.0, 1_000.0, []),
        (inside, full_day, 60.0, 100.0, 50.0, 70.0, 1_000.0, []),
        (no_minutes, full_day, 940.0, 995.0, 10.6, 945.0, 1_000.0, []),
        (unreached, full_day, 940.0, 995.0, 10.6, 945.0, 1_000.0, []),
    ])
    minutes = traded_minutes([
        (SCHW, on_the_full_day(14, 0), 80.0, 99.0, 100.0),
        (SCHW, on_the_full_day(14, 30), 88.95, 90.0, 100.0),
        (SCHW, on_the_full_day(20, 59), 90.0, 90.95, 100.0),
        (SCHW, on_the_full_day(21, 0), 80.0, 99.0, 100.0),
        (rising, on_the_full_day(15, 0), 99.5, 101.0, 100.0),
        (falling, on_the_full_day(15, 0), 99.5, 101.0, 100.0),
        (beyond, on_the_full_day(15, 0), 131.0, 135.95, 100.0),
        (beyond, on_the_full_day(15, 1), 129.0, 131.0, 100.0),
        (inside, on_the_full_day(15, 0), 50.04, 100.08, 100.0),
        (no_minutes, on_the_full_day(14, 0), 900.0, 948.56, 100.0),
        (unreached, on_the_full_day(15, 0), 930.0, 948.56, 100.0),
        (unreached, on_the_full_day(15, 1), 935.0, 940.0, 100.0),
    ])
    checked = daily_bars_checked_against_the_minute_bars(days.reverse(), minutes.reverse(), sessions_of_a_full_day_in_january_and_of_the_half_day_after_thanksgiving(), margin=0.001)
    assert checked.select("security", "doubts").collect().rows() == [
        (beyond, ["minute_bars_beyond_high", "minute_bars_beyond_low"]),
        (falling, []),
        (inside, []),
        (no_minutes, []),
        (rising, []),
        (SCHW, ["close_one_source"]),
        (unreached, ["high_not_reached_in_minute_bars", "low_not_reached_in_minute_bars"]),
    ]
    assert checked.collect_schema() == days.collect_schema()


def test_a_session_s_volume_is_that_of_its_own_minutes_and_a_daily_volume_under_the_least_percentage_of_it_is_listed_only_where_it_has_minutes():
    full_day, half_day = date(2022, 1, 26), date(2021, 11, 26)
    empty, no_minutes, only_before, thin, zero = [f"US:{name}@2021-01-04" for name in ("EMPTY", "NO_MINUTES", "ONLY_BEFORE", "THIN", "ZERO")]
    minutes = traded_minutes([
        (SCHW, on_the_full_day(14, 29), 90.0, 90.0, 50_000.0),
        (SCHW, on_the_full_day(14, 30), 90.0, 90.0, 800.0),
        (SCHW, on_the_full_day(17, 0), 90.0, 90.0, 700.0),
        (SCHW, on_the_full_day(20, 59), 90.0, 90.0, 1_000.0),
        (SCHW, on_the_full_day(21, 0), 90.0, 90.0, 90_000.0),
        (SCHW, on_the_full_day(21, 5), 90.0, 90.0, 300.0),
        (SLB, on_the_half_day(14, 30), 35.0, 35.0, 1_000.0),
        (SLB, on_the_half_day(17, 59), 35.0, 35.0, 3_000.0),
        (SLB, on_the_half_day(18, 0), 35.0, 35.0, 40_000.0),
        (SLB, on_the_full_day(15, 0), 35.0, 35.0, 0.0),
        (empty, on_the_full_day(15, 0), 10.0, 10.0, 1_000.0),
        (only_before, on_the_full_day(13, 0), 10.0, 10.0, 9_000.0),
        (thin, on_the_full_day(15, 0), 10.0, 10.0, 60.0),
        (thin, on_the_full_day(15, 1), 10.0, 10.0, 40.0),
        (zero, on_the_full_day(15, 0), 10.0, 10.0, 700.0),
    ])
    sessions = sessions_of_a_full_day_in_january_and_of_the_half_day_after_thanksgiving()
    session_volume = session_volume_of_the_minute_bars(minutes.reverse(), sessions)
    assert session_volume.sort("security", "day").collect().rows() == [
        (empty, full_day, 1_000.0), (SCHW, full_day, 2_500.0), (SLB, half_day, 4_000.0), (SLB, full_day, 0.0), (thin, full_day, 100.0), (zero, full_day, 700.0),
    ]
    bars = daily_bars_of_a_source([
        (SCHW, full_day, 90.0, 90.0, 90.0, 90.0, 249.0),
        (SCHW, date(2022, 1, 27), 90.0, 90.0, 90.0, 90.0, 1.0),
        (SLB, half_day, 35.0, 35.0, 35.0, 35.0, 400.0),
        (SLB, full_day, 35.0, 35.0, 35.0, 35.0, 0.0),
        (empty, full_day, 10.0, 10.0, 10.0, 10.0, None),
        (no_minutes, full_day, 10.0, 10.0, 10.0, 10.0, 1.0),
        (only_before, full_day, 10.0, 10.0, 10.0, 10.0, 1.0),
        (thin, full_day, 10.0, 10.0, 10.0, 10.0, 9.99),
        (zero, full_day, 10.0, 10.0, 10.0, 10.0, 0.0),
    ])
    below = daily_volumes_below_the_minute_bars(bars.reverse(), session_volume, least_percentage=10)
    assert below.collect().rows() == [(SCHW, full_day, 249.0, 2_500.0), (thin, full_day, 9.99, 100.0), (zero, full_day, 0.0, 700.0)]


def test_a_volume_left_out_is_emptied_only_on_its_day_and_the_chosen_day_says_so_once_whichever_sources_left_it_out():
    days = [date(2022, 1, 24) + timedelta(days=offset) for offset in range(4)]
    securities = [f"US:S{number}@2021-01-04" for number in range(5)]
    bars = daily_bars_of_a_source([(security, day, 10.0, 11.0, 9.0, 10.5, 1_000.0) for security in securities for day in days] + [(securities[0], days[0], 10.0, 11.0, 9.0, 10.5, 1_000.0)])
    left_out_of_one = pl.LazyFrame({"security": [securities[0], securities[0], securities[3]], "day": [days[0], days[0], days[2]], "volume": [1.0, 1.0, 2.0]})
    left_out_of_another = pl.LazyFrame({"security": [securities[0], securities[4]], "day": [days[0], days[3]], "volume": [3.0, 4.0]})
    emptied = bars_with_these_volumes_left_out(bars.reverse(), left_out_of_one).collect()
    assert emptied.height == bars.collect().height and emptied.columns == bars.collect_schema().names()
    assert emptied.filter(pl.col("volume").is_null()).sort("security", "day").select("security", "day").rows() == [(securities[0], days[0]), (securities[0], days[0]), (securities[3], days[2])]
    assert emptied.filter(pl.col("volume").is_null()).select("open", "high", "low", "close").unique().rows() == [(10.0, 11.0, 9.0, 10.5)]
    chosen = chosen_days([(security, day, 10.0, 11.0, 9.0, 10.5, 1_000.0, ["close_one_source"] if day == days[0] else []) for security in securities for day in days])
    with_the_doubt = daily_bars_with_a_doubt_where_a_volume_was_left_out(chosen.reverse(), [left_out_of_one, left_out_of_another])
    doubted = [(security, day, doubts) for security, day, doubts in with_the_doubt.select("security", "day", "doubts").collect().rows() if "volume_below_the_minute_bars_left_out" in doubts]
    assert doubted == [
        (securities[0], days[0], ["close_one_source", "volume_below_the_minute_bars_left_out"]), (securities[3], days[2], ["volume_below_the_minute_bars_left_out"]),
        (securities[4], days[3], ["volume_below_the_minute_bars_left_out"]),
    ]
    assert with_the_doubt.collect().drop("doubts").rows() == chosen.collect().drop("doubts").rows() and with_the_doubt.collect_schema() == chosen.collect_schema()
    assert daily_bars_with_a_doubt_where_a_volume_was_left_out(chosen, []).collect().rows() == chosen.collect().rows()


def test_a_finished_daily_bar_may_lack_its_known_times_and_a_volume_left_out_but_no_other_value_and_a_known_time_that_cannot_be_is_counted():
    start, end = on_the_full_day(14, 30), on_the_full_day(21, 0)
    one_minute, values, sources = timedelta(minutes=1), (90.0, 91.0, 89.0, 90.5, 1_000.0), ["tiingo"] * 5
    every_doubt = [f"{value}_{kind}" for value in MARGINS for kind in ("sources_differ", "one_source", "sources_split")] + [
        "open_minute_approximate", "open_minute_not_found", "close_minute_uncertain", "close_minute_approximate", "close_minute_not_found",
        "high_not_reached_in_minute_bars", "low_not_reached_in_minute_bars", "minute_bars_beyond_high", "minute_bars_beyond_low", "volume_below_the_minute_bars_left_out",
    ]
    bars = pl.LazyFrame([
        (SCHW, date(2022, 1, 26), start, end, *values, start + one_minute, end + one_minute, *sources, every_doubt),
        (SCHW, date(2022, 1, 27), start, end, *values, None, None, *sources, []),
        (SCHW, date(2022, 1, 28), start, end, *values, start + one_minute, end, *sources, []),
        (SLB, date(2022, 1, 24), start, end, *values, start, end + one_minute, *sources, []),
        (SLB, date(2022, 1, 25), start, end, *values, start + one_minute, end - one_minute, *sources, []),
        (SLB, date(2022, 1, 26), start, end, *values, start + timedelta(seconds=90), end + one_minute, *sources, []),
        (SLB, date(2022, 1, 27), start, end, *values, start + one_minute, end + timedelta(seconds=90), *sources, []),
        (SLB, date(2022, 1, 28), start, start, *values, start + one_minute, start + one_minute, *sources, []),
        (SLB, date(2022, 1, 31), start, end, 90.0, 91.0, 89.0, 90.5, None, start + one_minute, end + one_minute, *sources, []),
        (SLB, date(2022, 2, 1), start, end, *values, start + one_minute, end + one_minute, "tiingo", "tiingo", None, "tiingo", "tiingo", ["looks_odd"]),
        (SLB, date(2022, 2, 2), start, end, 90.0, 91.0, 89.0, 90.5, None, start + one_minute, end + one_minute, *sources[:4], None, ["volume_below_the_minute_bars_left_out"]),
        (SLB, date(2022, 2, 3), start, end, *values, start + one_minute, end + one_minute, *sources[:4], None, ["volume_one_source"]),
    ], schema=DAILY_BARS.columns, orient="row")
    assert count_problems(bars, DAILY_BARS) == {
        "rows": 12, "same security and day twice": 0, "empty value": 1, "high below low": 0, "open outside low to high": 0, "close outside low to high": 0,
        "price not above zero": 0, "volume below zero": 0, "volume or its source empty, and no volume was left out": 2, "session does not end after it starts": 1,
        "open known before the session starts": 1, "close known before the session ends": 1, "known time not on a whole minute": 2, "doubt with no meaning stated": 1,
    }


def split_records(records):
    return pl.LazyFrame(records, schema={"security": pl.String, "ex_date": pl.Date, "new_shares_per_old_share": pl.Float64}, orient="row")


def dividend_records(records):
    columns = {"security": pl.String, "ex_date": pl.Date, "cash_per_share": pl.Float64, "currency": pl.String, "declaration_date": pl.Date, "pay_date": pl.Date, "cusip": pl.String, "source_record_id": pl.String}
    return pl.LazyFrame(records, schema=columns, orient="row")


def cash_days(records):
    return pl.LazyFrame(records, schema={"security": pl.String, "ex_date": pl.Date, "cash_per_share": pl.Float64}, orient="row")


def dividend_days(records):
    columns = {"security": pl.String, "ex_date": pl.Date, "cash_per_share": pl.Float64, "currency": pl.String, "pay_date": pl.Date, "known_at": pl.Datetime("ns", "UTC")}
    return pl.LazyFrame(records, schema=columns, orient="row")


def test_a_split_or_a_dividend_record_on_the_ex_date_of_a_spin_off_of_the_same_security_is_left_out():
    spin_off_day, another_day = date(2021, 11, 4), date(2022, 6, 6)
    records = split_records([(SCHW, spin_off_day, 1.046), (SCHW, another_day, 4.0), (SLB, spin_off_day, 2.0)])
    spin_offs = pl.LazyFrame({"security": [SCHW, SCHW, SLB], "ex_date": [spin_off_day, spin_off_day, another_day], "received_ticker": ["KD", "KD2", "X"]})
    assert records_that_state_no_spin_off(records, spin_offs).sort("security").collect().rows() == [(SCHW, another_day, 4.0), (SLB, spin_off_day, 2.0)]
    what_the_received_shares_were_worth = (SCHW, spin_off_day, 28.186385, None, None, None, None, None)
    dividends = dividend_records([what_the_received_shares_were_worth, (SCHW, another_day, 0.25, None, None, None, None, None)])
    assert records_that_state_no_spin_off(dividends, spin_offs).select("ex_date", "cash_per_share").collect().rows() == [(another_day, 0.25)]


def test_a_dividend_filed_under_two_cusips_counts_once_and_two_equal_records_under_one_cusip_stay_two():
    in_may, in_august, paid = date(2021, 5, 11), date(2021, 8, 10), date(2021, 9, 1)
    records = dividend_records([
        (SCHW, in_may, 0.67, None, None, paid, "G7945M107", "under the old cusip"),
        (SCHW, in_may, 0.67, None, None, paid, "G7997R103", "under the new cusip and the new ticker"),
        (SLB, in_may, 0.15, None, None, paid, "345370860", "regular"),
        (SLB, in_may, 0.15, None, None, paid, "345370860", "supplemental, of the same amount"),
        (SLB, in_august, 0.15, None, None, paid, "345370860", "paid on one day"),
        (SLB, in_august, 0.15, None, None, date(2021, 9, 15), "806857108", "paid on another, so another dividend"),
        (SCHW, in_august, 0.18, "USD", None, paid, None, "from a source that states no cusip"),
        (SCHW, in_august, 0.18, "USD", None, paid, None, "and its second record"),
    ]).with_columns(pl.Series("ticker", ["LB", "BBWI", "F", "F", "F", "F", "SCHW", "SCHW"]))
    counted = dividend_records_filed_under_several_cusips_counted_once(records).collect()
    assert counted.columns == records.collect_schema().names()
    every_record_but_the_one_under_the_new_cusip = [record for record in records.collect().rows() if record[-2] != "under the new cusip and the new ticker"]
    assert sorted(counted.rows(), key=str) == sorted(every_record_but_the_one_under_the_new_cusip, key=str)


def test_the_cash_of_a_day_is_the_sum_of_its_parts_and_is_known_at_the_end_of_the_day_its_last_part_was_declared():
    in_march, in_july, in_august = date(2021, 3, 12), date(2021, 7, 1), date(2021, 8, 2)
    records = dividend_records([
        (SCHW, in_march, 0.1, "USD", date(2020, 12, 2), date(2021, 3, 30), None, "fixed"),
        (SCHW, in_march, 0.2, "USD", date(2021, 2, 16), date(2021, 3, 31), None, "variable, declared later"),
        (SLB, in_march, 0.84, "USD", None, date(2021, 3, 31), None, "a part with no declaration date"),
        (SLB, in_march, 0.16, None, date(2021, 2, 15), None, None, "a part with no currency and no pay date"),
        (SLB, in_july, 0.25, "USD", date(2021, 6, 30), None, None, "declared in summer time"),
        (SCHW, in_july, 0.25, "USD", date(2021, 6, 1), None, None, "in dollars"),
        (SCHW, in_july, 0.25, "CAD", date(2021, 6, 1), None, None, "in another currency"),
        (SCHW, in_august, 0.5, None, None, None, None, "from a source that states only the cash"),
    ])
    days = cash_of_each_day(records.reverse(), "America/New_York").sort("security", "ex_date").collect()
    assert days.rows() == [
        (SCHW, in_march, 0.3, "USD", date(2021, 3, 31), utc(2021, 2, 17, 5, 0)),
        (SCHW, in_july, 0.5, None, None, utc(2021, 6, 2, 4, 0)),
        (SCHW, in_august, 0.5, None, None, None),
        (SLB, in_march, 1.0, "USD", date(2021, 3, 31), None),
        (SLB, in_july, 0.25, "USD", None, utc(2021, 7, 1, 4, 0)),
    ]
    what_adding_in_binary_leaves_behind_is_taken_away = 0.1 + 0.2 != 0.3 and days["cash_per_share"][0] == 0.3
    assert what_adding_in_binary_leaves_behind_is_taken_away
    assert days.collect_schema()["known_at"] == pl.Datetime("ns", "UTC")


def test_an_adjusted_series_shows_the_cash_of_each_day_whatever_scale_the_vendor_keeps_its_prices_on():
    days = [date(2024, 2, 5), date(2024, 2, 6), date(2024, 2, 7), date(2024, 2, 8), date(2024, 2, 9)]
    daily_bars = pl.LazyFrame({"security": [SCHW] * 5 + [SLB] * 4, "day": days + days[:4], "close": [100.0, 99.0, 100.0, 50.0, 50.0] + [20.0] * 4, "open": [1.0] * 9})
    restated_for_a_later_split = [50.0, 49.5, 50.0, 50.0, 50.0]
    lowered_by_one_percent_before_the_dividend_of_6_february = [49.5, 49.5, 50.0, 50.0, 50.0]
    without_6_february = [days[0], days[2], days[3]]
    of_the_vendor = pl.LazyFrame({"security": [SCHW] * 5 + [SLB] * 3, "day": days + without_6_february, "close": restated_for_a_later_split + [20.0] * 3})
    adjusted = pl.LazyFrame({"security": [SCHW] * 5 + [SLB] * 3, "day": days + without_6_february, "close": lowered_by_one_percent_before_the_dividend_of_6_february + [19.0, 20.0, 20.0]})
    shown = dividends_shown_by_an_adjusted_series(of_the_vendor.reverse(), adjusted, daily_bars.reverse()).sort("security", "ex_date").collect()
    assert shown.columns == ["security", "ex_date", "cash_per_share"]
    assert shown.select("security", "ex_date").rows() == [(SCHW, days[1]), (SCHW, days[2]), (SCHW, days[3]), (SCHW, days[4]), (SLB, days[3])]
    one_percent_of_the_set_s_close_before, nothing_on_the_other_days = shown["cash_per_share"][0], shown["cash_per_share"][1:].to_list()
    assert abs(one_percent_of_the_set_s_close_before - 1.0) < 1e-9 and nothing_on_the_other_days == [0.0, 0.0, 0.0, 0.0]


def test_a_lone_dividend_is_left_out_when_a_witness_holds_the_day_and_shows_cash_nearer_to_none_than_to_it():
    first, second, third = date(2021, 3, 30), date(2021, 5, 14), date(2021, 6, 29)
    tiingo = cash_days([(SCHW, first, 1.27), (SCHW, second, 0.44), (SLB, first, 0.5)])
    massive = cash_days([(SCHW, second, 0.44), (SLB, second, 0.3), (SLB, third, 0.2), (SCHW, third, 0.65)])
    witness = cash_days([(SCHW, first, 0.00005), (SCHW, second, 0.0), (SLB, first, 0.5001), (SLB, third, 0.0999), (SCHW, third, 0.33)])
    left_out = lone_dividends_no_witness_shows({"tiingo": tiingo, "massive": massive}, {"ibkr": witness}).sort("security").collect()
    another_company_s_dividend, just_under_half_is_shown = ("tiingo", SCHW, first, 1.27), ("massive", SLB, third, 0.2)
    assert left_out.rows() == [another_company_s_dividend, just_under_half_is_shown]
    stays = [(SCHW, second), (SLB, first), (SLB, second), (SCHW, third)]
    assert not set(stays) & set(left_out.select("security", "ex_date").rows())
    second_witness_that_shows_it = cash_days([(SCHW, first, 1.2701)])
    with_two_witnesses = lone_dividends_no_witness_shows({"tiingo": tiingo, "massive": massive}, {"ibkr": witness, "another": second_witness_that_shows_it}).collect()
    assert with_two_witnesses.rows() == [just_under_half_is_shown]
    with_no_witness = lone_dividends_no_witness_shows({"tiingo": tiingo, "massive": massive}, {}).collect()
    assert with_no_witness.height == 0 and with_no_witness.columns == left_out.columns
    assert lone_dividends_no_witness_shows({}, {"ibkr": witness}).collect().height == 0


def test_the_cash_of_a_day_is_what_most_vendors_agree_on_and_a_witness_within_the_margin_gives_the_very_same():
    all_agree, part_only, rounded, no_witness, after_tax = date(2023, 1, 12), date(2023, 4, 13), date(2023, 7, 13), date(2023, 10, 12), date(2024, 1, 11)
    paid, paid_later, known = date(2024, 2, 1), date(2024, 2, 5), utc(2023, 9, 21, 4, 0)
    tiingo = dividend_days([(SCHW, all_agree, 1.0, None, None, None), (SCHW, part_only, 0.15, None, None, None), (SCHW, rounded, 0.344, None, paid_later, None), (SLB, no_witness, 0.98, None, None, None)])
    massive = dividend_days([
        (SCHW, all_agree, 1.0, "USD", paid, known), (SCHW, part_only, 0.075, "USD", paid, known), (SCHW, rounded, 0.34375, "USD", paid, known), (SLB, after_tax, 1.12, "USD", paid, known),
    ])
    alpaca = dividend_days([
        (SCHW, all_agree, 1.0, None, paid_later, None), (SCHW, part_only, 0.075, None, paid, None), (SCHW, rounded, 0.34375, None, paid, None), (SLB, no_witness, 0.95, None, paid, None),
        (SLB, after_tax, 0.84, None, paid_later, None),
    ])
    on_a_day_no_source_holds = (SLB, all_agree, 0.0)
    shown_by_the_prices = cash_days([(SCHW, all_agree, 1.0002), (SCHW, part_only, 0.1501), (SCHW, rounded, 0.3437), (SLB, after_tax, 1.1201), on_a_day_no_source_holds])
    sources = {"tiingo": tiingo, "massive": massive, "alpaca": alpaca}
    dividends = cash_dividends_chosen_among_sources(sources, CASH_DIVIDENDS, margin=0.01, sources_of_the_same_vendor=(), witnesses={"ibkr": shown_by_the_prices})
    assert dividends.collect().rows() == [
        (SCHW, all_agree, 1.0, "USD", paid, known, "tiingo", []),
        (SCHW, part_only, 0.15, None, None, None, "tiingo", ["sources_split"]),
        (SCHW, rounded, 0.34375, "USD", paid, known, "massive", []),
        (SLB, no_witness, 0.98, None, None, None, "tiingo", ["sources_differ"]),
        (SLB, after_tax, 1.12, "USD", paid, known, "massive", []),
    ]
    assert dividends.collect_schema() == CASH_DIVIDENDS.columns
    problems = count_problems(dividends, CASH_DIVIDENDS)
    assert problems.pop("rows") == 5 and not any(problems.values())

    as_the_shared_rule_is = rows_chosen_among_sources(sources, CASH_DIVIDENDS, ["cash_per_share"], 0.01, (), witnesses={"ibkr": shown_by_the_prices}).select("ex_date", "cash_per_share", "currency", "source").collect()
    two_sources_with_the_same_part_win_against_the_source_the_witness_backs = (part_only, 0.075, "USD", "massive")
    what_the_source_taken_does_not_state_stays_empty = (all_agree, 1.0, None, "tiingo")
    assert as_the_shared_rule_is.rows()[:2] == [what_the_source_taken_does_not_state_stays_empty, two_sources_with_the_same_part_win_against_the_source_the_witness_backs]
    without_the_witness = cash_dividends_chosen_among_sources(sources, CASH_DIVIDENDS, margin=0.01, sources_of_the_same_vendor=(), witnesses={}).select("ex_date", "cash_per_share", "source", "doubts").collect()
    assert without_the_witness.rows()[1] == (part_only, 0.075, "massive", [])
    assert without_the_witness.rows()[4] == (after_tax, 1.12, "massive", ["sources_differ"])
    assert cash_dividends_chosen_among_sources({}, CASH_DIVIDENDS, 0.01, (), {}).collect_schema() == CASH_DIVIDENDS.columns
    two_sources_of_one_vendor = cash_dividends_chosen_among_sources(sources, CASH_DIVIDENDS, margin=0.01, sources_of_the_same_vendor=[("massive", "alpaca")], witnesses={"ibkr": shown_by_the_prices})
    are_no_second_group_against_the_source_the_witness_backs = (part_only, 0.15, "tiingo", [])
    assert two_sources_of_one_vendor.select("ex_date", "cash_per_share", "source", "doubts").collect().rows()[1] == are_no_second_group_against_the_source_the_witness_backs


def test_a_hand_entered_dividend_takes_the_place_of_the_chosen_one_and_one_of_no_cash_leaves_the_day_out():
    first, second = date(2024, 11, 22), date(2025, 2, 21)
    paid, known, known_by_hand = date(2024, 12, 6), utc(2024, 3, 14, 4, 0), utc(2024, 10, 1, 4, 0)
    chosen = pl.LazyFrame([
        (SCHW, first, 1.3, "USD", None, known, "massive", ["sources_differ"]),
        (SCHW, second, 0.71, None, None, None, "tiingo", []),
    ], schema=CASH_DIVIDENDS.columns, orient="row")
    hand_entered = dividend_days([(SCHW, first, 0.65, "USD", paid, known_by_hand), (SLB, first, 0.15, None, None, None)])
    dividends = cash_dividends_with_the_hand_entered_ones(chosen, hand_entered, CASH_DIVIDENDS, "manual")
    assert dividends.collect().rows() == [
        (SCHW, first, 0.65, "USD", paid, known_by_hand, "manual", []),
        (SCHW, second, 0.71, None, None, None, "tiingo", []),
        (SLB, first, 0.15, None, None, None, "manual", []),
    ]
    assert dividends.collect_schema() == CASH_DIVIDENDS.columns
    assert cash_dividends_with_the_hand_entered_ones(chosen, hand_entered.filter(False), CASH_DIVIDENDS, "manual").collect().rows() == chosen.collect().rows()
    nothing_was_paid_on_these_days = dividend_days([(SCHW, second, 0.0, None, None, None), (SLB, second, 0.0, None, None, None)])
    with_a_day_left_out = cash_dividends_with_the_hand_entered_ones(chosen, nothing_was_paid_on_these_days, CASH_DIVIDENDS, "manual").collect()
    assert with_a_day_left_out.rows() == [(SCHW, first, 1.3, "USD", None, known, "massive", ["sources_differ"])]
    assert with_a_day_left_out.schema == CASH_DIVIDENDS.columns


def test_a_finished_cash_dividend_may_lack_its_currency_its_pay_date_and_its_known_time_but_not_its_source_and_cash_not_above_zero_is_counted():
    first, second = date(2022, 6, 6), date(2022, 9, 6)
    dividends = pl.LazyFrame([
        (SCHW, first, 0.25, None, None, None, "tiingo", ["one_source", "sources_differ", "sources_split"]),
        (SCHW, second, 0.0, "USD", None, None, "massive", []),
        (SLB, first, 0.25, "USD", None, None, None, []),
        (SLB, second, 0.25, "USD", None, None, "massive", ["not_seen_in_the_price"]),
    ], schema=CASH_DIVIDENDS.columns, orient="row")
    assert count_problems(dividends, CASH_DIVIDENDS) == {"rows": 4, "same security and ex_date twice": 0, "empty value": 1, "cash per share not above zero": 1, "doubt with no meaning stated": 1}


def test_a_split_is_the_ratio_most_sources_agree_on_and_its_known_time_is_empty():
    first, second, third = date(2022, 6, 6), date(2022, 7, 18), date(2022, 8, 25)
    alpaca = split_records([(SCHW, first, 4.0), (SCHW, second, 0.971647), (SLB, second, 2.0), (SLB, third, 0.0001), (SLB, third, 10000.0)])
    massive = split_records([(SCHW, first, 4.0), (SCHW, second, 0.971647), (SLB, first, 1.030603), (SLB, second, 3.0), (SLB, third, 5.0)])
    tiingo = split_records([(SCHW, first, 4.0), (SCHW, second, 0.971), (SLB, first, 1.0306)])
    of_one_vendor = splits_chosen_among_sources({"alpaca": alpaca, "massive": massive, "tiingo": tiingo}, SPLITS, margin=0.001, sources_of_the_same_vendor=[("massive", "tiingo")])
    assert of_one_vendor.filter(pl.col("ex_date") == first).collect().rows() == [(SCHW, first, 4.0, None, "alpaca", []), (SLB, first, 1.030603, None, "massive", ["one_source"])]
    splits = splits_chosen_among_sources({"alpaca": alpaca, "massive": massive, "tiingo": tiingo}, SPLITS, margin=0.001, sources_of_the_same_vendor=())
    assert splits.collect().rows() == [
        (SCHW, first, 4.0, None, "alpaca", []),
        (SCHW, second, 0.971647, None, "alpaca", []),
        (SLB, first, 1.030603, None, "massive", []),
        (SLB, second, 2.0, None, "alpaca", ["sources_differ"]),
        (SLB, third, 5.0, None, "massive", ["one_source"]),
    ]
    assert splits.collect_schema() == SPLITS.columns
    problems = count_problems(splits, SPLITS)
    assert problems.pop("rows") == 5 and not any(problems.values())


def test_a_split_is_seen_in_the_price_when_the_price_moved_more_like_the_split_than_like_no_split():
    four_for_one, one_for_eight, small_one, on_a_first_bar, on_a_day_with_no_bar = [f"US:{name}@2021-01-04" for name in ("FOUR", "EIGHT", "SMALL", "FIRST", "NO_BAR")]
    just_over_halfway, its_mirror = "US:HALFWAY@2021-01-04", "US:MIRROR@2021-01-04"
    friday, monday, tuesday = date(2022, 1, 21), date(2022, 1, 24), date(2022, 1, 25)
    splits = pl.LazyFrame([
        (four_for_one, monday, 4.0, None, "alpaca", ["one_source"]),
        (one_for_eight, monday, 0.125, None, "alpaca", []),
        (small_one, monday, 0.970309, None, "alpaca", []),
        (small_one, tuesday, 0.970309, None, "alpaca", []),
        (on_a_first_bar, friday, 2.0, None, "alpaca", []),
        (on_a_day_with_no_bar, monday, 2.0, None, "alpaca", []),
        (just_over_halfway, monday, 4.0, None, "alpaca", []),
        (its_mirror, monday, 0.25, None, "alpaca", []),
    ], schema=SPLITS.columns, orient="row")
    daily_bars = pl.LazyFrame([
        (four_for_one, friday, 399.0, 400.0), (four_for_one, monday, 100.5, 300.0),
        (one_for_eight, friday, 13.0, 12.95), (one_for_eight, monday, 104.48, 105.0),
        (small_one, friday, 73.0, 73.56), (small_one, monday, 74.55, 75.82), (small_one, tuesday, 78.2, 78.0),
        (on_a_first_bar, friday, 50.0, 50.0),
        (on_a_day_with_no_bar, friday, 100.0, 100.0), (on_a_day_with_no_bar, tuesday, 50.0, 50.0),
        (just_over_halfway, friday, 219.0, 220.0), (just_over_halfway, monday, 100.0, 101.0),
        (its_mirror, friday, 99.0, 100.0), (its_mirror, monday, 220.0, 221.0),
    ], schema={"security": pl.String, "day": pl.Date, "open": pl.Float64, "close": pl.Float64}, orient="row")
    tested = splits_set_against_the_price(splits.reverse(), SPLITS, daily_bars.reverse())
    assert tested.select("security", "ex_date", "doubts").collect().rows() == [
        (one_for_eight, monday, []),
        (on_a_first_bar, friday, ["no_price_to_set_it_against"]),
        (four_for_one, monday, ["one_source"]),
        (just_over_halfway, monday, []),
        (its_mirror, monday, []),
        (on_a_day_with_no_bar, monday, ["no_price_to_set_it_against"]),
        (small_one, monday, ["not_seen_in_the_price"]),
        (small_one, tuesday, []),
    ]
    assert tested.collect_schema() == SPLITS.columns


def test_a_finished_split_may_lack_its_known_time_but_not_its_source_and_a_ratio_of_one_is_counted():
    splits = pl.LazyFrame([
        (SCHW, date(2022, 6, 6), 4.0, None, "alpaca", ["one_source", "sources_differ", "sources_split", "not_seen_in_the_price", "no_price_to_set_it_against"]),
        (SCHW, date(2022, 7, 18), 1.0, None, "alpaca", []),
        (SCHW, date(2022, 8, 25), 0.0, None, "alpaca", []),
        (SLB, date(2022, 6, 6), 2.0, None, None, []),
        (SLB, date(2022, 7, 18), 2.0, None, "alpaca", ["looks_odd"]),
    ], schema=SPLITS.columns, orient="row")
    assert count_problems(splits, SPLITS) == {
        "rows": 5, "same security and ex_date twice": 0, "empty value": 1, "new shares per old share not above zero": 1, "one new share per old share is no split": 1, "doubt with no meaning stated": 1,
    }


def spin_off_records(records):
    columns = {"security": pl.String, "ex_date": pl.Date, "received_ticker": pl.String, "received_security": pl.String, "received_shares_per_share_held": pl.Float64, "pay_date": pl.Date}
    return pl.LazyFrame(records, schema=columns, orient="row")


def test_a_spin_off_is_the_record_most_sources_agree_on_and_one_filed_twice_counts_once_with_its_latest_pay_date():
    two_on_one_day, of_both_sources, differing, filed_three_times = date(2020, 4, 3), date(2021, 11, 4), date(2025, 1, 21), date(2026, 2, 9)
    carrier, otis, kyndryl, millrose = "US:CARR@2020-04-03", "US:OTIS@2020-04-03", "US:KD@2021-11-04", "US:MRP@2025-02-07"
    manual = spin_off_records([
        (SCHW, of_both_sources, "KD", kyndryl, 0.2, None),
        (SCHW, differing, "MRP", millrose, 0.5, None),
        (SLB, filed_three_times, "XW", None, 0.25, None),
    ])
    alpaca = spin_off_records([
        (SCHW, of_both_sources, "KD", kyndryl, 0.20001, date(2021, 11, 3)),
        (SCHW, differing, "MRP", millrose, 0.25, date(2025, 2, 7)),
        (SCHW, filed_three_times, "XRXDW", None, 0.5, None), (SCHW, filed_three_times, "XRXDW", None, 0.5, date(2026, 2, 12)), (SCHW, filed_three_times, "XRXDW", None, 0.5, date(2026, 2, 10)),
        (SLB, two_on_one_day, "OTIS", otis, 0.5, two_on_one_day), (SLB, two_on_one_day, "CARR", carrier, 1.0, two_on_one_day),
        (SLB, of_both_sources, "TWO_NUMBERS", None, 0.5, None), (SLB, of_both_sources, "TWO_NUMBERS", None, 0.4, None),
        (SLB, filed_three_times, "XW", None, 0.5, None), (SLB, filed_three_times, "XW", None, 0.3, None),
    ])
    of_one_vendor = spin_offs_chosen_among_sources({"manual": manual, "alpaca": alpaca}, SPIN_OFFS, margin=0.001, sources_of_the_same_vendor=[("manual", "alpaca")])
    no_price_yet = (None, None, None)
    assert of_one_vendor.filter(pl.col("ex_date") == of_both_sources).collect().rows() == [(SCHW, of_both_sources, "KD", kyndryl, 0.2, *no_price_yet, None, None, "manual", ["one_source"])]
    spin_offs = spin_offs_chosen_among_sources({"manual": manual, "alpaca": alpaca}, SPIN_OFFS, margin=0.001, sources_of_the_same_vendor=())
    assert spin_offs.collect().rows() == [
        (SCHW, of_both_sources, "KD", kyndryl, 0.2, *no_price_yet, None, None, "manual", []),
        (SCHW, differing, "MRP", millrose, 0.5, *no_price_yet, None, None, "manual", ["sources_differ"]),
        (SCHW, filed_three_times, "XRXDW", None, 0.5, *no_price_yet, date(2026, 2, 12), None, "alpaca", ["one_source"]),
        (SLB, two_on_one_day, "CARR", carrier, 1.0, *no_price_yet, two_on_one_day, None, "alpaca", ["one_source"]),
        (SLB, two_on_one_day, "OTIS", otis, 0.5, *no_price_yet, two_on_one_day, None, "alpaca", ["one_source"]),
        (SLB, filed_three_times, "XW", None, 0.25, *no_price_yet, None, None, "manual", ["one_source"]),
    ]
    assert spin_offs.collect_schema() == SPIN_OFFS.columns
    problems = count_problems(spin_offs, SPIN_OFFS)
    assert problems.pop("rows") == 6 and not any(problems.values())


def test_a_spin_off_is_seen_in_the_price_when_the_price_fell_more_like_the_worth_of_the_received_shares_than_like_nothing():
    third_of_a_share, small_one, ten_times_too_many, right_number = [f"US:{name}@2021-01-04" for name in ("THIRD", "SMALL", "TENFOLD", "RIGHT")]
    outside_the_set, starting_later, on_a_first_bar, on_a_day_with_no_bar, with_no_price = [f"US:{name}@2021-01-04" for name in ("OUTSIDE", "LATER", "FIRST", "NO_BAR", "UNPRICED")]
    new_share, old_share, tenth_share, late_share = "US:NEW@2022-01-24", "US:OLD@2021-01-04", "US:TENTH@2022-01-24", "US:LATE@2022-01-25"
    friday, monday, tuesday = date(2022, 1, 21), date(2022, 1, 24), date(2022, 1, 25)
    spin_offs = pl.LazyFrame([
        (third_of_a_share, monday, "NEW", new_share, 0.33333, 54.13, monday, "massive", None, None, "alpaca", ["one_source"]),
        (small_one, monday, "OLD", old_share, 0.060835, 21.57, monday, "massive", date(2022, 2, 7), None, "alpaca", []),
        (ten_times_too_many, monday, "TENTH", tenth_share, 1.0, 34.15, monday, "massive", None, None, "alpaca", []),
        (right_number, monday, "TENTH", tenth_share, 0.1, 34.15, monday, "massive", None, None, "alpaca", ["received_price_one_source"]),
        (outside_the_set, monday, "VMW", None, 0.440626, 125.59, monday, "alpaca", None, None, "manual", []),
        (starting_later, monday, "LATE", late_share, 0.5, 9.0, tuesday, "massive", tuesday, None, "alpaca", []),
        (on_a_first_bar, monday, "NEW", new_share, 0.5, 54.13, monday, "massive", None, None, "alpaca", []),
        (on_a_day_with_no_bar, monday, "NEW", new_share, 0.5, 54.13, monday, "massive", None, None, "alpaca", []),
        (with_no_price, monday, "THNPF", None, 0.2, None, None, None, None, None, "alpaca", []),
    ], schema=SPIN_OFFS.columns, orient="row")
    # The received shares' own bars are given too, at other prices: the test reads the price the row carries.
    daily_bars = pl.LazyFrame([
        (third_of_a_share, friday, 85.0, 84.98), (third_of_a_share, monday, 68.41, 70.2),
        (small_one, friday, 128.0, 128.8), (small_one, monday, 128.37, 129.17),
        (ten_times_too_many, friday, 76.0, 75.87), (ten_times_too_many, monday, 73.22, 73.91),
        (right_number, friday, 76.0, 75.87), (right_number, monday, 73.22, 73.91),
        (outside_the_set, friday, 111.0, 111.51), (outside_the_set, monday, 56.66, 54.61),
        (starting_later, friday, 141.0, 141.54), (starting_later, monday, 136.01, 133.14),
        (on_a_first_bar, monday, 50.0, 50.0),
        (on_a_day_with_no_bar, friday, 100.0, 100.0), (on_a_day_with_no_bar, tuesday, 80.0, 80.0),
        (with_no_price, friday, 10.0, 10.0), (with_no_price, monday, 8.0, 8.0),
        (new_share, monday, 1.0, 1.0), (old_share, monday, 1.0, 1.0), (tenth_share, monday, 1.0, 1.0), (late_share, monday, 11.0, 11.0),
    ], schema={"security": pl.String, "day": pl.Date, "open": pl.Float64, "close": pl.Float64}, orient="row")
    tested = spin_offs_set_against_the_price(spin_offs.reverse(), SPIN_OFFS, daily_bars.reverse())
    assert tested.select("security", "doubts").collect().rows() == [
        (on_a_first_bar, ["no_price_to_set_it_against"]),
        (starting_later, ["no_price_to_set_it_against"]),
        (on_a_day_with_no_bar, ["no_price_to_set_it_against"]),
        (outside_the_set, []),
        (right_number, ["received_price_one_source"]),
        (small_one, ["not_seen_in_the_price"]),
        (ten_times_too_many, ["not_seen_in_the_price"]),
        (third_of_a_share, ["one_source"]),
        (with_no_price, ["no_price_to_set_it_against"]),
    ]
    assert tested.collect_schema() == SPIN_OFFS.columns
    assert tested.select(pl.exclude("doubts")).collect().sort("security").equals(spin_offs.select(pl.exclude("doubts")).collect().sort("security"))


def test_a_finished_spin_off_may_lack_its_received_security_its_pay_date_and_its_known_time_but_not_its_source_and_shares_not_above_zero_are_counted():
    kyndryl, ex_date, later = "US:KD@2021-11-04", date(2021, 11, 4), date(2021, 11, 8)
    every_doubt_of_a_spin_off = [
        "one_source", "sources_differ", "sources_split", "received_price_one_source", "received_price_sources_differ", "received_price_sources_split", "not_seen_in_the_price",
        "no_price_to_set_it_against",
    ]
    spin_offs = pl.LazyFrame([
        (SCHW, ex_date, "KD", kyndryl, 0.2, 26.5, ex_date, "massive", date(2021, 11, 3), None, "manual", every_doubt_of_a_spin_off),
        (SCHW, ex_date, "VMW", None, 0.440626, None, None, None, None, None, "manual", []),
        (SCHW, ex_date, "LATE", None, 0.5, 9.0, later, "alpaca", None, None, "manual", []),
        (SCHW, date(2022, 6, 6), "KD", kyndryl, 0.0, None, None, None, None, None, "alpaca", []),
        (SLB, ex_date, "KD", kyndryl, 0.2, None, None, None, None, None, None, []),
        (SLB, date(2022, 6, 6), "KD", kyndryl, 0.2, None, None, None, None, None, "alpaca", ["looks_odd"]),
        (SLB, ex_date, "FREE", None, 0.2, 0.0, ex_date, "alpaca", None, None, "alpaca", []),
        (SLB, ex_date, "NO_DAY", None, 0.2, 5.0, None, "alpaca", None, None, "alpaca", []),
        (SLB, ex_date, "NO_SOURCE", None, 0.2, 5.0, ex_date, None, None, None, "alpaca", []),
        (SLB, ex_date, "EARLY", None, 0.2, 5.0, date(2021, 11, 3), "alpaca", None, None, "alpaca", []),
    ], schema=SPIN_OFFS.columns, orient="row")
    assert count_problems(spin_offs, SPIN_OFFS) == {
        "rows": 10, "same security and ex_date and received_ticker twice": 0, "empty value": 1, "received shares per share held not above zero": 1, "received price not above zero": 1,
        "received price, its day and its source not given together": 2, "received price of a day before the ex-date": 1, "doubt with no meaning stated": 1,
    }


def test_a_source_stands_apart_when_two_other_vendors_agree_and_it_agrees_with_neither_of_them():
    days = [date(2022, 1, 24), date(2022, 1, 25), date(2022, 1, 26), date(2022, 1, 27)]
    highs_by_day = {
        "massive": (100.0, 50.0, None, 10.0), "tiingo": (100.0, 50.04, 30.0, 10.0), "alpaca": (105.0, 50.08, 30.0, 20.0), "tradingview": (None, None, None, 20.0),
        "minute_bars": (105.0, None, 30.0, None),
    }
    sources = {name: pl.LazyFrame({"security": [SCHW] * 4, "day": days, "high": highs}, schema={"security": pl.String, "day": pl.Date, "high": pl.Float64}).drop_nulls() for name, highs in highs_by_day.items()}
    apart = times_each_source_stands_apart(sources, ("security", "day"), ["high"], margin=0.001, sources_of_the_same_vendor=[("alpaca", "minute_bars")])
    assert apart.collect().rows() == [("massive", 2, 1), ("tiingo", 1, 1), ("alpaca", 3, 2), ("tradingview", 1, 1), ("minute_bars", 1, 1)]
    each_its_own_vendor = times_each_source_stands_apart(sources, ("security", "day"), ["high"], margin=0.001, sources_of_the_same_vendor=())
    assert each_its_own_vendor.collect().rows() == [("massive", 3, 2), ("tiingo", 3, 2), ("alpaca", 4, 2), ("tradingview", 1, 1), ("minute_bars", 2, 1)]
    two_vendors_cannot_judge = times_each_source_stands_apart({name: sources[name] for name in ("massive", "alpaca", "minute_bars")}, ("security", "day"), ["high"], margin=0.001, sources_of_the_same_vendor=[("alpaca", "minute_bars")])
    assert two_vendors_cannot_judge.collect().rows() == []


def test_the_table_given_says_which_columns_come_out_and_a_set_with_no_source_gets_the_table_empty():
    first, second = date(2022, 6, 6), date(2022, 7, 18)
    columns = {"security": pl.String, "ex_date": pl.Date, "new_shares_per_old_share": pl.Float64, "cusip": pl.String}
    alpaca = pl.LazyFrame([(SCHW, first, 4.0, "808513105"), (SLB, second, 2.0, "806857108")], schema=columns, orient="row")
    massive_which_states_no_cusip = split_records([(SCHW, first, 4.0), (SCHW, second, 3.0)])
    with_the_cusip = replace(SPLITS, columns={**SPLITS.columns, "cusip": pl.String})
    splits = splits_chosen_among_sources({"alpaca": alpaca, "massive": massive_which_states_no_cusip}, with_the_cusip, margin=0.001, sources_of_the_same_vendor=())
    assert splits.collect().rows() == [
        (SCHW, first, 4.0, None, "alpaca", [], "808513105"),
        (SCHW, second, 3.0, None, "massive", ["one_source"], None),
        (SLB, second, 2.0, None, "alpaca", ["one_source"], "806857108"),
    ]
    without_the_known_time = replace(SPLITS, columns={name: dtype for name, dtype in SPLITS.columns.items() if name != "known_at"})
    assert splits_chosen_among_sources({"alpaca": alpaca}, without_the_known_time, margin=0.001, sources_of_the_same_vendor=()).collect().columns == ["security", "ex_date", "new_shares_per_old_share", "source", "doubts"]
    for chosen_with_no_source in (splits_chosen_among_sources({}, SPLITS, 0.001, ()), spin_offs_chosen_among_sources({}, SPIN_OFFS, 0.001, ())):
        assert chosen_with_no_source.collect().height == 0
    assert splits_chosen_among_sources({}, SPLITS, 0.001, ()).collect_schema() == SPLITS.columns


def test_a_finished_stock_dividend_may_lack_its_known_time_but_not_its_source_and_shares_not_above_zero_are_counted():
    stock_dividends = pl.LazyFrame([
        (SCHW, date(2022, 6, 6), 0.5, None, "alpaca", ["one_source", "sources_differ", "sources_split", "not_seen_in_the_price", "no_price_to_set_it_against"]),
        (SCHW, date(2022, 7, 18), 0.0, None, "alpaca", []),
        (SLB, date(2022, 6, 6), 0.05, None, None, []),
        (SLB, date(2022, 7, 18), 0.05, None, "alpaca", ["far_from_the_last_price"]),
    ], schema=STOCK_DIVIDENDS.columns, orient="row")
    assert count_problems(stock_dividends, STOCK_DIVIDENDS) == {
        "rows": 4, "same security and ex_date twice": 0, "empty value": 1, "shares paid per share held not above zero": 1, "doubt with no meaning stated": 1,
    }


def exit_rows(rows):
    return pl.LazyFrame(rows, schema=EXITS.columns, orient="row")


def test_a_finished_exit_may_lack_the_names_of_what_was_received_and_of_the_buyer_and_what_cannot_be_is_counted():
    amd, first, second = "US:AMD@2021-01-04", date(2022, 2, 14), date(2022, 10, 28)
    for_shares, for_cash, for_a_right_and_a_share, with_cash_below_zero, with_shares_below_zero, with_a_ticker_and_no_shares, on_two_days, with_no_source, with_another_table_s_doubt, twice = [
        f"US:{name}@2021-01-04" for name in ("SHARES", "CASH", "BOTH", "MINUS", "FEWER", "NONE", "TWODAYS", "NOSOURCE", "DOUBT", "TWICE")
    ]
    every_doubt_of_an_exit = [
        "one_source", "sources_differ", "sources_split", "received_price_one_source", "received_price_sources_differ", "received_price_sources_split", "far_from_the_last_price",
        "no_price_to_set_it_against",
    ]
    priced_with_no_ticker, priced_at_nothing, priced_with_no_day = [f"US:{name}@2021-01-04" for name in ("PRICED", "FREE", "NODAY")]
    no_price, friday = (None, None, None), date(2022, 2, 11)
    exits = exit_rows([
        (for_shares, first, 0.0, "AMD", amd, 1.7234, 113.18, friday, "massive", None, "AMD", amd, None, "alpaca", every_doubt_of_an_exit),
        (for_cash, second, 54.2, None, None, 0.0, *no_price, None, None, None, None, "alpaca", []),
        (for_a_right_and_a_share, first, 11.45, "931CVR013", None, 1.0, *no_price, first, None, None, None, "alpaca", []),
        (for_a_right_and_a_share, first, 0.0, "AMD", amd, 0.5, *no_price, None, None, None, None, "alpaca", []),
        (with_cash_below_zero, first, -1.0, None, None, 0.0, *no_price, None, None, None, None, "alpaca", []),
        (with_shares_below_zero, first, 0.0, "AMD", amd, -0.5, *no_price, None, None, None, None, "alpaca", []),
        (with_a_ticker_and_no_shares, first, 5.0, "AMD", amd, 0.0, *no_price, None, None, None, None, "alpaca", []),
        (on_two_days, first, 1.0, "AMD", amd, 1.0, *no_price, None, None, None, None, "alpaca", []),
        (on_two_days, second, 0.0, "931CVR013", None, 1.0, *no_price, None, None, None, None, "alpaca", []),
        (with_no_source, first, 1.0, None, None, 0.0, *no_price, None, None, None, None, None, []),
        (with_another_table_s_doubt, first, 1.0, None, None, 0.0, *no_price, None, None, None, None, "alpaca", ["not_seen_in_the_price"]),
        (twice, first, 1.0, None, None, 0.0, *no_price, None, None, None, None, "alpaca", []),
        (twice, first, 1.0, None, None, 0.0, *no_price, None, None, None, None, "manual", []),
        (priced_with_no_ticker, first, 1.0, None, None, 0.0, 5.0, friday, "alpaca", None, None, None, None, "alpaca", []),
        (priced_at_nothing, first, 0.0, "AMD", amd, 1.0, 0.0, friday, "alpaca", None, None, None, None, "alpaca", []),
        (priced_with_no_day, first, 0.0, "AMD", amd, 1.0, 5.0, None, "alpaca", None, None, None, None, "alpaca", []),
    ])
    assert count_problems(exits, EXITS) == {
        "rows": 16, "same security and received_ticker twice": 2, "empty value": 1, "cash per share below zero": 1, "received shares per share held below zero": 1,
        "a received ticker with no shares": 1, "a security given up on two days": 2, "received price not above zero": 1,
        "received price, its day and its source not given together": 1, "a received price where nothing but cash was received": 1, "doubt with no meaning stated": 1,
    }


def test_the_last_day_a_security_traded_is_that_of_its_last_ticker_and_is_empty_while_it_still_trades():
    twitter, paramount, fiserv = "US:TWTR@2021-01-04", "US:VIAC@2021-01-04", "US:FISV@2021-01-04"
    history = pl.LazyFrame([
        (paramount, "PSKY", date(2025, 8, 7), None),
        (paramount, "PARA", date(2022, 2, 17), date(2025, 8, 6)),
        (paramount, "VIAC", None, date(2022, 2, 16)),
        (twitter, "TWTR", None, date(2022, 10, 27)),
        (fiserv, "FI", date(2023, 6, 7), date(2025, 11, 10)),
        (fiserv, "FISV", None, date(2023, 6, 6)),
    ], schema={"security": pl.String, "ticker": pl.String, "first_day": pl.Date, "last_day": pl.Date}, orient="row")
    assert days_each_security_last_traded(history).sort("security").collect().rows() == [(fiserv, date(2025, 11, 10)), (twitter, date(2022, 10, 27)), (paramount, None)]


def test_a_record_is_an_exit_only_when_its_security_does_not_trade_after_its_day_and_every_other_record_is_handed_back():
    twitter, concho, hess, apollo, unknown = [f"US:{name}@2021-01-04" for name in ("TWTR", "CXO", "HES", "APO", "UNKNOWN")]
    last_days = pl.LazyFrame([(twitter, date(2022, 10, 27)), (concho, date(2021, 1, 15)), (hess, date(2025, 7, 18)), (apollo, None)], schema={"security": pl.String, "last_day": pl.Date}, orient="row")
    records = pl.LazyFrame([
        (twitter, date(2022, 10, 28), "the day after its last trade"),
        (concho, date(2021, 1, 15), "on its last traded day"),
        (concho, date(2021, 1, 14), "the day before its last trade"),
        (hess, date(2024, 9, 30), "ten months before it stopped"),
        (hess, date(2025, 7, 21), "the session after its last trade"),
        (apollo, date(2022, 1, 1), "of a share that still trades"),
        (unknown, date(2022, 1, 3), "of a security the history does not hold"),
        (twitter, None, "with no day"),
    ], schema={"security": pl.String, "effective_date": pl.Date, "source_record_id": pl.String}, orient="row")
    given_up = records_of_a_share_given_up(records.reverse(), last_days).sort("security", "effective_date").collect()
    assert given_up.columns == ["security", "effective_date", "source_record_id"]
    assert given_up["source_record_id"].to_list() == ["on its last traded day", "the session after its last trade", "the day after its last trade"]
    trading_on = records_of_a_security_that_trades_on(records.reverse(), last_days).collect()
    assert trading_on.columns == given_up.columns
    assert sorted(trading_on["source_record_id"].to_list()) == [
        "of a security the history does not hold", "of a share that still trades", "ten months before it stopped", "the day before its last trade", "with no day",
    ]
    assert given_up.height + trading_on.height == records.collect().height


def exit_records(records):
    columns = {
        "security": pl.String, "effective_date": pl.Date, "cash_per_share": pl.Float64, "received_ticker": pl.String, "received_security": pl.String,
        "received_shares_per_share_held": pl.Float64, "pay_date": pl.Date, "buyer_ticker": pl.String, "buyer_security": pl.String,
    }
    return pl.LazyFrame(records, schema=columns, orient="row")


def test_what_a_holder_received_is_kept_as_numbers_and_a_column_a_source_does_not_give_is_left_empty():
    amd = "US:AMD@2021-01-04"
    of_a_source_that_states_no_cash_and_no_buyer = pl.LazyFrame(
        [(SCHW, date(2026, 2, 11), "PANW", amd, 2.2005, date(2026, 2, 12)), (SCHW, date(2026, 2, 11), "M26CNT069", None, 1.0, date(2026, 2, 12))],
        schema={"security": pl.String, "effective_date": pl.Date, "received_ticker": pl.String, "received_security": pl.String, "received_shares_per_share_held": pl.Float64, "pay_date": pl.Date}, orient="row",
    )
    in_numbers = what_the_holder_received_in_numbers(of_a_source_that_states_no_cash_and_no_buyer, EXITS).collect()
    assert in_numbers.select("cash_per_share", "received_shares_per_share_held", "buyer_ticker", "buyer_security", "known_at").rows() == [(0.0, 2.2005, None, None, None), (0.0, 1.0, None, None, None)]
    assert in_numbers.schema["cash_per_share"] == pl.Float64 and in_numbers.schema["buyer_ticker"] == pl.String
    for_cash_and_for_shares = exit_records([
        (SCHW, date(2022, 10, 28), 54.2, None, None, None, None, None, None),
        (SLB, date(2022, 2, 14), None, "AMD", amd, 1.7234, None, "AMD", amd),
    ])
    assert what_the_holder_received_in_numbers(for_cash_and_for_shares, EXITS).select("cash_per_share", "received_shares_per_share_held").collect().rows() == [(54.2, 0.0), (0.0, 1.7234)]


def test_records_that_give_the_same_cash_and_the_same_shares_are_one_exit_with_its_earliest_day_and_its_latest_pay_date():
    juniper, dayforce, right_and_a_share, two_amounts, buyer_named_later, other_things = [f"US:{name}@2021-01-04" for name in ("JNPR", "CDAY", "BOTH", "TWO", "LATER", "THINGS")]
    hpe, amd = "US:HPE@2021-01-04", "US:AMD@2021-01-04"
    # For the same cash, another thing received, or another count of the same thing, is another record.
    for_the_same_cash = [
        (other_things, date(2025, 5, 1), 0.0, "931CVR013", None, 1.0, None, None, None),
        (other_things, date(2025, 5, 1), 0.0, "931CVR021", None, 1.0, None, None, None),
        (other_things, date(2025, 5, 1), 0.0, "AMD", amd, 0.5, None, None, None),
        (other_things, date(2025, 5, 1), 0.0, "AMD", amd, 0.75, None, None, None),
    ]
    records = exit_records([
        (juniper, date(2025, 7, 3), 40.0, None, None, 0.0, date(2025, 7, 3), None, None),
        (juniper, date(2025, 7, 2), 40.0, None, None, 0.0, None, "HPE", hpe),
        (dayforce, date(2026, 2, 4), 70.0, None, None, 0.0, date(2026, 2, 4), None, None),
        (dayforce, date(2026, 2, 4), 70.0, None, None, 0.0, date(2026, 2, 5), None, None),
        (right_and_a_share, date(2025, 8, 29), 11.45, "931CVR013", None, 1.0, date(2025, 8, 29), None, None),
        (right_and_a_share, date(2025, 8, 29), 0.0, "AMD", amd, 0.5, None, "AMD", amd),
        (two_amounts, date(2025, 8, 7), 15.0, None, None, 0.0, None, None, None),
        (two_amounts, date(2025, 8, 7), 20.0, None, None, 0.0, None, None, None),
        (buyer_named_later, date(2024, 3, 1), 5.0, "AMD", amd, 1.0, None, None, None),
        (buyer_named_later, date(2024, 3, 4), 5.0, "AMD", amd, 1.0, date(2024, 3, 6), "AMD", amd),
        (buyer_named_later, date(2024, 3, 5), 5.0, "AMD", amd, 1.0, date(2024, 3, 5), "HPE", hpe),
        *for_the_same_cash,
    ])
    counted_once = exit_records_filed_twice_counted_once(records.reverse(), EXITS).sort("security", "cash_per_share", "received_ticker", "received_shares_per_share_held").collect()
    assert counted_once.select(exit_records([]).collect_schema().names()).rows() == [
        (right_and_a_share, date(2025, 8, 29), 0.0, "AMD", amd, 0.5, None, "AMD", amd),
        (right_and_a_share, date(2025, 8, 29), 11.45, "931CVR013", None, 1.0, date(2025, 8, 29), None, None),
        (dayforce, date(2026, 2, 4), 70.0, None, None, 0.0, date(2026, 2, 5), None, None),
        (juniper, date(2025, 7, 2), 40.0, None, None, 0.0, date(2025, 7, 3), "HPE", hpe),
        (buyer_named_later, date(2024, 3, 1), 5.0, "AMD", amd, 1.0, date(2024, 3, 6), "AMD", amd),
        *for_the_same_cash,
        (two_amounts, date(2025, 8, 7), 15.0, None, None, 0.0, None, None, None),
        (two_amounts, date(2025, 8, 7), 20.0, None, None, 0.0, None, None, None),
    ]


def test_an_exit_is_what_most_sources_agree_on_and_a_cash_exit_two_sources_date_a_day_apart_is_one_row():
    twitter, xilinx, abiomed, disputed, two_amounts, shares_disputed = [f"US:{name}@2021-01-04" for name in ("TWTR", "XLNX", "ABMD", "DISPUTED", "TWO", "SHARES")]
    amd, jnj = "US:AMD@2021-01-04", "US:JNJ@2021-01-04"
    alpaca = exit_records([
        (twitter, date(2022, 10, 28), 54.2, None, None, 0.0, None, None, None),
        (xilinx, date(2022, 2, 14), 0.0, "AMD", amd, 1.7234, None, "AMD", amd),
        (disputed, date(2023, 5, 1), 10.0, None, None, 0.0, None, None, None),
        (two_amounts, date(2025, 8, 7), 15.0, None, None, 0.0, None, None, None),
        (two_amounts, date(2025, 8, 7), 20.0, None, None, 0.0, None, None, None),
        (shares_disputed, date(2024, 5, 3), 0.0, "AMD", amd, 0.5, None, None, None),
    ])
    manual = exit_records([
        (twitter, date(2022, 10, 31), 54.2, None, None, 0.0, date(2022, 11, 2), None, None),
        (xilinx, date(2022, 2, 14), 0.0, "AMD", amd, 1.7233, date(2022, 2, 15), None, None),
        (abiomed, date(2022, 12, 22), 380.0, None, None, 0.0, None, "JNJ", jnj),
        (disputed, date(2023, 5, 1), 12.0, None, None, 0.0, None, None, None),
        (two_amounts, date(2025, 8, 7), 15.0, None, None, 0.0, None, None, None),
        (shares_disputed, date(2024, 5, 3), 0.0, "AMD", amd, 0.6, None, None, None),
    ])
    exits = exits_chosen_among_sources({"alpaca": alpaca, "manual": manual}, EXITS, margin=0.001, sources_of_the_same_vendor=())
    no_price_yet = (None, None, None)
    one_amount_the_other_source_holds_once = (two_amounts, date(2025, 8, 7), 15.0, None, None, 0.0, *no_price_yet, None, None, None, None, "manual", ["one_source"])
    assert exits.collect().rows() == [
        (abiomed, date(2022, 12, 22), 380.0, None, None, 0.0, *no_price_yet, None, "JNJ", jnj, None, "manual", ["one_source"]),
        (disputed, date(2023, 5, 1), 10.0, None, None, 0.0, *no_price_yet, None, None, None, None, "alpaca", ["sources_differ"]),
        (shares_disputed, date(2024, 5, 3), 0.0, "AMD", amd, 0.5, *no_price_yet, None, None, None, None, "alpaca", ["sources_differ"]),
        one_amount_the_other_source_holds_once,
        (twitter, date(2022, 10, 28), 54.2, None, None, 0.0, *no_price_yet, None, None, None, None, "alpaca", []),
        (xilinx, date(2022, 2, 14), 0.0, "AMD", amd, 1.7234, *no_price_yet, None, "AMD", amd, None, "alpaca", []),
    ]
    assert exits.collect_schema() == EXITS.columns
    problems = count_problems(exits, EXITS)
    assert problems.pop("rows") == 6 and not any(problems.values())
    of_one_vendor = exits_chosen_among_sources({"alpaca": alpaca, "manual": manual}, EXITS, margin=0.001, sources_of_the_same_vendor=[("alpaca", "manual")])
    assert of_one_vendor.filter(pl.col("security") == twitter).select("effective_date", "source", "doubts").collect().rows() == [(date(2022, 10, 28), "alpaca", ["one_source"])]
    assert exits_chosen_among_sources({}, EXITS, 0.001, ()).collect_schema() == EXITS.columns


def test_the_worth_of_an_exit_is_its_cash_and_its_shares_at_the_close_of_its_last_day_and_double_or_half_the_price_is_far():
    names = ("CASH", "SHARES", "BOTH", "OUTSIDE", "RIGHT", "PARTS", "TWICE", "HALF", "INSIDE", "BEYOND", "NOBAR", "LATER", "NOTHING", "NOTRADE")
    (
        for_cash, for_shares, for_both, received_outside_the_set, with_a_right, in_two_parts, counted_twice, at_half, just_inside, just_beyond, with_no_bar, received_starts_later, for_nothing,
        with_a_last_bar_of_no_trade,
    ) = [f"US:{name}@2021-01-04" for name in names]
    amd, teledyne, late = "US:AMD@2021-01-04", "US:TDY@2021-01-04", "US:LATE@2022-02-15"
    day_before, last_day, day_after = date(2022, 2, 10), date(2022, 2, 11), date(2022, 2, 14)
    no_price, amd_s_close, teledyne_s_close = (None, None, None), (113.18, last_day, "massive"), (409.41, last_day, "massive")
    exits = exit_rows([
        (for_cash, day_after, 54.2, None, None, 0.0, *no_price, None, None, None, None, "alpaca", ["one_source"]),
        (for_shares, day_after, 0.0, "AMD", amd, 1.7234, *amd_s_close, None, "AMD", amd, None, "alpaca", []),
        (for_both, day_after, 28.0, "TDY", teledyne, 0.0718, *teledyne_s_close, None, None, None, None, "alpaca", []),
        (received_outside_the_set, day_after, 60.0, "AZN", None, 2.1243, 57.54, last_day, "alpaca", None, None, None, None, "alpaca", ["one_source", "received_price_one_source"]),
        (with_a_right, day_after, 11.45, "931CVR013", None, 1.0, *no_price, None, None, None, None, "alpaca", []),
        (with_a_right, day_after, 0.0, "AMD", amd, 0.01, *amd_s_close, None, None, None, None, "alpaca", []),
        (in_two_parts, day_after, 10.0, "AMD", amd, 0.1, *amd_s_close, None, None, None, None, "alpaca", []),
        (in_two_parts, day_after, 0.0, "TDY", teledyne, 0.05, *teledyne_s_close, None, None, None, None, "alpaca", []),
        (counted_twice, day_after, 80.0, None, None, 0.0, *no_price, None, None, None, None, "alpaca", []),
        (at_half, day_after, 20.0, None, None, 0.0, *no_price, None, None, None, None, "alpaca", []),
        (just_inside, day_after, 141.0, None, None, 0.0, *no_price, None, None, None, None, "alpaca", []),
        (just_beyond, day_after, 142.0, None, None, 0.0, *no_price, None, None, None, None, "alpaca", []),
        (with_no_bar, day_after, 5.0, None, None, 0.0, *no_price, None, None, None, None, "alpaca", []),
        (received_starts_later, day_after, 0.0, "LATE", late, 1.0, 3.0, day_after, "massive", None, None, None, None, "manual", []),
        (for_nothing, day_after, 0.0, None, None, 0.0, *no_price, None, None, None, None, "manual", []),
        (with_a_last_bar_of_no_trade, day_after, 50.0, None, None, 0.0, *no_price, None, None, None, None, "alpaca", []),
    ])
    # The received shares' own bars are given too, at other prices: the worth reads the price the row carries.
    closes = [
        (for_cash, day_before, 50.0, 900.0), (for_cash, last_day, 53.7, 900.0),
        (for_shares, last_day, 194.92, 900.0), (for_both, last_day, 57.34, 900.0), (received_outside_the_set, last_day, 182.5, 900.0), (with_a_right, last_day, 11.98, 900.0),
        (in_two_parts, last_day, 41.0, 900.0), (counted_twice, last_day, 39.95, 900.0), (at_half, last_day, 39.95, 900.0), (just_inside, last_day, 100.0, 900.0), (just_beyond, last_day, 100.0, 900.0),
        (received_starts_later, last_day, 3.0, 900.0), (for_nothing, last_day, 3.0, 900.0),
        (with_a_last_bar_of_no_trade, day_before, 50.0, 900.0), (with_a_last_bar_of_no_trade, last_day, 99.0, 0.0),
        (amd, last_day, 1.0, 900.0), (teledyne, last_day, 1.0, 900.0), (late, last_day, 1.0, 900.0),
    ]
    daily_bars = pl.LazyFrame(closes, schema={"security": pl.String, "day": pl.Date, "close": pl.Float64, "volume": pl.Float64}, orient="row")
    worth = worth_of_each_exit_at_the_last_close(exits.reverse(), daily_bars.reverse()).sort("security", "received_ticker").collect()
    assert worth.columns == [*EXITS.columns, "last_day_with_a_bar", "last_close", "worth"]
    by_security = {security: (last, close, value) for security, last, close, value in worth.select("security", "last_day_with_a_bar", "last_close", "worth").unique().rows()}
    assert by_security[for_cash] == (last_day, 53.7, 54.2)
    assert by_security[for_shares][:2] == (last_day, 194.92) and abs(by_security[for_shares][2] - 1.7234 * 113.18) < 1e-9
    assert abs(by_security[for_both][2] - (28.0 + 0.0718 * 409.41)) < 1e-9
    every_part_of_the_two_rows_together = 10.0 + 0.1 * 113.18 + 0.05 * 409.41
    assert abs(by_security[in_two_parts][2] - every_part_of_the_two_rows_together) < 1e-9
    assert worth.filter(pl.col("security") == in_two_parts).height == 2
    assert abs(by_security[received_outside_the_set][2] - (60.0 + 2.1243 * 57.54)) < 1e-9
    one_part_with_no_price_leaves_the_whole_worth_empty = (last_day, 11.98, None)
    assert by_security[with_a_right] == one_part_with_no_price_leaves_the_whole_worth_empty
    cash_is_worth_itself_also_with_no_bar_to_set_it_against = (None, None, 5.0)
    price_of_a_later_day_is_not_counted = (last_day, 3.0, None)
    assert by_security[with_no_bar] == cash_is_worth_itself_also_with_no_bar_to_set_it_against and by_security[received_starts_later] == price_of_a_later_day_is_not_counted
    assert by_security[for_nothing] == (last_day, 3.0, 0.0)
    last_close_is_that_of_the_last_traded_bar = (day_before, 50.0, 50.0)
    assert by_security[with_a_last_bar_of_no_trade] == last_close_is_that_of_the_last_traded_bar

    tested = exits_set_against_the_price(exits.reverse(), EXITS, daily_bars.reverse())
    assert tested.collect_schema() == EXITS.columns
    assert tested.select("security", "received_ticker", "doubts").collect().rows() == [
        (just_beyond, None, ["far_from_the_last_price"]),
        (for_both, "TDY", []),
        (for_cash, None, ["one_source"]),
        (at_half, None, ["far_from_the_last_price"]),
        (just_inside, None, []),
        (received_starts_later, "LATE", ["no_price_to_set_it_against"]),
        (with_no_bar, None, ["no_price_to_set_it_against"]),
        (for_nothing, None, ["far_from_the_last_price"]),
        (with_a_last_bar_of_no_trade, None, []),
        (received_outside_the_set, "AZN", ["one_source", "received_price_one_source"]),
        (in_two_parts, "AMD", []),
        (in_two_parts, "TDY", []),
        (with_a_right, "931CVR013", ["no_price_to_set_it_against"]),
        (with_a_right, "AMD", ["no_price_to_set_it_against"]),
        (for_shares, "AMD", []),
        (counted_twice, None, ["far_from_the_last_price"]),
    ]
    assert tested.select(pl.exclude("doubts")).collect().equals(exits.select(pl.exclude("doubts")).collect().sort("security", "received_ticker"))


def stock_dividend_records(records):
    return pl.LazyFrame(records, schema={"security": pl.String, "ex_date": pl.Date, "shares_paid_per_share_held": pl.Float64}, orient="row")


def test_a_stock_dividend_is_chosen_and_set_against_the_price_as_a_split_of_one_share_and_what_was_paid_for_it():
    three_for_two, not_paid, on_a_day_with_no_bar = [f"US:{name}@2021-01-04" for name in ("HALF", "FALSE", "NOBAR")]
    friday, monday = date(2023, 4, 14), date(2023, 4, 17)
    alpaca = stock_dividend_records([(three_for_two, monday, 0.5), (not_paid, monday, 1.3), (on_a_day_with_no_bar, monday, 0.05)])
    massive = stock_dividend_records([(three_for_two, monday, 0.5), (on_a_day_with_no_bar, monday, 0.1)])
    chosen = stock_dividends_chosen_among_sources({"alpaca": alpaca, "massive": massive}, STOCK_DIVIDENDS, margin=0.001, sources_of_the_same_vendor=())
    assert chosen.collect().rows() == [
        (not_paid, monday, 1.3, None, "alpaca", ["one_source"]),
        (three_for_two, monday, 0.5, None, "alpaca", []),
        (on_a_day_with_no_bar, monday, 0.05, None, "alpaca", ["sources_differ"]),
    ]
    assert chosen.collect_schema() == STOCK_DIVIDENDS.columns
    daily_bars = pl.LazyFrame([
        (three_for_two, friday, 149.0, 150.0), (three_for_two, monday, 100.5, 101.0),
        (not_paid, friday, 92.0, 92.08), (not_paid, monday, 92.09, 92.86),
        (on_a_day_with_no_bar, friday, 10.0, 10.0),
    ], schema={"security": pl.String, "day": pl.Date, "open": pl.Float64, "close": pl.Float64}, orient="row")
    tested = stock_dividends_set_against_the_price(chosen, STOCK_DIVIDENDS, daily_bars.reverse())
    assert tested.select("security", "doubts").collect().rows() == [
        (not_paid, ["one_source", "not_seen_in_the_price"]),
        (three_for_two, []),
        (on_a_day_with_no_bar, ["sources_differ", "no_price_to_set_it_against"]),
    ]
    assert tested.collect_schema() == STOCK_DIVIDENDS.columns
    assert stock_dividends_chosen_among_sources({}, STOCK_DIVIDENDS, 0.001, ()).collect_schema() == STOCK_DIVIDENDS.columns

    by_hand = stock_dividend_records([(not_paid, monday, 0.0), (on_a_day_with_no_bar, monday, 0.1), (three_for_two, friday, 0.25)])
    with_the_hand_entered_ones = stock_dividends_with_the_hand_entered_ones(tested, by_hand, STOCK_DIVIDENDS, "manual")
    assert with_the_hand_entered_ones.collect().rows() == [
        (three_for_two, friday, 0.25, None, "manual", []),
        (three_for_two, monday, 0.5, None, "alpaca", []),
        (on_a_day_with_no_bar, monday, 0.1, None, "manual", []),
    ]
    assert with_the_hand_entered_ones.collect_schema() == STOCK_DIVIDENDS.columns


def test_a_source_of_minute_bars_gives_a_day_as_the_first_and_the_last_traded_price_of_its_session():
    full_day, half_day, saturday = date(2022, 1, 26), date(2021, 11, 26), date(2022, 1, 29)
    # Polars hands the rows to a group in no fixed order, so many minutes of many shares make it all but sure
    # that an unordered first or last minute comes out wrong somewhere.
    many_minutes_of_many_shares = [
        (f"MANY{share}", utc(2022, 1, 26, 14, 30) + timedelta(minutes=minute), full_day, 100.0 + share + minute, 200.0 + share + minute, 1.0)
        for share in range(5) for minute in reversed(range(20))
    ]
    minutes = pl.LazyFrame([
        *many_minutes_of_many_shares,
        ("SIVBQ", utc(2022, 1, 26, 14, 29), full_day, 9.0, 9.0, 100.0),
        ("SIVBQ", utc(2022, 1, 26, 20, 58), full_day, 0.44, 0.43, 25.0),
        ("SIVBQ", utc(2022, 1, 26, 14, 30), full_day, 0.53, 0.5, 100.0),
        ("SIVBQ", utc(2022, 1, 26, 14, 31), full_day, 7.0, 7.0, 0.0),
        ("SIVBQ", utc(2022, 1, 26, 20, 59), full_day, 0.42, 0.41, 50.0),
        ("SIVBQ", utc(2022, 1, 26, 15, 0), full_day, 0.5, 0.49, 10.0),
        ("SIVBQ", utc(2022, 1, 26, 21, 0), full_day, 0.99, 0.99, 10.0),
        ("SIVBQ", utc(2021, 11, 26, 17, 59), half_day, 1.0, 1.1, 5.0),
        ("SIVBQ", utc(2021, 11, 26, 18, 0), half_day, 2.0, 2.0, 5.0),
        ("NOTRADE", utc(2022, 1, 26, 15, 0), full_day, 3.0, 3.0, 0.0),
        ("AFTER", utc(2022, 1, 26, 22, 0), full_day, 4.0, 4.0, 10.0),
        ("WEEKEND", utc(2022, 1, 29, 15, 0), saturday, 5.0, 5.0, 10.0),
    ], schema={"ticker": pl.String, "start": pl.Datetime("ns", "UTC"), "day": pl.Date, "open": pl.Float64, "close": pl.Float64, "volume": pl.Float64}, orient="row")
    days = session_days_of_minute_bars(minutes, sessions_of_a_full_day_in_january_and_of_the_half_day_after_thanksgiving())
    first_open_and_last_close_of_each = [(f"MANY{share}", full_day, 100.0 + share, 219.0 + share, 20.0) for share in range(5)]
    assert days.sort("ticker", "day").collect().rows() == [*first_open_and_last_close_of_each, ("SIVBQ", half_day, 1.0, 1.1, 5.0), ("SIVBQ", full_day, 0.53, 0.41, 185.0)]


def test_a_minute_held_in_parts_gives_the_day_their_summed_volume_and_only_a_price_every_part_gives():
    full_day = date(2022, 1, 26)
    first, middle, last = utc(2022, 1, 26, 14, 30), utc(2022, 1, 26, 17, 0), utc(2022, 1, 26, 20, 59)
    minutes = pl.LazyFrame([
        ("OPENTOLD", first, full_day, 10.0, 10.1, 100.0), ("OPENTOLD", first, full_day, 10.0, 10.2, 300.0),
        ("OPENTOLD", middle, full_day, 11.0, 11.5, 5.0), ("OPENTOLD", middle, full_day, 12.0, 11.0, 7.0),
        ("OPENTOLD", last, full_day, 13.0, 14.0, 20.0), ("OPENTOLD", last, full_day, 13.5, 14.5, 30.0),
        ("CLOSETOLD", first, full_day, 10.0, 10.1, 100.0), ("CLOSETOLD", first, full_day, 10.5, 10.2, 300.0), ("CLOSETOLD", first, full_day, 10.0, 10.2, 1.0),
        ("CLOSETOLD", last, full_day, 13.0, 14.0, 20.0), ("CLOSETOLD", last, full_day, 13.5, 14.0, 30.0), ("CLOSETOLD", last, full_day, 9.0, 9.9, 0.0),
    ], schema={"ticker": pl.String, "start": pl.Datetime("ns", "UTC"), "day": pl.Date, "open": pl.Float64, "close": pl.Float64, "volume": pl.Float64}, orient="row")
    days = session_days_of_minute_bars(minutes, sessions_of_a_full_day_in_january_and_of_the_half_day_after_thanksgiving())
    assert days.sort("ticker").collect().rows() == [
        ("CLOSETOLD", full_day, None, 14.0, 451.0),
        ("OPENTOLD", full_day, 10.0, None, 462.0),
    ]


def daily_bars_of_the_set(bars):
    schema = {
        "security": pl.String, "day": pl.Date, "open": pl.Float64, "close": pl.Float64, "volume": pl.Float64, "open_source": pl.String, "close_source": pl.String, "doubts": pl.List(pl.String),
    }
    return pl.LazyFrame(bars, schema=schema, orient="row")


def traded_days_of_a_source(bars):
    return pl.LazyFrame(bars, schema={"ticker": pl.String, "day": pl.Date, "open": pl.Float64, "close": pl.Float64, "volume": pl.Float64}, orient="row")


def rows_with_no_price_yet(rows, columns_given, table):
    given = pl.LazyFrame(rows, schema={name: table.columns[name] for name in columns_given}, orient="row")
    return given.with_columns([pl.lit(None, dtype=dtype).alias(name) for name, dtype in table.columns.items() if name not in columns_given]).select(list(table.columns))


def test_what_was_received_in_a_spin_off_is_priced_at_the_open_of_the_ex_date_or_of_its_first_traded_day_within_reach():
    new_share, late_share, far_share, edge_share, quiet_share, old_share, last_share = [f"US:{name}@2022-01-24" for name in ("NEW", "LATE", "FAR", "EDGE", "QUIET", "OLD", "LAST")]
    friday, sunday, monday, tuesday, wednesday, thursday, next_friday = [date(2022, 1, day) for day in (21, 23, 24, 25, 26, 27, 28)]
    second_last_session, last_session = date(2022, 1, 31), date(2022, 2, 1)
    sessions = pl.LazyFrame({"day": [last_session, second_last_session, next_friday, thursday, wednesday, tuesday, monday, friday]}, schema={"day": pl.Date})
    spin_offs = rows_with_no_price_yet([
        (SCHW, second_last_session, "LAST", last_share, 0.5, []),
        (SCHW, monday, "NEW", new_share, 0.5, ["one_source"]),
        (SCHW, monday, "LATE", late_share, 0.5, []),
        (SCHW, monday, "FAR", far_share, 0.5, []),
        (SCHW, monday, "EDGE", edge_share, 0.5, []),
        (SCHW, monday, "QUIET", quiet_share, 0.5, []),
        (SCHW, monday, "OLD", old_share, 0.5, []),
        (SCHW, monday, "VMW", None, 0.44, []),
        (SCHW, monday, "GRAL", None, 0.1667, []),
        (SCHW, monday, "DIFF", None, 1.0, []),
        (SCHW, monday, "THNPF", None, 0.2, []),
        (SCHW, monday, "SBNY", None, 1.0, []),
        (SCHW, monday, "931CVR013", None, 1.0, []),
        (SCHW, sunday, "NEW", new_share, 0.5, []),
    ], ("security", "ex_date", "received_ticker", "received_security", "received_shares_per_share_held", "doubts"), SPIN_OFFS)
    daily_bars = daily_bars_of_the_set([
        (new_share, monday, 54.13, 60.49, 900.0, "massive", "tiingo", ["open_one_source", "close_sources_differ"]),
        (late_share, wednesday, 26.0, 26.74, 900.0, "alpaca", "massive", ["open_sources_split", "close_one_source"]),
        (late_share, thursday, 27.0, 27.0, 900.0, "massive", "massive", []),
        (far_share, next_friday, 5.0, 5.0, 900.0, "massive", "massive", []),
        (edge_share, thursday, 4.0, 4.4, 900.0, "tiingo", "massive", ["open_sources_differ"]),
        (quiet_share, monday, 70.0, 70.0, 0.0, "alpaca", "alpaca", ["open_one_source"]),
        (quiet_share, tuesday, 8.0, 8.1, 10.0, "massive", "massive", []),
        (old_share, friday, 21.0, 21.3, 900.0, "massive", "massive", []),
        (last_share, last_session, 6.0, 6.6, 900.0, "massive", "massive", []),
    ])
    ticker_of_the_set_at_a_source_is_not_read = [("NEW", monday, 1.0, 1.0, 100.0), ("FAR", monday, 5.0, 5.0, 100.0)]
    sources = {
        "massive": traded_days_of_a_source([("VMW", monday, 125.59, 134.87, 100.0), ("DIFF", monday, 10.0, 10.0, 100.0), *ticker_of_the_set_at_a_source_is_not_read]),
        "alpaca": traded_days_of_a_source([
            ("VMW", monday, 125.6, 134.9, 100.0), ("GRAL", friday, 99.0, 99.0, 100.0), ("GRAL", monday, 18.63, 17.0, 100.0), ("GRAL", tuesday, 17.0, 17.0, 100.0), ("DIFF", monday, 11.0, 11.0, 100.0),
            ("THNPF", thursday, 15.6, 15.6, 100.0), ("SBNY", monday, 70.0, 70.0, 0.0),
        ]),
        "hugging_face": traded_days_of_a_source([("THNPF", wednesday, 15.45, 15.5, 100.0), ("SBNY", tuesday, 0.41, 0.14, 500.0)]),
    }
    priced = spin_offs_with_the_price_of_what_was_received(spin_offs.reverse(), SPIN_OFFS, daily_bars.reverse(), sources, sessions, 3, 0.001, ())
    assert priced.collect_schema() == SPIN_OFFS.columns
    no_price = (None, None, None)
    assert priced.select("ex_date", "received_ticker", "received_price", "received_price_day", "received_price_source", "doubts").collect().rows() == [
        (sunday, "NEW", *no_price, []),
        (monday, "931CVR013", *no_price, []),
        (monday, "DIFF", 10.0, monday, "massive", ["received_price_sources_differ"]),
        (monday, "EDGE", 4.0, thursday, "tiingo", ["received_price_sources_differ"]),
        (monday, "FAR", *no_price, []),
        (monday, "GRAL", 18.63, monday, "alpaca", ["received_price_one_source"]),
        (monday, "LATE", 26.0, wednesday, "alpaca", ["received_price_sources_split"]),
        (monday, "NEW", 54.13, monday, "massive", ["one_source", "received_price_one_source"]),
        (monday, "OLD", *no_price, []),
        (monday, "QUIET", 8.0, tuesday, "massive", []),
        (monday, "SBNY", 0.41, tuesday, "hugging_face", ["received_price_one_source"]),
        (monday, "THNPF", 15.45, wednesday, "hugging_face", ["received_price_one_source"]),
        (monday, "VMW", 125.59, monday, "massive", []),
        (second_last_session, "LAST", 6.0, last_session, "massive", []),
    ]
    nothing_else_of_a_row_is_changed = pl.exclude("received_price", "received_price_day", "received_price_source", "doubts")
    assert priced.select(nothing_else_of_a_row_is_changed).collect().equals(spin_offs.select(nothing_else_of_a_row_is_changed).sort(SPIN_OFFS.key).collect())
    problems = count_problems(priced, SPIN_OFFS)
    assert problems.pop("rows") == 14 and problems.pop("empty value") == 14 and not any(problems.values())

    of_one_vendor = spin_offs_with_the_price_of_what_was_received(spin_offs, SPIN_OFFS, daily_bars, sources, sessions, 3, 0.001, [("massive", "alpaca")])
    assert of_one_vendor.filter(pl.col("received_ticker").is_in(["VMW", "DIFF"])).select("received_ticker", "received_price", "doubts").collect().rows() == [
        ("DIFF", 10.0, ["received_price_one_source"]), ("VMW", 125.59, ["received_price_one_source"]),
    ]
    with_no_source = spin_offs_with_the_price_of_what_was_received(spin_offs, SPIN_OFFS, daily_bars, {}, sessions, 3, 0.001, ())
    assert with_no_source.filter(pl.col("received_price").is_not_null()).select("received_ticker").collect()["received_ticker"].to_list() == ["EDGE", "LATE", "NEW", "QUIET", "LAST"]
    reaching_one_session_further = spin_offs_with_the_price_of_what_was_received(spin_offs, SPIN_OFFS, daily_bars, sources, sessions, 4, 0.001, ())
    assert reaching_one_session_further.filter(pl.col("received_ticker") == "FAR").select("received_price", "received_price_day").collect().rows() == [(5.0, next_friday)]


def test_a_day_whose_price_no_source_tells_gives_no_price_and_no_later_day_s_open_takes_its_place():
    monday, tuesday = date(2022, 1, 24), date(2022, 1, 25)
    sessions = pl.LazyFrame({"day": [tuesday, monday]}, schema={"day": pl.Date})
    spin_offs = rows_with_no_price_yet(
        [(SCHW, monday, ticker, None, 1.0, []) for ticker in ("UNTOLD", "TOLDELSEWHERE", "UNTOLDLATER")], ("security", "ex_date", "received_ticker", "received_security", "received_shares_per_share_held", "doubts"), SPIN_OFFS,
    )
    no_bar_of_the_set = daily_bars_of_the_set([])
    sources = {
        "alpaca": traded_days_of_a_source([("UNTOLD", tuesday, 5.5, 5.5, 100.0), ("TOLDELSEWHERE", monday, 6.0, 6.1, 100.0), ("UNTOLDLATER", tuesday, 7.0, 7.0, 100.0)]),
        "hugging_face": traded_days_of_a_source([("UNTOLD", monday, None, 5.0, 100.0), ("TOLDELSEWHERE", monday, None, 6.1, 100.0), ("UNTOLDLATER", tuesday, None, 7.0, 100.0)]),
    }
    priced = spin_offs_with_the_price_of_what_was_received(spin_offs, SPIN_OFFS, no_bar_of_the_set, sources, sessions, 3, 0.001, ())
    assert priced.select("received_ticker", "received_price", "received_price_day", "received_price_source", "doubts").collect().rows() == [
        ("TOLDELSEWHERE", 6.0, monday, "alpaca", ["received_price_one_source"]),
        ("UNTOLD", None, None, None, []),
        ("UNTOLDLATER", 7.0, tuesday, "alpaca", ["received_price_one_source"]),
    ]
    problems = count_problems(priced, SPIN_OFFS)
    assert problems.pop("rows") == 3 and not any(count for name, count in problems.items() if name != "empty value")


def test_what_was_received_in_an_exit_is_priced_at_the_close_of_the_security_s_last_traded_day_or_at_the_open_of_a_later_one():
    alexion, starting_later, with_no_bar, with_a_right, bank, twitter, xilinx = [f"US:{name}@2021-01-04" for name in ("ALXN", "LATER", "NOBAR", "RIGHT", "SIVB", "TWTR", "XLNX")]
    amd, late = "US:AMD@2021-01-04", "US:LATE@2022-02-14"
    thursday, friday, monday, tuesday, wednesday = [date(2022, 2, day) for day in (10, 11, 14, 15, 16)]
    sessions = pl.LazyFrame({"day": [date(2022, 2, 17), wednesday, tuesday, monday, friday, thursday]}, schema={"day": pl.Date})
    exits = rows_with_no_price_yet([
        (xilinx, monday, 0.0, "AMD", amd, 1.7234, []),
        (alexion, monday, 60.0, "AZN", None, 2.1243, ["one_source"]),
        (bank, friday, 0.0, "SIVBQ", None, 1.0, []),
        (starting_later, monday, 0.0, "LATE", late, 1.0, []),
        (twitter, monday, 54.2, None, None, 0.0, ["one_source"]),
        (with_no_bar, monday, 0.0, "AMD", amd, 0.5, []),
        (with_a_right, monday, 11.45, "931CVR013", None, 1.0, []),
        (with_a_right, monday, 0.0, "AMD", amd, 0.01, []),
    ], ("security", "effective_date", "cash_per_share", "received_ticker", "received_security", "received_shares_per_share_held", "doubts"), EXITS)
    traded, from_massive = 900.0, ("massive", "massive", [])
    daily_bars = daily_bars_of_the_set([
        (xilinx, thursday, 190.0, 191.0, traded, *from_massive), (xilinx, friday, 193.0, 194.92, traded, *from_massive), (xilinx, monday, 194.92, 194.92, 0.0, *from_massive),
        (alexion, friday, 182.0, 182.5, traded, *from_massive), (bank, friday, 100.0, 106.04, traded, *from_massive), (starting_later, friday, 3.0, 3.0, traded, *from_massive),
        (twitter, friday, 53.0, 53.7, traded, *from_massive), (with_a_right, friday, 12.0, 11.98, traded, *from_massive),
        (amd, thursday, 125.0, 125.0, traded, *from_massive), (amd, friday, 120.0, 113.18, traded, "massive", "tiingo", ["close_one_source", "open_sources_differ"]),
        (amd, monday, 114.0, 114.27, traded, *from_massive),
        (late, monday, 3.0, 3.3, traded, "alpaca", "tiingo", ["close_sources_split"]),
    ])
    sources = {
        "alpaca": traded_days_of_a_source([("AZN", friday, 57.27, 57.54, 100.0), ("AZN", monday, 58.0, 58.0, 100.0)]),
        "hugging_face": traded_days_of_a_source([("SIVBQ", tuesday, 0.53, 0.41, 100.0), ("SIVBQ", wednesday, 0.4, 0.4, 100.0)]),
    }
    priced = exits_with_the_price_of_what_was_received(exits.reverse(), EXITS, daily_bars.reverse(), sources, sessions, 3, 0.001, ())
    assert priced.collect_schema() == EXITS.columns
    no_price = (None, None, None)
    assert priced.select("security", "received_ticker", "received_price", "received_price_day", "received_price_source", "doubts").collect().rows() == [
        (alexion, "AZN", 57.54, friday, "alpaca", ["one_source", "received_price_one_source"]),
        (starting_later, "LATE", 3.0, monday, "alpaca", []),
        (with_no_bar, "AMD", *no_price, []),
        (with_a_right, "931CVR013", *no_price, []),
        (with_a_right, "AMD", 113.18, friday, "tiingo", ["received_price_one_source"]),
        (bank, "SIVBQ", 0.53, tuesday, "hugging_face", ["received_price_one_source"]),
        (twitter, None, *no_price, ["one_source"]),
        (xilinx, "AMD", 113.18, friday, "tiingo", ["received_price_one_source"]),
    ]
    nothing_else_of_a_row_is_changed = pl.exclude("received_price", "received_price_day", "received_price_source", "doubts")
    assert priced.select(nothing_else_of_a_row_is_changed).collect().equals(exits.select(nothing_else_of_a_row_is_changed).sort(EXITS.key).collect())

    tested = exits_set_against_the_price(priced, EXITS, daily_bars)
    assert tested.select("security", "received_ticker", "doubts").collect().rows() == [
        (alexion, "AZN", ["one_source", "received_price_one_source"]),
        (starting_later, "LATE", ["no_price_to_set_it_against"]),
        (with_no_bar, "AMD", ["no_price_to_set_it_against"]),
        (with_a_right, "931CVR013", ["no_price_to_set_it_against"]),
        (with_a_right, "AMD", ["received_price_one_source", "no_price_to_set_it_against"]),
        (bank, "SIVBQ", ["received_price_one_source", "no_price_to_set_it_against"]),
        (twitter, None, ["one_source"]),
        (xilinx, "AMD", ["received_price_one_source"]),
    ]


IBM, KYNDRYL, TWITTER, SANDISK, SPY = [f"US:{name}@2021-01-04" for name in ("IBM", "KD", "TWTR", "SNDK", "SPY")]


def market_days_of_november_2021():
    every_day = [date(2021, 11, number) for number in range(1, 31)]
    return [day for day in every_day if day.weekday() < 5 and day != date(2021, 11, 25)]


def sessions_of_november_2021():
    return pl.LazyFrame({"day": market_days_of_november_2021()})


def stays_with_securities(*rows):
    return pl.LazyFrame(list(rows), schema={"ticker": pl.String, "first_day": pl.Date, "last_day": pl.Date, "security": pl.String}, orient="row")


def member_days(*rows):
    return pl.LazyFrame(list(rows), schema={"security": pl.String, "day": pl.Date, "in_the_index": pl.Int8}, orient="row")


def test_a_source_s_member_days_run_from_the_first_day_it_states_to_its_last_and_a_security_it_states_nothing_for_is_out():
    history = stays_with_securities(
        ("IBM", date(1962, 6, 30), None, IBM), ("KD", date(2021, 11, 4), date(2021, 11, 4), KYNDRYL), ("TWTR", date(2018, 6, 7), date(2021, 11, 10), TWITTER),
        ("KD", date(2021, 11, 4), date(2021, 11, 4), KYNDRYL),
    )
    securities = pl.LazyFrame({"security": [IBM, KYNDRYL, TWITTER, SPY]})
    days = member_days_of_a_source(history.reverse(), securities, sessions_of_november_2021()).collect()
    every_market_day = market_days_of_november_2021()
    assert days.columns == ["security", "day", "in_the_index"] and days.schema["in_the_index"] == pl.Int8
    assert days.height == 4 * len(every_market_day)
    in_the_index = days.filter(pl.col("in_the_index") == 1)
    assert sorted(in_the_index.filter(pl.col("security") == IBM)["day"].to_list()) == every_market_day
    assert in_the_index.filter(pl.col("security") == KYNDRYL)["day"].to_list() == [date(2021, 11, 4)]
    assert sorted(in_the_index.filter(pl.col("security") == TWITTER)["day"].to_list()) == [day for day in every_market_day if day <= date(2021, 11, 10)]
    assert in_the_index.filter(pl.col("security") == SPY).height == 0
    fund_s_holdings_of_one_week = stays_with_securities(("IBM", date(2021, 11, 15), date(2021, 11, 19), IBM), ("GONE", date(2021, 11, 10), date(2021, 11, 22), None))
    days_of_the_fund = member_days_of_a_source(fund_s_holdings_of_one_week, securities, sessions_of_november_2021()).collect()
    assert sorted(set(days_of_the_fund["day"].to_list())) == [date(2021, 11, number) for number in (15, 16, 17, 18, 19)]
    assert days_of_the_fund.filter(pl.col("in_the_index") == 1)["security"].unique().to_list() == [IBM]
    assert days_of_the_fund.filter(pl.col("security") == KYNDRYL)["in_the_index"].to_list() == [0] * 5


def test_a_member_day_is_what_most_vendors_agree_on_and_a_day_a_source_gives_as_in_and_the_choice_leaves_out_is_handed_back():
    by_source = {
        "history": member_days((KYNDRYL, date(2021, 11, 4), 1), (TWITTER, date(2021, 11, 11), 0), (IBM, date(2021, 11, 30), 1), (SANDISK, date(2021, 11, 12), 1)),
        "holdings": member_days((KYNDRYL, date(2021, 11, 4), 1), (TWITTER, date(2021, 11, 11), 1)),
        "manual": member_days((KYNDRYL, date(2021, 11, 4), 1), (TWITTER, date(2021, 11, 11), 0), (SANDISK, date(2021, 11, 12), 0)),
    }
    chosen = member_days_chosen_among_sources(by_source, MEMBER_DAYS, []).collect()
    assert chosen.rows() == [
        (IBM, date(2021, 11, 30), 1, "history", ["one_source"]),
        (KYNDRYL, date(2021, 11, 4), 1, "history", []),
        (SANDISK, date(2021, 11, 12), 1, "history", ["sources_differ"]),
        (TWITTER, date(2021, 11, 11), 0, "history", []),
    ]
    assert member_days_a_source_states_and_the_choice_leaves_out(by_source, chosen.lazy()).collect().rows() == [("holdings", TWITTER, date(2021, 11, 11))]
    two_of_one_vendor_count_once = member_days_chosen_among_sources(by_source, MEMBER_DAYS, [("history", "manual")]).collect()
    assert two_of_one_vendor_count_once.filter(pl.col("security") == TWITTER).rows() == [(TWITTER, date(2021, 11, 11), 0, "history", ["sources_differ"])]
    assert member_days_chosen_among_sources({}, MEMBER_DAYS, []).collect().schema == MEMBER_DAYS.columns
    neither_in_nor_out_with_the_doubts_of_a_choice = member_days((IBM, date(2021, 11, 1), 2)).with_columns(
        pl.lit("history").alias("source"), pl.lit(["one_source", "sources_differ", "sources_split"]).alias("doubts"),
    )
    assert count_problems(neither_in_nor_out_with_the_doubts_of_a_choice, MEMBER_DAYS) == {
        "rows": 1, "same security and day twice": 0, "empty value": 0, "in the index neither 1 nor 0": 1, "doubt with no meaning stated": 0,
    }


def test_market_days_in_a_row_make_one_stay_and_a_stay_that_holds_a_day_outside_the_set_leaves_that_end_empty():
    set_begins, set_ends = date(2021, 11, 2), date(2021, 11, 29)
    every_market_day = market_days_of_november_2021()
    days_in = {
        IBM: every_market_day,
        TWITTER: [day for day in every_market_day if day <= date(2021, 11, 10)],
        KYNDRYL: [date(2021, 11, 4)],
        SANDISK: [date(2021, 11, 4)] + [day for day in every_market_day if day >= date(2021, 11, 18)],
        "US:HOLIDAY@2021-01-04": [date(2021, 11, 24), date(2021, 11, 26)],
        "US:ONEDAYOUT@2021-01-04": [date(2021, 11, 8), date(2021, 11, 9), date(2021, 11, 10), date(2021, 11, 12), date(2021, 11, 15)],
        "US:EDGES@2021-01-04": [day for day in every_market_day if set_begins <= day <= set_ends],
        "US:BEFORE@2021-01-04": [date(2021, 11, 1)],
        "US:AFTER@2021-01-04": [date(2021, 11, 30)],
    }
    doubted = {(SANDISK, date(2021, 11, 19)): ["one_source"], (SANDISK, date(2021, 11, 22)): ["sources_differ", "one_source"], (KYNDRYL, date(2021, 11, 4)): ["one_source"]}
    sources_in_no_order_of_their_names = ["manual", "witness", "fund", "history", "census", "board"]
    first_days_of_twitter = [date(2021, 11, number) for number in (1, 2, 3, 4, 5, 8)]
    sources = {(SANDISK, date(2021, 11, 22)): "manual", **{(TWITTER, day): source for day, source in zip(first_days_of_twitter, sources_in_no_order_of_their_names)}}
    rows = [
        (security, day, int(day in days_in.get(security, [])), sources.get((security, day), "history"), doubted.get((security, day), []))
        for security in [*days_in, SPY] for day in every_market_day
    ]
    chosen = pl.DataFrame(rows, schema=MEMBER_DAYS.columns, orient="row").sample(fraction=1.0, shuffle=True, seed=7).lazy()
    sessions_newest_first = sessions_of_november_2021().reverse()
    stays = stays_from_member_days(chosen, INDEX_MEMBERSHIP, sessions_newest_first, set_begins, set_ends).collect()
    assert stays.schema == INDEX_MEMBERSHIP.columns
    assert stays.select("security", "first_day", "last_day", "source", "doubts").rows() == [
        ("US:EDGES@2021-01-04", set_begins, set_ends, "history", []),
        ("US:HOLIDAY@2021-01-04", date(2021, 11, 24), date(2021, 11, 26), "history", []),
        (IBM, None, None, "history", []),
        (KYNDRYL, date(2021, 11, 4), date(2021, 11, 4), "history", ["one_source"]),
        ("US:ONEDAYOUT@2021-01-04", date(2021, 11, 8), date(2021, 11, 10), "history", []),
        ("US:ONEDAYOUT@2021-01-04", date(2021, 11, 12), date(2021, 11, 15), "history", []),
        (SANDISK, date(2021, 11, 4), date(2021, 11, 4), "history", []),
        (SANDISK, date(2021, 11, 18), None, "history, manual", ["one_source", "sources_differ"]),
        (TWITTER, None, date(2021, 11, 10), ", ".join(sources_in_no_order_of_their_names), []),
    ]
    assert stays["first_day_known_at"].null_count() == stays["last_day_known_at"].null_count() == stays.height
    assert count_problems(stays.lazy(), INDEX_MEMBERSHIP) == {
        "rows": 9, "same security and first_day twice": 0, "empty value": 0, "last day before first day": 0, "a stay that begins before the stay before it ends": 0,
        "doubt with no meaning stated": 0,
    }


def test_a_finished_stay_may_lack_its_days_and_known_times_but_not_its_source_and_stays_of_one_security_that_overlap_are_counted():
    stays = pl.LazyFrame([
        ("US:A@2021-01-04", None, date(2021, 11, 10), None, None, "history", []),
        ("US:A@2021-01-04", date(2021, 11, 8), None, None, None, "history", []),
        ("US:B@2021-01-04", date(2021, 11, 18), None, None, None, "history", ["one_source"]),
        ("US:B@2021-01-04", date(2021, 11, 4), date(2021, 11, 4), None, None, "history", []),
        ("US:C@2021-01-04", date(2021, 11, 10), date(2021, 11, 5), None, None, "history", []),
        ("US:D@2021-01-04", date(2021, 11, 4), None, None, None, None, []),
        ("US:E@2021-01-04", date(2021, 11, 4), None, None, None, "history", ["not_seen_in_the_price"]),
        ("US:F@2021-01-04", date(2021, 11, 18), date(2021, 11, 19), None, None, "history", []),
        ("US:F@2021-01-04", None, None, None, None, "history", []),
        ("US:G@2021-01-04", date(2021, 11, 10), None, None, None, "history", []),
        ("US:G@2021-01-04", date(2021, 11, 1), date(2021, 11, 10), None, None, "history", []),
    ], schema=INDEX_MEMBERSHIP.columns, orient="row")
    stay_after_an_open_one_and_one_that_begins_on_the_day_the_one_before_ends = 2
    assert count_problems(stays, INDEX_MEMBERSHIP) == {
        "rows": 11, "same security and first_day twice": 0, "empty value": 1, "last day before first day": 1,
        "a stay that begins before the stay before it ends": 1 + stay_after_an_open_one_and_one_that_begins_on_the_day_the_one_before_ends, "doubt with no meaning stated": 1,
    }

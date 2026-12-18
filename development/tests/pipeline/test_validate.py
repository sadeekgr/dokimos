from datetime import date, datetime, timedelta, timezone

import polars as pl

from pipeline.shared.market.bar_tables import DAILY_BARS
from pipeline.validate.market.bar_checks import (
    largest_moves_with_no_corporate_action, late_opens_and_closes_by_year_and_exchange, longest_runs_of_an_unchanged_close, rows_out_of_the_order_of_their_key,
)
from pipeline.validate.market.corporate_action_checks import (
    days_a_witness_shows_cash_and_the_set_has_no_dividend, dividends_a_witness_shows_nothing_for, dividends_in_another_currency_than_their_security,
)
from pipeline.validate.market.daily_bars_against_the_minute_bars import (
    minute_volume_against_daily_volume, official_prices_against_the_minute_of_their_known_time, trades_toward_the_close,
)
from pipeline.validate.market.known_cases import (
    RESULTS, KnownCase, known_cases_against_the_rows, known_cases_found_in_any_piece, known_cases_of_a_table_not_built, what_a_case_names_that_its_table_lacks,
)
from pipeline.validate.market.membership_checks import member_days_with_no_daily_bar
from pipeline.validate.market.minute_bar_checks import agreement_of_each_price_with_a_witness, largest_gaps_from_a_witness, minute_bars_against_a_witness
from pipeline.validate.market.session_checks import securities_and_shares_of_each_minute, sessions_against_the_trading
from pipeline.validate.market.source_checks import daily_values_by_year_and_source, doubts_by_year
from pipeline.validate.market.total_return_checks import total_return_against_a_witness, total_return_of_an_adjusted_series, total_return_of_each_day

IBM, TWITTER, MILLROSE, XILINX, GHOST = [f"US:{name}@2021-01-04" for name in ("IBM", "TWTR", "MRP", "XLNX", "GHOST")]


def market_days_of_november_2021():
    every_day = [date(2021, 11, number) for number in range(1, 31)]
    return [day for day in every_day if day.weekday() < 5 and day != date(2021, 11, 25)]


def daily_closes(*rows):
    return pl.DataFrame(list(rows), schema={"security": pl.String, "day": pl.Date, "close": pl.Float64}, orient="row")


def stays(*rows):
    return pl.LazyFrame(list(rows), schema={"security": pl.String, "first_day": pl.Date, "last_day": pl.Date}, orient="row")


def test_a_member_day_with_no_daily_bar_is_named_with_its_reason_and_one_between_two_bars_has_none():
    days = market_days_of_november_2021()
    bars = daily_closes(
        *[(IBM, day, 140.0) for day in days],
        *[(TWITTER, day, 50.0) for day in days if day <= date(2021, 11, 5)],
        *[(MILLROSE, day, 23.0) for day in days if day >= date(2021, 11, 10)],
        *[(XILINX, day, 200.0) for day in days if day <= date(2021, 11, 26) and day != date(2021, 11, 16)],
    ).sample(fraction=1.0, shuffle=True, seed=3).lazy()
    membership = stays(
        (IBM, None, None), (TWITTER, None, date(2021, 11, 10)), (MILLROSE, date(2021, 11, 3), date(2021, 11, 12)), (XILINX, None, None), (GHOST, date(2021, 11, 15), date(2021, 11, 15)),
    )
    exits = pl.LazyFrame({"security": [TWITTER, TWITTER]})
    missing = member_days_with_no_daily_bar(membership, bars, pl.LazyFrame({"day": days}), exits).collect()
    assert missing.rows() == [
        (GHOST, date(2021, 11, 15), "the security has no daily bar"),
        (MILLROSE, date(2021, 11, 3), "before its first daily bar"),
        (MILLROSE, date(2021, 11, 4), "before its first daily bar"),
        (MILLROSE, date(2021, 11, 5), "before its first daily bar"),
        (MILLROSE, date(2021, 11, 8), "before its first daily bar"),
        (MILLROSE, date(2021, 11, 9), "before its first daily bar"),
        (TWITTER, date(2021, 11, 8), "after its last daily bar, with an exit"),
        (TWITTER, date(2021, 11, 9), "after its last daily bar, with an exit"),
        (TWITTER, date(2021, 11, 10), "after its last daily bar, with an exit"),
        (XILINX, date(2021, 11, 16), "between two of its daily bars"),
        (XILINX, date(2021, 11, 29), "after its last daily bar, with no exit"),
        (XILINX, date(2021, 11, 30), "after its last daily bar, with no exit"),
    ]


def test_rows_out_of_the_order_of_their_key_are_handed_back_and_an_empty_day_comes_first():
    in_order = stays((IBM, None, None), (IBM, date(2021, 11, 18), None), (TWITTER, None, date(2021, 11, 10)), (XILINX, date(2021, 11, 4), None))
    assert rows_out_of_the_order_of_their_key(in_order, ("security", "first_day")).collect().height == 0
    two_swapped = stays((IBM, date(2021, 11, 18), None), (IBM, None, None), (TWITTER, None, date(2021, 11, 10)), (XILINX, date(2021, 11, 4), None))
    assert rows_out_of_the_order_of_their_key(two_swapped, ("security", "first_day")).collect().rows() == [(IBM, None), (IBM, date(2021, 11, 18))]


def test_the_largest_moves_from_one_close_to_the_next_are_listed_and_a_day_of_a_corporate_action_is_left_out():
    bars = daily_closes(
        (IBM, date(2021, 11, 1), 120.0), (IBM, date(2021, 11, 2), 120.6), (IBM, date(2021, 11, 3), 60.0), (IBM, date(2021, 11, 4), 61.0),
        (TWITTER, date(2021, 11, 1), 50.0), (TWITTER, date(2021, 11, 2), 100.0), (TWITTER, date(2021, 11, 3), 99.0),
        (XILINX, date(2021, 11, 1), 200.0), (XILINX, date(2021, 11, 2), 50.0), (XILINX, date(2021, 11, 3), 52.0),
    ).reverse().lazy()
    split_of_ibm = pl.LazyFrame({"security": [IBM], "day": [date(2021, 11, 3)]})
    moves = largest_moves_with_no_corporate_action(bars, split_of_ibm, 3).collect()
    assert moves.select("security", "day", "close_before", "close").rows() == [
        (XILINX, date(2021, 11, 2), 200.0, 50.0), (TWITTER, date(2021, 11, 2), 50.0, 100.0), (XILINX, date(2021, 11, 3), 50.0, 52.0),
    ]
    assert round(moves["move"][0], 4) == round(-2 * moves["move"][1], 4)


def test_the_longest_runs_of_an_unchanged_close_are_listed_with_their_days():
    days = market_days_of_november_2021()
    bars = daily_closes(
        *[(IBM, day, 140.0 + number) for number, day in enumerate(days)],
        *[(XILINX, day, 70.0) for day in days[:5]], (XILINX, days[5], 71.0), *[(XILINX, day, 70.0) for day in days[6:9]],
        (TWITTER, days[0], 50.0), (TWITTER, days[1], 50.0),
    ).sample(fraction=1.0, shuffle=True, seed=5).lazy()
    assert longest_runs_of_an_unchanged_close(bars, 2).collect().rows() == [(XILINX, 70.0, 5, days[0], days[4]), (XILINX, 70.0, 3, days[6], days[8])]


def utc(day, hour, minute):
    return datetime(2021, 11, day, hour, minute, tzinfo=timezone.utc)


def test_the_part_of_opens_and_closes_that_show_up_late_is_counted_by_year_and_exchange_and_one_not_found_apart():
    bars = pl.LazyFrame([
        (IBM, date(2021, 11, 1), utc(1, 13, 30), utc(1, 20, 0), utc(1, 13, 31), utc(1, 20, 1)),
        (IBM, date(2021, 11, 2), utc(2, 13, 30), utc(2, 20, 0), utc(2, 13, 31), utc(2, 20, 4)),
        (IBM, date(2021, 11, 3), utc(3, 13, 30), utc(3, 20, 0), utc(3, 13, 35), None),
        (XILINX, date(2021, 11, 1), utc(1, 13, 30), utc(1, 20, 0), None, utc(1, 20, 1)),
        (IBM, date(2022, 1, 3), datetime(2022, 1, 3, 14, 30, tzinfo=timezone.utc), datetime(2022, 1, 3, 21, 0, tzinfo=timezone.utc), datetime(2022, 1, 3, 14, 31, tzinfo=timezone.utc), datetime(2022, 1, 3, 21, 3, tzinfo=timezone.utc)),
    ], schema={"security": pl.String, "day": pl.Date, "start": pl.Datetime("ns", "UTC"), "end": pl.Datetime("ns", "UTC"), "open_known_at": pl.Datetime("ns", "UTC"), "close_known_at": pl.Datetime("ns", "UTC")}, orient="row")
    exchanges = pl.LazyFrame({"security": [IBM, XILINX], "exchange": ["XNYS", "XNAS"]})
    assert late_opens_and_closes_by_year_and_exchange(bars, exchanges).collect().rows() == [
        (2021, "XNAS", 1, None, 0.0, 1, 0),
        (2021, "XNYS", 3, 1 / 3, 0.5, 0, 1),
        (2022, "XNYS", 1, 0.0, 1.0, 0, 0),
    ]


def test_each_daily_value_is_counted_by_year_and_source_and_each_doubt_by_year():
    bars = pl.LazyFrame([
        (IBM, date(2021, 12, 31), "tiingo", "massive", ["close_one_source"]),
        (IBM, date(2022, 1, 3), "tiingo", "tiingo", []),
        (XILINX, date(2022, 1, 3), "alpaca", "tiingo", ["close_one_source", "open_sources_differ"]),
        (TWITTER, date(2022, 1, 3), "alpaca", "alpaca", None),
    ], schema={"security": pl.String, "day": pl.Date, "open_source": pl.String, "close_source": pl.String, "doubts": pl.List(pl.String)}, orient="row")
    assert daily_values_by_year_and_source(bars, ["open", "close"]).collect().rows() == [
        (2021, "close", "massive", 1), (2021, "open", "tiingo", 1), (2022, "close", "alpaca", 1), (2022, "close", "tiingo", 2), (2022, "open", "alpaca", 2), (2022, "open", "tiingo", 1),
    ]
    assert doubts_by_year(bars, "day").collect().rows() == [(2021, "close_one_source", 1), (2022, "close_one_source", 1), (2022, "open_sources_differ", 1)]
    assert doubts_by_year(bars).collect().rows() == [(None, "close_one_source", 2), (None, "open_sources_differ", 1)]


def test_a_step_of_the_witness_with_no_dividend_and_a_dividend_it_shows_nothing_for_are_handed_back_the_largest_first():
    shown = pl.LazyFrame([
        (IBM, date(2021, 11, 9), 1.64), (IBM, date(2021, 11, 10), 0.0001), (IBM, date(2021, 11, 11), 0.5), (IBM, date(2021, 11, 12), -2.5),
        (XILINX, date(2021, 11, 9), 2.0), (XILINX, date(2021, 11, 10), 0.01),
    ], schema={"security": pl.String, "ex_date": pl.Date, "cash_per_share": pl.Float64}, orient="row")
    dividends = pl.LazyFrame([(IBM, date(2021, 11, 9), 1.64), (XILINX, date(2021, 11, 10), 0.4), (TWITTER, date(2021, 11, 9), 0.1)], schema={"security": pl.String, "ex_date": pl.Date, "cash_per_share": pl.Float64}, orient="row")
    bars = daily_closes(
        (IBM, date(2021, 11, 8), 100.0), (IBM, date(2021, 11, 9), 100.0), (IBM, date(2021, 11, 10), 100.0), (IBM, date(2021, 11, 11), 125.0), (IBM, date(2021, 11, 12), 126.0),
        (XILINX, date(2021, 11, 8), 200.0), (XILINX, date(2021, 11, 9), 200.0), (XILINX, date(2021, 11, 10), 200.0),
    ).reverse().lazy()
    steps = days_a_witness_shows_cash_and_the_set_has_no_dividend(shown, dividends, bars).collect()
    step_up_weighs_as_much_as_a_step_down = (IBM, date(2021, 11, 12), -2.5)
    assert steps.select("security", "ex_date", "cash_the_witness_shows").rows() == [
        step_up_weighs_as_much_as_a_step_down, (XILINX, date(2021, 11, 9), 2.0), (IBM, date(2021, 11, 11), 0.5), (IBM, date(2021, 11, 10), 0.0001),
    ]
    part_is_of_the_close_before = [-0.02, 0.01, 0.005, 0.000001]
    assert steps["part_of_the_price"].to_list() == part_is_of_the_close_before
    assert dividends_a_witness_shows_nothing_for(shown, dividends).collect().rows() == [(XILINX, date(2021, 11, 10), 0.4, 0.01)]


DISNEY, COCA_COLA, EXXON = "US:DIS@2021-01-04", "US:KO@2021-01-04", "US:XOM@2021-01-04"
TENTH_OF_MARCH_2021 = date(2021, 3, 10)


def at(hour, minute):
    return datetime(2021, 3, 10, hour + 5, minute, tzinfo=timezone.utc)


def disney_s_closing_minutes_of_10_march_2021_and_two_other_days():
    minute_bars = pl.DataFrame([
        (DISNEY, at(9, 30), 197.31, 197.50, 197.20, 197.40, 300000.0),
        (DISNEY, at(15, 59), 195.24, 195.27, 194.99, 195.05, 74225.0),
        (DISNEY, at(16, 0), 194.96, 195.25, 194.96, 195.25, 1024.0),
        (DISNEY, at(16, 2), 195.03, 195.04, 195.03, 195.04, 403.0),
        (DISNEY, at(16, 3), 195.25, 195.25, 195.25, 195.25, 228.0),
        (DISNEY, at(16, 4), 195.06, 195.06, 194.83, 195.06, 1931072.0),
        (DISNEY, at(16, 6), 195.10, 195.12, 195.08, 195.12, 500.0),
        (DISNEY, at(16, 11), 195.14, 195.16, 195.13, 195.15, 200.0),
        (DISNEY, at(16, 12), 195.18, 195.20, 195.18, 195.20, 300.0),
        (COCA_COLA, at(9, 30), 51.90, 51.95, 51.80, 51.85, 100.0),
        (COCA_COLA, at(16, 30), 52.40, 52.50, 52.40, 52.50, 50.0),
        (EXXON, at(16, 0), 59.00, 59.20, 58.90, 59.10, 2000.0),
        (EXXON, at(16, 1), 59.25, 59.25, 59.25, 59.25, 100.0),
        (EXXON, at(16, 5), 59.30, 59.30, 59.30, 59.30, 100.0),
    ], schema={"security": pl.String, "start": pl.Datetime("ns", "UTC"), "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64, "volume": pl.Float64}, orient="row")
    daily_bars = pl.DataFrame([
        (DISNEY, TENTH_OF_MARCH_2021, at(9, 30), at(16, 0), 197.31, 195.06, 14079418.0, at(9, 31), at(16, 5)),
        (COCA_COLA, TENTH_OF_MARCH_2021, at(9, 30), at(16, 0), 52.00, 52.50, 1000.0, at(9, 31), None),
        (EXXON, TENTH_OF_MARCH_2021, at(9, 30), at(16, 0), 58.50, 59.10, 4000.0, at(9, 35), at(16, 1)),
        (GHOST, TENTH_OF_MARCH_2021, at(9, 30), at(16, 0), 10.00, 10.00, 500.0, None, None),
    ], schema={
        "security": pl.String, "day": pl.Date, "start": pl.Datetime("ns", "UTC"), "end": pl.Datetime("ns", "UTC"), "open": pl.Float64, "close": pl.Float64, "volume": pl.Float64,
        "open_known_at": pl.Datetime("ns", "UTC"), "close_known_at": pl.Datetime("ns", "UTC"),
    }, orient="row")
    return minute_bars.sample(fraction=1.0, shuffle=True, seed=11).lazy(), daily_bars.reverse().lazy()


def test_each_official_open_and_close_is_set_against_the_minute_its_known_time_names():
    minute_bars, daily_bars = disney_s_closing_minutes_of_10_march_2021_and_two_other_days()
    places = official_prices_against_the_minute_of_their_known_time(daily_bars, minute_bars).collect()
    assert places.select("security", "value", "place", "distance").rows() == [
        (DISNEY, "close", "inside its minute", 0.0),
        (DISNEY, "open", "inside its minute", 0.0),
        (GHOST, "close", "no known time", None),
        (GHOST, "open", "no known time", None),
        (COCA_COLA, "close", "no known time", None),
        (COCA_COLA, "open", "outside its minute", (52.00 - 51.95) / 52.00),
        (EXXON, "close", "inside its minute", 0.0),
        (EXXON, "open", "no bar in its minute", None),
    ]


def test_a_trade_toward_the_close_decided_before_it_is_known_wins_and_one_decided_when_it_is_known_does_not():
    minute_bars, daily_bars = disney_s_closing_minutes_of_10_march_2021_and_two_other_days()
    when_it_is_known = trades_toward_the_close(daily_bars, minute_bars, pl.col("close_known_at"), 10).collect()
    last_price_seen_is_the_close_so_there_is_nothing_to_trade_toward = [(DISNEY, TENTH_OF_MARCH_2021, 195.06, 195.20, 0.0), (EXXON, TENTH_OF_MARCH_2021, 59.10, 59.30, 0.0)]
    assert when_it_is_known.rows() == last_price_seen_is_the_close_so_there_is_nothing_to_trade_toward
    at_the_end_of_the_minute_that_starts_at_the_close = trades_toward_the_close(daily_bars, minute_bars, pl.col("end").dt.offset_by("1m"), 10).collect()
    sold_at_the_close_of_16_00_toward_195_06_and_bought_back_at_the_close_of_16_06 = -(195.12 / 195.25 - 1)
    assert at_the_end_of_the_minute_that_starts_at_the_close.rows() == [
        (DISNEY, TENTH_OF_MARCH_2021, 195.25, 195.12, sold_at_the_close_of_16_00_toward_195_06_and_bought_back_at_the_close_of_16_06),
        (EXXON, TENTH_OF_MARCH_2021, 59.10, 59.30, 0.0),
    ]


def test_the_minute_bars_volume_is_counted_from_the_session_s_start_to_the_end_of_the_minute_the_close_shows_up_in():
    minute_bars, daily_bars = disney_s_closing_minutes_of_10_march_2021_and_two_other_days()
    disney_s_minutes_to_16_04 = 300000.0 + 74225.0 + 1024.0 + 403.0 + 228.0 + 1931072.0
    assert minute_volume_against_daily_volume(daily_bars, minute_bars).collect().rows() == [
        (DISNEY, TENTH_OF_MARCH_2021, disney_s_minutes_to_16_04, 14079418.0, disney_s_minutes_to_16_04 / 14079418.0),
        (GHOST, TENTH_OF_MARCH_2021, 0.0, 500.0, 0.0),
        (COCA_COLA, TENTH_OF_MARCH_2021, 100.0, 1000.0, 0.1),
        (EXXON, TENTH_OF_MARCH_2021, 2000.0, 4000.0, 0.5),
    ]


def rows_of_a_small_table():
    columns = {
        "security": pl.String, "day": pl.Date, "start": pl.Datetime("ns", "UTC"), "first_day": pl.Date, "high": pl.Float64, "volume": pl.Float64,
        "known_at": pl.Datetime("ns", "UTC"), "source": pl.String, "doubts": pl.List(pl.String),
    }
    known_at = datetime(2021, 3, 1, 21, 5, tzinfo=timezone.utc)
    rows = [
        (IBM, date(2021, 3, 1), None, None, 719.0, 1000.0, known_at, "tiingo", ["one_source", "volume_sources_differ"]),
        (IBM, date(2021, 3, 2), None, None, 718.99999896, None, None, "tradingview", []),
        (IBM, date(2021, 3, 3), None, None, 700.0, 1.0, None, "alpaca", []),
        (IBM, date(2021, 3, 3), None, None, 700.0, 1.0, None, "alpaca", []),
        (TWITTER, None, datetime(2021, 3, 1, 20, 59, tzinfo=timezone.utc), None, 50.0, 7.0, None, "alpaca", []),
        (MILLROSE, None, None, None, 30.0, None, None, "manual", []),
        (MILLROSE, None, None, date(2025, 1, 21), 31.0, None, None, "manual", []),
    ] + [(GHOST, date(2021, 3, 1) + timedelta(days=number), None, None, 1.0, 1.0, None, "alpaca", []) for number in range(12)]
    return pl.LazyFrame(rows, schema=columns, orient="row").reverse()


def test_a_known_case_is_met_as_stated_or_within_its_column_s_margin_and_a_list_holds_the_value_it_names():
    on = {day: {"security": IBM, "day": date(2021, 3, day)} for day in (1, 2, 3, 4)}
    cases = {
        0: KnownCase("t", on[1], "high", 719.0, "equal"), 1: KnownCase("t", on[2], "high", 719.0, "float noise"), 2: KnownCase("t", on[1], "high", 720.0, "beyond the margin"),
        3: KnownCase("t", on[1], "volume", 1000, "a whole number"), 4: KnownCase("t", on[2], "volume", None, "empty"), 5: KnownCase("t", on[1], "volume", None, "not empty"),
        6: KnownCase("t", on[1], "source", "tiingo", "text"), 7: KnownCase("t", on[2], "source", "tiingo", "other text"),
        8: KnownCase("t", on[1], "doubts", "one_source", "held"), 9: KnownCase("t", on[1], "doubts", "sources_differ", "not held"),
        10: KnownCase("t", on[1], "known_at", datetime(2021, 3, 1, 21, 5, tzinfo=timezone.utc), "a time"),
        11: KnownCase("t", {"security": TWITTER, "start": datetime(2021, 3, 1, 20, 59, tzinfo=timezone.utc)}, "volume", 7.05, "within a volume's margin"),
        12: KnownCase("t", {"security": MILLROSE, "first_day": None}, "high", 30.0, "an empty key"), 13: KnownCase("t", {"security": MILLROSE, "first_day": date(2025, 1, 21)}, "high", 31.0, "a day"),
        14: KnownCase("t", on[3], "high", 700.0, "twice"), 15: KnownCase("t", on[4], "high", 700.0, "no such day"),
        16: KnownCase("t", on[1], "high", 719.7195, "within a part of the larger number, not of the smaller"),
    }
    results = known_cases_against_the_rows(rows_of_a_small_table(), cases, {"high": 0.001, "volume": 0.01})
    assert results.select("number", "outcome", "found").rows() == [
        (0, "as stated", "719.0"), (1, "within the margin", "718.99999896"), (2, "differs", "719.0"), (3, "as stated", "1000.0"), (4, "as stated", None), (5, "differs", "1000.0"),
        (6, "as stated", "tiingo"), (7, "differs", "tradingview"), (8, "as stated", "['one_source', 'volume_sources_differ']"), (9, "differs", "['one_source', 'volume_sources_differ']"),
        (10, "as stated", "2021-03-01 21:05:00+00:00"), (11, "within the margin", "7.0"), (12, "as stated", "30.0"), (13, "as stated", "31.0"), (14, "several rows", None), (15, "no row", None),
        (16, "differs", "719.0"),
    ]
    assert results.row(2) == (2, "t", f"security {IBM}, day 2021-03-01", "high", "720.0", "719.0", "differs", "beyond the margin")
    assert results.schema == RESULTS


def test_a_case_is_taken_from_the_piece_that_holds_its_row_and_a_table_not_built_or_a_name_its_table_lacks_is_said():
    cases = {number: KnownCase("t", {"security": IBM, "day": date(2021, 3, day)}, "high", 719.0, "") for number, day in ((5, 1), (8, 2), (9, 4))}
    rows = rows_of_a_small_table().collect()
    first_piece, second_piece = rows.filter(pl.col("day") == date(2021, 3, 2)), rows.filter(pl.col("day") != date(2021, 3, 2))
    pieces = [known_cases_against_the_rows(piece.lazy(), cases, {}) for piece in (first_piece, second_piece)]
    assert known_cases_found_in_any_piece(pieces).select("number", "outcome").rows() == [(5, "as stated"), (8, "differs"), (9, "no row")]
    assert known_cases_found_in_any_piece(pieces[::-1]).select("number", "outcome").rows() == [(5, "as stated"), (8, "differs"), (9, "no row")]
    assert known_cases_of_a_table_not_built(cases).select("number", "found", "outcome").rows() == [(5, None, "table not built"), (8, None, "table not built"), (9, None, "table not built")]
    tables = {"bars_1day": DAILY_BARS}
    assert what_a_case_names_that_its_table_lacks(KnownCase("bars_2day", {"security": IBM}, "close", 1.0, ""), tables) == ["table bars_2day"]
    assert what_a_case_names_that_its_table_lacks(KnownCase("bars_1day", {"security": IBM, "dy": date(2021, 3, 1)}, "hgh", 1.0, ""), tables) == ["column dy of bars_1day", "column hgh of bars_1day"]
    assert what_a_case_names_that_its_table_lacks(KnownCase("bars_1day", {"security": IBM, "day": date(2021, 3, 1)}, "doubts", "one_source", ""), tables) == []


def test_the_minute_bars_are_set_against_a_witness_only_in_the_session_of_the_days_it_holds_and_the_set_has():
    tenth = date(2021, 3, 10)
    session = {"start": datetime(2021, 3, 10, 14, 30, tzinfo=timezone.utc), "end": datetime(2021, 3, 10, 21, 0, tzinfo=timezone.utc)}
    daily_bars = pl.LazyFrame([{"security": security, "day": tenth, **session} for security in (IBM, TWITTER)])
    minute_columns = {"security": pl.String, "start": pl.Datetime("ns", "UTC"), "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64, "source": pl.String}
    of_the_set = [(IBM, at(9, 29), 100.0, 100.0, 100.0, 100.0), (IBM, at(9, 30), 100.0, 100.0, 100.0, 100.0), (IBM, at(9, 31), 100.0, 100.2, 99.9, 100.1), (IBM, at(9, 32), 100.0, 100.0, 100.0, 100.0)]
    of_the_set += [(IBM, at(10, minute), 101.0, 101.0, 101.0, 101.0) for minute in range(10)] + [(IBM, at(16, 0), 100.0, 100.0, 100.0, 100.0), (TWITTER, at(9, 30), 50.0, 50.0, 50.0, 50.0)]
    of_the_witness = [(IBM, at(9, 30), 100.0, 100.0, 100.0, 100.0), (IBM, at(9, 31), 100.0, 100.05, 99.95, 100.1), (IBM, at(9, 33), 100.0, 100.0, 100.0, 100.0)]
    of_the_witness += [(IBM, at(10, minute), 101.0, 101.0, 101.0, 101.0) for minute in range(10)] + [(IBM, at(16, 5), 100.0, 100.0, 100.0, 100.0), (GHOST, at(9, 30), 1.0, 1.0, 1.0, 1.0)]
    minute_bars = pl.LazyFrame([(*row, "alpaca") for row in of_the_set], schema=minute_columns, orient="row").reverse()
    witness_bars = pl.LazyFrame([(*row, None) for row in of_the_witness], schema=minute_columns, orient="row").drop("source").reverse()
    compared = minute_bars_against_a_witness(minute_bars, witness_bars, daily_bars).collect()
    assert compared.filter(pl.col("start") < at(10, 0)).select("security", "start", "held_by").rows() == [
        (IBM, at(9, 30), "both"), (IBM, at(9, 31), "both"), (IBM, at(9, 32), "the set only"), (IBM, at(9, 33), "the witness only"),
    ]
    assert compared.height == 4 + 10
    agreement = agreement_of_each_price_with_a_witness(compared, margin=0.001).with_columns(pl.col("part_equal").round(4), pl.col("largest_gap").round(6))
    low_within_the_margin = ("low", 12, 0.9167, 0, 0.0005)
    assert agreement.rows() == [("open", 12, 1.0, 0, 0.0), ("high", 12, 0.9167, 1, 0.001499), low_within_the_margin, ("close", 12, 1.0, 0, 0.0)]
    largest = largest_gaps_from_a_witness(compared, 2)
    assert largest.select("security", "start", "price", "of_the_set", "of_the_witness", "source").rows() == [(IBM, at(9, 31), "high", 100.2, 100.05, "alpaca"), (IBM, at(9, 31), "low", 99.9, 99.95, "alpaca")]


def november_2021(day):
    return date(2021, 11, day)


def test_the_total_return_of_a_day_counts_the_cash_the_shares_and_what_a_spin_off_hands_out_and_is_set_against_an_adjusted_series():
    closes = [(IBM, november_2021(day), close) for day, close in ((1, 100.0), (2, 99.0), (3, 49.5), (4, 45.0), (5, 45.45), (8, 36.36), (9, 30.0), (10, 30.3))]
    closes += [(TWITTER, november_2021(1), 10.0), (TWITTER, november_2021(3), 11.0)] + [(GHOST, november_2021(day), 1.0) for day in range(1, 11)]
    daily_bars = pl.LazyFrame(closes, schema={"security": pl.String, "day": pl.Date, "close": pl.Float64}, orient="row").reverse()
    cash = pl.LazyFrame({"security": [IBM], "ex_date": [november_2021(2)], "cash_per_share": [2.0]})
    splits = pl.LazyFrame({"security": [IBM], "ex_date": [november_2021(3)], "new_shares_per_old_share": [2.0]})
    stock = pl.LazyFrame({"security": [IBM], "ex_date": [november_2021(8)], "shares_paid_per_share_held": [0.25]})
    spin_offs = pl.LazyFrame({
        "security": [IBM, IBM, IBM], "ex_date": [november_2021(4), november_2021(4), november_2021(9)], "received_shares_per_share_held": [0.5, 0.25, 1.0], "received_price": [5.0, 8.0, None],
    })
    returns = total_return_of_each_day(daily_bars, cash, splits, stock, spin_offs).with_columns(pl.col("total_return").round(10)).collect()
    assert returns.filter(pl.col("security") != GHOST).rows() == [
        (IBM, november_2021(2), november_2021(1), 0.01, "cash dividend"), (IBM, november_2021(3), november_2021(2), 0.0, "split"), (IBM, november_2021(4), november_2021(3), 0.0, "spin-off"),
        (IBM, november_2021(5), november_2021(4), 0.01, "no corporate action"), (IBM, november_2021(8), november_2021(5), 0.0, "stock dividend"),
        (IBM, november_2021(9), november_2021(8), None, "spin-off"), (IBM, november_2021(10), november_2021(9), 0.01, "no corporate action"),
        (TWITTER, november_2021(3), november_2021(1), 0.1, "no corporate action"),
    ]
    adjusted = [(IBM, november_2021(day), close) for day, close in ((1, 50.0), (2, 50.5), (3, 50.5), (4, 50.5), (5, 51.0), (8, 51.0), (9, 60.0), (10, 60.6))]
    adjusted += [(TWITTER, november_2021(day), close) for day, close in ((1, 10.0), (2, 10.5), (3, 11.0))] + [(GHOST, november_2021(day), 1.0) for day in range(1, 11)]
    witness = total_return_of_an_adjusted_series(pl.LazyFrame(adjusted, schema={"security": pl.String, "day": pl.Date, "close": pl.Float64}, orient="row").reverse())
    compared = total_return_against_a_witness(returns.lazy(), witness).collect()
    assert compared["gap"].to_list() == sorted(compared["gap"].to_list(), reverse=True)
    rounded = compared.with_columns(pl.col("witness_return").round(10), pl.col("gap").round(10)).filter(pl.col("security") != GHOST).sort("security", "day")
    assert rounded.select("security", "day", "kind_of_day", "witness_return", "gap").rows() == [
        (IBM, november_2021(2), "cash dividend", 0.01, 0.0), (IBM, november_2021(3), "split", 0.0, 0.0), (IBM, november_2021(4), "spin-off", 0.0, 0.0),
        (IBM, november_2021(5), "no corporate action", 0.0099009901, 0.0000990099), (IBM, november_2021(8), "stock dividend", 0.0, 0.0), (IBM, november_2021(10), "no corporate action", 0.01, 0.0),
    ]
    assert compared.row(0)[:2] == (IBM, november_2021(5)) and compared.height == 6 + 9


def in_march_2021(day, hour, minute):
    return datetime(2021, 3, day, hour + 5, minute, tzinfo=timezone.utc)


def minute_bars_of_as_many_securities(*minutes):
    rows = [(f"US:S{number}@2021-01-04", in_march_2021(day, hour, minute), shares_of_each) for day, hour, minute, securities, shares_of_each in minutes for number in range(securities)]
    return pl.LazyFrame(rows, schema={"security": pl.String, "start": pl.Datetime("ns", "UTC"), "volume": pl.Float64}, orient="row")


def test_a_day_s_close_shows_as_its_busiest_minute_and_its_open_as_the_first_minute_most_securities_trade_in_a_minute_alone_not_counted():
    basket_reported_late, one_trade_after_it = (8, 8, 17, 9, 100.0), (8, 8, 18, 1, 100.0)
    open_with_exactly_half_as_many_in_the_minute_after = [(8, 9, 30, 10, 1000.0), (8, 9, 31, 5, 100.0)]
    day_with_a_basket_before_its_open = [basket_reported_late, one_trade_after_it, (8, 9, 29, 7, 100.0), *open_with_exactly_half_as_many_in_the_minute_after, (8, 15, 59, 10, 500.0), (8, 16, 0, 4, 5000.0)]
    two_minutes_in_which_exactly_four_in_five_trade = [(9, 9, 28, 8, 100.0), (9, 9, 29, 8, 100.0)]
    half_day = [*two_minutes_in_which_exactly_four_in_five_trade, (9, 9, 30, 9, 100.0), (9, 9, 31, 5, 100.0), (9, 13, 0, 10, 300.0)]
    day_with_no_bar_in_the_minute_after_its_open_and_three_minutes_as_busy = [(10, 9, 30, 10, 100.0), (10, 9, 32, 10, 100.0), (10, 9, 33, 9, 100.0), (10, 16, 0, 2, 500.0)]
    day_the_table_does_not_state = [(12, 9, 30, 2, 100.0)]
    bars = minute_bars_of_as_many_securities(
        *day_with_a_basket_before_its_open, *half_day, *day_with_no_bar_in_the_minute_after_its_open_and_three_minutes_as_busy, *day_the_table_does_not_state,
    )
    minutes = securities_and_shares_of_each_minute(bars.reverse())
    assert minutes.collect().rows()[:3] == [
        (date(2021, 3, 8), in_march_2021(8, 8, 17), 9, 900.0, 10), (date(2021, 3, 8), in_march_2021(8, 8, 18), 1, 100.0, 10), (date(2021, 3, 8), in_march_2021(8, 9, 29), 7, 700.0, 10),
    ]
    stated = [(8, 16), (9, 13), (10, 16), (11, 16)]
    sessions = pl.LazyFrame({
        "day": [date(2021, 3, day) for day, closes in stated],
        "session_start": [in_march_2021(day, 9, 30) for day, closes in stated],
        "session_end": [in_march_2021(day, closes, 0) for day, closes in stated],
    })
    shown = sessions_against_the_trading(sessions.reverse(), minutes.reverse(), 80, 50).collect()
    assert shown.rows() == [
        (date(2021, 3, 8), in_march_2021(8, 9, 30), in_march_2021(8, 16, 0), in_march_2021(8, 16, 0), in_march_2021(8, 9, 30)),
        (date(2021, 3, 9), in_march_2021(9, 9, 30), in_march_2021(9, 13, 0), in_march_2021(9, 13, 0), in_march_2021(9, 9, 30)),
        (date(2021, 3, 10), in_march_2021(10, 9, 30), in_march_2021(10, 16, 0), in_march_2021(10, 9, 30), in_march_2021(10, 9, 32)),
        (date(2021, 3, 11), in_march_2021(11, 9, 30), in_march_2021(11, 16, 0), None, None),
        (date(2021, 3, 12), None, None, in_march_2021(12, 9, 30), None),
    ]
    with_most_meaning_over_half = sessions_against_the_trading(sessions, minutes, 50, 50).collect()
    minute_before_the_open_is_then_taken_for_it = in_march_2021(8, 9, 29)
    assert with_most_meaning_over_half["first_minute_most_securities_trade"][0] == minute_before_the_open_is_then_taken_for_it
    with_a_minute_alone_counted = sessions_against_the_trading(sessions, minutes, 80, 0).collect()
    basket_is_then_taken_for_the_open = in_march_2021(8, 8, 17)
    assert with_a_minute_alone_counted["first_minute_most_securities_trade"][0] == basket_is_then_taken_for_the_open


# A is in US dollars: its dividend in dollars and the one that states no currency are its own, the one in Canadian
# dollars is not. B states no currency, so its dividend has nothing to be set against.
def test_a_dividend_in_another_currency_than_its_security_s_is_listed():
    securities = pl.DataFrame([("US:A@2021-01-04", "USD"), ("US:B@2021-01-04", None)], schema={"security": pl.String, "currency": pl.String}, orient="row").lazy()
    dividends = pl.DataFrame(
        [("US:A@2021-01-04", date(2021, 9, 1), 0.5, "CAD"), ("US:A@2021-01-04", date(2021, 3, 1), 0.5, "USD"), ("US:A@2021-01-04", date(2021, 6, 1), 0.5, None), ("US:B@2021-01-04", date(2021, 3, 1), 1.0, "USD")],
        schema={"security": pl.String, "ex_date": pl.Date, "cash_per_share": pl.Float64, "currency": pl.String}, orient="row",
    ).lazy()
    assert dividends_in_another_currency_than_their_security(dividends, securities).collect().rows() == [("US:A@2021-01-04", date(2021, 9, 1), "CAD", "USD")]

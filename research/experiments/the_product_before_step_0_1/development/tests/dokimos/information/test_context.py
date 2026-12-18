import json
import os
import random
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from dokimos import _core
from dokimos.core.sessions import SESSION_TYPES
from dokimos.data.declarations import Dataset, KnownTime, SeriesTable, dataset_declared_in
from dokimos.information.context import Context, ServedDataset
from dokimos.information.working_copy import WorkingCopy

DATA =Path(__file__).resolve().parents[4] / "archive" / "data"
REFINED_SET = DATA / "refined" / "sp500"
ITS_DECLARATION = Path(__file__).resolve().parents[3] / "configs" / "datasets" / "sp500.json"
DECLARATION = dataset_declared_in(ITS_DECLARATION)
ITS_MINUTE_BARS, ITS_DAILY_BARS = DECLARATION.series
MOMENT = pl.Datetime("ns", "UTC")
A, B, NEVER_TRADED = "US:A@2021-01-04", "US:B@2021-01-04", "US:C@2021-01-04"
OF_A_MINUTE_BAR = ("open", "high", "low", "close", "volume", "trades")
OF_A_DAILY_BAR = ("open", "high", "low", "close", "volume")
MINUTE_BARS = {
    "security": pl.String, "start": MOMENT, "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64, "volume": pl.Float64, "trades": pl.Int64,
    "source": pl.String, "doubts": pl.List(pl.String),
}
DAILY_BARS = {
    "security": pl.String, "day": pl.Date, "start": MOMENT, "end": MOMENT, "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64, "volume": pl.Float64,
    "open_known_at": MOMENT, "close_known_at": MOMENT, "open_source": pl.String, "high_source": pl.String, "low_source": pl.String, "close_source": pl.String, "volume_source": pl.String,
    "doubts": pl.List(pl.String),
}
SESSIONS = {"day": pl.Date, "pre_market_start": MOMENT, "session_start": MOMENT, "session_end": MOMENT, "after_hours_end": MOMENT}


def in_new_york(*moment):
    return datetime(*moment, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)


def nanoseconds(moment):
    return (moment - datetime(1970, 1, 1, tzinfo=timezone.utc)) // timedelta(microseconds=1) * 1000


# The reference every read is held against: a plain Polars query on the rows of the set's Parquet files. A value is
# known once its known time is at or before now; a bar is shown once a wanted value of it is known; the newest bars
# of each security come back, by security and then time, with a value not yet known left empty.
WHEN_EACH_VALUE_IS_KNOWN = {
    "1min": dict.fromkeys((*OF_A_MINUTE_BAR, "session_type"), pl.col("start").dt.offset_by("1m")),
    "1day": {"open": pl.coalesce("open_known_at", "after_hours_end"), **dict.fromkeys(("high", "low", "close", "volume"), pl.coalesce("close_known_at", "after_hours_end"))},
}
TIME_OF_A_BAR = {"1min": "start", "1day": "day"}


def with_the_session_type_of_each_minute(rows, sessions):
    with_their_day = rows.with_columns(pl.col("start").dt.convert_time_zone("America/New_York").dt.date().alias("day")).join(sessions, on="day", how="left", maintain_order="left")
    return with_their_day.with_columns(
        pl.when(pl.col("start") < pl.col("session_start")).then(pl.lit("pre-market"))
        .when(pl.col("start") < pl.col("session_end")).then(pl.lit("regular"))
        .otherwise(pl.lit("after-hours")).alias("session_type")
    )


# A limit of a read is a moment, or a day, which stands for the moment its pre-market starts or the next session's;
# a day after the last session stands for a moment after every bar.
AFTER_EVERY_BAR_OF_ANY_SET = nanoseconds(datetime(2100, 1, 1, tzinfo=timezone.utc))


def moment_a_limit_plainly_stands_for(sessions, limit):
    if isinstance(limit, datetime):
        return nanoseconds(limit)
    if isinstance(limit, int):
        return limit
    of_the_sessions_from_that_day = sessions.filter(pl.col("day") >= limit)["pre_market_start"].dt.epoch("ns")
    return AFTER_EVERY_BAR_OF_ANY_SET if of_the_sessions_from_that_day.is_empty() else of_the_sessions_from_that_day.min()


# A bar is in a read when it starts at or after `since` and before `until`. A look-back is a number of bars, or a
# length of time counted back from where the read ends: `until`, or now where that is earlier.
def bars_by_a_plain_polars_query(rows_of_the_parquet_files, sessions, interval, securities, values, lookback, now, since=None, until=None):
    rows, start = rows_of_the_parquet_files.filter(pl.col("security").is_in(securities)), pl.col("start").dt.epoch("ns")
    read_ends = now
    if until is not None:
        rows = rows.filter(start < moment_a_limit_plainly_stands_for(sessions, until))
        read_ends = min(now, moment_a_limit_plainly_stands_for(sessions, until))
    if since is not None:
        rows = rows.filter(start >= moment_a_limit_plainly_stands_for(sessions, since))
    if isinstance(lookback, timedelta):
        rows = rows.filter(start >= read_ends - lookback // timedelta(microseconds=1) * 1000)
    if interval == "1day":
        rows = rows.join(sessions.select("day", "after_hours_end"), on="day", how="left")
    else:
        rows = with_the_session_type_of_each_minute(rows, sessions)
    at_now = pl.lit(now, dtype=pl.Int64).cast(MOMENT)
    known = {value: WHEN_EACH_VALUE_IS_KNOWN[interval][value] <= at_now for value in values}
    shown = rows.filter(pl.any_horizontal(list(known.values()))).sort("security", TIME_OF_A_BAR[interval], maintain_order=True)
    newest = shown.group_by("security", maintain_order=True).tail(lookback if isinstance(lookback, int) else shown.height)
    return newest.select("security", TIME_OF_A_BAR[interval], *[pl.when(known[value]).then(pl.col(value)).alias(value) for value in values])


def assert_the_very_same(of_the_context, by_polars, case):
    with_the_types_spelled_out = of_the_context.with_columns(pl.col(pl.Enum).cast(pl.String))
    assert with_the_types_spelled_out.schema == by_polars.schema, case
    assert with_the_types_spelled_out.equals(by_polars), case


def rows_of_the_files(folder):
    return pl.concat([pl.read_parquet(file) for file in sorted(folder.glob("*.parquet"))])


def session(year, month, day, closes=(16, 0), ends=(20, 0)):
    return (date(year, month, day), in_new_york(year, month, day, 4, 0), in_new_york(year, month, day, 9, 30), in_new_york(year, month, day, *closes), in_new_york(year, month, day, *ends))


def minute_bar(security, start, close, trades=5):
    return (security, start, close - 0.25, close + 0.5, close - 0.5, close, 100.0, trades, "alpaca", [])


def daily_bar(security, day, open_known_at, close_known_at, close):
    opens, closes = in_new_york(day.year, day.month, day.day, 9, 30), in_new_york(day.year, day.month, day.day, 16, 0)
    return (security, day, opens, closes, close - 0.25, close + 0.5, close - 0.5, close, 1000.0, open_known_at, close_known_at, "massive", "massive", "tiingo", "alpaca", "tiingo", [])


NOVEMBER_24, HALF_DAY, DECEMBER_1, JANUARY_3 = date(2021, 11, 24), date(2021, 11, 26), date(2021, 12, 1), date(2022, 1, 3)
A_IN_NOVEMBER = [
    minute_bar(A, in_new_york(2021, 11, 24, 9, 30), 10.25), minute_bar(A, in_new_york(2021, 11, 24, 9, 31), 10.5, trades=None), minute_bar(A, in_new_york(2021, 11, 24, 16, 0), 10.75),
    minute_bar(A, in_new_york(2021, 11, 26, 12, 59), 11.0), minute_bar(A, in_new_york(2021, 11, 26, 13, 30), 11.25),
]
B_IN_NOVEMBER = [minute_bar(B, in_new_york(2021, 11, 24, 9, 30), 20.0), minute_bar(B, in_new_york(2021, 11, 26, 12, 59), 20.5)]
A_IN_DECEMBER = [minute_bar(A, in_new_york(2021, 12, 1, 9, 30), 12.0), minute_bar(A, in_new_york(2021, 12, 1, 9, 31), 12.25)]
DAYS_OF_2021 = [
    daily_bar(A, NOVEMBER_24, in_new_york(2021, 11, 24, 9, 31), in_new_york(2021, 11, 24, 16, 5), 10.75),
    daily_bar(A, HALF_DAY, None, in_new_york(2021, 11, 26, 13, 1), 11.0),
    daily_bar(A, DECEMBER_1, in_new_york(2021, 12, 1, 9, 31), in_new_york(2021, 12, 1, 16, 1), 12.25),
    daily_bar(B, NOVEMBER_24, in_new_york(2021, 11, 24, 9, 31), None, 20.0),
]
DAYS_OF_2022 = [daily_bar(A, JANUARY_3, in_new_york(2022, 1, 3, 9, 31), in_new_york(2022, 1, 3, 16, 2), 13.0)]


# Two securities that trade and one that never does; a full day, a half day, the first day of a month and of a year;
# an open and a close with no known time; minute bars in two files and daily bars in two.
def small_set_in(data_folder):
    set_folder = data_folder / "refined" / "small"
    (set_folder / "bars_1min").mkdir(parents=True)
    (set_folder / "bars_1day").mkdir()
    pl.DataFrame({"security": [A, B, NEVER_TRADED], "security_kind": ["CS", "CS", "CS"], "doubts": [[], [], []]}, schema_overrides={"doubts": pl.List(pl.String)}).write_parquet(set_folder / "securities.parquet")
    sessions = [session(2021, 11, 24), session(2021, 11, 26, closes=(13, 0), ends=(17, 0)), session(2021, 11, 29), session(2021, 12, 1), session(2022, 1, 3)]
    pl.DataFrame(sessions, schema=SESSIONS, orient="row").write_parquet(set_folder / "sessions.parquet")
    pl.DataFrame(A_IN_NOVEMBER + B_IN_NOVEMBER, schema=MINUTE_BARS, orient="row").write_parquet(set_folder / "bars_1min" / "month=2021-11.parquet")
    pl.DataFrame(A_IN_DECEMBER, schema=MINUTE_BARS, orient="row").write_parquet(set_folder / "bars_1min" / "month=2021-12.parquet")
    pl.DataFrame(DAYS_OF_2021, schema=DAILY_BARS, orient="row").write_parquet(set_folder / "bars_1day" / "year=2021.parquet")
    pl.DataFrame(DAYS_OF_2022, schema=DAILY_BARS, orient="row").write_parquet(set_folder / "bars_1day" / "year=2022.parquet")
    return set_folder


MOMENTS_OF_THE_SMALL_SET = [
    in_new_york(2021, 11, 23, 12, 0), in_new_york(2021, 11, 24, 4, 0), in_new_york(2021, 11, 24, 9, 30), in_new_york(2021, 11, 24, 9, 31), in_new_york(2021, 11, 24, 9, 32),
    in_new_york(2021, 11, 24, 16, 1), in_new_york(2021, 11, 24, 16, 5), in_new_york(2021, 11, 24, 20, 0), in_new_york(2021, 11, 25, 12, 0), in_new_york(2021, 11, 26, 13, 0),
    in_new_york(2021, 11, 26, 13, 1), in_new_york(2021, 11, 26, 13, 31), in_new_york(2021, 11, 26, 17, 0), in_new_york(2021, 11, 30, 23, 0), in_new_york(2021, 12, 1, 4, 0),
    in_new_york(2021, 12, 1, 9, 31), in_new_york(2021, 12, 1, 9, 32), in_new_york(2021, 12, 1, 16, 1), in_new_york(2021, 12, 31, 20, 0), in_new_york(2022, 1, 3, 9, 31),
    in_new_york(2022, 1, 3, 16, 2), in_new_york(2023, 6, 1, 12, 0),
]
WHAT_IS_ASKED_OF_EACH_INTERVAL = {
    "1min": [("close",), OF_A_MINUTE_BAR, ("volume", "session_type", "open"), ("session_type",)],
    "1day": [("close",), ("open",), OF_A_DAILY_BAR, ("volume", "open")],
}


# Each is a look-back, a `since` and an `until`.
LIMITS_ASKED = [
    (None, None, None), (1, None, None), (100, None, None), (None, date(2021, 11, 26), None), (timedelta(days=6), None, None), (2, datetime(2021, 11, 24, 14, 31, tzinfo=timezone.utc), None),
    (None, None, date(2021, 12, 1)), (2, None, datetime(2021, 11, 26, 18, 30, tzinfo=timezone.utc)), (timedelta(days=3), date(2021, 11, 24), date(2021, 12, 1)),
]


def assert_every_read_is_the_plain_query_s(set_folder, served, limits_asked):
    sessions = pl.read_parquet(set_folder / "sessions.parquet")
    for interval, asked in WHAT_IS_ASKED_OF_EACH_INTERVAL.items():
        rows = rows_of_the_files(set_folder / f"bars_{interval}")
        for moment in MOMENTS_OF_THE_SMALL_SET:
            for now in (nanoseconds(moment) - 1, nanoseconds(moment)):
                for values in asked:
                    for lookback, since, until in limits_asked:
                        case = (interval, moment, now, values, lookback, since, until)
                        of_the_context = Context([served], now).bars(interval, subjects=[B, A, NEVER_TRADED], values=values, lookback=lookback, since=since, until=until)
                        assert_the_very_same(of_the_context, bars_by_a_plain_polars_query(rows, sessions, interval, [A, B, NEVER_TRADED], values, lookback, now, since, until), case)


def test_a_minute_bar_is_shown_from_the_end_of_its_minute_with_the_values_asked_for_in_the_set_s_own_types(tmp_path):
    set_folder = small_set_in(tmp_path)
    with WorkingCopy(tmp_path) as working_copy:
        served = ServedDataset(DECLARATION, set_folder, working_copy)
        as_the_first_minute_ends = in_new_york(2021, 11, 24, 9, 31)
        shown = Context([served], as_the_first_minute_ends).bars("1min", subjects=[B, A, B], values=("close", "trades"), lookback=5)
        assert shown.rows() == [(A, in_new_york(2021, 11, 24, 9, 30), 10.25, 5), (B, in_new_york(2021, 11, 24, 9, 30), 20.0, 5)]
        assert shown.schema == {"security": pl.String, "start": MOMENT, "close": pl.Float64, "trades": pl.Int64}
        one_nanosecond_before = Context([served], nanoseconds(as_the_first_minute_ends) - 1).bars("1min", subjects=[A, B], values=("close", "trades"), lookback=5)
        assert one_nanosecond_before.height == 0 and one_nanosecond_before.schema == shown.schema
        file_of_a_later_month_is_not_copied = not (working_copy.folder / served.declared_as / "refined" / "small" / "bars_1min" / "month=2021-12.arrow").exists()
        assert file_of_a_later_month_is_not_copied and (working_copy.folder / served.declared_as / "refined" / "small" / "bars_1min" / "month=2021-11.arrow").is_file()
        minute_later = Context([served], in_new_york(2021, 11, 24, 9, 32)).bars("1min", subjects=[A], values=("trades", "open", "high", "low", "volume"), lookback=1)
        assert minute_later.columns == ["security", "start", "trades", "open", "high", "low", "volume"]
        assert minute_later.rows() == [(A, in_new_york(2021, 11, 24, 9, 31), None, 10.25, 11.0, 10.0, 100.0)]
        now_as_a_count_of_nanoseconds = Context([served], nanoseconds(in_new_york(2021, 11, 24, 9, 32)))
        assert now_as_a_count_of_nanoseconds.now == Context([served], in_new_york(2021, 11, 24, 9, 32)).now == 1_637_764_320_000_000_000


def test_the_newest_bars_of_each_security_come_back_by_security_and_then_time_from_as_many_files_as_it_takes(tmp_path):
    set_folder = small_set_in(tmp_path)
    with WorkingCopy(tmp_path) as working_copy:
        served = ServedDataset(DECLARATION, set_folder, working_copy)
        in_december = Context([served], in_new_york(2021, 12, 1, 9, 32))
        assert in_december.bars("1min", subjects=[A], values=("close",), lookback=2)["close"].to_list() == [12.0, 12.25]
        file_no_bar_is_wanted_from_is_not_copied = [path.name for path in (working_copy.folder / served.declared_as / "refined" / "small" / "bars_1min").iterdir()] == ["month=2021-12.arrow"]
        assert file_no_bar_is_wanted_from_is_not_copied
        last_three_of_a = [(A, in_new_york(2021, 11, 26, 13, 30), 11.25), (A, in_new_york(2021, 12, 1, 9, 30), 12.0), (A, in_new_york(2021, 12, 1, 9, 31), 12.25)]
        two_of_b = [(B, in_new_york(2021, 11, 24, 9, 30), 20.0), (B, in_new_york(2021, 11, 26, 12, 59), 20.5)]
        assert in_december.bars("1min", subjects=[A], values=("close",), lookback=3).rows() == last_three_of_a
        assert in_december.bars("1min", subjects=[B], values=("close",), lookback=1).rows() == two_of_b[1:]
        assert in_december.bars("1min", subjects=[NEVER_TRADED, B, A], values=("close",), lookback=3).rows() == last_three_of_a + two_of_b
        every_bar = in_december.bars("1min", subjects=[A, B, NEVER_TRADED], values=("close",), lookback=100)
        assert every_bar["security"].to_list() == [A] * 7 + [B] * 2 and every_bar["close"].to_list() == [10.25, 10.5, 10.75, 11.0, 11.25, 12.0, 12.25, 20.0, 20.5]
        as_the_first_minute_of_december_ends = Context([served], in_new_york(2021, 12, 1, 9, 31)).bars("1min", subjects=[A], values=("close",), lookback=2)
        assert as_the_first_minute_of_december_ends["close"].to_list() == [11.25, 12.0]
        no_bars_asked_for = in_december.bars("1min", subjects=[A, B], values=("close",), lookback=0)
        assert no_bars_asked_for.height == 0 and no_bars_asked_for.schema == {"security": pl.String, "start": MOMENT, "close": pl.Float64}
        assert in_december.bars("1min", subjects=[], values=("close",), lookback=5).height == 0
        assert in_december.read_one_by_one == [] and in_december.served_by_the_fallback == []


def test_the_session_type_of_a_minute_bar_and_of_now_is_told_from_the_set_s_sessions(tmp_path):
    set_folder = small_set_in(tmp_path)
    with WorkingCopy(tmp_path) as working_copy:
        served = ServedDataset(DECLARATION, set_folder, working_copy)
        of_a = Context([served], in_new_york(2021, 12, 1, 9, 32)).bars("1min", subjects=[A], values=("close", "session_type"), lookback=100)
        assert of_a.schema == {"security": pl.String, "start": MOMENT, "close": pl.Float64, "session_type": SESSION_TYPES}
        bar_at_half_past_one_on_the_half_day_is_after_hours = of_a.rows()[4] == (A, in_new_york(2021, 11, 26, 13, 30), 11.25, "after-hours")
        assert bar_at_half_past_one_on_the_half_day_is_after_hours
        assert of_a["session_type"].to_list() == ["regular", "regular", "after-hours", "regular", "after-hours", "regular", "regular"]
        type_alone = Context([served], in_new_york(2021, 11, 24, 16, 1)).bars("1min", subjects=[A, B], values=("session_type",), lookback=1)
        assert type_alone.rows() == [(A, in_new_york(2021, 11, 24, 16, 0), "after-hours"), (B, in_new_york(2021, 11, 24, 9, 30), "regular")]
        type_of_each_moment = {
            in_new_york(2021, 11, 24, 3, 0): None, in_new_york(2021, 11, 24, 4, 0): "pre-market", in_new_york(2021, 11, 24, 9, 30): "regular", in_new_york(2021, 11, 24, 16, 0): "after-hours",
            in_new_york(2021, 11, 25, 10, 0): "closed", in_new_york(2021, 11, 26, 13, 30): "after-hours", in_new_york(2021, 11, 26, 18, 0): "closed",
        }
        assert {moment: Context([served], moment).session_type() for moment in type_of_each_moment} == type_of_each_moment
        one_nanosecond_before_pre_market_starts, one_before_the_open = nanoseconds(in_new_york(2021, 11, 24, 4, 0)) - 1, nanoseconds(in_new_york(2021, 11, 24, 9, 30)) - 1
        assert Context([served], one_nanosecond_before_pre_market_starts).session_type() is None and Context([served], one_before_the_open).session_type() == "pre-market"


def test_a_daily_bar_shows_its_open_from_one_moment_and_its_other_values_from_another_and_a_value_not_yet_known_is_empty(tmp_path):
    set_folder = small_set_in(tmp_path)
    with WorkingCopy(tmp_path) as working_copy:
        served = ServedDataset(DECLARATION, set_folder, working_copy)
        once_the_opens_are_known = Context([served], in_new_york(2021, 11, 24, 9, 31)).bars("1day", subjects=[A, B], values=OF_A_DAILY_BAR, lookback=5)
        assert once_the_opens_are_known.rows() == [(A, NOVEMBER_24, 10.5, None, None, None, None), (B, NOVEMBER_24, 19.75, None, None, None, None)]
        assert once_the_opens_are_known.schema == {"security": pl.String, "day": pl.Date, "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64, "volume": pl.Float64}
        one_nanosecond_before = Context([served], nanoseconds(in_new_york(2021, 11, 24, 9, 31)) - 1).bars("1day", subjects=[A, B], values=OF_A_DAILY_BAR, lookback=5)
        assert one_nanosecond_before.height == 0 and one_nanosecond_before.schema == once_the_opens_are_known.schema
        once_the_close_of_a_is_known = Context([served], in_new_york(2021, 11, 24, 16, 5))
        assert once_the_close_of_a_is_known.bars("1day", subjects=[A, B], values=OF_A_DAILY_BAR, lookback=5).rows() == [
            (A, NOVEMBER_24, 10.5, 11.25, 10.25, 10.75, 1000.0), (B, NOVEMBER_24, 19.75, None, None, None, None),
        ]
        bar_with_no_wanted_value_known_is_not_shown = once_the_close_of_a_is_known.bars("1day", subjects=[A, B], values=("close",), lookback=5).rows() == [(A, NOVEMBER_24, 10.75)]
        assert bar_with_no_wanted_value_known_is_not_shown
        assert Context([served], nanoseconds(in_new_york(2021, 11, 24, 16, 5)) - 1).bars("1day", subjects=[A, B], values=("close",), lookback=5).height == 0
        on_the_first_morning_of_2022 = Context([served], in_new_york(2022, 1, 3, 9, 31))
        assert on_the_first_morning_of_2022.bars("1day", subjects=[A], values=("volume", "open"), lookback=2).rows() == [(A, DECEMBER_1, 1000.0, 12.0), (A, JANUARY_3, None, 12.75)]
        assert on_the_first_morning_of_2022.bars("1day", subjects=[A, B], values=("close",), lookback=10)["day"].to_list() == [NOVEMBER_24, HALF_DAY, DECEMBER_1, NOVEMBER_24]
        assert once_the_close_of_a_is_known.read_one_by_one == [] and once_the_close_of_a_is_known.served_by_the_fallback == []


def test_a_value_with_no_known_time_is_not_served_before_the_end_of_its_day_s_hours_and_the_read_says_it_used_the_rule(tmp_path):
    set_folder = small_set_in(tmp_path)
    with WorkingCopy(tmp_path) as working_copy:
        served = ServedDataset(DECLARATION, set_folder, working_copy)
        with_no_open = (A, HALF_DAY, None, 11.5, 10.5, 11.0, 1000.0)
        for not_yet in (in_new_york(2021, 11, 26, 13, 1), in_new_york(2021, 11, 26, 16, 59)):
            before_the_half_day_s_hours_end = Context([served], not_yet)
            assert before_the_half_day_s_hours_end.bars("1day", subjects=[A], values=OF_A_DAILY_BAR, lookback=1).rows() == [with_no_open]
            assert before_the_half_day_s_hours_end.bars("1day", subjects=[A], values=("open",), lookback=1).rows() == [(A, NOVEMBER_24, 10.5)]
            assert before_the_half_day_s_hours_end.served_by_the_fallback == []
        one_nanosecond_before_five = Context([served], nanoseconds(in_new_york(2021, 11, 26, 17, 0)) - 1)
        assert one_nanosecond_before_five.bars("1day", subjects=[A], values=OF_A_DAILY_BAR, lookback=1).rows() == [with_no_open] and one_nanosecond_before_five.served_by_the_fallback == []
        at_five = Context([served], in_new_york(2021, 11, 26, 17, 0))
        assert at_five.bars("1day", subjects=[A], values=OF_A_DAILY_BAR, lookback=2).rows() == [(A, NOVEMBER_24, 10.5, 11.25, 10.25, 10.75, 1000.0), (A, HALF_DAY, 10.75, 11.5, 10.5, 11.0, 1000.0)]
        assert at_five.served_by_the_fallback == [("sp500", "bars_1day", A, HALF_DAY, "open")]
        at_five.bars("1day", subjects=[A], values=("open", "close"), lookback=1)
        value_served_twice_is_said_once = at_five.served_by_the_fallback == [("sp500", "bars_1day", A, HALF_DAY, "open")]
        assert value_served_twice_is_said_once
        one_nanosecond_before_eight = Context([served], nanoseconds(in_new_york(2021, 11, 24, 20, 0)) - 1)
        assert one_nanosecond_before_eight.bars("1day", subjects=[B], values=("open", "close", "volume"), lookback=1).rows() == [(B, NOVEMBER_24, 19.75, None, None)]
        assert one_nanosecond_before_eight.served_by_the_fallback == []
        at_eight = Context([served], in_new_york(2021, 11, 24, 20, 0))
        assert at_eight.bars("1day", subjects=[B, A], values=("volume", "open", "close"), lookback=1).rows() == [(A, NOVEMBER_24, 1000.0, 10.5, 10.75), (B, NOVEMBER_24, 1000.0, 19.75, 20.0)]
        only_the_values_asked_for_are_said = at_eight.served_by_the_fallback == [("sp500", "bars_1day", B, NOVEMBER_24, "volume"), ("sp500", "bars_1day", B, NOVEMBER_24, "close")]
        assert only_the_values_asked_for_are_said


def test_a_read_goes_back_a_length_of_time_or_to_a_moment_or_a_day_and_every_limit_given_holds(tmp_path):
    set_folder = small_set_in(tmp_path)
    with WorkingCopy(tmp_path) as working_copy:
        served = ServedDataset(DECLARATION, set_folder, working_copy)
        copies = working_copy.folder / served.declared_as / "refined" / "small"
        in_december = Context([served], in_new_york(2021, 12, 1, 9, 32))
        since_the_first_of_december = in_december.bars("1min", subjects=[A, B], values=("close",), since=DECEMBER_1)
        assert since_the_first_of_december.rows() == [(A, in_new_york(2021, 12, 1, 9, 30), 12.0), (A, in_new_york(2021, 12, 1, 9, 31), 12.25)]
        read_by_time_copies_only_the_files_of_its_time = [path.name for path in (copies / "bars_1min").iterdir()] == ["month=2021-12.arrow"]
        assert read_by_time_copies_only_the_files_of_its_time
        half_past_one_on_the_half_day = in_new_york(2021, 11, 26, 13, 30)
        bar_that_starts_at_the_moment_is_in = in_december.bars("1min", subjects=[A, B], values=("close",), since=half_past_one_on_the_half_day)["close"].to_list() == [11.25, 12.0, 12.25]
        assert bar_that_starts_at_the_moment_is_in
        assert in_december.bars("1min", subjects=[A, B], values=("close",), since=nanoseconds(half_past_one_on_the_half_day) + 1)["close"].to_list() == [12.0, 12.25]
        thanksgiving_has_no_session_so_it_stands_for_the_next_one = in_december.bars("1min", subjects=[A, B], values=("close",), since=date(2021, 11, 25))
        assert thanksgiving_has_no_session_so_it_stands_for_the_next_one["close"].to_list() == [11.0, 11.25, 12.0, 12.25, 20.5]
        assert in_december.bars("1min", subjects=[A, B], values=("close",), since=date(2030, 1, 1)).height == 0
        two_minutes_into_the_first_day = Context([served], in_new_york(2021, 11, 24, 9, 32))
        assert two_minutes_into_the_first_day.bars("1min", subjects=[A, B], values=("close",), lookback=timedelta(minutes=1)).rows() == [(A, in_new_york(2021, 11, 24, 9, 31), 10.5)]
        assert two_minutes_into_the_first_day.bars("1min", subjects=[A, B], values=("close",), lookback=timedelta(minutes=2))["close"].to_list() == [10.25, 10.5, 20.0]
        assert two_minutes_into_the_first_day.bars("1min", subjects=[A, B], values=("close",), lookback=timedelta(0)).height == 0
        last_bar_and_none_before_the_half_day = in_december.bars("1min", subjects=[A, B], values=("close",), lookback=1, since=HALF_DAY)
        assert last_bar_and_none_before_the_half_day["close"].to_list() == [12.25, 20.5]
        assert in_december.bars("1min", subjects=[A, B], values=("close",), lookback=5, since=DECEMBER_1)["close"].to_list() == [12.0, 12.25]
        of_a_length_and_a_day_the_later_holds = in_december.bars("1min", subjects=[A, B], values=("close",), lookback=timedelta(days=30), since=DECEMBER_1)["close"].to_list() == [12.0, 12.25]
        assert of_a_length_and_a_day_the_later_holds
        assert in_december.bars("1min", subjects=[A, B], values=("close",), lookback=timedelta(minutes=1), since=NOVEMBER_24)["close"].to_list() == [12.25]
        as_2022_s_first_close_is_known = Context([served], in_new_york(2022, 1, 3, 16, 2))
        assert as_2022_s_first_close_is_known.bars("1day", subjects=[A, B], values=("close",), since=JANUARY_3).rows() == [(A, JANUARY_3, 13.0)]
        assert [path.name for path in (copies / "bars_1day").iterdir()] == ["year=2022.arrow"]
        assert as_2022_s_first_close_is_known.bars("1day", subjects=[A, B], values=("close",), since=HALF_DAY).rows() == [(A, HALF_DAY, 11.0), (A, DECEMBER_1, 12.25), (A, JANUARY_3, 13.0)]
        daily_bar_starts_as_its_session_opens = as_2022_s_first_close_is_known.bars("1day", subjects=[A, B], values=("close",), since=in_new_york(2021, 11, 24, 9, 30))
        assert daily_bar_starts_as_its_session_opens["day"].to_list() == [NOVEMBER_24, HALF_DAY, DECEMBER_1, JANUARY_3, NOVEMBER_24]
        assert as_2022_s_first_close_is_known.bars("1day", subjects=[A, B], values=("close",), since=in_new_york(2021, 11, 24, 12, 0))["day"].to_list() == [HALF_DAY, DECEMBER_1, JANUARY_3]
        forty_days_back_is_the_afternoon_of_the_24th = as_2022_s_first_close_is_known.bars("1day", subjects=[A, B], values=("close",), lookback=timedelta(days=40))
        assert forty_days_back_is_the_afternoon_of_the_24th["day"].to_list() == [HALF_DAY, DECEMBER_1, JANUARY_3]
        long_after_the_last_session = Context([served], in_new_york(2023, 6, 1, 12, 0))
        since_the_day_after_the_last_session_there_is_no_bar = long_after_the_last_session.bars("1day", subjects=[A, B], values=("close",), since=date(2022, 1, 4)).height == 0
        assert since_the_day_after_the_last_session_there_is_no_bar and long_after_the_last_session.bars("1day", subjects=[A, B], values=("close",), since=JANUARY_3)["day"].to_list() == [JANUARY_3]


def test_a_read_ends_before_until_and_counts_back_from_its_end_and_with_no_limit_takes_every_bar_known(tmp_path):
    set_folder = small_set_in(tmp_path)
    with WorkingCopy(tmp_path) as working_copy:
        served = ServedDataset(DECLARATION, set_folder, working_copy)
        copies = working_copy.folder / served.declared_as / "refined" / "small"
        in_december = Context([served], in_new_york(2021, 12, 1, 9, 32))
        every_close_of_november = [10.25, 10.5, 10.75, 11.0, 11.25, 20.0, 20.5]
        assert in_december.bars("1min", subjects=[A, B], values=("close",), until=DECEMBER_1)["close"].to_list() == every_close_of_november
        read_of_a_past_month_copies_no_later_month = [path.name for path in (copies / "bars_1min").iterdir()] == ["month=2021-11.arrow"]
        assert read_of_a_past_month_copies_no_later_month
        with_no_limit_every_bar_known = in_december.bars("1min", subjects=[A, B], values=("close",))["close"].to_list() == [10.25, 10.5, 10.75, 11.0, 11.25, 12.0, 12.25, 20.0, 20.5]
        assert with_no_limit_every_bar_known
        end_after_now_changes_nothing = [in_december.bars("1min", subjects=[A, B], values=("close",), until=later).height for later in (date(2022, 1, 3), date(2030, 1, 1), in_new_york(2021, 12, 1, 9, 33))]
        assert end_after_now_changes_nothing == [9, 9, 9]
        assert in_december.bars("1min", subjects=[A, B], values=("close",), since=HALF_DAY, until=DECEMBER_1)["close"].to_list() == [11.0, 11.25, 20.5]
        half_past_one_on_the_half_day = in_new_york(2021, 11, 26, 13, 30)
        bar_that_starts_at_the_end_is_out = in_december.bars("1min", subjects=[A, B], values=("close",), until=half_past_one_on_the_half_day)["close"].to_list() == [10.25, 10.5, 10.75, 11.0, 20.0, 20.5]
        assert bar_that_starts_at_the_end_is_out
        assert in_december.bars("1min", subjects=[A, B], values=("close",), until=nanoseconds(half_past_one_on_the_half_day) + 1)["close"].to_list() == every_close_of_november
        last_two_bars_before_the_half_day = in_december.bars("1min", subjects=[A, B], values=("close",), lookback=2, until=HALF_DAY)
        assert last_two_bars_before_the_half_day.rows() == [(A, in_new_york(2021, 11, 24, 9, 31), 10.5), (A, in_new_york(2021, 11, 24, 16, 0), 10.75), (B, in_new_york(2021, 11, 24, 9, 30), 20.0)]
        length_of_time_is_counted_back_from_the_end = in_december.bars("1min", subjects=[A, B], values=("close",), lookback=timedelta(minutes=31), until=half_past_one_on_the_half_day)
        assert length_of_time_is_counted_back_from_the_end["close"].to_list() == [11.0, 20.5]
        assert in_december.bars("1min", subjects=[A, B], values=("close",), lookback=timedelta(minutes=30), until=half_past_one_on_the_half_day).height == 0
        from_now_where_the_end_is_later = in_december.bars("1min", subjects=[A, B], values=("close",), lookback=timedelta(minutes=1), until=date(2030, 1, 1))["close"].to_list() == [12.25]
        assert from_now_where_the_end_is_later
        assert in_december.bars("1min", subjects=[A, B], values=("close",), since=DECEMBER_1, until=HALF_DAY).height == 0
        long_after = Context([served], in_new_york(2023, 6, 1, 12, 0))
        end_limits_which_bars_never_what_is_known = long_after.bars("1day", subjects=[A, B], values=OF_A_DAILY_BAR, until=in_new_york(2021, 11, 24, 16, 4))
        assert end_limits_which_bars_never_what_is_known.rows() == [(A, NOVEMBER_24, 10.5, 11.25, 10.25, 10.75, 1000.0), (B, NOVEMBER_24, 19.75, 20.5, 19.5, 20.0, 1000.0)]
        assert [path.name for path in (copies / "bars_1day").iterdir()] == ["year=2021.arrow"]
        assert long_after.bars("1day", subjects=[A, B], values=("close",), since=HALF_DAY, until=JANUARY_3)["day"].to_list() == [HALF_DAY, DECEMBER_1]
        assert long_after.bars("1day", subjects=[A, B], values=("close",), until=in_new_york(2021, 11, 24, 9, 30)).height == 0
        assert long_after.bars("1day", subjects=[A, B], values=("close",))["day"].to_list() == [NOVEMBER_24, HALF_DAY, DECEMBER_1, JANUARY_3, NOVEMBER_24]
        assert long_after.bars("1day", subjects=[A, B], values=("close",), lookback=1, until=JANUARY_3)["day"].to_list() == [DECEMBER_1, NOVEMBER_24]


def in_utc(*moment):
    return datetime(*moment, tzinfo=timezone.utc)


# A dataset that shares nothing with a market set's layout: its subjects are listed under other names, its bars lie in
# one file, its values have one known time of their own, and its days have no pre-market and no after-hours.
RATES = Dataset(
    name="rates", subjects_table="instruments", subjects_column="id", sessions_table="calendar",
    series=(SeriesTable(name="prices", interval="1day", subject="instrument", time="date", start="opens_at", known_times=(KnownTime(("price", "turnover"), column="published_at"),)),),
)
# A dataset that states no sessions at all: readings of things, each known an hour after its moment.
SENSORS = Dataset(
    name="sensors", subjects_table="things", subjects_column="thing",
    series=(SeriesTable(name="readings", interval="1hour", subject="thing", time="at", start="at", known_times=(KnownTime(("value",), column="at", step=timedelta(hours=1)),)),),
)


def rates_in(data_folder):
    folder = data_folder / "refined" / "rates"
    folder.mkdir(parents=True)
    pl.DataFrame({"id": ["BUND", "GILT", "NOTE"]}).write_parquet(folder / "instruments.parquet")
    days = [(date(2021, 11, day), in_utc(2021, 11, day, 8, 0), in_utc(2021, 11, day, 8, 0), in_utc(2021, 11, day, 16, 0), in_utc(2021, 11, day, 16, 0)) for day in (24, 25, 26)]
    pl.DataFrame(days, schema=SESSIONS, orient="row").write_parquet(folder / "calendar.parquet")
    prices = [
        ("BUND", date(2021, 11, 24), in_utc(2021, 11, 24, 8, 0), 100.0, 5.0, in_utc(2021, 11, 24, 17, 0)), ("BUND", date(2021, 11, 25), in_utc(2021, 11, 25, 8, 0), 101.0, 6.0, in_utc(2021, 11, 25, 17, 0)),
        ("BUND", date(2021, 11, 26), in_utc(2021, 11, 26, 8, 0), 102.0, 7.0, in_utc(2021, 11, 26, 17, 0)), ("GILT", date(2021, 11, 25), in_utc(2021, 11, 25, 8, 0), 200.0, 8.0, in_utc(2021, 11, 25, 17, 0)),
    ]
    columns = {"instrument": pl.String, "date": pl.Date, "opens_at": MOMENT, "price": pl.Float64, "turnover": pl.Float64, "published_at": MOMENT}
    pl.DataFrame(prices, schema=columns, orient="row").write_parquet(folder / "prices.parquet")
    return folder


def sensors_in(data_folder):
    folder = data_folder / "refined" / "sensors"
    (folder / "readings").mkdir(parents=True)
    pl.DataFrame({"thing": ["X", "Y"]}).write_parquet(folder / "things.parquet")
    columns = {"thing": pl.String, "at": MOMENT, "value": pl.Float64}
    of_2021 = [("X", in_utc(2021, 11, 24, 10, 0), 1.0), ("X", in_utc(2021, 11, 24, 11, 0), 2.0), ("Y", in_utc(2021, 11, 24, 10, 0), 5.0)]
    pl.DataFrame(of_2021, schema=columns, orient="row").write_parquet(folder / "readings" / "year=2021.parquet")
    pl.DataFrame([("X", in_utc(2022, 1, 3, 10, 0), 3.0)], schema=columns, orient="row").write_parquet(folder / "readings" / "year=2022.parquet")
    return folder


def test_a_dataset_laid_out_in_another_way_is_read_by_what_it_declares(tmp_path):
    folder = rates_in(tmp_path)
    with WorkingCopy(tmp_path) as working_copy:
        rates = ServedDataset(RATES, folder, working_copy)
        as_the_25th_is_published = Context([rates], in_utc(2021, 11, 25, 17, 0))
        known = as_the_25th_is_published.bars("1day", subjects=["GILT", "BUND", "NOTE"], values=("price",))
        assert known.rows() == [("BUND", date(2021, 11, 24), 100.0), ("BUND", date(2021, 11, 25), 101.0), ("GILT", date(2021, 11, 25), 200.0)]
        assert known.schema == {"instrument": pl.String, "date": pl.Date, "price": pl.Float64}
        its_bars_lie_in_one_file = [path.name for path in (working_copy.folder / rates.declared_as / "refined" / "rates").iterdir()] == ["prices.arrow"]
        assert its_bars_lie_in_one_file and as_the_25th_is_published.read_one_by_one == []
        one_nanosecond_before = Context([rates], nanoseconds(in_utc(2021, 11, 25, 17, 0)) - 1).bars("1day", subjects=["GILT", "BUND"], values=("turnover", "price"))
        assert one_nanosecond_before.rows() == [("BUND", date(2021, 11, 24), 5.0, 100.0)]
        assert as_the_25th_is_published.bars("1day", subjects=["BUND", "GILT"], values=("price",), lookback=1)["price"].to_list() == [101.0, 200.0]
        day_is_a_moment_by_its_own_calendar = as_the_25th_is_published.bars("1day", subjects=["BUND", "GILT"], values=("price",), since=date(2021, 11, 25))
        assert day_is_a_moment_by_its_own_calendar["price"].to_list() == [101.0, 200.0]
        assert as_the_25th_is_published.bars("1day", subjects=["BUND", "GILT"], values=("price",), until=date(2021, 11, 25))["price"].to_list() == [100.0]
        assert Context([rates], in_utc(2021, 11, 25, 10, 0)).session_type() == "regular" and Context([rates], in_utc(2021, 11, 25, 7, 59)).session_type() == "closed"
        assert Context([rates], in_utc(2021, 11, 23, 12, 0)).bars("1day", subjects=["BUND"], values=("price",)).height == 0
        with pytest.raises(ValueError, match="prices serves price, turnover, each asked for once: asked for session_type"):
            as_the_25th_is_published.bars("1day", subjects=["BUND"], values=("session_type",))
        with pytest.raises(KeyError, match="US:A@2021-01-04"):
            as_the_25th_is_published.bars("1day", subjects=[A], values=("price",))


def test_a_dataset_that_states_no_sessions_is_read_by_moments_and_any_of_its_files_may_hold_a_bar_wanted(tmp_path):
    folder = sensors_in(tmp_path)
    with WorkingCopy(tmp_path) as working_copy:
        sensors = ServedDataset(SENSORS, folder, working_copy)
        at_noon = Context([sensors], in_utc(2021, 11, 24, 12, 0))
        assert at_noon.bars("1hour", subjects=["Y", "X"], values=("value",)).rows() == [("X", in_utc(2021, 11, 24, 10, 0), 1.0), ("X", in_utc(2021, 11, 24, 11, 0), 2.0), ("Y", in_utc(2021, 11, 24, 10, 0), 5.0)]
        with_no_day_to_go_by_the_later_file_is_copied_too = sorted(path.name for path in (working_copy.folder / sensors.declared_as / "refined" / "sensors" / "readings").iterdir()) == ["year=2021.arrow", "year=2022.arrow"]
        assert with_no_day_to_go_by_the_later_file_is_copied_too
        known_an_hour_after_its_moment = Context([sensors], nanoseconds(in_utc(2021, 11, 24, 12, 0)) - 1).bars("1hour", subjects=["X"], values=("value",))["value"].to_list() == [1.0]
        assert known_an_hour_after_its_moment
        assert at_noon.bars("1hour", subjects=["X", "Y"], values=("value",), lookback=1)["value"].to_list() == [2.0, 5.0]
        assert at_noon.bars("1hour", subjects=["X", "Y"], values=("value",), since=in_utc(2021, 11, 24, 11, 0))["value"].to_list() == [2.0]
        assert at_noon.bars("1hour", subjects=["X", "Y"], values=("value",), lookback=timedelta(hours=2), until=in_utc(2021, 11, 24, 11, 0))["value"].to_list() == [1.0, 5.0]
        assert Context([sensors], in_utc(2023, 1, 1, 0, 0)).bars("1hour", subjects=["X"], values=("value",))["value"].to_list() == [1.0, 2.0, 3.0]
        its_newest_file_is_read_first = Context([sensors], in_utc(2023, 1, 1, 0, 0)).bars("1hour", subjects=["X", "Y"], values=("value",), lookback=1)["value"].to_list() == [3.0, 5.0]
        assert its_newest_file_is_read_first
        with pytest.raises(ValueError, match="sensors states no sessions, so a day is no moment for it: 2021-11-24"):
            at_noon.bars("1hour", subjects=["X"], values=("value",), since=date(2021, 11, 24))
        with pytest.raises(ValueError, match="the session type of now: the datasets that can answer are none, and the read names none"):
            at_noon.session_type()


def test_one_context_reads_several_datasets_at_one_moment_and_a_read_names_its_dataset_where_more_than_one_can_answer(tmp_path):
    set_folder, rates_folder, sensors_folder = small_set_in(tmp_path), rates_in(tmp_path), sensors_in(tmp_path)
    with WorkingCopy(tmp_path) as working_copy:
        shares, rates, sensors = ServedDataset(DECLARATION, set_folder, working_copy), ServedDataset(RATES, rates_folder, working_copy), ServedDataset(SENSORS, sensors_folder, working_copy)
        on_thanksgiving = Context([shares, rates, sensors], in_utc(2021, 11, 25, 17, 0))
        only_the_shares_have_minute_bars = on_thanksgiving.bars("1min", subjects=[A, B], values=("close",))["close"].to_list() == [10.25, 10.5, 10.75, 20.0]
        only_the_sensors_have_hourly_ones = on_thanksgiving.bars("1hour", subjects=["X", "Y"], values=("value",))["value"].to_list() == [1.0, 2.0, 5.0]
        assert only_the_shares_have_minute_bars and only_the_sensors_have_hourly_ones
        with pytest.raises(ValueError, match="bars of 1day: the datasets that can answer are sp500, rates, and the read names none"):
            on_thanksgiving.bars("1day", subjects=[A], values=("close",))
        assert on_thanksgiving.bars("1day", subjects=[A, B], values=("close",), dataset="sp500").rows() == [(A, NOVEMBER_24, 10.75), (B, NOVEMBER_24, 20.0)]
        assert on_thanksgiving.bars("1day", subjects=["BUND", "GILT"], values=("price",), dataset="rates")["price"].to_list() == [100.0, 101.0, 200.0]
        each_dataset_says_what_its_own_rule_served = on_thanksgiving.served_by_the_fallback == [("sp500", "bars_1day", B, NOVEMBER_24, "close")]
        assert each_dataset_says_what_its_own_rule_served
        with pytest.raises(ValueError, match="bars of 1day: the datasets that can answer are sp500, rates, and the read names sensors"):
            on_thanksgiving.bars("1day", subjects=["X"], values=("value",), dataset="sensors")
        with pytest.raises(KeyError, match="BUND"):
            on_thanksgiving.bars("1day", subjects=["BUND"], values=("close",), dataset="sp500")
        day_stands_for_a_moment_by_each_dataset_s_own_sessions = (
            on_thanksgiving.bars("1day", subjects=["BUND"], values=("price",), since=date(2021, 11, 25), dataset="rates")["date"].to_list(),
            Context([shares, rates], in_utc(2021, 11, 27, 0, 0)).bars("1day", subjects=[A], values=("close",), since=date(2021, 11, 25), dataset="sp500")["day"].to_list(),
        )
        assert day_stands_for_a_moment_by_each_dataset_s_own_sessions == ([date(2021, 11, 25)], [HALF_DAY])
        in_the_morning = Context([shares, rates, sensors], in_utc(2021, 11, 25, 10, 0))
        assert (in_the_morning.session_type("rates"), in_the_morning.session_type("sp500")) == ("regular", "closed")
        with pytest.raises(ValueError, match="the session type of now: the datasets that can answer are sp500, rates, and the read names none"):
            in_the_morning.session_type()
        with pytest.raises(ValueError, match="the session type of now: the datasets that can answer are sp500, rates, and the read names sensors"):
            in_the_morning.session_type("sensors")
        with pytest.raises(ValueError, match="two datasets of a Context share a name: rates, rates"):
            Context([rates, ServedDataset(RATES, rates_folder, working_copy)], in_utc(2021, 11, 25, 10, 0))
        under_its_own_declaration = {(shares.declared_as, "refined", "small"), (rates.declared_as, "refined", "rates"), (sensors.declared_as, "refined", "sensors")}
        each_keeps_its_copy_under_its_own_path = {path.relative_to(working_copy.folder).parts[:3] for path in working_copy.folder.rglob("*.arrow")} == under_its_own_declaration
        assert each_keeps_its_copy_under_its_own_path


def test_a_month_that_holds_none_of_the_securities_a_read_wants_is_not_copied(tmp_path):
    set_folder = small_set_in(tmp_path)
    first_traded_in_2022 = NEVER_TRADED
    its_bars = [minute_bar(first_traded_in_2022, in_new_york(2022, 1, 3, 9, 30), 30.0), minute_bar(first_traded_in_2022, in_new_york(2022, 1, 3, 9, 31), 30.5)]
    pl.DataFrame(its_bars, schema=MINUTE_BARS, orient="row").write_parquet(set_folder / "bars_1min" / "month=2022-01.parquet")
    with WorkingCopy(tmp_path) as working_copy:
        served = ServedDataset(DECLARATION, set_folder, working_copy)
        on_its_first_morning = Context([served], in_new_york(2022, 1, 3, 10, 0))
        with_less_history_than_asked_for = on_its_first_morning.bars("1min", subjects=[first_traded_in_2022], values=("close",), lookback=100)
        assert with_less_history_than_asked_for["close"].to_list() == [30.0, 30.5]
        copies = working_copy.folder / served.declared_as / "refined" / "small" / "bars_1min"
        assert [path.name for path in copies.iterdir()] == ["month=2022-01.arrow"]
        earlier_months_were_looked_into_and_passed_over = sorted(file.name for file, subject in working_copy.subjects_of_each_file) == ["month=2021-11.parquet", "month=2021-12.parquet", "month=2022-01.parquet"]
        assert earlier_months_were_looked_into_and_passed_over
        assert working_copy.subjects_in(set_folder / "bars_1min" / "month=2021-11.parquet", ITS_MINUTE_BARS) == {A, B}
        assert working_copy.subjects_in(set_folder / "bars_1min" / "month=2022-01.parquet", ITS_MINUTE_BARS) == {first_traded_in_2022}
        with_a_security_of_the_earlier_months = on_its_first_morning.bars("1min", subjects=[first_traded_in_2022, A, B], values=("close",), lookback=3)
        assert with_a_security_of_the_earlier_months["close"].to_list() == [11.25, 12.0, 12.25, 20.0, 20.5, 30.0, 30.5]
        assert sorted(path.name for path in copies.iterdir()) == ["month=2021-11.arrow", "month=2021-12.arrow", "month=2022-01.arrow"]


def test_on_a_small_set_every_read_is_the_one_a_plain_polars_query_gives(tmp_path):
    set_folder = small_set_in(tmp_path)
    with WorkingCopy(tmp_path) as working_copy:
        assert_every_read_is_the_plain_query_s(set_folder, ServedDataset(DECLARATION, set_folder, working_copy), LIMITS_ASKED)


def test_where_a_security_s_rows_are_out_of_order_it_is_read_row_by_row_with_the_same_answer_and_the_read_says_so(tmp_path):
    set_folder = small_set_in(tmp_path)
    newest_first = pl.DataFrame(A_IN_NOVEMBER + B_IN_NOVEMBER, schema=MINUTE_BARS, orient="row").reverse()
    newest_first.write_parquet(set_folder / "bars_1min" / "month=2021-11.parquet")
    close_known_two_days_late_after_the_next_day_s_close = daily_bar(A, NOVEMBER_24, in_new_york(2021, 11, 24, 9, 31), in_new_york(2021, 11, 26, 14, 0), 10.75)
    never_served = daily_bar(B, date(2021, 12, 2), in_new_york(2021, 12, 2, 9, 31), None, 21.0)
    days = [close_known_two_days_late_after_the_next_day_s_close, DAYS_OF_2021[1], DAYS_OF_2021[2], DAYS_OF_2021[3], never_served]
    pl.DataFrame(days, schema=DAILY_BARS, orient="row").write_parquet(set_folder / "bars_1day" / "year=2021.parquet")
    with WorkingCopy(tmp_path) as working_copy:
        served = ServedDataset(DECLARATION, set_folder, working_copy)
        number_of_bars_a_length_of_time_and_a_day_at_each_end = [(1, None, None), (100, None, None), (timedelta(days=6), None, None), (None, date(2021, 11, 26), None), (2, None, date(2021, 12, 1))]
        assert_every_read_is_the_plain_query_s(set_folder, served, number_of_bars_a_length_of_time_and_a_day_at_each_end)
        in_december = Context([served], in_new_york(2021, 12, 1, 9, 32))
        assert in_december.bars("1min", subjects=[A, B], values=("close",), lookback=3)["close"].to_list() == [11.25, 12.0, 12.25, 20.0, 20.5]
        assert in_december.bars("1min", subjects=[A, B], values=("close",), lookback=2, since=in_new_york(2021, 11, 26, 12, 59))["close"].to_list() == [12.0, 12.25, 20.5]
        read_row_by_row_a_bar_that_starts_at_the_end_is_out = in_december.bars("1min", subjects=[A, B], values=("close",), until=in_new_york(2021, 11, 26, 13, 30))
        assert read_row_by_row_a_bar_that_starts_at_the_end_is_out["close"].to_list() == [10.25, 10.5, 10.75, 11.0, 20.0, 20.5]
        assert in_december.bars("1min", subjects=[A, B], values=("close",), since=in_new_york(2021, 11, 26, 13, 30), until=DECEMBER_1)["close"].to_list() == [11.25]
        only_november_s_file_is_out_of_order = [("sp500", "bars_1min", A, "month=2021-11.parquet"), ("sp500", "bars_1min", B, "month=2021-11.parquet")]
        assert in_december.read_one_by_one == only_november_s_file_is_out_of_order
        at_half_past_one_on_the_half_day = Context([served], in_new_york(2021, 11, 26, 13, 30))
        earlier_day_s_close_is_not_known_yet_and_the_later_day_s_is = [(A, NOVEMBER_24, 10.5, None, None, None, None), (A, HALF_DAY, None, 11.5, 10.5, 11.0, 1000.0)]
        assert at_half_past_one_on_the_half_day.bars("1day", subjects=[A, B], values=OF_A_DAILY_BAR, lookback=5).rows() == [
            *earlier_day_s_close_is_not_known_yet_and_the_later_day_s_is, (B, NOVEMBER_24, 19.75, 20.5, 19.5, 20.0, 1000.0),
        ]
        assert at_half_past_one_on_the_half_day.bars("1day", subjects=[A], values=("close",), lookback=5).rows() == [(A, HALF_DAY, 11.0)]
        assert at_half_past_one_on_the_half_day.read_one_by_one == [("sp500", "bars_1day", A, "year=2021.parquet"), ("sp500", "bars_1day", B, "year=2021.parquet")]
        asked_for_the_open_alone = Context([served], in_new_york(2021, 11, 24, 9, 31))
        assert asked_for_the_open_alone.bars("1day", subjects=[A, B], values=("open",), lookback=5).rows() == [(A, NOVEMBER_24, 10.5), (B, NOVEMBER_24, 19.75)]
        opens_are_in_order_so_they_are_found_by_halving = asked_for_the_open_alone.read_one_by_one == []
        assert opens_are_in_order_so_they_are_found_by_halving
        long_after = Context([served], in_new_york(2023, 6, 1, 12, 0))
        close_with_no_known_time_on_a_day_the_set_states_no_hours_for_is_never_served = (B, date(2021, 12, 2), 20.75, None, None, None, None)
        assert long_after.bars("1day", subjects=[B], values=OF_A_DAILY_BAR, lookback=1).rows() == [close_with_no_known_time_on_a_day_the_set_states_no_hours_for_is_never_served]
        assert long_after.bars("1day", subjects=[B], values=("close",), lookback=5).rows() == [(B, NOVEMBER_24, 20.0)]
        assert long_after.served_by_the_fallback == [("sp500", "bars_1day", B, NOVEMBER_24, "close")]


# Daily bars of one name, each known as its day's hours end: the bar of the 3rd states a start before the 2nd's.
def test_where_a_bar_starts_before_the_bar_before_it_its_name_is_read_row_by_row_and_each_limit_holds(tmp_path):
    folder = tmp_path / "refined" / "daily"
    folder.mkdir(parents=True)
    pl.DataFrame({"name": ["A"]}).write_parquet(folder / "names.parquet")
    rows = [("A", date(2024, 1, 2), in_utc(2024, 1, 2, 9), in_utc(2024, 1, 2, 17), 1.0), ("A", date(2024, 1, 3), in_utc(2024, 1, 1, 9), in_utc(2024, 1, 3, 17), 2.0), ("A", date(2024, 1, 4), in_utc(2024, 1, 4, 9), in_utc(2024, 1, 4, 17), 3.0)]
    pl.DataFrame(rows, schema={"name": pl.String, "day": pl.Date, "start": MOMENT, "known_at": MOMENT, "close": pl.Float64}, orient="row").write_parquet(folder / "bars.parquet")
    bars = SeriesTable(name="bars", subject="name", time="day", start="start", interval="1day", known_times=(KnownTime(("close",), column="known_at"),))
    with WorkingCopy(tmp_path) as working_copy:
        daily = Context([ServedDataset(Dataset(name="daily", subjects_table="names", subjects_column="name", series=(bars,)), folder, working_copy)], in_utc(2024, 1, 5, 0))
        by_their_starts = daily.bars("1day", values=("close",), subjects=["A"])["close"].to_list() == [2.0, 1.0, 3.0]
        assert by_their_starts and daily.read_one_by_one == [("daily", "bars", "A", "bars.parquet")]
        assert daily.bars("1day", values=("close",), subjects=["A"], since=in_utc(2024, 1, 2, 0))["close"].to_list() == [1.0, 3.0]
        assert daily.bars("1day", values=("close",), subjects=["A"], until=in_utc(2024, 1, 3, 0))["close"].to_list() == [2.0, 1.0]


# Two datasets over the same files, each listing the names in its own order: one run's copy serves each by its own.
def test_two_datasets_declared_over_the_same_files_are_each_served_by_their_own_declaration(tmp_path):
    folder = tmp_path / "refined" / "prices"
    folder.mkdir(parents=True)
    pl.DataFrame({"name": ["A", "B"]}).write_parquet(folder / "everything.parquet")
    pl.DataFrame({"name": ["B", "A"]}).write_parquet(folder / "b_first.parquet")
    ten = in_utc(2024, 1, 2, 10)
    pl.DataFrame({"name": ["A", "B"], "start": [ten, ten], "close": [100.0, 5.0]}, schema={"name": pl.String, "start": MOMENT, "close": pl.Float64}).write_parquet(folder / "bars.parquet")
    bars = SeriesTable(name="bars", subject="name", time="start", start="start", interval="1h", known_times=(KnownTime(("close",), column="start", step=timedelta(hours=1)),))
    everything = Dataset(name="everything", subjects_table="everything", subjects_column="name", series=(bars,))
    b_first = Dataset(name="b_first", subjects_table="b_first", subjects_column="name", series=(bars,))
    with WorkingCopy(tmp_path) as working_copy:
        two_hours_later = ten + timedelta(hours=2)
        assert Context([ServedDataset(everything, folder, working_copy)], two_hours_later).bars("1h", values=("close",), subjects=["A"]).rows() == [("A", ten, 100.0)]
        assert Context([ServedDataset(b_first, folder, working_copy)], two_hours_later).bars("1h", values=("close",), subjects=["B"]).rows() == [("B", ten, 5.0)]


# The small set's first session is the 24th of November 2021. A day before it, given as a limit, would stand for that
# session's start and leave out all that was known between the two, so it is refused; the same limit as a moment is
# taken as it is.
def test_a_day_before_the_set_s_first_session_is_refused_as_a_limit_and_a_moment_is_taken(tmp_path):
    set_folder = small_set_in(tmp_path)
    with WorkingCopy(tmp_path) as working_copy:
        served = ServedDataset(DECLARATION, set_folder, working_copy)
        in_december = Context([served], in_new_york(2021, 12, 1, 9, 32))
        for limit in ({"since": date(2021, 11, 1)}, {"until": date(2021, 11, 23)}):
            with pytest.raises(ValueError, match="sp500 states no session before 2021-11-24, so the day 2021-11-.. is no moment for it: give the limit as a moment"):
                in_december.bars("1min", subjects=[A], values=("close",), **limit)
        every_bar = in_december.bars("1min", subjects=[A], values=("close",))
        since_the_same_day_as_a_moment = in_december.bars("1min", subjects=[A], values=("close",), since=in_new_york(2021, 11, 1, 0, 0))
        assert since_the_same_day_as_a_moment.equals(every_bar) and every_bar.height > 0
        assert in_december.bars("1min", subjects=[A], values=("close",), since=date(2021, 11, 24)).equals(every_bar)


def test_before_the_set_s_first_day_nothing_is_known_and_no_file_is_copied(tmp_path):
    set_folder = small_set_in(tmp_path)
    with WorkingCopy(tmp_path) as working_copy:
        served = ServedDataset(DECLARATION, set_folder, working_copy)
        day_before = Context([served], in_new_york(2021, 11, 23, 12, 0))
        of_no_minute, of_no_day = day_before.bars("1min", subjects=[A, B], values=("close", "session_type"), lookback=5), day_before.bars("1day", subjects=[A, B], values=OF_A_DAILY_BAR, lookback=5)
        assert of_no_minute.height == 0 and of_no_minute.schema == {"security": pl.String, "start": MOMENT, "close": pl.Float64, "session_type": SESSION_TYPES}
        assert of_no_day.height == 0 and of_no_day.columns == ["security", "day", *OF_A_DAILY_BAR]
        assert day_before.session_type() is None and served.files_opened == {} and [path.name for path in working_copy.folder.iterdir()] == ["in_use"]


def test_a_read_that_asks_for_what_is_not_served_is_refused_with_what_is(tmp_path):
    set_folder = small_set_in(tmp_path)
    with WorkingCopy(tmp_path) as working_copy:
        served = ServedDataset(DECLARATION, set_folder, working_copy)
        context = Context([served], in_new_york(2021, 12, 1, 9, 32))
        with pytest.raises(ValueError, match="bars_1day serves open, high, low, close, volume, each asked for once: asked for close, session_type"):
            context.bars("1day", subjects=[A], values=("close", "session_type"), lookback=1)
        with pytest.raises(ValueError, match="bars_1min serves open, high, low, close, volume, trades, session_type, each asked for once: asked for close, close"):
            context.bars("1min", subjects=[A], values=("close", "close"), lookback=1)
        with pytest.raises(ValueError, match="asked for source"):
            context.bars("1min", subjects=[A], values=("source",), lookback=1)
        with pytest.raises(ValueError, match="asked for nothing"):
            context.bars("1min", subjects=[A], values=(), lookback=1)
        with pytest.raises(ValueError, match="bars of 1hour: the datasets that can answer are none, and the read names none"):
            context.bars("1hour", subjects=[A], values=("close",), lookback=1)
        with pytest.raises(ValueError, match="a look-back of -1 goes forward, not back"):
            context.bars("1min", subjects=[A], values=("close",), lookback=-1)
        with pytest.raises(ValueError, match="a look-back of -1 day, 23:59:00 goes forward, not back"):
            context.bars("1min", subjects=[A], values=("close",), lookback=timedelta(minutes=-1))
        with pytest.raises(ValueError, match="names no time zone"):
            context.bars("1min", subjects=[A], values=("close",), since=datetime(2021, 12, 1, 9, 30))
        with pytest.raises(ValueError, match="names no time zone"):
            context.bars("1min", subjects=[A], values=("close",), until=datetime(2021, 12, 1, 9, 30))
        with pytest.raises(KeyError, match="US:Z@2021-01-04"):
            context.bars("1min", subjects=[A, "US:Z@2021-01-04"], values=("close",), lookback=1)
        with pytest.raises(ValueError, match="names no time zone"):
            Context([served], datetime(2021, 12, 1, 9, 32))
        (set_folder / "bars_1min" / "month=2021-11.parquet").unlink()
        (set_folder / "bars_1min" / "month=2021-12.parquet").unlink()
        with pytest.raises(FileNotFoundError, match="holds no file of bars_1min"):
            Context([ServedDataset(DECLARATION, set_folder, working_copy)], in_new_york(2021, 12, 1, 9, 32)).bars("1min", subjects=[A], values=("close",), lookback=1)


FILES_MAPPED = []
MAPPING_OF_A_FILE = _core.MappedFile


def mapping_that_takes_a_while(arrow_file):
    FILES_MAPPED.append(arrow_file)
    time.sleep(0.3)
    return MAPPING_OF_A_FILE(arrow_file)


def closes_one_thread_reads(served, now):
    return Context([served], now).bars("1min", subjects=[A, B], values=("close",), lookback=5)


def test_two_threads_that_read_one_file_at_once_share_the_one_mapping_of_it(tmp_path, monkeypatch):
    set_folder = small_set_in(tmp_path)
    monkeypatch.setattr(_core, "MappedFile", mapping_that_takes_a_while)
    FILES_MAPPED.clear()
    with WorkingCopy(tmp_path) as working_copy:
        served = ServedDataset(DECLARATION, set_folder, working_copy)
        with ThreadPoolExecutor(max_workers=2) as two_threads:
            read_by_each = list(two_threads.map(closes_one_thread_reads, [served, served], [in_new_york(2021, 11, 26, 13, 0)] * 2))
        assert len(FILES_MAPPED) == 1 and len(served.files_opened) == 1
        assert read_by_each[0].equals(read_by_each[1]) and read_by_each[0]["close"].to_list() == [10.25, 10.5, 10.75, 11.0, 20.0, 20.5]


DISNEY, FUND, APPLE = "US:DIS@2021-01-04", "US:SPY@2021-01-04", "US:AAPL@2021-01-04"
TIFFANY_WHOSE_LAST_BAR_IS_IN_JANUARY_2021, CHESAPEAKE_WHOSE_FIRST_BAR_IS_IN_FEBRUARY_2021, COINBASE_WHOSE_FIRST_BAR_IS_IN_APRIL_2021 = "US:TIF@2021-01-04", "US:CHK@2021-02-10", "US:COIN@2021-04-14"
SAMPLED = [DISNEY, FUND, APPLE, TIFFANY_WHOSE_LAST_BAR_IS_IN_JANUARY_2021, CHESAPEAKE_WHOSE_FIRST_BAR_IS_IN_FEBRUARY_2021, COINBASE_WHOSE_FIRST_BAR_IS_IN_APRIL_2021]
FIRST_THREE_MONTHS = ("2021-01", "2021-02", "2021-03")
ONE_MINUTE = 60_000_000_000


def minute_bars_of(months, securities):
    return pl.concat([pl.read_parquet(REFINED_SET / "bars_1min" / f"month={month}.parquet").filter(pl.col("security").is_in(securities)) for month in months])


@pytest.fixture(scope="module")
def real_set():
    if not (REFINED_SET / "sessions.parquet").exists():
        pytest.skip(f"the refined set is not on this machine: {REFINED_SET}")
    with WorkingCopy(DATA) as working_copy:
        yield ServedDataset(DECLARATION, REFINED_SET, working_copy)


@pytest.fixture(scope="module")
def sessions_of_the_real_set():
    if not (REFINED_SET / "sessions.parquet").exists():
        pytest.skip(f"the refined set is not on this machine: {REFINED_SET}")
    return pl.read_parquet(REFINED_SET / "sessions.parquet")


@pytest.fixture(scope="module")
def sampled_minute_bars_of_early_2021():
    if not (REFINED_SET / "sessions.parquet").exists():
        pytest.skip(f"the refined set is not on this machine: {REFINED_SET}")
    return minute_bars_of(FIRST_THREE_MONTHS, SAMPLED)


@pytest.fixture(scope="module")
def every_daily_bar():
    if not (REFINED_SET / "sessions.parquet").exists():
        pytest.skip(f"the refined set is not on this machine: {REFINED_SET}")
    return rows_of_the_files(REFINED_SET / "bars_1day")


def test_on_disney_s_10_march_2021_the_closing_auction_s_bar_and_the_day_s_close_appear_at_five_past_four(real_set):
    at_four_past_four, at_five_past_four = Context([real_set], in_new_york(2021, 3, 10, 16, 4)), Context([real_set], in_new_york(2021, 3, 10, 16, 5))
    assert at_four_past_four.bars("1min", subjects=[DISNEY], values=("close",), lookback=1).rows() == [(DISNEY, in_new_york(2021, 3, 10, 16, 3), 195.25)]
    assert at_four_past_four.bars("1day", subjects=[DISNEY], values=OF_A_DAILY_BAR, lookback=1).rows() == [(DISNEY, date(2021, 3, 10), 197.31, None, None, None, None)]
    minute_of_the_closing_auction = (DISNEY, in_new_york(2021, 3, 10, 16, 4), 195.06, 1931072.0, "after-hours")
    assert at_five_past_four.bars("1min", subjects=[DISNEY], values=("close", "volume", "session_type"), lookback=1).rows() == [minute_of_the_closing_auction]
    assert at_five_past_four.bars("1day", subjects=[DISNEY], values=OF_A_DAILY_BAR, lookback=1).rows() == [(DISNEY, date(2021, 3, 10), 197.31, 198.8, 194.68, 195.06, 13662052.0)]
    open_has_been_known_since_the_first_minute_s_end = Context([real_set], in_new_york(2021, 3, 10, 9, 31)).bars("1day", subjects=[DISNEY], values=("open",), lookback=1)
    assert open_has_been_known_since_the_first_minute_s_end.rows() == [(DISNEY, date(2021, 3, 10), 197.31)]
    assert Context([real_set], nanoseconds(in_new_york(2021, 3, 10, 9, 31)) - 1).bars("1day", subjects=[DISNEY], values=("open",), lookback=1)["day"].to_list() == [date(2021, 3, 9)]
    assert at_five_past_four.session_type() == "after-hours" and at_five_past_four.read_one_by_one == []


def test_the_real_set_keeps_what_the_context_takes_for_granted_each_bar_in_the_file_of_its_day_and_nothing_known_before_its_day_begins(sessions_of_the_real_set):
    hours = sessions_of_the_real_set.select("day", "pre_market_start", "after_hours_end")
    assert hours.sort("day")["pre_market_start"].is_sorted()
    of_march = pl.read_parquet(REFINED_SET / "bars_1min" / "month=2021-03.parquet", columns=["start"])
    with_their_day_s_hours = of_march.with_columns(pl.col("start").dt.convert_time_zone("America/New_York").dt.date().alias("day")).join(hours, on="day", how="left")
    outside_their_day_s_hours = pl.col("pre_market_start").is_null() | (pl.col("start") < pl.col("pre_market_start")) | (pl.col("start") >= pl.col("after_hours_end"))
    assert with_their_day_s_hours.height > 5_000_000 and with_their_day_s_hours.filter(outside_their_day_s_hours).height == 0
    assert with_their_day_s_hours.filter(pl.col("day").dt.strftime("%Y-%m") != "2021-03").height == 0
    known_before_their_day_begins = pl.col("pre_market_start").is_null() | (pl.col("open_known_at") < pl.col("pre_market_start")) | (pl.col("close_known_at") < pl.col("pre_market_start"))
    for file in sorted((REFINED_SET / "bars_1day").glob("*.parquet")):
        of_a_year = pl.read_parquet(file, columns=["day", "open_known_at", "close_known_at"]).join(hours, on="day", how="left")
        assert of_a_year.filter(pl.col("day").dt.year() != int(file.stem.partition("=")[2])).height == 0, file.name
        assert of_a_year.filter(known_before_their_day_begins).height == 0, file.name


def test_on_real_months_the_minute_bars_read_are_the_ones_a_plain_polars_query_gives(real_set, sessions_of_the_real_set, sampled_minute_bars_of_early_2021):
    rows = sampled_minute_bars_of_early_2021
    window_s_first_start = nanoseconds(pl.read_parquet(REFINED_SET / "bars_1min" / "month=2021-01.parquet", columns=["start"])["start"].min())
    assert window_s_first_start == nanoseconds(in_new_york(2021, 1, 4, 4, 0))
    moments = [
        nanoseconds(in_new_york(2021, 3, 10, 16, 4)), nanoseconds(in_new_york(2021, 3, 10, 16, 5)) - 1, nanoseconds(in_new_york(2021, 3, 10, 16, 5)),
        window_s_first_start, window_s_first_start + ONE_MINUTE - 1, window_s_first_start + ONE_MINUTE,
        nanoseconds(in_new_york(2021, 2, 26, 20, 0)) - 1, nanoseconds(in_new_york(2021, 2, 26, 20, 0)), nanoseconds(in_new_york(2021, 2, 28, 12, 0)),
        nanoseconds(in_new_york(2021, 3, 1, 4, 0)), nanoseconds(in_new_york(2021, 3, 1, 4, 1)), nanoseconds(in_new_york(2021, 3, 1, 9, 31)),
        nanoseconds(in_new_york(2021, 2, 9, 20, 0)), nanoseconds(in_new_york(2021, 2, 10, 9, 31)), nanoseconds(in_new_york(2021, 1, 7, 16, 30)), nanoseconds(in_new_york(2021, 1, 20, 12, 0)),
    ]
    for now in moments:
        for values in (("close",), OF_A_MINUTE_BAR, ("volume", "session_type", "open")):
            for lookback in (1, 390, 5000):
                of_the_context = Context([real_set], now).bars("1min", subjects=SAMPLED, values=values, lookback=lookback)
                assert_the_very_same(of_the_context, bars_by_a_plain_polars_query(rows, sessions_of_the_real_set, "1min", SAMPLED, values, lookback, now), (now, values, lookback))
    after_tiffany_s_last_bar = Context([real_set], in_new_york(2021, 3, 10, 16, 5)).bars("1min", subjects=[TIFFANY_WHOSE_LAST_BAR_IS_IN_JANUARY_2021, COINBASE_WHOSE_FIRST_BAR_IS_IN_APRIL_2021], values=("close",), lookback=2)
    its_last_two_bars_are_shown_and_a_security_not_yet_trading_has_none = after_tiffany_s_last_bar["security"].to_list() == [TIFFANY_WHOSE_LAST_BAR_IS_IN_JANUARY_2021] * 2
    assert its_last_two_bars_are_shown_and_a_security_not_yet_trading_has_none and after_tiffany_s_last_bar["start"].max() < in_new_york(2021, 1, 8, 0, 0)
    before_chesapeake_s_first_bar = Context([real_set], in_new_york(2021, 2, 9, 20, 0)).bars("1min", subjects=[CHESAPEAKE_WHOSE_FIRST_BAR_IS_IN_FEBRUARY_2021], values=("close",), lookback=5)
    assert before_chesapeake_s_first_bar.height == 0
    files_copied = sorted(path.name for path in (real_set.working_copy.folder / real_set.declared_as / "refined" / "sp500" / "bars_1min").iterdir())
    assert files_copied == [f"month={month}.arrow" for month in FIRST_THREE_MONTHS]


def test_on_real_months_minute_bars_read_at_moments_and_for_securities_drawn_by_chance_are_the_plain_polars_query_s(real_set, sessions_of_the_real_set, sampled_minute_bars_of_early_2021):
    rows, chance = sampled_minute_bars_of_early_2021, random.Random(20261124)
    starts = rows["start"].dt.epoch("ns")
    refused = 0
    for case in range(150):
        drawn_start = starts[chance.randrange(rows.height)]
        now = drawn_start + chance.choice([0, ONE_MINUTE - 1, ONE_MINUTE, ONE_MINUTE + 1, chance.randrange(86_400_000_000_000)])
        securities = chance.sample(SAMPLED, chance.randint(1, len(SAMPLED)))
        values = chance.sample([*OF_A_MINUTE_BAR, "session_type"], chance.randint(1, 7))
        number_of_bars, length_of_time = chance.choice([1, 2, 60, 390, 5000, 100_000]), timedelta(minutes=chance.choice([1, 30, 390, 14_400]))
        moment_or_a_day = chance.choice([starts[chance.randrange(rows.height)], date(2021, chance.randint(1, 3), chance.randint(1, 28))])
        lookback, since = chance.choice([(number_of_bars, None), (number_of_bars, None), (length_of_time, None), (None, moment_or_a_day), (number_of_bars, moment_or_a_day), (length_of_time, moment_or_a_day)])
        until = chance.choice([None, None, starts[chance.randrange(rows.height)], date(2021, chance.randint(1, 3), chance.randint(1, 28))])
        days_before_the_first_session = [limit for limit in (since, until) if isinstance(limit, date) and limit < real_set.days[0]]
        if days_before_the_first_session:
            with pytest.raises(ValueError, match="sp500 states no session before 2021-01-04, so the day 2021-01-0. is no moment for it"):
                Context([real_set], now).bars("1min", subjects=securities, values=values, lookback=lookback, since=since, until=until)
            refused += 1
            continue
        of_the_context = Context([real_set], now).bars("1min", subjects=securities, values=values, lookback=lookback, since=since, until=until)
        by_polars = bars_by_a_plain_polars_query(rows, sessions_of_the_real_set, "1min", securities, values, lookback, now, since, until)
        assert_the_very_same(of_the_context, by_polars, (case, now, securities, values, lookback, since, until))
    a_day_before_the_first_session_was_drawn_and_refused = 0 < refused < 30
    assert a_day_before_the_first_session_was_drawn_and_refused, refused


def test_on_the_half_day_of_november_2021_bars_after_one_o_clock_are_after_hours_and_the_hours_end_at_five(real_set, sessions_of_the_real_set):
    traded_all_month = [DISNEY, FUND, APPLE]
    rows = minute_bars_of(("2021-11",), traded_all_month)
    for moment in (in_new_york(2021, 11, 26, 13, 0), in_new_york(2021, 11, 26, 13, 1), in_new_york(2021, 11, 26, 13, 31), in_new_york(2021, 11, 26, 17, 0), in_new_york(2021, 11, 26, 17, 1), in_new_york(2021, 11, 26, 18, 0)):
        for now in (nanoseconds(moment) - 1, nanoseconds(moment)):
            for lookback in (1, 300):
                of_the_context = Context([real_set], now).bars("1min", subjects=traded_all_month, values=("close", "volume", "session_type"), lookback=lookback)
                assert_the_very_same(of_the_context, bars_by_a_plain_polars_query(rows, sessions_of_the_real_set, "1min", traded_all_month, ("close", "volume", "session_type"), lookback, now), (now, lookback))
    at_six_in_the_evening = Context([real_set], in_new_york(2021, 11, 26, 18, 0))
    of_the_half_day = at_six_in_the_evening.bars("1min", subjects=traded_all_month, values=("session_type",), lookback=1000).filter(pl.col("start") >= in_new_york(2021, 11, 26, 4, 0))
    after_one = of_the_half_day.filter(pl.col("start") >= in_new_york(2021, 11, 26, 13, 0))
    assert after_one.height > 100 and after_one["session_type"].unique().to_list() == ["after-hours"] and after_one["start"].max() < in_new_york(2021, 11, 26, 17, 0)
    assert set(of_the_half_day.filter(pl.col("start") < in_new_york(2021, 11, 26, 13, 0))["session_type"].unique().to_list()) == {"pre-market", "regular"}
    assert at_six_in_the_evening.session_type() == "closed" and Context([real_set], in_new_york(2021, 11, 26, 13, 30)).session_type() == "after-hours"


def test_at_the_end_of_the_window_s_last_minute_and_long_after_the_last_bars_are_the_plain_polars_query_s(real_set, sessions_of_the_real_set):
    trading_to_the_end = [DISNEY, FUND, APPLE]
    rows = minute_bars_of(("2026-03",), trading_to_the_end)
    last_start = nanoseconds(pl.read_parquet(REFINED_SET / "bars_1min" / "month=2026-03.parquet", columns=["start"])["start"].max())
    assert last_start == nanoseconds(in_new_york(2026, 3, 31, 19, 59))
    for now in (last_start + ONE_MINUTE - 1, last_start + ONE_MINUTE, nanoseconds(in_new_york(2027, 6, 1, 12, 0))):
        for lookback in (1, 3):
            of_the_context = Context([real_set], now).bars("1min", subjects=trading_to_the_end, values=OF_A_MINUTE_BAR, lookback=lookback)
            assert_the_very_same(of_the_context, bars_by_a_plain_polars_query(rows, sessions_of_the_real_set, "1min", trading_to_the_end, OF_A_MINUTE_BAR, lookback, now), (now, lookback))
    assert Context([real_set], in_new_york(2027, 6, 1, 12, 0)).session_type() is None


def test_a_real_security_with_less_history_than_its_look_back_makes_no_earlier_month_be_copied(real_set, sessions_of_the_real_set):
    first_traded_on_5_january_2026, day_after = "US:VSNT@2026-01-05", nanoseconds(in_new_york(2026, 1, 6, 16, 0))
    copies = real_set.working_copy.folder / real_set.declared_as / "refined" / "sp500" / "bars_1min"
    copied_before = {path.name for path in copies.iterdir()}
    of_the_context = Context([real_set], day_after).bars("1min", subjects=[first_traded_on_5_january_2026], values=("close", "volume"), lookback=5000)
    its_bars = minute_bars_of(("2026-01",), [first_traded_on_5_january_2026])
    assert_the_very_same(of_the_context, bars_by_a_plain_polars_query(its_bars, sessions_of_the_real_set, "1min", [first_traded_on_5_january_2026], ("close", "volume"), 5000, day_after), "the new share")
    assert 0 < of_the_context.height < 5000 and of_the_context["start"].min() >= in_new_york(2026, 1, 5, 4, 0)
    assert {path.name for path in copies.iterdir()} - copied_before == {"month=2026-01.arrow"}
    months_looked_into = {file.name for file, subject in real_set.working_copy.subjects_of_each_file if file.parent.name == "bars_1min"}
    months_to_january_2026 = {f"month={year}-{month:02}.parquet" for year in range(2021, 2026) for month in range(1, 13)} | {"month=2026-01.parquet"}
    assert months_to_january_2026 <= months_looked_into
    since_a_day_the_read_knows_its_files = Context([real_set], day_after).bars("1min", subjects=[DISNEY, first_traded_on_5_january_2026], values=("close",), since=date(2026, 1, 5))
    bars_of_both = minute_bars_of(("2026-01",), [DISNEY, first_traded_on_5_january_2026])
    assert_the_very_same(since_a_day_the_read_knows_its_files, bars_by_a_plain_polars_query(bars_of_both, sessions_of_the_real_set, "1min", [DISNEY, first_traded_on_5_january_2026], ("close",), None, day_after, date(2026, 1, 5)), "since a day")
    assert {path.name for path in copies.iterdir()} - copied_before == {"month=2026-01.arrow"} and since_a_day_the_read_knows_its_files["security"].n_unique() == 2
    march_2021_read_in_2026 = Context([real_set], day_after).bars("1min", subjects=[DISNEY, APPLE], values=("close", "volume"), since=date(2021, 3, 1), until=date(2021, 4, 1))
    of_march_2021 = minute_bars_of(("2021-03",), [DISNEY, APPLE])
    assert_the_very_same(march_2021_read_in_2026, of_march_2021.sort("security", "start").select("security", "start", "close", "volume"), "a past month")
    read_of_a_past_month_copies_no_later_month = {path.name for path in copies.iterdir()} - copied_before == {"month=2026-01.arrow"}
    assert read_of_a_past_month_copies_no_later_month and march_2021_read_in_2026.height > 30_000


def test_on_every_year_the_daily_bars_read_are_the_ones_a_plain_polars_query_gives(real_set, sessions_of_the_real_set, every_daily_bar):
    moments = [
        nanoseconds(in_new_york(2021, 3, 10, 16, 4)), nanoseconds(in_new_york(2021, 3, 10, 16, 5)) - 1, nanoseconds(in_new_york(2021, 3, 10, 16, 5)),
        nanoseconds(in_new_york(2021, 1, 4, 4, 0)), nanoseconds(in_new_york(2021, 1, 4, 9, 31)) - 1, nanoseconds(in_new_york(2021, 1, 4, 9, 31)), nanoseconds(in_new_york(2021, 1, 4, 20, 0)),
        nanoseconds(in_new_york(2021, 12, 31, 16, 10)), nanoseconds(in_new_york(2022, 1, 3, 4, 0)), nanoseconds(in_new_york(2022, 1, 3, 9, 31)), nanoseconds(in_new_york(2022, 1, 3, 16, 10)),
        nanoseconds(in_new_york(2021, 11, 26, 13, 5)), nanoseconds(in_new_york(2021, 11, 26, 17, 0)), nanoseconds(in_new_york(2026, 3, 31, 20, 0)), nanoseconds(in_new_york(2027, 6, 1, 12, 0)),
    ]
    for now in moments:
        for values in (OF_A_DAILY_BAR, ("close",), ("open",), ("volume", "open")):
            for lookback in (1, 2, 252, 5000):
                of_the_context = Context([real_set], now).bars("1day", subjects=SAMPLED, values=values, lookback=lookback)
                assert_the_very_same(of_the_context, bars_by_a_plain_polars_query(every_daily_bar, sessions_of_the_real_set, "1day", SAMPLED, values, lookback, now), (now, values, lookback))
    every_security, chance = real_set.name_of_each_code, random.Random(20261124)
    known_times = every_daily_bar.select(pl.col("open_known_at", "close_known_at").dt.epoch("ns"))
    for case in range(200):
        known_time = known_times[chance.choice(["open_known_at", "close_known_at"])][chance.randrange(every_daily_bar.height)]
        now = (known_time or real_set.pre_market_starts[chance.randrange(len(real_set.pre_market_starts))]) + chance.choice([-1, 0, 1, chance.randrange(86_400_000_000_000)])
        securities = chance.sample(every_security, chance.choice([1, 3, 40]))
        values = chance.sample(OF_A_DAILY_BAR, chance.randint(1, 5))
        number_of_bars, length_of_time = chance.choice([1, 2, 20, 252, 5000]), timedelta(days=chance.choice([1, 7, 365, 2000]))
        moment_or_a_day = chance.choice([real_set.pre_market_starts[chance.randrange(len(real_set.pre_market_starts))] + chance.randrange(86_400_000_000_000), date(chance.randint(2021, 2026), chance.randint(1, 12), chance.randint(1, 28))])
        lookback, since = chance.choice([(number_of_bars, None), (number_of_bars, None), (length_of_time, None), (None, moment_or_a_day), (number_of_bars, moment_or_a_day), (length_of_time, moment_or_a_day)])
        end = chance.choice([real_set.pre_market_starts[chance.randrange(len(real_set.pre_market_starts))] + chance.randrange(86_400_000_000_000), date(chance.randint(2021, 2026), chance.randint(1, 12), chance.randint(1, 28))])
        until = chance.choice([None, None, end])
        of_the_context = Context([real_set], now).bars("1day", subjects=securities, values=values, lookback=lookback, since=since, until=until)
        by_polars = bars_by_a_plain_polars_query(every_daily_bar, sessions_of_the_real_set, "1day", securities, values, lookback, now, since, until)
        assert_the_very_same(of_the_context, by_polars, (case, now, securities, values, lookback, since, until))
    every_bar_of_the_set = Context([real_set], in_new_york(2027, 6, 1, 12, 0)).bars("1day", subjects=every_security, values=OF_A_DAILY_BAR, lookback=5000)
    assert every_bar_of_the_set.height == every_daily_bar.height == 761_744
    assert_the_very_same(every_bar_of_the_set, every_daily_bar.sort("security", "day").select("security", "day", *OF_A_DAILY_BAR), "every daily bar of the set")


def test_no_open_or_close_without_a_known_time_is_served_before_the_end_of_its_day_s_hours_and_each_is_said_to_be_served_by_the_rule(real_set, sessions_of_the_real_set, every_daily_bar):
    end_of_each_day_s_hours = dict(sessions_of_the_real_set.select("day", pl.col("after_hours_end").dt.epoch("ns")).rows())
    without_a_known_time = {"open_known_at": ("open",), "close_known_at": ("high", "low", "close", "volume")}
    served_by_the_rule = {known_at: every_daily_bar.filter(pl.col(known_at).is_null()) for known_at in without_a_known_time}
    assert {known_at: rows.height for known_at, rows in served_by_the_rule.items()} == {"open_known_at": 16, "close_known_at": 5}
    for known_at, values in without_a_known_time.items():
        for bar in served_by_the_rule[known_at].iter_rows(named=True):
            security, day, its_hours_end = bar["security"], bar["day"], end_of_each_day_s_hours[bar["day"]]
            one_nanosecond_before = Context([real_set], its_hours_end - 1)
            day_s_bar = one_nanosecond_before.bars("1day", subjects=[security], values=OF_A_DAILY_BAR, lookback=1).filter(pl.col("day") == day)
            assert day_s_bar.height == 0 or day_s_bar.select(values).row(0) == (None,) * len(values), (security, day)
            assert one_nanosecond_before.bars("1day", subjects=[security], values=values, lookback=5000).filter(pl.col("day") == day).height == 0, (security, day)
            assert [said for said in one_nanosecond_before.served_by_the_fallback if said[2] == day] == [], (security, day)
            as_its_hours_end = Context([real_set], its_hours_end)
            served = as_its_hours_end.bars("1day", subjects=[security], values=values, lookback=1)
            assert served.rows() == [(security, day, *[bar[value] for value in values])], (security, day)
            assert as_its_hours_end.served_by_the_fallback == [("sp500", "bars_1day", security, day, value) for value in values], (security, day)
    long_after = Context([real_set], in_new_york(2027, 6, 1, 12, 0))
    long_after.bars("1day", subjects=real_set.name_of_each_code, values=OF_A_DAILY_BAR, lookback=5000)
    assert len(long_after.served_by_the_fallback) == 16 * 1 + 5 * 4 and long_after.read_one_by_one == []


# A run that makes its copy of some months, then lets itself ask for only a little more memory than it holds, and reads
# every bar of those months: through the Context, or by reading the Parquet files into memory. One thread, and memory
# given back as soon as it is freed, so that what the process holds when the limit is set is what it uses. The limit
# is set once the copy is made: making a month's copy reads its Parquet file into memory.
RUN_THAT_LIMITS_ITS_OWN_MEMORY_AND_READS_EVERY_BAR = r"""
import bisect, ctypes, json, sys
from ctypes import wintypes
from datetime import date
from pathlib import Path
import polars as pl
from dokimos.data.declarations import dataset_declared_in
from dokimos.information.context import Context, ServedDataset
from dokimos.information.working_copy import WorkingCopy


class Counters(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), *[(name, ctypes.c_size_t) for name in (
        "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage", "PrivateUsage",
    )]]


class BasicLimits(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong), ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD), ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD),
    ]


class Limits(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", BasicLimits), ("IoInfo", ctypes.c_ulonglong * 6), *[(name, ctypes.c_size_t) for name in ("ProcessMemoryLimit", "JobMemoryLimit", "PeakProcessMemoryUsed", "PeakJobMemoryUsed")]]


LIMIT_ON_THE_MEMORY_OF_A_PROCESS, LIMITS_OF_A_JOB = 0x100, 9
kernel32, psapi = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("psapi", use_last_error=True)
kernel32.GetCurrentProcess.restype = wintypes.HANDLE
kernel32.CreateJobObjectW.restype = wintypes.HANDLE
kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]


def memory_this_process_holds():
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    assert psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
    return counters.PrivateUsage


def let_this_process_hold_no_more_than(most):
    limits = Limits()
    limits.BasicLimitInformation.LimitFlags = LIMIT_ON_THE_MEMORY_OF_A_PROCESS
    limits.ProcessMemoryLimit = most
    job = kernel32.CreateJobObjectW(None, None)
    assert kernel32.SetInformationJobObject(job, LIMITS_OF_A_JOB, ctypes.byref(limits), ctypes.sizeof(limits)), ctypes.get_last_error()
    assert kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess()), ctypes.get_last_error()


data, set_folder, months, way, more_it_may_hold = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3].split(","), sys.argv[4], int(sys.argv[5])
values = ("open", "high", "low", "close", "volume", "trades")
with WorkingCopy(data) as working_copy:
    served_set = ServedDataset(dataset_declared_in(sys.argv[6]), set_folder, working_copy)
    minute_bars = served_set.table_of_bars("1min")
    files = [set_folder / minute_bars.name / f"month={month}.parquet" for month in months]
    for file in files:
        served_set.file_of_the_copy(minute_bars, file)
    told = {"bytes of the copy": sum(path.stat().st_size for path in working_copy.folder.rglob("*.arrow")), "held once the copy is made": memory_this_process_holds()}
    if more_it_may_hold:
        told["may hold"] = told["held once the copy is made"] + more_it_may_hold
        let_this_process_hold_no_more_than(told["may hold"])
    if way == "through the Context":
        year, month = [int(number) for number in months[-1].split("-")]
        just_before_the_month_after_begins = served_set.pre_market_starts[bisect.bisect_left(served_set.days, date(year, month + 1, 1))] - 1
        context = Context([served_set], just_before_the_month_after_begins)
        rows, sums, most_held = 0, dict.fromkeys(values, 0), 0
        for name in served_set.name_of_each_code:
            of_a_security = context.bars("1min", subjects=[name], values=values, lookback=10**9)
            rows += of_a_security.height
            for value in values:
                sums[value] += of_a_security[value].sum()
            most_held = max(most_held, memory_this_process_holds())
        told["most held while reading"] = most_held
    else:
        whole = pl.concat([pl.read_parquet(file) for file in files])
        rows, sums = whole.height, {value: whole[value].sum() for value in values}
print(json.dumps({"rows": rows, "sums": {value: repr(total) for value, total in sums.items()}, **told}))
"""
FIRST_FOUR_MONTHS = "2021-01,2021-02,2021-03,2021-04"
MORE_A_LIMITED_RUN_MAY_HOLD = 128 * 1024 * 1024


def run_started(way, more_it_may_hold):
    settings = {**os.environ, "POLARS_MAX_THREADS": "1", "MIMALLOC_PURGE_DELAY": "0", "PYTHONIOENCODING": "utf-8"}
    command = [sys.executable, "-c", RUN_THAT_LIMITS_ITS_OWN_MEMORY_AND_READS_EVERY_BAR, str(DATA), str(REFINED_SET), FIRST_FOUR_MONTHS, way, str(more_it_may_hold), str(ITS_DECLARATION)]
    return subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", env=settings)


def test_a_run_let_hold_less_memory_than_the_data_it_reads_returns_the_rows_of_a_run_with_no_limit_and_a_read_that_copies_fails_under_the_same_limit():
    files = [REFINED_SET / "bars_1min" / f"month={month}.parquet" for month in FIRST_FOUR_MONTHS.split(",")]
    if not all(file.exists() for file in files):
        pytest.skip(f"the refined set is not on this machine: {files[0]}")
    runs = {"limited": run_started("through the Context", MORE_A_LIMITED_RUN_MAY_HOLD), "not limited": run_started("through the Context", 0), "limited, copying": run_started("by copying", MORE_A_LIMITED_RUN_MAY_HOLD)}
    ended = {name: (run.communicate(), run.returncode) for name, run in runs.items()}
    assert ended["limited"][1] == 0 and ended["not limited"][1] == 0, (ended["limited"][0][1][-2000:], ended["not limited"][0][1][-2000:])
    limited, not_limited = json.loads(ended["limited"][0][0]), json.loads(ended["not limited"][0][0])
    assert limited["rows"] == not_limited["rows"] and limited["sums"] == not_limited["sums"]
    counted_in_the_parquet_files = pl.scan_parquet(files).select(pl.len().alias("rows"), pl.col("trades").sum()).collect().row(0)
    assert (limited["rows"], int(limited["sums"]["trades"])) == counted_in_the_parquet_files and limited["rows"] > 18_000_000
    one_gigabyte = 1024 ** 3
    assert limited["bytes of the copy"] > one_gigabyte and limited["may hold"] < limited["bytes of the copy"] / 3
    assert limited["most held while reading"] <= limited["may hold"]
    assert not_limited["most held while reading"] - not_limited["held once the copy is made"] < MORE_A_LIMITED_RUN_MAY_HOLD
    limit_bites = ended["limited, copying"][1] != 0 and ended["limited, copying"][0][0] == ""
    assert limit_bites, ended["limited, copying"]

import re
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from dokimos.core.sessions import AFTER_HOURS, CLOSED, PRE_MARKET, REGULAR, SESSION_TYPES, session_types, sessions_read_from

REFINED_SET = Path(__file__).resolve().parents[4] / "archive" / "data" / "refined" / "sp500"
MOMENT = pl.Datetime("ns", "UTC")
COLUMNS = {"day": pl.Date, "pre_market_start": MOMENT, "session_start": MOMENT, "session_end": MOMENT, "after_hours_end": MOMENT}


def in_new_york(day, hour, minute):
    return datetime(2021, 11, day, hour, minute, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)


def day_of_november_2021(day, pre_market=(4, 0), opens=(9, 30), closes=(16, 0), ends=(20, 0)):
    return (date(2021, 11, day), *[in_new_york(day, *time_of_day) for time_of_day in (pre_market, opens, closes, ends)])


def moments(*python_moments):
    return pl.Series("start", list(python_moments), dtype=MOMENT)


def one_nanosecond_before(these_moments):
    return (these_moments.dt.epoch("ns") - 1).cast(MOMENT)


def wednesday_the_half_day_and_the_monday_around_thanksgiving():
    half_day = day_of_november_2021(26, closes=(13, 0), ends=(17, 0))
    newest_first = [day_of_november_2021(29), half_day, day_of_november_2021(24)]
    return pl.DataFrame(newest_first, schema=COLUMNS, orient="row")


def test_a_moment_has_the_type_of_the_span_it_falls_in_and_the_end_of_each_span_belongs_to_the_next():
    sessions = wednesday_the_half_day_and_the_monday_around_thanksgiving()
    where_each_span_begins = moments(
        in_new_york(24, 4, 0), in_new_york(24, 9, 30), in_new_york(24, 16, 0), in_new_york(24, 20, 0),
        in_new_york(26, 4, 0), in_new_york(26, 9, 30), in_new_york(26, 13, 0), in_new_york(26, 17, 0),
    )
    from_each_beginning = session_types(where_each_span_begins, sessions)
    assert from_each_beginning.dtype == SESSION_TYPES and from_each_beginning.name == "session_type"
    assert from_each_beginning.to_list() == [PRE_MARKET, REGULAR, AFTER_HOURS, CLOSED, PRE_MARKET, REGULAR, AFTER_HOURS, CLOSED]
    set_says_nothing_before_its_first_day = None
    assert session_types(one_nanosecond_before(where_each_span_begins), sessions).to_list() == [
        set_says_nothing_before_its_first_day, PRE_MARKET, REGULAR, AFTER_HOURS, CLOSED, PRE_MARKET, REGULAR, AFTER_HOURS,
    ]


# A market open round the clock: each day's hours after the close end at midnight in New York, as the next day's hours
# before the open begin.
def test_where_one_day_s_hours_end_as_the_next_day_s_begin_that_moment_begins_the_next_day():
    days = [(date(2021, 11, day), in_new_york(day, 0, 0), in_new_york(day, 9, 30), in_new_york(day, 16, 0), in_new_york(day + 1, 0, 0)) for day in (22, 23)]
    sessions = pl.DataFrame(days, schema=COLUMNS, orient="row")
    asked = moments(in_new_york(22, 23, 0), in_new_york(23, 0, 0), in_new_york(23, 3, 0))
    assert session_types(asked, sessions).to_list() == [AFTER_HOURS, PRE_MARKET, PRE_MARKET]


def test_sessions_whose_moments_name_no_zone_are_refused(tmp_path):
    with_no_zone = wednesday_the_half_day_and_the_monday_around_thanksgiving().with_columns(pl.col("session_start").dt.replace_time_zone(None))
    with_no_zone.write_parquet(tmp_path / "sessions.parquet")
    with pytest.raises(ValueError, match=re.escape("sessions.parquet holds session_start as Datetime(time_unit='ns', time_zone=None): a moment is a time that names its zone")):
        sessions_read_from(tmp_path / "sessions.parquet")


def test_the_market_is_closed_on_a_holiday_and_a_weekend_and_a_moment_outside_the_days_stated_has_no_type():
    sessions = wednesday_the_half_day_and_the_monday_around_thanksgiving()
    on_thanksgiving, half_past_one_on_the_half_day, six_in_the_evening_of_the_half_day = in_new_york(25, 10, 0), in_new_york(26, 13, 30), in_new_york(26, 18, 0)
    on_the_saturday, as_the_last_day_s_after_hours_end, week_before_the_first_day = in_new_york(27, 12, 0), in_new_york(29, 20, 0), in_new_york(17, 10, 0)
    asked = moments(on_thanksgiving, half_past_one_on_the_half_day, six_in_the_evening_of_the_half_day, on_the_saturday, as_the_last_day_s_after_hours_end, week_before_the_first_day)
    assert session_types(asked, sessions).to_list() == [CLOSED, AFTER_HOURS, CLOSED, CLOSED, None, None]
    in_the_last_minute_of_the_last_day = one_nanosecond_before(moments(as_the_last_day_s_after_hours_end))
    assert session_types(in_the_last_minute_of_the_last_day, sessions).to_list() == [AFTER_HOURS]
    assert session_types(moments(), sessions).to_list() == []


def test_a_span_of_no_length_holds_no_moment():
    with_no_pre_market_and_no_after_hours = day_of_november_2021(24, pre_market=(9, 30), ends=(16, 0))
    sessions = pl.DataFrame([day_of_november_2021(23), with_no_pre_market_and_no_after_hours, day_of_november_2021(26)], schema=COLUMNS, orient="row")
    as_the_session_opens, as_it_closes = moments(in_new_york(24, 9, 30)), moments(in_new_york(24, 16, 0))
    assert session_types(as_the_session_opens, sessions).to_list() == [REGULAR] and session_types(one_nanosecond_before(as_the_session_opens), sessions).to_list() == [CLOSED]
    assert session_types(as_it_closes, sessions).to_list() == [CLOSED] and session_types(one_nanosecond_before(as_it_closes), sessions).to_list() == [REGULAR]


def test_the_sessions_of_a_dataset_are_read_from_their_file_in_the_order_of_their_days(tmp_path):
    written = wednesday_the_half_day_and_the_monday_around_thanksgiving()
    written.write_parquet(tmp_path / "sessions.parquet")
    sessions = sessions_read_from(tmp_path / "sessions.parquet")
    assert sessions.schema == COLUMNS and sessions.columns == list(COLUMNS)
    assert sessions["day"].to_list() == [date(2021, 11, 24), date(2021, 11, 26), date(2021, 11, 29)]
    assert sessions.equals(written.sort("day"))


def test_on_the_real_set_each_minute_bar_has_the_session_type_a_plain_polars_computation_gives():
    november = REFINED_SET / "bars_1min" / "month=2021-11.parquet"
    if not november.exists():
        pytest.skip(f"the refined set is not on this machine: {november}")
    sessions = sessions_read_from(REFINED_SET / "sessions.parquet")
    assert sessions.schema == COLUMNS and sessions["day"].is_sorted() and sessions["day"].n_unique() == sessions.height
    bars = pl.read_parquet(november, columns=["start"])
    of_the_package = session_types(bars["start"], sessions)
    with_their_day = bars.with_columns(pl.col("start").dt.convert_time_zone("America/New_York").dt.date().alias("day")).join(sessions, on="day", how="left", maintain_order="left")
    plainly = with_their_day.select(
        pl.when(pl.col("pre_market_start").is_null() | (pl.col("start") < pl.col("pre_market_start")) | (pl.col("start") >= pl.col("after_hours_end"))).then(pl.lit(CLOSED))
        .when(pl.col("start") < pl.col("session_start")).then(pl.lit(PRE_MARKET))
        .when(pl.col("start") < pl.col("session_end")).then(pl.lit(REGULAR))
        .otherwise(pl.lit(AFTER_HOURS)).alias("session_type")
    )["session_type"]
    assert of_the_package.len() == bars.height and (of_the_package.cast(pl.String) == plainly).all()
    bars_of_each_type = dict(of_the_package.value_counts().rows())
    assert set(bars_of_each_type) == {PRE_MARKET, REGULAR, AFTER_HOURS} and bars_of_each_type[REGULAR] > bars_of_each_type[PRE_MARKET] > bars_of_each_type[AFTER_HOURS]
    half_past_one_and_six_in_the_evening_of_the_half_day = moments(in_new_york(26, 13, 30), in_new_york(26, 18, 0))
    assert session_types(half_past_one_and_six_in_the_evening_of_the_half_day, sessions).to_list() == [AFTER_HOURS, CLOSED]

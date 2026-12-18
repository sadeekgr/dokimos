import json
from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from dokimos.core.sessions import ALWAYS_OPEN
from dokimos.data.declarations import Dataset, KnownTime, SeriesTable, StaysTable, dataset_declared_in
from dokimos.data.universes import Universe, universe_declared_in
from dokimos.information.context import Context, ServedDataset
from dokimos.information.working_copy import WorkingCopy

DATA = Path(__file__).resolve().parents[4] / "archive" / "data"
REFINED_SET = DATA / "refined" / "sp500"
CONFIGS = Path(__file__).resolve().parents[3] / "configs"
MOMENT = pl.Datetime("ns", "UTC")
SESSIONS = {"day": pl.Date, "pre_market_start": MOMENT, "session_start": MOMENT, "session_end": MOMENT, "after_hours_end": MOMENT}

MONDAY, TUESDAY, WEDNESDAY, THURSDAY, FRIDAY, NEXT_MONDAY = [date(2021, 11, day) for day in (22, 23, 24, 25, 26, 29)]
FUNDS = Dataset(
    name="funds", subjects_table="funds", subjects_column="fund", sessions="calendar",
    series=(SeriesTable(name="values", interval="1day", subject="fund", time="date", start="opens_at", known_times=(KnownTime(("value",), column="published_at"),)),),
    stays=(StaysTable(name="listed", subject="fund", first_day="joined", last_day="left", first_day_known_at="joined_known_at", last_day_known_at="left_known_at"),),
)
LISTED_FUNDS = Universe(name="listed_funds", dataset="funds", stays="listed")


def at(day, hour, minute=0):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=timezone.utc)


def nanoseconds(moment):
    return pl.Series([moment], dtype=MOMENT).dt.epoch("ns").item()


def funds_in(data_folder):
    folder = data_folder / "refined" / "funds"
    folder.mkdir(parents=True)
    pl.DataFrame({"fund": ["F1", "F2", "F3", "F4"]}).write_parquet(folder / "funds.parquet")
    days = [(day, at(day, 8), at(day, 8), at(day, 16), at(day, 16)) for day in (MONDAY, TUESDAY, WEDNESDAY, THURSDAY, FRIDAY, NEXT_MONDAY)]
    pl.DataFrame(days, schema=SESSIONS, orient="row").write_parquet(folder / "calendar.parquet")
    valued_on = {"F1": [MONDAY, TUESDAY, WEDNESDAY, THURSDAY, FRIDAY], "F2": [WEDNESDAY, THURSDAY, FRIDAY], "F3": [MONDAY, TUESDAY, WEDNESDAY, THURSDAY, FRIDAY]}
    values = [(fund, day, at(day, 8), float(day.day), at(day, 17)) for fund, its_days in valued_on.items() for day in its_days]
    pl.DataFrame(values, schema={"fund": pl.String, "date": pl.Date, "opens_at": MOMENT, "value": pl.Float64, "published_at": MOMENT}, orient="row").write_parquet(folder / "values.parquet")
    stays = [
        ("F1", None, WEDNESDAY, None, None),
        ("F2", WEDNESDAY, FRIDAY, None, None),
        ("F3", TUESDAY, TUESDAY, None, None),
        ("F3", FRIDAY, None, at(FRIDAY, 12), None),
        ("F4", THURSDAY, THURSDAY, None, at(NEXT_MONDAY, 9)),
    ]
    pl.DataFrame(stays, schema={"fund": pl.String, "joined": pl.Date, "left": pl.Date, "joined_known_at": MOMENT, "left_known_at": MOMENT}, orient="row").write_parquet(folder / "listed.parquet")
    return folder


def held(funds, moment, universe=LISTED_FUNDS):
    return Context([funds], moment, universe=universe).universe()


# The funds' first session starts at 8:00 on Monday. At 6:00 a universe that names F2 and F1 holds none of them where
# the funds keep that calendar, and both where they are always open, in the dataset's order, at a moment of that one
# session type. Aged in sessions, it is refused where they are always open.
def test_a_universe_of_a_dataset_always_open_holds_the_subjects_it_names_at_any_moment(tmp_path):
    folder = funds_in(tmp_path)
    with WorkingCopy(tmp_path) as working_copy:
        on_its_calendar, always_open = ServedDataset(FUNDS, folder, working_copy), ServedDataset(replace(FUNDS, sessions=ALWAYS_OPEN), folder, working_copy)
        named = Universe(name="named", dataset="funds", subjects=("F2", "F1"))
        assert (held(on_its_calendar, at(MONDAY, 6), named), held(always_open, at(MONDAY, 6), named)) == ([], ["F1", "F2"])
        assert Context([always_open], at(MONDAY, 6)).session_type() == ALWAYS_OPEN
        with pytest.raises(ValueError, match="funds has no trading days, so it tells no age in sessions"):
            held(always_open, at(MONDAY, 6), replace(named, min_age_sessions=1, aged_by="values"))


def test_a_universe_holds_the_subjects_whose_stay_holds_at_the_moment_from_the_start_of_its_first_day_to_the_start_of_the_session_after_its_last(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        dataset_says_nothing_before_its_first_day = held(funds, nanoseconds(at(MONDAY, 8)) - 1) == []
        stay_with_no_first_day_began_before_the_dataset = held(funds, at(MONDAY, 8)) == ["F1"]
        assert dataset_says_nothing_before_its_first_day and stay_with_no_first_day_began_before_the_dataset
        assert held(funds, nanoseconds(at(TUESDAY, 8)) - 1) == ["F1"] and held(funds, at(TUESDAY, 8)) == ["F1", "F3"]
        stay_of_one_day_ends_as_the_next_session_begins = held(funds, nanoseconds(at(WEDNESDAY, 8)) - 1) == ["F1", "F3"] and held(funds, at(WEDNESDAY, 8)) == ["F1", "F2"]
        assert stay_of_one_day_ends_as_the_next_session_begins
        assert held(funds, at(THURSDAY, 8)) == ["F2", "F4"]
        first_day_known_later_counts_from_when_it_was_known = held(funds, nanoseconds(at(FRIDAY, 12)) - 1) == ["F2", "F4"] and held(funds, at(FRIDAY, 12)) == ["F2", "F3", "F4"]
        assert first_day_known_later_counts_from_when_it_was_known
        stay_that_ends_on_a_friday_holds_over_the_weekend = held(funds, datetime(2021, 11, 27, 12, 0, tzinfo=timezone.utc)) == ["F2", "F3", "F4"] and held(funds, at(NEXT_MONDAY, 8)) == ["F3", "F4"]
        assert stay_that_ends_on_a_friday_holds_over_the_weekend
        last_day_known_later_counts_until_it_was_known = held(funds, nanoseconds(at(NEXT_MONDAY, 9)) - 1) == ["F3", "F4"] and held(funds, at(NEXT_MONDAY, 9)) == ["F3"]
        assert last_day_known_later_counts_until_it_was_known
        assert held(funds, datetime(2030, 1, 1, tzinfo=timezone.utc)) == ["F3"]


def test_a_universe_of_named_subjects_is_the_same_at_every_moment_after_the_dataset_s_first_day_and_names_only_subjects_of_the_dataset(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        two_named = Universe(name="two", dataset="funds", subjects=("F3", "F1"))
        assert [held(funds, moment, two_named) for moment in (at(MONDAY, 8), at(THURSDAY, 12), datetime(2030, 1, 1, tzinfo=timezone.utc))] == [["F1", "F3"]] * 3
        assert held(funds, nanoseconds(at(MONDAY, 8)) - 1, two_named) == []
        with pytest.raises(KeyError, match="the universe one_unknown names subjects funds does not list: F9"):
            held(funds, at(MONDAY, 8), Universe(name="one_unknown", dataset="funds", subjects=("F1", "F9")))


def test_an_age_leaves_a_subject_out_until_its_first_row_lies_that_many_sessions_back_and_one_there_from_the_first_day_is_let_through_and_said(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        seasoned = replace(LISTED_FUNDS, name="seasoned", min_age_sessions=2, aged_by="values")
        on_tuesday = Context([funds], at(TUESDAY, 8), universe=seasoned)
        there_from_the_first_day_so_of_an_age_the_dataset_cannot_tell = on_tuesday.universe() == ["F1", "F3"] and on_tuesday.of_unknown_age == ["F1", "F3"]
        assert there_from_the_first_day_so_of_an_age_the_dataset_cannot_tell
        on_wednesday = Context([funds], at(WEDNESDAY, 8), universe=seasoned)
        new_fund_is_too_young_and_the_old_one_now_counts_two_sessions = on_wednesday.universe() == ["F1"] and on_wednesday.of_unknown_age == []
        assert new_fund_is_too_young_and_the_old_one_now_counts_two_sessions
        assert held(funds, at(THURSDAY, 8), seasoned) == []
        fund_with_no_row_is_never_old_enough = held(funds, at(FRIDAY, 12), seasoned) == ["F2", "F3"] and held(funds, at(FRIDAY, 12)) == ["F2", "F3", "F4"]
        assert fund_with_no_row_is_never_old_enough
        assert held(funds, at(FRIDAY, 8) , replace(seasoned, min_age_sessions=3)) == [] and held(funds, at(NEXT_MONDAY, 8), replace(seasoned, min_age_sessions=3)) == ["F3"]
        named_and_seasoned = Universe(name="named", dataset="funds", subjects=("F1", "F2", "F4"), min_age_sessions=1, aged_by="values")
        assert held(funds, at(WEDNESDAY, 8), named_and_seasoned) == ["F1"] and held(funds, at(THURSDAY, 8), named_and_seasoned) == ["F1", "F2"]


def test_a_read_that_names_no_securities_takes_those_of_the_universe_at_now(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        on_wednesday_evening = Context([funds], at(WEDNESDAY, 17), universe=LISTED_FUNDS)
        assert on_wednesday_evening.bars("1day", values=("value",), lookback=1).rows() == [("F1", WEDNESDAY, 24.0), ("F2", WEDNESDAY, 24.0)]
        history_of_today_s_members = on_wednesday_evening.bars("1day", values=("value",))["fund"].to_list() == ["F1", "F1", "F1", "F2"]
        assert history_of_today_s_members
        assert on_wednesday_evening.bars("1day", values=("value",), subjects=["F3"], lookback=1).rows() == [("F3", WEDNESDAY, 24.0)]
        with pytest.raises(ValueError, match="this Context was given no universe"):
            Context([funds], at(WEDNESDAY, 17)).bars("1day", values=("value",))
        with pytest.raises(ValueError, match="the universe elsewhere is of the dataset rates, which this Context does not hold"):
            Context([funds], at(WEDNESDAY, 17), universe=Universe(name="elsewhere", dataset="rates", stays="listed"))
        with pytest.raises(ValueError, match="funds declares no table members"):
            held(funds, at(WEDNESDAY, 17), Universe(name="of_no_table", dataset="funds", stays="members"))


def test_a_universe_states_where_its_members_come_from_once_and_an_age_with_the_table_that_tells_it(tmp_path):
    with pytest.raises(ValueError, match="the universe both takes its members from a table of stays or names them, one of the two"):
        Universe(name="both", dataset="funds", stays="listed", subjects=("F1",))
    with pytest.raises(ValueError, match="the universe neither takes its members"):
        Universe(name="neither", dataset="funds")
    with pytest.raises(ValueError, match="the universe aged states an age together with the table that tells it, or neither"):
        Universe(name="aged", dataset="funds", stays="listed", min_age_sessions=5)
    with pytest.raises(ValueError, match="the universe newborn asks for an age of 0 sessions: one session is the least"):
        Universe(name="newborn", dataset="funds", stays="listed", min_age_sessions=0, aged_by="values")
    assert universe_declared_in(CONFIGS / "universes" / "sp500_members.json") == Universe(name="sp500_members", dataset="sp500", stays="sp500_membership")
    (tmp_path / "named.json").write_text(json.dumps({"name": "named", "dataset": "funds", "subjects": ["F1", "F3"], "min_age_sessions": 20, "aged_by": "values"}), encoding="utf-8")
    assert universe_declared_in(tmp_path / "named.json") == Universe(name="named", dataset="funds", subjects=("F1", "F3"), min_age_sessions=20, aged_by="values")


def in_new_york(*moment):
    return datetime(*moment, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)


ORGANON, TWITTER, MILLROSE, SANDISK, DT_MIDSTREAM, FUND = "US:OGN@2021-06-03", "US:TWTR@2021-01-04", "US:MRP@2025-02-07", "US:SNDK@2025-02-24", "US:DTM@2021-07-01", "US:SPY@2021-01-04"


@pytest.fixture(scope="module")
def real_set():
    if not (REFINED_SET / "sessions.parquet").exists():
        pytest.skip(f"the refined set is not on this machine: {REFINED_SET}")
    with WorkingCopy(DATA) as working_copy:
        yield ServedDataset(dataset_declared_in(CONFIGS / "datasets" / "sp500.json"), REFINED_SET, working_copy)


@pytest.fixture(scope="module")
def members_of_each_day_by_a_plain_polars_query():
    if not (REFINED_SET / "sessions.parquet").exists():
        pytest.skip(f"the refined set is not on this machine: {REFINED_SET}")
    days, stays = pl.read_parquet(REFINED_SET / "sessions.parquet").select("day").sort("day"), pl.read_parquet(REFINED_SET / "sp500_membership.parquet")
    in_its_stay = (pl.col("first_day").is_null() | (pl.col("first_day") <= pl.col("day"))) & (pl.col("last_day").is_null() | (pl.col("last_day") >= pl.col("day")))
    return days.join(stays.select("security", "first_day", "last_day"), how="cross").filter(in_its_stay).select("day", "security").sort("day", "security")


def test_on_every_day_of_the_real_set_the_universe_holds_the_members_a_plain_polars_query_gives(real_set, members_of_each_day_by_a_plain_polars_query):
    members = universe_declared_in(CONFIGS / "universes" / "sp500_members.json")
    of_each_day = {day: names for day, names in members_of_each_day_by_a_plain_polars_query.group_by("day", maintain_order=True).agg("security").rows()}
    assert members_of_each_day_by_a_plain_polars_query.height == 662_676 and len(of_each_day) == 1316
    assert (min(len(names) for names in of_each_day.values()), max(len(names) for names in of_each_day.values())) == (503, 506)
    day_before = None
    for day, as_its_pre_market_starts in zip(real_set.days, real_set.pre_market_starts):
        assert Context([real_set], as_its_pre_market_starts, universe=members).universe() == of_each_day[day], day
        nanosecond_before_it_is_still_the_day_before = Context([real_set], as_its_pre_market_starts - 1, universe=members).universe() == of_each_day.get(day_before, [])
        assert nanosecond_before_it_is_still_the_day_before, day
        day_before = day
    long_after_the_last_day = Context([real_set], in_new_york(2027, 6, 1, 12, 0), universe=members).universe()
    assert long_after_the_last_day == of_each_day[real_set.days[-1]] and len(long_after_the_last_day) == 503


def test_on_the_real_set_a_stay_counts_from_the_start_of_its_first_day_to_the_start_of_the_session_after_its_last(real_set):
    members = universe_declared_in(CONFIGS / "universes" / "sp500_members.json")
    minute_before_organon_s_first_pre_market, as_it_starts = Context([real_set], in_new_york(2021, 6, 3, 3, 59), universe=members).universe(), Context([real_set], in_new_york(2021, 6, 3, 4, 0), universe=members).universe()
    assert ORGANON not in minute_before_organon_s_first_pre_market and ORGANON in as_it_starts and (len(minute_before_organon_s_first_pre_market), len(as_it_starts)) == (505, 506)
    twitter_last_traded_on_the_27th_and_left_after_the_31st = [TWITTER in Context([real_set], moment, universe=members).universe() for moment in (in_new_york(2022, 10, 31, 19, 0), in_new_york(2022, 11, 1, 3, 59), in_new_york(2022, 11, 1, 4, 0))]
    assert twitter_last_traded_on_the_27th_and_left_after_the_31st == [True, True, False]
    millrose_is_a_member_before_it_first_trades = Context([real_set], in_new_york(2025, 1, 21, 10, 0), universe=members)
    assert MILLROSE in millrose_is_a_member_before_it_first_trades.universe()
    assert millrose_is_a_member_before_it_first_trades.bars("1day", values=("close",), subjects=[MILLROSE]).height == 0
    sandisk_has_two_stays = [SANDISK in Context([real_set], in_new_york(*day, 10, 0), universe=members).universe() for day in ((2025, 2, 21), (2025, 2, 24), (2025, 2, 25), (2025, 11, 26), (2025, 11, 28))]
    assert sandisk_has_two_stays == [False, True, False, False, True]
    dt_midstream_stays_one_day = [DT_MIDSTREAM in Context([real_set], in_new_york(2021, *day, 10, 0), universe=members).universe() for day in ((6, 30), (7, 1), (7, 2))]
    assert dt_midstream_stays_one_day == [False, True, False]
    fund_is_never_a_member = [FUND in Context([real_set], in_new_york(year, 6, 15, 10, 0), universe=members).universe() for year in range(2021, 2026)]
    assert fund_is_never_a_member == [False] * 5


def test_on_the_real_set_an_age_of_252_sessions_leaves_out_only_the_days_of_securities_new_to_the_set(real_set, members_of_each_day_by_a_plain_polars_query):
    seasoned = replace(universe_declared_in(CONFIGS / "universes" / "sp500_members.json"), name="seasoned", min_age_sessions=252, aged_by="bars_1day")
    first_bars = pl.concat([pl.read_parquet(file, columns=["security", "day"]) for file in sorted((REFINED_SET / "bars_1day").glob("*.parquet"))]).group_by("security").agg(pl.col("day").min().alias("first_bar"))
    place_of_each_day = {day: place for place, day in enumerate(real_set.days)}
    with_their_age = members_of_each_day_by_a_plain_polars_query.join(first_bars, on="security", how="left").with_columns(
        (pl.col("day").replace_strict(place_of_each_day, return_dtype=pl.Int32) - pl.col("first_bar").replace_strict(place_of_each_day, return_dtype=pl.Int32)).alias("sessions_since_its_first_bar"),
        (pl.col("first_bar") == real_set.days[0]).alias("there_from_the_first_day"),
    )
    too_young = (pl.col("sessions_since_its_first_bar") < 252) & ~pl.col("there_from_the_first_day")
    let_through = (pl.col("sessions_since_its_first_bar") < 252) & pl.col("there_from_the_first_day")
    assert (with_their_age.filter(too_young).height, with_their_age.filter(let_through).height) == (1_972, 127_113)
    eligible_by_polars = {day: names for day, names in with_their_age.filter(~too_young).group_by("day", maintain_order=True).agg("security").rows()}
    eligible, of_unknown_age = 0, 0
    for day, as_its_pre_market_starts in zip(real_set.days, real_set.pre_market_starts):
        context = Context([real_set], as_its_pre_market_starts, universe=seasoned)
        assert context.universe() == eligible_by_polars[day], day
        eligible, of_unknown_age = eligible + len(context.universe()), of_unknown_age + len(context.of_unknown_age)
    assert (eligible, of_unknown_age) == (662_676 - 1_972, 127_113)
    organon_s_first_day = real_set.days.index(date(2021, 6, 3))
    its_252nd_session_after = real_set.pre_market_starts[organon_s_first_day + 252]
    assert ORGANON not in Context([real_set], its_252nd_session_after - 1, universe=seasoned).universe() and ORGANON in Context([real_set], its_252nd_session_after, universe=seasoned).universe()


def test_on_the_real_set_a_read_of_the_universe_s_bars_is_the_plain_polars_query_s(real_set, members_of_each_day_by_a_plain_polars_query):
    members = universe_declared_in(CONFIGS / "universes" / "sp500_members.json")
    five_past_four = Context([real_set], in_new_york(2021, 3, 10, 16, 5), universe=members)
    of_the_members = five_past_four.bars("1day", values=("close",), lookback=1)
    that_day_s_members = members_of_each_day_by_a_plain_polars_query.filter(pl.col("day") == date(2021, 3, 10))["security"].to_list()
    assert five_past_four.universe() == that_day_s_members and len(that_day_s_members) == 505
    of_2021 = pl.read_parquet(REFINED_SET / "bars_1day" / "year=2021.parquet")
    known_by_five_past_four = of_2021.filter(pl.col("security").is_in(that_day_s_members) & (pl.col("close_known_at") <= in_new_york(2021, 3, 10, 16, 5)))
    last_close_of_each = known_by_five_past_four.sort("security", "day").group_by("security", maintain_order=True).tail(1).select("security", "day", "close")
    assert of_the_members.equals(last_close_of_each) and of_the_members.height == 505

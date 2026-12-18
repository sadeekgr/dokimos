import json
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from dokimos.data.declarations import Dataset, KnownTime, RevisedTable, UndatedTable, dataset_declared_in
from dokimos.data.universes import Universe
from dokimos.information.context import Context, ServedDataset
from dokimos.information.working_copy import WorkingCopy

DATA = Path(__file__).resolve().parents[4] / "archive" / "data"
MACRO_SET, SHARES_SET = DATA / "refined" / "macro", DATA / "refined" / "sp500"
CONFIGS = Path(__file__).resolve().parents[3] / "configs" / "datasets"
MOMENT = pl.Datetime("ns", "UTC")

# A dataset that is no market set and states no sessions: weather stations, where each stands, and the rain each
# reported for a month, which a later report can change or withdraw.
RAINFALL = RevisedTable(name="rainfall", subject="station", period="month", known_at="reported_at", values=("millimetres", "note"))
WHERE_EACH_STANDS = UndatedTable(name="stations", subject="station", values=("place", "altitude"))
WHO_KEEPS_EACH = UndatedTable(name="keepers", subject="station", values=("keeper",))
STATIONS = Dataset(name="stations", subjects_table="stations", subjects_column="station", revised=(RAINFALL,), undated=(WHERE_EACH_STANDS, WHO_KEEPS_EACH))
JANUARY, FEBRUARY, MARCH = date(2021, 1, 1), date(2021, 2, 1), date(2021, 3, 1)


def on(month, day, hour=10):
    return datetime(2021, month, day, hour, tzinfo=timezone.utc)


def nanoseconds(moment):
    return pl.Series([moment], dtype=MOMENT).dt.epoch("ns").item()


def stations_in(data_folder):
    folder = data_folder / "refined" / "stations"
    folder.mkdir(parents=True)
    stations = [("S1", "on the hill", 310.0), ("S2", "by the river", 12.0), ("S3", "at the harbour", 2.0), ("S4", None, None)]
    pl.DataFrame(stations, schema={"station": pl.String, "place": pl.String, "altitude": pl.Float64}, orient="row").write_parquet(folder / "stations.parquet")
    reports = [
        ("S1", JANUARY, on(2, 5), 50.0, "first count"),
        ("S1", JANUARY, on(3, 1, 9), 55.0, "a gauge read again"),
        ("S1", FEBRUARY, on(3, 5), 20.0, None),
        ("S1", FEBRUARY, on(4, 2), None, "withdrawn"),
        ("S1", FEBRUARY, on(4, 20), 22.0, "given again"),
        ("S1", MARCH, on(4, 5), 30.0, None),
        ("S2", JANUARY, on(2, 6), 70.0, None),
        ("S2", FEBRUARY, on(3, 6), 80.0, None),
        ("S3", JANUARY, None, 5.0, "never reported"),
        ("S3", FEBRUARY, on(3, 7), 6.0, None),
    ]
    columns = {"station": pl.String, "month": pl.Date, "reported_at": MOMENT, "millimetres": pl.Float64, "note": pl.String}
    pl.DataFrame(reports, schema=columns, orient="row").write_parquet(folder / "rainfall.parquet")
    in_another_order_than_the_stations = [("S3", "Ada"), ("S1", "Ben"), ("S2", "Cy")]
    pl.DataFrame(in_another_order_than_the_stations, schema={"station": pl.String, "keeper": pl.String}, orient="row").write_parquet(folder / "keepers.parquet")
    return folder


def rain(stations, moment, **asked):
    return Context([stations], moment).series("rainfall", values=("millimetres",), subjects=["S1", "S2"], **asked).select("station", "month", "millimetres").rows()


LONG_AFTER = datetime(2030, 1, 1, tzinfo=timezone.utc)


def test_a_period_is_served_as_its_last_release_known_at_now_stated_it_and_every_release_known_can_be_read(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        stations = ServedDataset(STATIONS, stations_in(tmp_path), working_copy)
        assert rain(stations, nanoseconds(on(2, 5)) - 1) == [] and rain(stations, on(2, 5)) == [("S1", JANUARY, 50.0)]
        assert rain(stations, on(2, 28)) == [("S1", JANUARY, 50.0), ("S2", JANUARY, 70.0)]
        later_release_takes_the_place_of_the_one_before = rain(stations, nanoseconds(on(3, 1, 9)) - 1)[0] == ("S1", JANUARY, 50.0) and rain(stations, on(3, 1, 9))[0] == ("S1", JANUARY, 55.0)
        assert later_release_takes_the_place_of_the_one_before
        release_that_withdraws_a_value_leaves_it_empty = rain(stations, on(4, 10)) == [("S1", JANUARY, 55.0), ("S1", FEBRUARY, None), ("S1", MARCH, 30.0), ("S2", JANUARY, 70.0), ("S2", FEBRUARY, 80.0)]
        assert release_that_withdraws_a_value_leaves_it_empty and rain(stations, on(4, 20))[1] == ("S1", FEBRUARY, 22.0)
        every_release = Context([stations], on(4, 10)).series("rainfall", subjects=["S1"], revisions="all")
        assert every_release.schema == {"station": pl.String, "month": pl.Date, "reported_at": MOMENT, "millimetres": pl.Float64, "note": pl.String}
        assert every_release.rows() == [
            ("S1", JANUARY, on(2, 5), 50.0, "first count"), ("S1", JANUARY, on(3, 1, 9), 55.0, "a gauge read again"),
            ("S1", FEBRUARY, on(3, 5), 20.0, None), ("S1", FEBRUARY, on(4, 2), None, "withdrawn"), ("S1", MARCH, on(4, 5), 30.0, None),
        ]
        latest_says_when_it_became_known = Context([stations], on(4, 10)).series("rainfall", values=("note", "millimetres"), subjects=["S1"]).rows()
        assert latest_says_when_it_became_known == [("S1", JANUARY, on(3, 1, 9), "a gauge read again", 55.0), ("S1", FEBRUARY, on(4, 2), "withdrawn", None), ("S1", MARCH, on(4, 5), None, 30.0)]
        long_after = Context([stations], LONG_AFTER)
        release_with_no_known_time_is_never_served = long_after.series("rainfall", values=("millimetres",), subjects=["S3"]).select("month", "millimetres").rows() == [(FEBRUARY, 6.0)]
        assert release_with_no_known_time_is_never_served and long_after.read_one_by_one == [("stations", "rainfall", "S3", "rainfall.parquet")]
        nothing_known = Context([stations], on(1, 1)).series("rainfall", values=("millimetres",), subjects=["S1", "S2"])
        assert nothing_known.height == 0 and nothing_known.schema == {"station": pl.String, "month": pl.Date, "reported_at": MOMENT, "millimetres": pl.Float64}
        its_bytes_lie_in_the_run_s_copy = [path.name for path in (working_copy.folder / stations.declared_as / "refined" / "stations").iterdir()] == ["rainfall.arrow"]
        assert its_bytes_lie_in_the_run_s_copy


def test_the_limits_of_a_revised_series_choose_periods_and_a_read_is_refused_where_it_asks_for_what_is_not_there(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        stations = ServedDataset(STATIONS, stations_in(tmp_path), working_copy)
        assert rain(stations, LONG_AFTER, since=FEBRUARY) == [("S1", FEBRUARY, 22.0), ("S1", MARCH, 30.0), ("S2", FEBRUARY, 80.0)]
        assert rain(stations, LONG_AFTER, until=FEBRUARY) == [("S1", JANUARY, 55.0), ("S2", JANUARY, 70.0)]
        assert rain(stations, LONG_AFTER, since=FEBRUARY, until=MARCH) == [("S1", FEBRUARY, 22.0), ("S2", FEBRUARY, 80.0)]
        last_periods_of_each = rain(stations, LONG_AFTER, lookback=1) == [("S1", MARCH, 30.0), ("S2", FEBRUARY, 80.0)]
        assert last_periods_of_each and rain(stations, LONG_AFTER, lookback=2) == [("S1", FEBRUARY, 22.0), ("S1", MARCH, 30.0), ("S2", JANUARY, 70.0), ("S2", FEBRUARY, 80.0)]
        assert rain(stations, LONG_AFTER, lookback=0) == [] and rain(stations, LONG_AFTER, lookback=1, until=MARCH) == [("S1", FEBRUARY, 22.0), ("S2", FEBRUARY, 80.0)]
        with_every_release_of_them = rain(stations, LONG_AFTER, lookback=2, revisions="all")
        assert with_every_release_of_them == [("S1", FEBRUARY, 20.0), ("S1", FEBRUARY, None), ("S1", FEBRUARY, 22.0), ("S1", MARCH, 30.0), ("S2", JANUARY, 70.0), ("S2", FEBRUARY, 80.0)]
        two_at_the_river = Universe(name="named", dataset="stations", subjects=("S2", "S3"))
        of_the_universe = Context([stations], LONG_AFTER, universe=two_at_the_river).series("rainfall", values=("millimetres",), lookback=1)
        assert of_the_universe.select("station", "month", "millimetres").rows() == [("S2", FEBRUARY, 80.0), ("S3", FEBRUARY, 6.0)]
        context = Context([stations], LONG_AFTER)
        with pytest.raises(ValueError, match="the series snowfall: the datasets that can answer are none, and the read names none"):
            context.series("snowfall", subjects=["S1"])
        with pytest.raises(ValueError, match="the revisions of rainfall are read as latest or all: asked for first"):
            context.series("rainfall", subjects=["S1"], revisions="first")
        for no_number_of_periods in (timedelta(days=30), -1, 1.5):
            with pytest.raises(ValueError, match="a look-back over rainfall is a number of periods, nought or more"):
                context.series("rainfall", subjects=["S1"], lookback=no_number_of_periods)
        with pytest.raises(ValueError, match="rainfall serves millimetres, note, each asked for once: asked for month"):
            context.series("rainfall", values=("month",), subjects=["S1"])
        with pytest.raises(KeyError, match="S9"):
            context.series("rainfall", subjects=["S9"])
        with pytest.raises(ValueError, match="this Context was given no universe"):
            context.series("rainfall")


def test_a_table_that_states_no_time_is_served_at_every_moment_and_its_read_says_it_is_not_point_in_time(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        stations = ServedDataset(STATIONS, stations_in(tmp_path), working_copy)
        long_before, context = Context([stations], datetime(1990, 1, 1, tzinfo=timezone.utc)), Context([stations], LONG_AFTER)
        assert long_before.not_point_in_time == [] and context.not_point_in_time == []
        where = context.undated("stations", subjects=["S3", "S1"])
        in_the_dataset_s_order = where.rows() == [("S1", "on the hill", 310.0), ("S3", "at the harbour", 2.0)]
        assert in_the_dataset_s_order and where.schema == {"station": pl.String, "place": pl.String, "altitude": pl.Float64}
        same_at_every_moment = long_before.undated("stations", subjects=["S3", "S1"]).equals(where)
        assert same_at_every_moment and long_before.not_point_in_time == [("stations", "stations")]
        context.undated("stations", values=("altitude",), subjects=["S2"])
        it_is_said_once = context.not_point_in_time == [("stations", "stations")]
        assert it_is_said_once and context.undated("stations", values=("altitude", "place"), subjects=["S4", "S2"]).rows() == [("S2", 12.0, "by the river"), ("S4", None, None)]
        whatever_the_order_of_its_file = context.undated("keepers", subjects=["S3", "S2", "S1"]).rows() == [("S1", "Ben"), ("S2", "Cy"), ("S3", "Ada")]
        assert whatever_the_order_of_its_file and context.not_point_in_time == [("stations", "stations"), ("stations", "keepers")]
        station_with_no_row_has_none = context.undated("keepers", subjects=["S4", "S2"]).rows() == [("S2", "Cy")]
        assert station_with_no_row_has_none
        one_at_the_river = Universe(name="named", dataset="stations", subjects=("S2",))
        assert Context([stations], LONG_AFTER, universe=one_at_the_river).undated("stations", values=("place",)).rows() == [("S2", "by the river")]
        nothing_is_copied_for_it = not (working_copy.folder / stations.declared_as).exists()
        assert nothing_is_copied_for_it
        with pytest.raises(ValueError, match="the undated table rainfall: the datasets that can answer are none, and the read names none"):
            context.undated("rainfall", subjects=["S1"])
        for not_served in (("station",), ("place", "place"), ()):
            with pytest.raises(ValueError, match="stations serves place, altitude, each asked for once"):
                context.undated("stations", values=not_served, subjects=["S1"])
        with pytest.raises(KeyError, match="S9"):
            context.undated("stations", subjects=["S9"])
        with pytest.raises(ValueError, match="this Context was given no universe"):
            context.undated("stations")


def test_a_dataset_declares_its_tables_of_revised_values_and_those_that_state_no_time(tmp_path):
    written = {
        "name": "stations", "subjects_table": "stations", "subjects_column": "station",
        "revised": [{"name": "rainfall", "subject": "station", "period": "month", "known_at": "reported_at", "values": ["millimetres", "note"]}],
        "undated": [{"name": "stations", "subject": "station", "values": ["place", "altitude"]}, {"name": "keepers", "subject": "station", "values": ["keeper"]}],
    }
    (tmp_path / "stations.json").write_text(json.dumps(written), encoding="utf-8")
    declared = dataset_declared_in(tmp_path / "stations.json")
    assert declared == STATIONS and declared.series == () and declared.events == () and declared.sessions_table is None
    its_rows_are_laid_by_when_each_became_known = (RAINFALL.time, RAINFALL.start, RAINFALL.copy_lays_its_rows_by_when_they_are_served) == ("month", "reported_at", True)
    assert its_rows_are_laid_by_when_each_became_known and RAINFALL.known_times == (KnownTime(("millimetres", "note"), column="reported_at"),)
    assert (RAINFALL.interval, RAINFALL.session_type_from, RAINFALL.day, RAINFALL.end) == (None, None, None, None)
    worked_example = dataset_declared_in(CONFIGS / "macro.json")
    assert worked_example == Dataset(
        name="macro", subjects_table="series", subjects_column="series",
        revised=(RevisedTable(name="observations", subject="series", period="period", known_at="known_at", values=("value", "released_on")),),
        undated=(UndatedTable(name="series", subject="series", values=("title", "frequency", "units", "seasonal_adjustment")),),
    )
    (tmp_path / "misspelt.json").write_text(json.dumps({**written, "revised": [{**written["revised"][0], "knwon_at": "reported_at"}]}), encoding="utf-8")
    with pytest.raises(TypeError, match="knwon_at"):
        dataset_declared_in(tmp_path / "misspelt.json")


def in_new_york(*moment):
    return datetime(*moment, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)


CONSUMER_PRICES, TWO_YEAR_YIELD = "CPIAUCSL", "DGS2"


@pytest.fixture(scope="module")
def real_sets():
    if not (MACRO_SET / "observations.parquet").exists() or not (SHARES_SET / "sessions.parquet").exists():
        pytest.skip(f"the macro set or the refined set is not on this machine: {MACRO_SET}")
    with WorkingCopy(DATA) as working_copy:
        macro = ServedDataset(dataset_declared_in(CONFIGS / "macro.json"), MACRO_SET, working_copy)
        yield macro, ServedDataset(dataset_declared_in(CONFIGS / "sp500.json"), SHARES_SET, working_copy)


# The reference: a plain Polars query on the table's Parquet file. A row is known once its known time is at or before
# now. The latest of each period is its row with the latest known time among those. The limits choose periods.
def series_by_a_plain_polars_query(set_folder, table, securities, values, now, revisions, lookback=None, since=None, until=None):
    rows = pl.read_parquet(set_folder / f"{table.name}.parquet").filter(pl.col(table.subject).is_in(securities) & (pl.col(table.known_at).dt.epoch("ns") <= now))
    if since is not None:
        rows = rows.filter(pl.col(table.period) >= since)
    if until is not None:
        rows = rows.filter(pl.col(table.period) < until)
    in_order = rows.sort(table.subject, table.period, table.known_at)
    if revisions == "latest":
        in_order = in_order.group_by(table.subject, table.period, maintain_order=True).last()
    if lookback is not None:
        last_periods = in_order.select(table.subject, table.period).unique().sort(table.subject, table.period).group_by(table.subject, maintain_order=True).tail(lookback)
        in_order = in_order.join(last_periods, on=[table.subject, table.period], how="semi").sort(table.subject, table.period, table.known_at)
    return in_order.select(table.subject, table.period, table.known_at, *values)


def test_on_the_real_macro_set_a_series_read_is_the_one_a_plain_polars_query_gives(real_sets):
    macro, shares = real_sets
    table, every_series = macro.declaration.revised[0], macro.name_of_each_code
    chance = random.Random(20261125)
    long_after = Context([macro], in_new_york(2027, 6, 1, 12, 0))
    for revisions, rows_at_the_end in (("all", 127371), ("latest", 68517)):
        whole = long_after.series("observations", subjects=every_series, revisions=revisions)
        assert whole.height == rows_at_the_end and whole.columns == ["series", "period", "known_at", "value", "released_on"]
        assert whole.equals(series_by_a_plain_polars_query(MACRO_SET, table, every_series, table.values, long_after.now, revisions))
    one_day = 86_400_000_000_000
    known_times = pl.read_parquet(MACRO_SET / "observations.parquet")["known_at"].dt.epoch("ns").unique().sort().to_list()
    for case in range(150):
        now = chance.choice(known_times) + chance.choice([-1, 0, chance.randrange(40 * one_day)])
        securities = chance.choice([every_series, chance.sample(every_series, 3), [chance.choice(every_series)]])
        values = chance.choice([table.values, ("value",), ("released_on", "value")])
        revisions = chance.choice(["latest", "all"])
        lookback = chance.choice([None, None, 1, 12, 300])
        since = chance.choice([None, None, date(chance.randrange(1950, 2026), chance.randrange(1, 13), 1)])
        until = chance.choice([None, None, None, date(chance.randrange(1990, 2027), chance.randrange(1, 13), 15)])
        of_the_context = Context([macro], now).series("observations", values=values, subjects=securities, lookback=lookback, since=since, until=until, revisions=revisions)
        by_polars = series_by_a_plain_polars_query(MACRO_SET, table, securities, values, now, revisions, lookback, since, until)
        assert of_the_context.schema == by_polars.schema and of_the_context.equals(by_polars), (case, now, securities, values, revisions, lookback, since, until)
    assert long_after.read_one_by_one == [] and long_after.served_by_the_fallback == []


def test_on_the_real_macro_set_a_figure_is_seen_as_it_was_first_released_and_then_as_each_revision_left_it(real_sets):
    macro, shares = real_sets
    of_december_2020 = dict(values=("value",), subjects=[CONSUMER_PRICES], since=date(2020, 12, 1), until=date(2021, 1, 1))
    as_the_13th_of_january_ends_in_new_york = nanoseconds(datetime(2021, 1, 14, 5, tzinfo=timezone.utc))
    assert Context([macro], as_the_13th_of_january_ends_in_new_york - 1).series("observations", **of_december_2020).height == 0
    first_released = Context([macro], as_the_13th_of_january_ends_in_new_york).series("observations", **of_december_2020)
    assert first_released.rows() == [(CONSUMER_PRICES, date(2020, 12, 1), datetime(2021, 1, 14, 5, tzinfo=timezone.utc), 261.775)]
    assert Context([macro], in_new_york(2021, 2, 8, 23, 59)).series("observations", **of_december_2020)["value"].to_list() == [261.775]
    assert Context([macro], in_new_york(2021, 2, 9, 0, 0)).series("observations", **of_december_2020)["value"].to_list() == [261.56]
    assert Context([macro], in_new_york(2026, 11, 1, 12, 0)).series("observations", **of_december_2020)["value"].to_list() == [262.045]
    every_release = Context([macro], in_new_york(2026, 11, 1, 12, 0)).series("observations", revisions="all", **of_december_2020)
    assert every_release["value"].to_list() == [261.775, 261.56, 261.564, 262.035, 262.005, 262.045]
    known_in_march_2022 = Context([macro], in_new_york(2022, 3, 1, 12, 0)).series("observations", revisions="all", **of_december_2020)
    assert known_in_march_2022["value"].to_list() == [261.775, 261.56, 261.564]
    shown_for_a_day = dict(values=("value",), subjects=[TWO_YEAR_YIELD], since=date(2021, 6, 3), until=date(2021, 6, 4))
    assert Context([macro], in_new_york(2021, 6, 5, 12, 0)).series("observations", **shown_for_a_day)["value"].to_list() == [0.16]
    withdrawn_the_day_after = Context([macro], in_new_york(2021, 6, 6, 0, 0)).series("observations", **shown_for_a_day)["value"].to_list() == [None]
    assert withdrawn_the_day_after
    year_to_january_2021 = Context([macro], in_new_york(2021, 3, 1, 12, 0)).series("observations", values=("value",), subjects=[CONSUMER_PRICES], lookback=13)
    assert year_to_january_2021["period"].to_list()[0] == date(2020, 1, 1) and year_to_january_2021["period"].to_list()[-1] == date(2021, 1, 1)
    prices_rose_by_about_a_seventieth = year_to_january_2021["value"][-1] / year_to_january_2021["value"][0] - 1
    assert 0.013 < prices_rose_by_about_a_seventieth < 0.015


def test_on_the_real_sets_one_context_reads_shares_and_macro_figures_at_one_now_and_a_series_description_states_no_time(real_sets):
    macro, shares = real_sets
    on_the_10th_of_march = Context([shares, macro], in_new_york(2021, 3, 10, 16, 5))
    assert on_the_10th_of_march.bars("1day", values=("close",), subjects=["US:DIS@2021-01-04"], lookback=1).rows() == [("US:DIS@2021-01-04", date(2021, 3, 10), 195.06)]
    february_s_prices_were_released_that_morning = on_the_10th_of_march.series("observations", values=("value",), subjects=[CONSUMER_PRICES], lookback=1).select("period", "value").rows()
    assert february_s_prices_were_released_that_morning == [(date(2021, 1, 1), 262.231)]
    assert Context([shares, macro], in_new_york(2021, 3, 11, 0, 0)).series("observations", values=("value",), subjects=[CONSUMER_PRICES], lookback=1)["period"].to_list() == [date(2021, 2, 1)]
    described = on_the_10th_of_march.undated("series", values=("frequency", "units"), subjects=["GDP", CONSUMER_PRICES])
    assert described.rows() == [(CONSUMER_PRICES, "Monthly", "Index 1982-1984=100"), ("GDP", "Quarterly", "Billions of Dollars")]
    assert on_the_10th_of_march.not_point_in_time == [("macro", "series")]
    every_description = Context([macro], in_new_york(1950, 1, 1, 0, 0)).undated("series", subjects=macro.name_of_each_code)
    assert every_description.equals(pl.read_parquet(MACRO_SET / "series.parquet"))
    legend = pl.read_parquet(MACRO_SET / "legend.parquet").filter(pl.col("kind") == "times")
    set_says_when_a_value_is_known_in_the_column_declared = legend.filter(pl.col("table") == "observations").select("name", "meaning").rows() == [("value", "A range: the period that starts on period. Known: known_at.")]
    assert set_says_when_a_value_is_known_in_the_column_declared and macro.declaration.revised[0].known_at == "known_at"
    and_states_no_time_for_a_description = legend.filter(pl.col("table") == "series").height == 0
    assert and_states_no_time_for_a_description

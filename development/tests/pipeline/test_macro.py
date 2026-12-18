import gzip
import json
from datetime import date, datetime, timezone
from pathlib import Path

import polars as pl
import pytest

from pipeline.datasets.macro import MacroSet
from pipeline.shared.macro.observation_tables import OBSERVATIONS, SERIES_TABLE
from pipeline.standardise.macro.alfred import series_and_observations_of_alfred

RAW = Path(__file__).resolve().parents[3] / "archive" / "data" / "raw"
NEW_YORK = "America/New_York"
STILL_SHOWN = "9999-12-31"


def fetch(raw, fetched_on, shown_of_each_series):
    folder = raw / "alfred" / fetched_on
    folder.mkdir(parents=True)
    for name, shown in shown_of_each_series.items():
        observations = [{"realtime_start": released_on, "realtime_end": shown_until, "date": period, "value": value} for period, released_on, shown_until, value in shown]
        described = {"id": name, "title": f"The series {name}", "frequency": "Monthly", "units": "Percent", "seasonal_adjustment": "Not Seasonally Adjusted", "notes": "left out"}
        with gzip.open(folder / f"series_id={name}.json.gz", "wt", encoding="utf-8") as file:
            file.write(json.dumps({"series": described, "observations": observations}))


def raw_folder(raw):
    fetch(raw, "2025-01-01", {"OLD": [("2021-01-01", "2021-02-10", STILL_SHOWN, "9.0")]})
    of_x = [
        ("2021-01-01", "2021-02-10", "2021-03-09", "1.0"), ("2021-01-01", "2021-03-10", STILL_SHOWN, "1.5"),
        ("2021-02-01", "2021-03-10", "2021-04-09", "2.0"), ("2021-02-01", "2021-04-09", STILL_SHOWN, "2.0"),
        ("2021-03-01", "2021-04-10", "2021-05-09", "."), ("2021-03-01", "2021-05-10", "2021-06-30", "3.0"),
        ("2021-04-01", "2021-05-10", "2021-05-31", "4.0"), ("2021-04-01", "2021-06-15", STILL_SHOWN, "4.5"),
    ]
    fetch(raw, "2026-01-01", {"X": of_x, "A": [("2021-01-04", "2021-01-05", STILL_SHOWN, "0.25")]})


def as_a_day_ends_in_new_york(year, month, day, hour_in_utc):
    return datetime(year, month, day, hour_in_utc, tzinfo=timezone.utc)


def test_each_release_that_changed_a_value_is_a_row_known_at_the_end_of_its_day_and_a_value_withdrawn_is_a_row_with_none(tmp_path):
    raw_folder(tmp_path)
    files_read = set()
    series, observations, counted = series_and_observations_of_alfred(tmp_path, NEW_YORK, files_read)
    only_the_newest_fetch_is_read = sorted(path.parent.name + "/" + path.name for path in files_read) == ["2026-01-01/series_id=A.json.gz", "2026-01-01/series_id=X.json.gz"]
    assert only_the_newest_fetch_is_read
    assert series.schema == SERIES_TABLE.columns and series.rows() == [
        ("A", "The series A", "Monthly", "Percent", "Not Seasonally Adjusted"), ("X", "The series X", "Monthly", "Percent", "Not Seasonally Adjusted"),
    ]
    assert observations.schema == OBSERVATIONS.columns
    winter, summer = 5, 4
    assert observations.filter(pl.col("series") == "X").select("period", "known_at", "released_on", "value").rows() == [
        (date(2021, 1, 1), as_a_day_ends_in_new_york(2021, 2, 11, winter), date(2021, 2, 10), 1.0),
        (date(2021, 1, 1), as_a_day_ends_in_new_york(2021, 3, 11, winter), date(2021, 3, 10), 1.5),
        (date(2021, 2, 1), as_a_day_ends_in_new_york(2021, 3, 11, winter), date(2021, 3, 10), 2.0),
        (date(2021, 3, 1), as_a_day_ends_in_new_york(2021, 4, 11, summer), date(2021, 4, 10), None),
        (date(2021, 3, 1), as_a_day_ends_in_new_york(2021, 5, 11, summer), date(2021, 5, 10), 3.0),
        (date(2021, 3, 1), as_a_day_ends_in_new_york(2021, 7, 2, summer), date(2021, 7, 1), None),
        (date(2021, 4, 1), as_a_day_ends_in_new_york(2021, 5, 11, summer), date(2021, 5, 10), 4.0),
        (date(2021, 4, 1), as_a_day_ends_in_new_york(2021, 6, 2, summer), date(2021, 6, 1), None),
        (date(2021, 4, 1), as_a_day_ends_in_new_york(2021, 6, 16, summer), date(2021, 6, 15), 4.5),
    ]
    assert observations.filter(pl.col("series") == "A").select("period", "released_on", "value").rows() == [(date(2021, 1, 4), date(2021, 1, 5), 0.25)]
    assert counted == {"values the files show": 9, "of them with no value": 1, "rows added for a value withdrawn": 2, "repeats left out": 1}
    with pytest.raises(FileNotFoundError, match="holds no fetch"):
        (tmp_path / "empty" / "alfred").mkdir(parents=True)
        series_and_observations_of_alfred(tmp_path / "empty", NEW_YORK)


def test_the_macro_set_is_written_whole_with_its_legend_and_its_record(tmp_path):
    raw, refined = tmp_path / "raw", tmp_path / "refined" / "macro"
    raw_folder(raw)
    written = MacroSet(raw).write(refined)
    assert sorted(path.name for path, rows in written) == ["legend.parquet", "observations.parquet", "raw_files_read.parquet", "series.parquet"]
    assert sorted(path.name for path in refined.iterdir()) == ["file_identifiers.parquet", "legend.parquet", "observations.parquet", "raw_files_read.parquet", "series.parquet"]
    assert pl.read_parquet(refined / "observations.parquet").height == 10 and pl.read_parquet(refined / "series.parquet")["series"].to_list() == ["A", "X"]
    release_is_known_as_its_day_ends_in_new_york = pl.read_parquet(refined / "observations.parquet").equals(series_and_observations_of_alfred(raw, NEW_YORK)[1])
    assert release_is_known_as_its_day_ends_in_new_york and MacroSet.time_zone_of_a_release == NEW_YORK
    legend = pl.read_parquet(refined / "legend.parquet")
    legend_says_when_a_value_is_known = legend.filter((pl.col("table") == "observations") & (pl.col("kind") == "times")).select("name", "meaning").rows()
    assert legend_says_when_a_value_is_known == [("value", "A range: the period that starts on period. Known: known_at.")]
    descriptions_state_no_time = legend.filter((pl.col("table") == "series") & (pl.col("kind") == "times")).height == 0
    assert descriptions_state_no_time
    assert pl.read_parquet(refined / "raw_files_read.parquet")["file"].to_list() == ["alfred/2026-01-01/series_id=A.json.gz", "alfred/2026-01-01/series_id=X.json.gz"]
    assert pl.read_parquet(refined / "file_identifiers.parquet")["dataset"].unique().to_list() == ["refined/macro"]


def test_on_the_real_files_december_2020_s_consumer_prices_were_released_once_and_revised_five_times():
    if not (RAW / "alfred").exists():
        pytest.skip(f"the raw macro files are not on this machine: {RAW / 'alfred'}")
    series, observations, counted = series_and_observations_of_alfred(RAW, NEW_YORK)
    assert series["series"].to_list() == ["CPIAUCSL", "CPILFESL", "DGS10", "DGS2", "DTB3", "FEDFUNDS", "GDP", "INDPRO", "PAYEMS", "T10Y2Y", "UNRATE"]
    assert counted == {"values the files show": 222818, "of them with no value": 7784, "rows added for a value withdrawn": 1, "repeats left out": 95448}
    assert observations.height == 127371 and observations.unique(["series", "period", "known_at"]).height == 127371
    of_december_2020 = observations.filter((pl.col("series") == "CPIAUCSL") & (pl.col("period") == date(2020, 12, 1)))
    assert of_december_2020.select("released_on", "value").rows() == [
        (date(2021, 1, 13), 261.775), (date(2021, 2, 8), 261.56), (date(2022, 2, 8), 261.564), (date(2023, 2, 10), 262.035), (date(2024, 2, 9), 262.005), (date(2025, 2, 12), 262.045),
    ]
    assert of_december_2020["known_at"][0] == as_a_day_ends_in_new_york(2021, 1, 14, 5)
    shown_for_one_day_and_then_withdrawn = observations.filter((pl.col("series") == "DGS2") & (pl.col("period") == date(2021, 6, 3))).select("released_on", "value").rows()
    assert shown_for_one_day_and_then_withdrawn == [(date(2021, 6, 4), 0.16), (date(2021, 6, 5), None)]
    no_value_is_known_before_its_period_starts = observations.filter(pl.col("known_at").dt.date() <= pl.col("period")).height == 0
    assert no_value_is_known_before_its_period_starts

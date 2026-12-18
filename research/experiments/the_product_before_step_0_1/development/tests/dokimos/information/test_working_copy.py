import re
import struct
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import pyarrow as pa
import pytest

from dokimos.data.declarations import dataset_declared_in
from dokimos.information.working_copy import WorkingCopy, lock_on

ITS_DECLARATION = Path(__file__).resolve().parents[3] / "configs" / "datasets" / "sp500.json"
TABLE_OF_EACH_FOLDER = {table.name: table for table in dataset_declared_in(ITS_DECLARATION).series}
A, B, NEVER_TRADED = "US:A@2021-01-04", "US:B@2021-01-04", "US:C@2021-01-04"
MOMENT = pl.Datetime("ns", "UTC")
MINUTE_BARS = {
    "security": pl.String, "start": MOMENT, "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64, "volume": pl.Float64, "trades": pl.Int64,
    "source": pl.String, "doubts": pl.List(pl.String),
}
DAILY_BARS = {
    "security": pl.String, "day": pl.Date, "start": MOMENT, "end": MOMENT, "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64, "volume": pl.Float64,
    "open_known_at": MOMENT, "close_known_at": MOMENT, "open_source": pl.String, "high_source": pl.String, "low_source": pl.String, "close_source": pl.String, "volume_source": pl.String,
    "doubts": pl.List(pl.String),
}


def in_new_york(day, hour, minute):
    return datetime(2021, 11, day, hour, minute, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)


# The name the copy is told the declaration by, which gives it a folder of its own.
DECLARED_AS = "sp500-as-declared"


# What a dataset laid out as the declaration says hands the copy: the table of the file's folder, its securities in
# the order of their codes, its sessions, and the name of the declaration.
def what_the_copy_is_told(parquet_file):
    set_folder = Path(parquet_file).parent.parent
    names_of_the_subjects = pl.Enum(pl.read_parquet(set_folder / "securities.parquet")["security"])
    sessions = pl.read_parquet(set_folder / "sessions.parquet")
    return TABLE_OF_EACH_FOLDER[Path(parquet_file).parent.name], names_of_the_subjects, sessions, DECLARED_AS


def arrow_file_of(working_copy, parquet_file):
    return working_copy.arrow_file_of(parquet_file, *what_the_copy_is_told(parquet_file))


def minute_bar(security, day, hour, minute, close, trades, source, doubts):
    return (security, in_new_york(day, hour, minute), close, close + 0.5, close - 0.5, close, 100.0, trades, source, doubts)


def daily_bar(security, day, closes_at, open_known_at, close_known_at, volume_source="tiingo", doubts=()):
    volume = None if volume_source is None else 1000.0
    return (
        security, date(2021, 11, day), in_new_york(day, 9, 30), in_new_york(day, closes_at, 0), 10.0, 10.5, 9.5, 10.25, volume, open_known_at, close_known_at,
        "massive", "massive", "tiingo", "alpaca", volume_source, list(doubts),
    )


def small_set_in(data_folder):
    set_folder = data_folder / "refined" / "small"
    (set_folder / "bars_1min").mkdir(parents=True)
    (set_folder / "bars_1day").mkdir()
    pl.DataFrame({"security": [A, B, NEVER_TRADED], "security_kind": ["CS", "CS", "CS"], "doubts": [[], [], []]}, schema_overrides={"doubts": pl.List(pl.String)}).write_parquet(set_folder / "securities.parquet")
    full_day = (date(2021, 11, 24), in_new_york(24, 4, 0), in_new_york(24, 9, 30), in_new_york(24, 16, 0), in_new_york(24, 20, 0))
    half_day = (date(2021, 11, 26), in_new_york(26, 4, 0), in_new_york(26, 9, 30), in_new_york(26, 13, 0), in_new_york(26, 17, 0))
    sessions = pl.DataFrame([half_day, full_day], schema={"day": pl.Date, "pre_market_start": MOMENT, "session_start": MOMENT, "session_end": MOMENT, "after_hours_end": MOMENT}, orient="row")
    sessions.write_parquet(set_folder / "sessions.parquet")
    minute_bars = pl.DataFrame([
        minute_bar(A, 24, 9, 30, 10.25, 5, "alpaca", []),
        minute_bar(A, 24, 9, 31, 10.5, None, "hugging_face", ["from_a_less_trusted_source"]),
        minute_bar(B, 26, 12, 59, 20.0, 7, "alpaca", ["sources_differ"]),
    ], schema=MINUTE_BARS, orient="row")
    minute_bars.write_parquet(set_folder / "bars_1min" / "month=2021-11.parquet")
    daily_bars = pl.DataFrame([
        daily_bar(A, 24, 16, in_new_york(24, 9, 31), in_new_york(24, 16, 5)),
        daily_bar(A, 26, 13, None, in_new_york(26, 13, 1), doubts=["open_minute_not_found"]),
        daily_bar(B, 24, 16, in_new_york(24, 9, 31), None, volume_source=None, doubts=["close_minute_not_found", "volume_below_the_minute_bars_left_out"]),
    ], schema=DAILY_BARS, orient="row")
    daily_bars.write_parquet(set_folder / "bars_1day" / "year=2021.parquet")
    return set_folder, minute_bars, daily_bars


def rows_of(arrow_file):
    return pl.read_ipc(arrow_file.read_bytes())


def with_the_names_spelled_out(rows):
    return rows.with_columns(pl.col(pl.Enum).cast(pl.String))


def test_the_copy_of_a_file_holds_every_row_and_value_in_the_set_s_order_with_the_names_as_codes(tmp_path):
    set_folder, minute_bars, _ = small_set_in(tmp_path)
    with WorkingCopy(tmp_path) as working_copy:
        arrow_file = arrow_file_of(working_copy, set_folder / "bars_1min" / "month=2021-11.parquet")
        assert arrow_file == working_copy.folder / DECLARED_AS / "refined" / "small" / "bars_1min" / "month=2021-11.arrow"
        assert working_copy.folder.parent == tmp_path / "working_copy"
        rows = rows_of(arrow_file)
        assert with_the_names_spelled_out(rows).equals(minute_bars)
        code_is_the_security_s_place_in_the_set_s_securities = [0, 0, 1]
        assert rows["security"].to_physical().to_list() == code_is_the_security_s_place_in_the_set_s_securities
        assert rows["security"].dtype == pl.Enum([A, B, NEVER_TRADED]) and rows["source"].dtype == pl.Enum(["alpaca", "hugging_face"])
        as_bytes = arrow_file.read_bytes()
        assert pa.ipc.open_file(pa.BufferReader(as_bytes)).num_record_batches == 1
        closes_as_memory_holds_them = struct.pack("<3d", 10.25, 10.5, 20.0)
        assert closes_as_memory_holds_them in as_bytes
        assert working_copy.rows_out_of_order[arrow_file] == {"security": [], "start": []}
        made_at = arrow_file.stat().st_mtime_ns
        assert arrow_file_of(working_copy, set_folder / "bars_1min" / "month=2021-11.parquet") == arrow_file and arrow_file.stat().st_mtime_ns == made_at


def test_the_copy_of_the_daily_bars_also_holds_the_moment_each_open_and_close_is_served_from_the_end_of_the_day_s_hours_where_none_is_known(tmp_path):
    set_folder, _, daily_bars = small_set_in(tmp_path)
    with WorkingCopy(tmp_path) as working_copy:
        arrow_file = arrow_file_of(working_copy, set_folder / "bars_1day" / "year=2021.parquet")
        rows = rows_of(arrow_file)
        assert rows.columns == [*daily_bars.columns, "open_served_from", "close_served_from"]
        assert with_the_names_spelled_out(rows.drop("open_served_from", "close_served_from")).equals(daily_bars)
        half_day_s_hours_end_at_five, full_day_s_at_eight = in_new_york(26, 17, 0), in_new_york(24, 20, 0)
        assert rows.select("open_served_from", "close_served_from").rows() == [
            (in_new_york(24, 9, 31), in_new_york(24, 16, 5)), (half_day_s_hours_end_at_five, in_new_york(26, 13, 1)), (in_new_york(24, 9, 31), full_day_s_at_eight),
        ]
        assert rows.schema["open_served_from"] == MOMENT and rows.schema["close_served_from"] == MOMENT
        volume_with_no_source_keeps_none = rows["volume_source"].to_list() == ["tiingo", "tiingo", None]
        assert volume_with_no_source_keeps_none
        assert working_copy.rows_out_of_order[arrow_file] == {"security": [], "start": [], "open_served_from": [], "close_served_from": []}


def test_a_file_whose_rows_do_not_follow_their_securities_or_whose_moments_go_back_says_which_securities(tmp_path):
    set_folder, minute_bars, daily_bars = small_set_in(tmp_path)
    minute_bars.reverse().write_parquet(set_folder / "bars_1min" / "month=2021-12.parquet")
    known_a_day_before_the_day_before_it = pl.when(pl.col("day") == date(2021, 11, 26)).then(pl.lit(in_new_york(23, 16, 1), dtype=MOMENT)).otherwise(pl.col("close_known_at"))
    daily_bars.with_columns(known_a_day_before_the_day_before_it.alias("close_known_at")).write_parquet(set_folder / "bars_1day" / "year=2022.parquet")
    with WorkingCopy(tmp_path) as working_copy:
        newest_first = arrow_file_of(working_copy, set_folder / "bars_1min" / "month=2021-12.parquet")
        assert working_copy.rows_out_of_order[newest_first] == {"security": [A], "start": [A]}
        with_a_close_known_too_early = arrow_file_of(working_copy, set_folder / "bars_1day" / "year=2022.parquet")
        assert working_copy.rows_out_of_order[with_a_close_known_too_early] == {"security": [], "start": [], "open_served_from": [], "close_served_from": [A]}
        assert with_the_names_spelled_out(rows_of(newest_first)).equals(minute_bars.reverse())
        pl.concat([minute_bars.head(1), minute_bars]).write_parquet(set_folder / "bars_1min" / "month=2022-01.parquet")
        with_a_minute_held_twice = arrow_file_of(working_copy, set_folder / "bars_1min" / "month=2022-01.parquet")
        moment_equal_to_the_one_before_does_not_go_back = {"security": [], "start": []}
        assert working_copy.rows_out_of_order[with_a_minute_held_twice] == moment_equal_to_the_one_before_does_not_go_back
        no_close_known_on_a_day_whose_hours_the_set_does_not_state = pl.DataFrame([daily_bar(B, 29, 16, in_new_york(29, 9, 31), None)], schema=DAILY_BARS, orient="row")
        pl.concat([daily_bars, no_close_known_on_a_day_whose_hours_the_set_does_not_state]).write_parquet(set_folder / "bars_1day" / "year=2023.parquet")
        with_a_close_never_served = arrow_file_of(working_copy, set_folder / "bars_1day" / "year=2023.parquet")
        assert rows_of(with_a_close_never_served)["close_served_from"].to_list() == [in_new_york(24, 16, 5), in_new_york(26, 13, 1), in_new_york(24, 20, 0), None]
        row_with_no_moment_to_be_served_from_counts_as_out_of_order = {"security": [], "start": [], "open_served_from": [], "close_served_from": [B]}
        assert working_copy.rows_out_of_order[with_a_close_never_served] == row_with_no_moment_to_be_served_from_counts_as_out_of_order
        a_bar_that_starts_before_the_bar_before_it = pl.when(pl.col("day") == date(2021, 11, 26)).then(pl.lit(in_new_york(23, 9, 30), dtype=MOMENT)).otherwise(pl.col("start"))
        daily_bars.with_columns(a_bar_that_starts_before_the_bar_before_it.alias("start")).write_parquet(set_folder / "bars_1day" / "year=2024.parquet")
        with_a_start_that_goes_back = arrow_file_of(working_copy, set_folder / "bars_1day" / "year=2024.parquet")
        assert working_copy.rows_out_of_order[with_a_start_that_goes_back] == {"security": [], "start": [A], "open_served_from": [], "close_served_from": []}
        a_bar_with_no_start = pl.when(pl.col("day") == date(2021, 11, 26)).then(None).otherwise(pl.col("start"))
        daily_bars.with_columns(a_bar_with_no_start.alias("start")).write_parquet(set_folder / "bars_1day" / "year=2025.parquet")
        with pytest.raises(ValueError, match=re.escape(f"bars_1day holds rows with no start, of {A}: a row with no start lies nowhere in time")):
            arrow_file_of(working_copy, set_folder / "bars_1day" / "year=2025.parquet")


def test_a_moment_stored_as_a_date_or_with_no_zone_is_refused_and_one_in_another_zone_is_held_in_utc(tmp_path):
    set_folder, _, daily_bars = small_set_in(tmp_path)
    year = set_folder / "bars_1day" / "year=2022.parquet"
    with WorkingCopy(tmp_path) as working_copy:
        for stored, as_it_is_stored in ((pl.col("close_known_at").dt.date(), "Date"), (pl.col("close_known_at").dt.replace_time_zone(None), "Datetime(time_unit='ns', time_zone=None)")):
            daily_bars.with_columns(stored).write_parquet(year)
            with pytest.raises(ValueError, match=re.escape(f"bars_1day holds close_known_at as {as_it_is_stored}: a moment is a time that names its zone")):
                arrow_file_of(working_copy, year)
        in_new_york_to_the_microsecond = pl.col("close_known_at").dt.convert_time_zone("America/New_York").dt.cast_time_unit("us")
        daily_bars.with_columns(in_new_york_to_the_microsecond).write_parquet(year)
        held = rows_of(arrow_file_of(working_copy, year))
        assert held.schema["close_known_at"] == MOMENT and held["close_known_at"].to_list() == daily_bars["close_known_at"].to_list()


def test_a_file_served_by_two_declarations_has_a_copy_for_each(tmp_path):
    set_folder, _, _ = small_set_in(tmp_path)
    month = set_folder / "bars_1min" / "month=2021-11.parquet"
    table, names_of_the_subjects, sessions, declared_as = what_the_copy_is_told(month)
    with WorkingCopy(tmp_path) as working_copy:
        one = working_copy.arrow_file_of(month, table, names_of_the_subjects, sessions, "first")
        names_the_other_way_round = pl.Enum([NEVER_TRADED, B, A])
        other = working_copy.arrow_file_of(month, table, names_the_other_way_round, sessions, "second")
        each_holds_the_codes_of_its_own_declaration = rows_of(one)["security"].to_physical().to_list() == [0, 0, 1] and rows_of(other)["security"].to_physical().to_list() == [2, 2, 1]
        assert one != other and each_holds_the_codes_of_its_own_declaration
        assert working_copy.arrow_file_of(month, table, names_of_the_subjects, sessions, "first") == one


def test_a_run_s_folder_holds_its_mark_while_the_run_lasts_and_is_gone_when_it_ends(tmp_path):
    set_folder, _, _ = small_set_in(tmp_path)
    working_copy = WorkingCopy(tmp_path)
    folder = working_copy.folder
    in_november = working_copy.subjects_in(set_folder / "bars_1min" / "month=2021-11.parquet", TABLE_OF_EACH_FOLDER["bars_1min"])
    subjects_of_a_file_are_told_with_no_copy_made = in_november == {A, B} and [path.name for path in folder.iterdir()] == ["in_use"]
    assert subjects_of_a_file_are_told_with_no_copy_made and working_copy.subjects_in(set_folder / "bars_1day" / "year=2021.parquet", TABLE_OF_EACH_FOLDER["bars_1day"]) == {A, B}
    arrow_file_of(working_copy, set_folder / "bars_1min" / "month=2021-11.parquet")
    assert folder.is_dir() and (folder / "in_use").is_file() and folder.name.startswith("run=")
    working_copy.close()
    assert not folder.exists() and [path.name for path in (tmp_path / "working_copy").iterdir()] == ["folders.lock"]
    with WorkingCopy(tmp_path) as another:
        folder_of_another = another.folder
        assert folder_of_another.is_dir() and folder_of_another != folder
    assert not folder_of_another.exists()


def test_a_run_starts_and_ends_only_while_no_other_run_is_starting_or_ending(tmp_path):
    of_every_run = tmp_path / "working_copy"
    of_every_run.mkdir()
    held_by_a_run_that_is_starting = lock_on(of_every_run / "folders.lock")
    with ThreadPoolExecutor(max_workers=1) as another_thread:
        starting = another_thread.submit(WorkingCopy, tmp_path)
        time.sleep(0.2)
        it_waits_and_has_made_no_folder = not starting.done() and [path.name for path in of_every_run.iterdir()] == ["folders.lock"]
        assert it_waits_and_has_made_no_folder
        held_by_a_run_that_is_starting.close()
        working_copy = starting.result(timeout=10)
        assert working_copy.folder.is_dir() and (working_copy.folder / "in_use").is_file()
        held_by_a_run_that_is_ending = lock_on(of_every_run / "folders.lock")
        ending = another_thread.submit(working_copy.close)
        time.sleep(0.2)
        it_waits_and_has_deleted_nothing = not ending.done() and (working_copy.folder / "in_use").is_file()
        assert it_waits_and_has_deleted_nothing
        held_by_a_run_that_is_ending.close()
        ending.result(timeout=10)
        assert not working_copy.folder.exists()
        free_again = lock_on(of_every_run / "folders.lock")
        assert free_again is not None
        free_again.close()


RUN_THAT_ENDS_WITHOUT_DELETING_ITS_COPY = """
import os, sys
from pathlib import Path
from dokimos.data.declarations import dataset_declared_in
from dokimos.information.context import ServedDataset
from dokimos.information.working_copy import WorkingCopy
working_copy = WorkingCopy(sys.argv[1])
dataset = ServedDataset(dataset_declared_in(sys.argv[3]), Path(sys.argv[2]).parent.parent, working_copy)
dataset.file_of_the_copy(dataset.table_of_bars("1min"), Path(sys.argv[2]))
print(working_copy.folder, flush=True)
os._exit(1)
"""


def test_the_folder_of_a_run_that_ended_is_deleted_by_the_next_run_and_the_folder_of_a_run_under_way_is_left_alone(tmp_path):
    set_folder, _, _ = small_set_in(tmp_path)
    month = set_folder / "bars_1min" / "month=2021-11.parquet"
    under_way = WorkingCopy(tmp_path)
    its_file = arrow_file_of(under_way, month)
    crashed = subprocess.run([sys.executable, "-c", RUN_THAT_ENDS_WITHOUT_DELETING_ITS_COPY, str(tmp_path), str(month), str(ITS_DECLARATION)], capture_output=True, text=True)
    left_by_the_crash = Path(crashed.stdout.strip())
    assert crashed.returncode == 1 and left_by_the_crash.is_dir() and [path.name for path in left_by_the_crash.rglob("*.arrow")] == ["month=2021-11.arrow"]
    of_every_run = tmp_path / "working_copy"
    empty_folder_with_no_mark, folder_that_is_no_run_s = of_every_run / "run=left-before-its-mark", of_every_run / "notes"
    empty_folder_with_no_mark.mkdir()
    folder_that_is_no_run_s.mkdir()
    (folder_that_is_no_run_s / "kept.txt").write_text("not a run's")
    next_run = WorkingCopy(tmp_path)
    assert not left_by_the_crash.exists() and not empty_folder_with_no_mark.exists()
    assert under_way.folder.is_dir() and its_file.is_file() and (folder_that_is_no_run_s / "kept.txt").is_file()
    assert sorted(path.name for path in of_every_run.iterdir()) == sorted(["notes", "folders.lock", under_way.folder.name, next_run.folder.name])
    next_run.close()
    under_way.close()
    assert sorted(path.name for path in of_every_run.iterdir()) == ["folders.lock", "notes"]


def write_that_stops_halfway(rows, where, **options):
    Path(where).write_bytes(b"half a file")
    raise OSError("the disk is full")


def test_a_copy_is_used_only_once_it_is_whole(tmp_path, monkeypatch):
    set_folder, minute_bars, _ = small_set_in(tmp_path)
    month = set_folder / "bars_1min" / "month=2021-11.parquet"
    with WorkingCopy(tmp_path) as working_copy:
        arrow_file = working_copy.folder / DECLARED_AS / "refined" / "small" / "bars_1min" / "month=2021-11.arrow"
        monkeypatch.setattr(pl.DataFrame, "write_ipc", write_that_stops_halfway)
        with pytest.raises(OSError, match="the disk is full"):
            arrow_file_of(working_copy, month)
        assert not arrow_file.exists() and [path.name for path in arrow_file.parent.iterdir()] == ["month=2021-11.arrow.being_written"]
        monkeypatch.undo()
        assert arrow_file_of(working_copy, month) == arrow_file
        assert with_the_names_spelled_out(rows_of(arrow_file)).equals(minute_bars) and [path.name for path in arrow_file.parent.iterdir()] == ["month=2021-11.arrow"]


def test_a_long_file_read_in_many_pieces_is_written_as_one_batch_of_rows_and_a_file_of_no_rows_as_none(tmp_path):
    set_folder, minute_bars, _ = small_set_in(tmp_path)
    first_minute, minutes = in_new_york(1, 4, 0), 300_000
    many = pl.DataFrame({"security": [A] * minutes, "minute": range(minutes)}).select(
        "security", (pl.lit(first_minute, dtype=MOMENT) + pl.duration(minutes="minute", time_unit="ns")).alias("start"),
        *[pl.lit(10.0).alias(price) for price in ("open", "high", "low", "close")], pl.lit(100.0).alias("volume"), pl.col("minute").cast(pl.Int64).alias("trades"),
        pl.lit("alpaca").alias("source"), pl.lit([], dtype=pl.List(pl.String)).alias("doubts"),
    )
    many.write_parquet(set_folder / "bars_1min" / "month=2021-12.parquet", row_group_size=50_000)
    assert pl.read_parquet(set_folder / "bars_1min" / "month=2021-12.parquet").n_chunks() > 1
    minute_bars.head(0).write_parquet(set_folder / "bars_1min" / "month=2022-01.parquet")
    with WorkingCopy(tmp_path) as working_copy:
        long_file = arrow_file_of(working_copy, set_folder / "bars_1min" / "month=2021-12.parquet")
        as_bytes = long_file.read_bytes()
        assert pa.ipc.open_file(pa.BufferReader(as_bytes)).num_record_batches == 1
        assert with_the_names_spelled_out(pl.read_ipc(as_bytes)).equals(many)
        of_no_rows = rows_of(arrow_file_of(working_copy, set_folder / "bars_1min" / "month=2022-01.parquet"))
        assert of_no_rows.height == 0 and of_no_rows.columns == minute_bars.columns


COPIES_MADE = []
MAKING_OF_A_COPY = WorkingCopy.make


def making_that_takes_a_while(working_copy, parquet_file, arrow_file, *what_the_copy_is_told):
    COPIES_MADE.append(arrow_file)
    time.sleep(0.3)
    MAKING_OF_A_COPY(working_copy, parquet_file, arrow_file, *what_the_copy_is_told)


def test_two_threads_that_ask_for_one_file_at_once_get_the_one_copy_made_once(tmp_path, monkeypatch):
    set_folder, minute_bars, _ = small_set_in(tmp_path)
    month = set_folder / "bars_1min" / "month=2021-11.parquet"
    monkeypatch.setattr(WorkingCopy, "make", making_that_takes_a_while)
    COPIES_MADE.clear()
    with WorkingCopy(tmp_path) as working_copy:
        with ThreadPoolExecutor(max_workers=2) as two_threads:
            given_to_each = list(two_threads.map(arrow_file_of, [working_copy, working_copy], [month, month]))
        assert len(COPIES_MADE) == 1 and given_to_each == [COPIES_MADE[0], COPIES_MADE[0]]
        assert with_the_names_spelled_out(rows_of(given_to_each[0])).equals(minute_bars)


def test_a_table_that_serves_a_value_by_a_rule_of_its_days_is_refused_where_no_sessions_are_stated_and_another_table_is_copied(tmp_path):
    set_folder, minute_bars, _ = small_set_in(tmp_path)
    year, month = set_folder / "bars_1day" / "year=2021.parquet", set_folder / "bars_1min" / "month=2021-11.parquet"
    with WorkingCopy(tmp_path) as working_copy:
        daily_bars, names_of_the_subjects, sessions, declared_as = what_the_copy_is_told(year)
        with pytest.raises(ValueError, match="bars_1day serves a value from the end of the day's hours, and its dataset states no sessions"):
            working_copy.arrow_file_of(year, daily_bars, names_of_the_subjects, None, declared_as)
        with_no_hours_stated = working_copy.arrow_file_of(month, TABLE_OF_EACH_FOLDER["bars_1min"], names_of_the_subjects, None, declared_as)
        assert with_the_names_spelled_out(rows_of(with_no_hours_stated)).equals(minute_bars)

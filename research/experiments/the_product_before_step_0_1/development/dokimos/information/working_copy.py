import bisect
import msvcrt
import os
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import polars as pl

from dokimos.core.moments import MOMENT, as_moments
from dokimos.core.sessions import AFTER_HOURS_END, DAY, PRE_MARKET_START
from dokimos.data.declarations import END_OF_THE_DAY_S_HOURS
FOLDER_OF_EVERY_RUN = "working_copy"
MARK_OF_A_RUN_UNDER_WAY = "in_use"
# The lock a run holds while it makes or deletes the runs' folders, so that no two runs do it at once.
FOLDERS_LOCK = "folders.lock"


# The system frees the lock when the program that holds it ends, however it ends.
def lock_on(mark):
    held = open(mark, "a+b")
    held.seek(0)
    try:
        msvcrt.locking(held.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        held.close()
        return None
    return held


# One run at a time deletes folders and makes its own. So a folder just made, whose mark is not yet held, is never
# taken for one left behind, and no two runs delete one folder at the same moment.
def folders_lock_once_free(of_every_run):
    while True:
        held = lock_on(of_every_run / FOLDERS_LOCK)
        if held is not None:
            return held
        time.sleep(0.01)


# The mark goes last: a folder whose deleting stops halfway still holds it, so the next run finishes the work.
def delete_a_folder_and_its_mark_last(folder, held):
    mark = folder / MARK_OF_A_RUN_UNDER_WAY
    deepest_first = sorted((path for path in folder.rglob("*") if path != mark), reverse=True)
    for path in deepest_first:
        if path.is_dir():
            path.rmdir()
        else:
            path.unlink()
    held.close()
    mark.unlink(missing_ok=True)
    folder.rmdir()


def delete_the_folders_of_runs_that_ended(of_every_run):
    for folder in sorted(path for path in of_every_run.iterdir() if path.is_dir()):
        mark = folder / MARK_OF_A_RUN_UNDER_WAY
        if not mark.exists():
            if not any(folder.iterdir()):
                folder.rmdir()
            continue
        held = lock_on(mark)
        if held is not None:
            delete_a_folder_and_its_mark_last(folder, held)


# The moment that serves each day by a rule. Only a day with a session has an end of its hours. A day with no session
# starts as the next one with a session does, and a day after the last session never starts. The dataset hands over
# its sessions in the order of their days.
def moments_that_serve_days(days, rule, sessions):
    session_days = sessions[DAY].to_list()
    if rule == END_OF_THE_DAY_S_HOURS:
        end_of_each_day_s_hours = dict(zip(session_days, sessions[AFTER_HOURS_END].dt.epoch("ns").to_list()))
        return [end_of_each_day_s_hours.get(day) for day in days]
    starts = sessions[PRE_MARKET_START].dt.epoch("ns").to_list()
    sessions_before_each_day = [bisect.bisect_left(session_days, day) for day in days]
    return [starts[sessions_before] if sessions_before < len(starts) else None for sessions_before in sessions_before_each_day]


# The columns a known time is served from, each its own column of the copy or the column the dataset stores.
def columns_served_from(table):
    return [known.served_from or known.column for known in table.known_times]


# names_of_the_subjects holds the dataset's subjects in the order of their codes; sessions, the dataset's sessions
# where it states any. Every moment the table states is held as nanoseconds in UTC. A value whose known time is empty,
# or that has none stored, is served by its rule, from a moment of its day: the day the known time names, or the
# table's own. A value known later than its event is never served before the event: the copy holds the later of the
# two moments. A row is placed in time by its start, so a table whose start is a column of its own, apart from its
# known times, holds no row without one.
def rows_in_the_form_memory_holds(rows, table, names_of_the_subjects, sessions):
    stated_moments = [column for column in dict.fromkeys([table.start, table.end, *[known.column for known in table.known_times]]) if column in rows.columns]
    rows = as_moments(rows, stated_moments, table.name)
    if table.start not in columns_served_from(table):
        with_no_start = rows.filter(pl.col(table.start).is_null())[table.subject].unique().sort().to_list()
        if with_no_start:
            raise ValueError(f"{table.name} holds rows with no {table.start}, of {', '.join(with_no_start)}: a row with no start lies nowhere in time")
    other_names = [name for name, dtype in rows.schema.items() if dtype == pl.String and name != table.subject]
    as_codes = [pl.col(name).cast(pl.Enum(rows[name].drop_nulls().unique().sort())) for name in other_names]
    in_codes = rows.with_columns(pl.col(table.subject).cast(names_of_the_subjects), *as_codes)
    for known in table.known_times:
        if known.when_empty is None and known.never_before is None:
            continue
        if known.when_empty is None:
            served_from = pl.col(known.column)
        else:
            if sessions is None:
                raise ValueError(f"{table.name} serves a value from {known.when_empty}, and its dataset states no sessions")
            its_day = known.day or table.day
            days = in_codes[its_day].drop_nulls().unique()
            moments = pl.Series(moments_that_serve_days(days.to_list(), known.when_empty, sessions), dtype=pl.Int64).cast(MOMENT)
            by_the_rule = pl.col(its_day).replace_strict(days, moments, default=None, return_dtype=MOMENT)
            served_from = by_the_rule if known.column is None else pl.coalesce(known.column, by_the_rule)
        if known.never_before is not None:
            both_are_stated = served_from.is_not_null() & pl.col(known.never_before).is_not_null()
            served_from = pl.when(both_are_stated).then(pl.max_horizontal(served_from, pl.col(known.never_before)))
        in_codes = in_codes.with_columns(served_from.alias(known.served_from))
    if table.copy_lays_its_rows_by_when_they_are_served:
        return in_codes.sort(table.subject, table.start, table.time, maintain_order=True)
    return in_codes


# The rows a read wants are found by halving, on the starts and on the moments values are served from, each a stretch
# of a subject's rows. A subject whose start or moment goes back counts as out of order, and so does one with a row
# never known, which has no moment to be served from.
def subjects_whose_rows_are_out_of_order(rows, table):
    place = pl.col(table.subject).to_physical()
    out_of_order = {table.subject: place < place.shift(1)}
    for column in dict.fromkeys([table.start, *columns_served_from(table)]):
        moment = pl.col(column)
        goes_back = (moment < moment.shift(1)) & (place == place.shift(1))
        out_of_order[column] = goes_back | moment.is_null()
    return {column: rows.filter(where)[table.subject].unique().sort().cast(pl.String).to_list() for column, where in out_of_order.items()}


class WorkingCopy:
    def __init__(self, data_folder):
        self.data_folder = Path(data_folder).resolve()
        self.of_every_run = self.data_folder / FOLDER_OF_EVERY_RUN
        self.of_every_run.mkdir(exist_ok=True)
        with folders_lock_once_free(self.of_every_run):
            delete_the_folders_of_runs_that_ended(self.of_every_run)
            self.folder = self.of_every_run / f"run={datetime.now(timezone.utc):%Y%m%dT%H%M%S}Z-{secrets.token_hex(4)}"
            self.folder.mkdir()
            self.held = lock_on(self.folder / MARK_OF_A_RUN_UNDER_WAY)
        self.one_making_at_a_time = threading.Lock()
        self.rows_out_of_order = {}
        self.subjects_of_each_file = {}

    def __enter__(self):
        return self

    def __exit__(self, *error):
        self.close()

    def close(self):
        with folders_lock_once_free(self.of_every_run):
            delete_a_folder_and_its_mark_last(self.folder, self.held)

    def make(self, parquet_file, arrow_file, table, names_of_the_subjects, sessions):
        rows = rows_in_the_form_memory_holds(pl.read_parquet(parquet_file), table, names_of_the_subjects, sessions)
        self.rows_out_of_order[arrow_file] = subjects_whose_rows_are_out_of_order(rows, table)
        arrow_file.parent.mkdir(parents=True, exist_ok=True)
        being_written = arrow_file.with_name(f"{arrow_file.name}.being_written")
        rows.write_ipc(being_written, compression="uncompressed", compat_level=pl.CompatLevel.oldest(), record_batch_size=rows.height)
        os.replace(being_written, arrow_file)

    # The subjects a Parquet file holds, read from its column of names alone and remembered. A file that holds none
    # of the subjects a read wants is then never copied.
    def subjects_in(self, parquet_file, table):
        if (parquet_file, table.subject) not in self.subjects_of_each_file:
            names = pl.scan_parquet(parquet_file).select(pl.col(table.subject).unique()).collect()[table.subject]
            self.subjects_of_each_file[parquet_file, table.subject] = frozenset(names.to_list())
        return self.subjects_of_each_file[parquet_file, table.subject]

    # The copy of a file as the dataset `declared_as` serves it. A declaration shapes the copy, by its tables, its
    # subjects in the order of their codes and its sessions, so each declaration has copies of its own.
    def arrow_file_of(self, parquet_file, table, names_of_the_subjects, sessions, declared_as):
        parquet_file = Path(parquet_file).resolve()
        arrow_file = (self.folder / declared_as / parquet_file.relative_to(self.data_folder)).with_suffix(".arrow")
        with self.one_making_at_a_time:
            if not arrow_file.exists():
                self.make(parquet_file, arrow_file, table, names_of_the_subjects, sessions)
        return arrow_file

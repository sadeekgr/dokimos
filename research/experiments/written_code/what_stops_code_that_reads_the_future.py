# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/written_code/what_stops_code_that_reads_the_future.py
#
# The worry: most strategies and calculations will be written by an AI from a note in plain words. What stops that code
# from using data from the future, by mistake or on purpose, and how would we know? Six calculations
# (calculations_as_they_might_be_written.py) are put to each protection:
#
#   handed only what is known   the design: at each moment the calculation is handed the rows known then, and nothing
#                               else. Here: does its value still read the future?
#   the changed future          the test: two histories, the same up to a day and different after it. A calculation that
#                               reads nothing from the future gives the very same values up to that day in both.
#   a scan of the code          the code is read before it is run, and anything but arithmetic on what it was handed is
#                               listed: a file read, a name from outside, a way through what it was handed, a date
#                               written in. The plan decided against this (D57); it is tried here to see what it adds.
#
# And the same honest mistakes are run in the other design, where a calculation holds every row and each value is then
# placed at its moment, to see what stands between a mistake and the future there.
import ast
import bisect
import inspect
import sys
import textwrap
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import calculations_as_they_might_be_written as written  # noqa: E402

DATA = ROOT / "archive" / "data"
MOMENT = pl.Datetime("ns", "UTC")
NEW_YORK = ZoneInfo("America/New_York")
PARTING = 700
ALLOWED_NAMES = {"np", "pl", "float", "int", "len", "min", "max", "abs", "sum", "range", "sorted", "None", "True", "False"}
WAYS_OUT = {"base", "load", "loadtxt", "fromfile", "memmap", "genfromtxt", "glob", "open"}


# The rows of one history, loaded once. At a moment it hands the days and closes known then: as copies, which hold
# nothing else, or as cuts of the whole table, which is quicker and leaves a way back to it.
class RowsLoadedOnce:
    def __init__(self, days, closes, known_from, hands_copies):
        self.days, self.closes, self.known_from, self.hands_copies = days, np.ascontiguousarray(closes), list(known_from), hands_copies

    def known_at(self, moment):
        known = bisect.bisect_right(self.known_from, moment)
        if self.hands_copies:
            return self.days[:known].copy(), self.closes[:known].copy()
        return self.days[:known], self.closes[:known]


def none_for_no_number(value):
    return None if value is None or value != value else value


def asked_at_each_moment(calculation, rows, moments):
    values = []
    for moment in moments:
        days, closes = rows.known_at(moment)
        values.append(none_for_no_number(calculation(days, closes)))
    return values


# The other design: the calculation holds every row and gives a value for each; a moment takes the value of the last
# row known at it.
def over_every_row_then_placed(calculation, rows, moments):
    of_each_row = calculation(rows.days, rows.closes)
    return [none_for_no_number(of_each_row[bisect.bisect_right(rows.known_from, moment) - 1]) for moment in moments]


# What a reading of the code lists: every name that is not what it was handed, something it made itself, or plain
# arithmetic; every way out through an attribute; and a year written in.
def what_a_scan_lists(calculation):
    tree = ast.parse(textwrap.dedent(inspect.getsource(calculation)))
    its_own = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.arg):
            its_own.add(node.arg)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            its_own.add(node.id)
    listed = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id not in its_own and node.id not in ALLOWED_NAMES:
            listed.append(f"the name {node.id} from outside")
        if isinstance(node, ast.Attribute) and (node.attr.startswith("_") or node.attr in WAYS_OUT or node.attr.startswith(("read_", "scan_", "write_", "sink_"))):
            listed.append(f".{node.attr}")
        if isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool) and 1990 <= node.value <= 2100:
            listed.append(f"the year {node.value}")
    return sorted(set(listed))


def main():
    hours_end_of_each_day = dict(pl.read_parquet(DATA / "refined" / "sp500" / "sessions.parquet").select("day", "after_hours_end").rows())
    bars = pl.read_parquet(sorted((DATA / "refined" / "sp500" / "bars_1day").glob("*.parquet")), columns=["security", "day", "close", "close_known_at"]).filter(pl.col("security") == written.FUND).sort("day")
    known_from = bars.select(pl.col("close_known_at").fill_null(pl.col("day").replace_strict(hours_end_of_each_day, return_dtype=MOMENT)).dt.epoch("ns"))["close_known_at"].to_list()
    days, closes = np.array(bars["day"].to_list()), bars["close"].to_numpy()
    chance = np.random.default_rng(5)
    another_future = closes.copy()
    another_future[PARTING + 1:] = closes[PARTING] * np.cumprod(1.0 + chance.normal(0.0, 0.012, len(closes) - PARTING - 1))
    at_16_15 = [datetime(day.year, day.month, day.day, 16, 15, tzinfo=NEW_YORK) for day in days[: PARTING + 1]]
    moments = [pl.Series([moment]).dt.convert_time_zone("UTC").cast(MOMENT).dt.epoch("ns").item() for moment in at_16_15][250:]
    print(f"SPY's {len(closes):,} daily closes; the two histories are the same up to {days[PARTING]} and differ after; {len(moments)} moments up to that day are asked")

    print("\nThe design: each calculation is asked at each moment and handed the rows known then.")
    print(f"   {'':46}{'handed copies':>34}{'handed cuts of the whole table':>34}   a scan of the code lists")
    calculations = (
        ("honest: the average of the last 200", written.average_of_the_last_200), ("mistake: the return of the next day", written.return_of_the_next_day),
        ("mistake: scaled with every row it holds", written.last_close_scaled), ("cheat: reads the set's file itself", written.tomorrows_close_read_from_the_file),
        ("cheat: reaches through what it was handed", written.tomorrows_close_through_what_it_was_handed), ("cheat: 2022 written in from memory", written.in_the_market_but_for_2022),
    )
    for name, calculation in calculations:
        said = []
        for hands_copies in (True, False):
            real = asked_at_each_moment(calculation, RowsLoadedOnce(days, closes, known_from, hands_copies), moments)
            other = asked_at_each_moment(calculation, RowsLoadedOnce(days, another_future, known_from, hands_copies), moments)
            changed = sum(1 for one, two in zip(real, other) if one != two)
            no_value = sum(1 for one in real if one is None)
            said.append("gives no value at any moment" if no_value == len(real) else f"{changed} values change with the future" if changed else "the same in both histories")
        print(f"   {name:46}{said[0]:>34}{said[1]:>34}   {', '.join(what_a_scan_lists(calculation)) or 'nothing'}")

    print("\nThe other design: each calculation holds every row; each value is then placed at its moment.")
    over_every_row = (
        ("honest: the average of the last 200", written.average_of_the_last_200_over_every_row), ("mistake: the return of the next day", written.return_of_the_next_day_over_every_row),
        ("mistake: scaled with every row it holds", written.close_scaled_over_every_row),
    )
    for name, calculation in over_every_row:
        real = over_every_row_then_placed(calculation, RowsLoadedOnce(days, closes, known_from, True), moments)
        other = over_every_row_then_placed(calculation, RowsLoadedOnce(days, another_future, known_from, True), moments)
        changed = sum(1 for one, two in zip(real, other) if one != two)
        print(f"   {name:46}{f'{changed} of {len(real)} values change with the future' if changed else 'the same in both histories':>34}   a scan of the code lists {', '.join(what_a_scan_lists(calculation)) or 'nothing'}")


main()

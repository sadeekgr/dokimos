# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/feature_values/the_cost_on_minute_bars.py
#
# What does it cost to compute each value from its own window alone, where bars are many? One month of the real set's
# minute bars, every security, read through the Context: a running sum over the whole month against each row's window
# summed by itself (a_value_from_its_window_alone.py says what the two are).
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "development"))

from dokimos.data.declarations import dataset_declared_in  # noqa: E402
from dokimos.information.context import AFTER_EVERY_BAR, Context, ServedDataset  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402

DATA = ROOT / "archive" / "data"


def sliding(closes, window):
    return pl.Series(closes).rolling_mean(window).to_numpy()


def windowed(closes, window):
    values = np.full(len(closes), np.nan)
    if len(closes) >= window:
        values[window - 1:] = np.lib.stride_tricks.sliding_window_view(closes, window).mean(axis=1)
    return values


def seconds_for_every_security(compute, of_each, window):
    started = time.perf_counter()
    for closes in of_each:
        compute(closes, window)
    return time.perf_counter() - started


def main():
    with WorkingCopy(DATA) as working_copy:
        shares = ServedDataset(dataset_declared_in(ROOT / "development" / "configs" / "datasets" / "sp500.json"), DATA / "refined" / "sp500", working_copy)
        everything = Context([shares], AFTER_EVERY_BAR)
        table = everything.bars("1min", values=("close",), subjects=shares.name_of_each_code, since=date(2021, 3, 1), until=date(2021, 4, 1))
        of_each = [np.ascontiguousarray(rows["close"].to_numpy()) for (security,), rows in table.group_by("security", maintain_order=True)]
        print(f"minute closes of March 2021 read through the Context: {table.height:,} rows of {len(of_each)} securities")
        for window in (30, 390):
            differ, rows = 0, 0
            for closes in of_each:
                if len(closes) >= window:
                    one, other = sliding(closes, window)[window - 1:], windowed(closes, window)[window - 1:]
                    differ += int((one.view(np.int64) != other.view(np.int64)).sum())
                    rows += one.size
            print(
                f"a {window}-bar average: the running sum {seconds_for_every_security(sliding, of_each, window):.2f} s, each window by itself {seconds_for_every_security(windowed, of_each, window):.2f} s;"
                f" the two differ in their last bits on {differ:,} of {rows:,} values"
            )


main()

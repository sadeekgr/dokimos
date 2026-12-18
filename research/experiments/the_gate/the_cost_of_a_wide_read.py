# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/the_gate/the_cost_of_a_wide_read.py
#
# A strategy over many companies reads much more at each moment than one that follows a single fund: the last 253 daily
# closes of every security of the set, 609 of them. What does that read cost when the strategy is asked at each moment?
#   today's Context    the read as it is built: each file searched for each security, at every moment.
#   rows loaded once   every close loaded once, with the moment it became known; at a moment, the last 253 known of
#                      each security are cut out and handed over.
# At moments drawn by chance, the two must hand over the very same rows.
#
# One thing here is not as the product should be: the second way reads the column that says when a close became known
# straight from the set's files, since the Context has no read for it yet.
import bisect
import random
import sys
import time
from pathlib import Path

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "development"))

from dokimos.data.declarations import dataset_declared_in  # noqa: E402
from dokimos.information.context import Context, ServedDataset  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402

DATA = ROOT / "archive" / "data"
MOMENT = pl.Datetime("ns", "UTC")
LOOKBACK, MOMENTS = 253, 40


# Every security's closes with the moment each became known, loaded once. At a moment it hands, for each security, the
# days and closes of its last rows known then, copied, so that what is handed holds nothing else.
class RowsLoadedOnce:
    def __init__(self, bars):
        self.of_each = {}
        for (security,), rows in bars.group_by("security", maintain_order=True):
            self.of_each[security] = (rows["day"].to_numpy(), np.ascontiguousarray(rows["close"].to_numpy()), rows["known_from"].to_list())

    def known_at(self, moment, most):
        handed = {}
        for security, (days, closes, known_from) in self.of_each.items():
            known = bisect.bisect_right(known_from, moment)
            if known > 0:
                handed[security] = (days[max(0, known - most): known].copy(), closes[max(0, known - most): known].copy())
        return handed


def main():
    chance = random.Random(11)
    with WorkingCopy(DATA) as working_copy:
        shares = ServedDataset(dataset_declared_in(ROOT / "development" / "configs" / "datasets" / "sp500.json"), DATA / "refined" / "sp500", working_copy)
        hours_end_of_each_day = dict(zip(shares.sessions["day"].to_list(), shares.sessions["after_hours_end"].to_list()))
        started = time.perf_counter()
        bars = pl.read_parquet(sorted((DATA / "refined" / "sp500" / "bars_1day").glob("*.parquet")), columns=["security", "day", "close", "close_known_at"]).sort("security", "day")
        bars = bars.with_columns(pl.col("close_known_at").fill_null(pl.col("day").replace_strict(hours_end_of_each_day, return_dtype=MOMENT)).dt.epoch("ns").alias("known_from"))
        goes_back = bars.filter((pl.col("known_from") < pl.col("known_from").shift(1)) & (pl.col("security") == pl.col("security").shift(1))).height
        loaded = RowsLoadedOnce(bars)
        loading_took = time.perf_counter() - started
        print(f"{bars.height:,} daily closes of {len(loaded.of_each)} securities loaded once in {loading_took:.2f} s; closes of one security known before an earlier day's: {goes_back}")

        first, last = shares.pre_market_starts[300], shares.pre_market_starts[-1] + 86_400_000_000_000
        moments = sorted(chance.randrange(first, last) for _ in range(MOMENTS))
        subjects = list(shares.name_of_each_code)
        Context([shares], moments[0]).bars("1day", values=("close",), subjects=subjects, lookback=LOOKBACK)

        started = time.perf_counter()
        through_the_context = [Context([shares], moment).bars("1day", values=("close",), subjects=subjects, lookback=LOOKBACK) for moment in moments]
        context_took = time.perf_counter() - started
        started = time.perf_counter()
        cut_from_the_rows = [loaded.known_at(moment, LOOKBACK) for moment in moments]
        cut_took = time.perf_counter() - started

        the_same, rows_handed = 0, 0
        for read, handed in zip(through_the_context, cut_from_the_rows):
            rows_handed += read.height
            as_read = {security: (rows["day"].to_numpy(), rows["close"].to_numpy()) for (security,), rows in read.group_by("security", maintain_order=True)}
            the_same += as_read.keys() == handed.keys() and all(np.array_equal(as_read[security][0], handed[security][0]) and np.array_equal(as_read[security][1], handed[security][1]) for security in as_read)
        print(f"{MOMENTS} moments drawn by chance, {rows_handed // MOMENTS:,} rows handed at each on average; the very same rows both ways: {the_same} of {MOMENTS}")
        print(f"today's Context:  {context_took / MOMENTS * 1000:.1f} thousandths of a second a read; 1,316 daily decisions would spend {context_took / MOMENTS * 1316:.1f} s reading")
        print(f"rows loaded once: {cut_took / MOMENTS * 1000:.2f} thousandths of a second a read; 1,316 daily decisions would spend {cut_took / MOMENTS * 1316:.2f} s reading")


main()

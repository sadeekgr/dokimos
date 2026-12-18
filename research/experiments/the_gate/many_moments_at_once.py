# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/the_gate/many_moments_at_once.py
#
# The design being weighed: the Context is the only code that knows what was known when. Everything computed from data
# (an average, a table for a model to learn from) is done by code that is only ever handed rows by the Context, so it
# cannot reach a row it should not have. Asked at one moment at a time, that is safe and slow. The question here: can
# the Context itself answer for many moments in one go (for each moment, the rows known at that moment), and give the
# very same rows as when it is asked moment by moment? If so, the same calculations can run once for a whole run, and
# still never hold a row the Context did not hand them.
#
# What is compared, on the real set's daily closes: for 2,000 pairs of a security and a moment drawn by chance,
#   one at a time   the product's own read: a Context at that moment, the last 20 closes of that security;
#   in one go       one pass over the same security's rows that answers for all of its moments together.
# The second is written here, outside the product, and reads the column that says when each close became known straight
# from the set's files, since the Context has no such read yet. In the product it would live inside the Context.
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
LOOKBACK, PAIRS = 20, 2000


# For one security and many moments: for each moment, the days and closes of the last rows known at it.
def rows_known_at_each_moment(days, closes, known_from, moments, lookback):
    known_by_each = np.searchsorted(known_from, np.array(moments), side="right")
    return [(days[max(0, known - lookback): known], closes[max(0, known - lookback): known]) for known in known_by_each]


def main():
    chance = random.Random(3)
    with WorkingCopy(DATA) as working_copy:
        shares = ServedDataset(dataset_declared_in(ROOT / "development" / "configs" / "datasets" / "sp500.json"), DATA / "refined" / "sp500", working_copy)
        hours_end_of_each_day = dict(zip(shares.sessions["day"].to_list(), shares.sessions["after_hours_end"].to_list()))
        bars = pl.read_parquet(sorted((DATA / "refined" / "sp500" / "bars_1day").glob("*.parquet")), columns=["security", "day", "close", "close_known_at"]).sort("security", "day")
        with_no_known_time = bars.filter(pl.col("close_known_at").is_null()).height
        bars = bars.with_columns(pl.col("close_known_at").fill_null(pl.col("day").replace_strict(hours_end_of_each_day, return_dtype=MOMENT)).dt.epoch("ns").alias("known_from"))
        of_each = {security: rows for (security,), rows in bars.group_by("security", maintain_order=True)}
        first, last = shares.pre_market_starts[0], shares.pre_market_starts[-1] + 86_400_000_000_000
        moments_of_each = {}
        for pair in range(PAIRS):
            moments_of_each.setdefault(chance.choice(shares.name_of_each_code), []).append(chance.randrange(first, last))

        started = time.perf_counter()
        one_at_a_time = {}
        for security, moments in moments_of_each.items():
            for moment in moments:
                read = Context([shares], moment).bars("1day", values=("close",), subjects=[security], lookback=LOOKBACK)
                one_at_a_time[security, moment] = (read["day"].to_list(), read["close"].to_list())
        one_at_a_time_took = time.perf_counter() - started

        started = time.perf_counter()
        in_one_go = {}
        for security, moments in moments_of_each.items():
            rows = of_each[security]
            days, closes, known_from = rows["day"].to_list(), rows["close"].to_list(), rows["known_from"].to_numpy()
            for moment, (its_days, its_closes) in zip(moments, rows_known_at_each_moment(days, closes, known_from, moments, LOOKBACK)):
                in_one_go[security, moment] = (its_days, its_closes)
        in_one_go_took = time.perf_counter() - started

        the_same = sum(1 for pair in one_at_a_time if one_at_a_time[pair] == in_one_go[pair])
        short = sum(1 for days, closes in one_at_a_time.values() if len(days) < LOOKBACK)
        print(f"{PAIRS:,} pairs of a security and a moment, over {len(moments_of_each)} securities; {short} of the reads hold fewer than {LOOKBACK} closes; {with_no_known_time} closes of the set have no known time")
        print(f"the very same rows both ways: {the_same:,} of {len(one_at_a_time):,}")
        print(f"one at a time: {one_at_a_time_took:.2f} s; in one go: {in_one_go_took:.3f} s")
        for pair in one_at_a_time:
            if one_at_a_time[pair] != in_one_go[pair]:
                print("  differs:", pair, one_at_a_time[pair][0][-2:], in_one_go[pair][0][-2:])


main()

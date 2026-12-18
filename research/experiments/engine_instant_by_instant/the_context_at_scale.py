# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_instant_by_instant/the_context_at_scale.py [reads]
#
# The Context is the part of the product that hands data to a strategy as it was known at a moment. Is it right? It
# is checked here from the outside, with nothing of its own code and nothing of its tests: the refined set's files are
# read plainly, and for each read drawn by chance the answer is worked out by one rule, written here:
#   a daily bar's first price is known from `open_known_at`, its other values from `close_known_at`, and a value with
#   no such moment from the end of its day's hours; a one-minute bar's values are known as its minute ends.
# A read is right when the Context hands out exactly the rows that hold a known value, each known value as it is in the
# files, and nothing where a value is not known yet.
#
# Half of the moments are drawn one nanosecond before, at, or one nanosecond after a moment something became known,
# which is where a mistake of "before" for "at" would show.
import random
import sys
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "development"))

from dokimos.data.declarations import dataset_declared_in  # noqa: E402
from dokimos.information.context import Context, ServedDataset  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402

DATA = ROOT / "archive" / "data"
SET = DATA / "refined" / "sp500"
OF_A_DAY = ("open", "high", "low", "close", "volume")
MOMENT = pl.Datetime("ns", "UTC")


def daily_reads(shares, reads):
    sessions = pl.read_parquet(SET / "sessions.parquet")
    daily = pl.concat([pl.read_parquet(file) for file in sorted((SET / "bars_1day").glob("*.parquet"))]).join(sessions.select("day", "after_hours_end"), on="day")
    daily = daily.with_columns(
        first_known=pl.coalesce("open_known_at", "after_hours_end").dt.epoch("ns"), others_known=pl.coalesce("close_known_at", "after_hours_end").dt.epoch("ns"),
    ).sort("security", "day")
    every_security = daily["security"].unique().sort().to_list()
    known_moments = pl.concat([daily["first_known"], daily["others_known"]])
    chance, right, values_checked, early, first_wrong = random.Random(20261202), 0, 0, 0, None
    for read in range(reads):
        if chance.random() < 0.5:
            now = known_moments[chance.randrange(known_moments.len())] + chance.choice((-1, 0, 1))
        else:
            now = chance.randrange(daily["first_known"].min(), daily["others_known"].max())
        securities = chance.sample(every_security, chance.choice((1, 1, 3, 10)))
        values = tuple(chance.sample(OF_A_DAY, chance.randint(1, 5)))
        handed = Context([shares], now).bars("1day", subjects=securities, values=values, lookback=5000)
        rows = daily.filter(pl.col("security").is_in(securities))
        known = {value: (pl.col("first_known") if value == "open" else pl.col("others_known")) <= now for value in values}
        expected = rows.filter(pl.any_horizontal(list(known.values()))).select("security", "day", *[pl.when(known[value]).then(pl.col(value)).alias(value) for value in values])
        handed = handed.with_columns(pl.col(pl.Enum).cast(pl.String)).select("security", "day", *values).sort("security", "day")
        values_checked += handed.height * len(values)
        not_yet_known = rows.select("security", "day", *[pl.when(~known[value]).then(pl.col(value)).alias(value) for value in values])
        shown_early = handed.join(not_yet_known, on=["security", "day"], suffix="_not_yet_known")
        for value in values:
            early += shown_early.filter(pl.col(value).is_not_null() & pl.col(value + "_not_yet_known").is_not_null()).height
        if handed.equals(expected.sort("security", "day")):
            right += 1
        elif first_wrong is None:
            first_wrong = (read, now, securities, values)
    print(f"daily bars: {right:,} of {reads:,} reads are exactly what the rule gives ({values_checked:,} values handed out; values handed out before they were known: {early}); the first read apart: {first_wrong}")


def minute_reads(shares, reads):
    month = pl.read_parquet(SET / "bars_1min" / "month=2022-05.parquet", columns=["security", "start", "open", "high", "low", "close", "volume"])
    every_security = month["security"].unique().sort().to_list()
    chance, right, rows_checked, first_wrong = random.Random(20261203), 0, 0, None
    first, last = month["start"].dt.epoch("ns").min(), month["start"].dt.epoch("ns").max()
    for read in range(reads):
        securities = chance.sample(every_security, chance.choice((1, 2, 5)))
        its = month.filter(pl.col("security").is_in(securities)).with_columns(known=pl.col("start").dt.epoch("ns") + 60_000_000_000)
        if chance.random() < 0.5:
            now = its["known"][chance.randrange(its.height)] + chance.choice((-1, 0, 1))
        else:
            now = chance.randrange(first, last)
        since = pl.Series([first], dtype=pl.Int64).cast(MOMENT).item()
        handed = Context([shares], now).bars("1min", subjects=securities, values=("open", "high", "low", "close", "volume"), since=since)
        handed = handed.with_columns(pl.col(pl.Enum).cast(pl.String)).select("security", "start", "open", "high", "low", "close", "volume").sort("security", "start")
        expected = its.filter(pl.col("known") <= now).select("security", "start", "open", "high", "low", "close", "volume").sort("security", "start")
        rows_checked += handed.height
        if handed.equals(expected):
            right += 1
        elif first_wrong is None:
            first_wrong = (read, now, securities, handed.height, expected.height)
    print(f"one-minute bars of May 2022: {right:,} of {reads:,} reads are exactly what the rule gives ({rows_checked:,} bars handed out); the first read apart: {first_wrong}")


def main():
    reads = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
    with WorkingCopy(DATA) as working_copy:
        shares = ServedDataset(dataset_declared_in(ROOT / "development" / "configs" / "datasets" / "sp500.json"), SET, working_copy)
        daily_reads(shares, reads)
        minute_reads(shares, max(reads // 10, 20))


if __name__ == "__main__":
    main()

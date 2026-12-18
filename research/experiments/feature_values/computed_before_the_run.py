# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/feature_values/computed_before_the_run.py
#
# The question: where should a strategy's computed values (features) be worked out? One strategy is run two ways on the
# real set, with today's engine as it is: hold SPY while its close is above the average of its last 200 closes, decided at
# 16:15 New York time on every session, with 10,000 dollars.
#   asked at each moment     today's way: the engine stops at each of the 1,316 moments and calls a Python function, which
#                            reads the last 200 closes through its Context and answers.
#   computed before the run  the average is worked out once for every moment, each from its own 200 closes alone, and the
#                            run is handed the 1,316 answers as a table. Nothing is computed while the run goes.
# Do the two give the very same trades, and what does each cost?
#
# One thing here is not as the product should be: to know which closes were known at 16:15, this script reads the set's
# column `close_known_at` straight from its files, because the Context has no read yet that says when a value became
# known. Adding that read is part of the plan this experiment belongs to.
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "development"))

from dokimos.broker.profiles import BrokerProfile  # noqa: E402
from dokimos.data.declarations import dataset_declared_in  # noqa: E402
from dokimos.engine.run import DecidedInTheRun, account_replayed  # noqa: E402
from dokimos.information.context import ServedDataset  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402

DATA = ROOT / "archive" / "data"
FUND = "US:SPY@2021-01-04"
WINDOW = 200
MOMENT = pl.Datetime("ns", "UTC")
NEW_YORK = ZoneInfo("America/New_York")


class AskedAtEachMoment:
    def __call__(self, context):
        closes = context.bars("1day", values=("close",), subjects=[FUND], lookback=WINDOW)["close"]
        return {FUND: 1.0 if closes.len() > 0 and closes[-1] > closes.mean() else 0.0}


# The same answer for every moment at once: at each moment, the closes known by then, the last 200 of them averaged by
# themselves, as the function above averages what its Context serves.
def answers_computed_before_the_run(set_folder, moments, hours_end_of_each_day):
    bars = pl.read_parquet(sorted((set_folder / "bars_1day").glob("*.parquet")), columns=["security", "day", "close", "close_known_at"]).filter(pl.col("security") == FUND).sort("day")
    known_from = bars.select(pl.col("close_known_at").fill_null(pl.col("day").replace_strict(hours_end_of_each_day, return_dtype=MOMENT)).dt.epoch("ns"))["close_known_at"].to_numpy()
    closes = np.ascontiguousarray(bars["close"].to_numpy())
    known_by_each_moment = np.searchsorted(known_from, np.array(moments), side="right")
    answers = []
    for moment, known in zip(moments, known_by_each_moment):
        window = closes[max(0, known - WINDOW): known]
        answers.append((moment, FUND, 1.0 if known > 0 and window[-1] > pl.Series(window).mean() else 0.0))
    return pl.DataFrame(answers, schema={"moment": pl.Int64, "security": pl.String, "share": pl.Float64}, orient="row").with_columns(pl.col("moment").cast(MOMENT))


def main():
    profile = BrokerProfile(name="any_fraction", fills_in={"regular": ["market"]}, ways={"units": "fractional", "event_cash": "as_the_day_starts"})
    with WorkingCopy(DATA) as working_copy:
        shares = ServedDataset(dataset_declared_in(ROOT / "development" / "configs" / "datasets" / "sp500.json"), DATA / "refined" / "sp500", working_copy)
        at_16_15 = [datetime(day.year, day.month, day.day, 16, 15, tzinfo=NEW_YORK) for day in shares.days]
        moments = [pl.Series([moment]).dt.convert_time_zone("UTC").cast(MOMENT).dt.epoch("ns").item() for moment in at_16_15]
        hours_end_of_each_day = dict(zip(shares.sessions["day"].to_list(), shares.sessions["after_hours_end"].to_list()))

        account_replayed(shares, DecidedInTheRun(decide=AskedAtEachMoment(), at=at_16_15[:5], securities=(FUND,)), profile, 10_000, filled_on="1day", valued_on="1day")
        started = time.perf_counter()
        asked = account_replayed(shares, DecidedInTheRun(decide=AskedAtEachMoment(), at=at_16_15, securities=(FUND,)), profile, 10_000, filled_on="1day", valued_on="1day")
        asked_took = time.perf_counter() - started

        started = time.perf_counter()
        answers = answers_computed_before_the_run(DATA / "refined" / "sp500", moments, hours_end_of_each_day)
        computing_took = time.perf_counter() - started
        started = time.perf_counter()
        before = account_replayed(shares, answers, profile, 10_000, filled_on="1day", valued_on="1day")
        replay_took = time.perf_counter() - started

        columns = ["moment", "security", "units", "price", "decided_at", "received_at", "fee"]
        print(f"asked at each moment:    {asked.fills.height} fills, 10,000 becomes {asked.at_each_close['worth'][-1]:,.2f}; the run takes {asked_took:.3f} s")
        print(f"computed before the run: {before.fills.height} fills, 10,000 becomes {before.at_each_close['worth'][-1]:,.2f}; the values take {computing_took:.3f} s, the run {replay_took:.3f} s")
        print("the very same fills, to the last digit:", asked.fills.select(columns).equals(before.fills.select(columns)))
        print("the very same worth at every close:    ", asked.at_each_close.equals(before.at_each_close))


main()

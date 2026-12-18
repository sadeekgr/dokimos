# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/the_gate/the_cost_of_asking_at_each_moment.py
#
# The question: is it fast enough to ask every strategy at each of its moments, with nothing worked out ahead? And how
# far is that from the fastest way there is? Two strategies are run on the real set with today's engine, each four ways:
#   asked, today's Context    at each moment the strategy reads its rows through the Context as it is built, and answers.
#   asked, rows loaded once   at each moment the strategy is handed the rows known then, cut from rows loaded once
#                             before the run, and answers. It is still asked live, and could look at its account.
#   one pass, then a list     the rows known at every moment are cut in one go, each answer is computed from its own
#                             rows, and the engine reads the answers as a list. The strategy cannot look at its account.
#   over the whole history    one running average over every row, each value then placed at its moment: the fastest
#                             way, and the one where a mistake in the placing reads the future.
# The two strategies:
#   by the day     hold SPY while its close is above the average of its last 200 daily closes; 1,316 decisions.
#   by the minute  hold SPY while its last minute close is above the average of its last 30; a decision as each minute
#                  of the regular session ends, in March 2021.
#
# One thing here is not as the product should be: for the daily bars, the three ways that do not use today's Context read
# the column that says when a close became known straight from the set's files, since the Context has no read for it yet.
import bisect
import sys
import time
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "development"))

from dokimos.broker.profiles import BrokerProfile  # noqa: E402
from dokimos.data.declarations import dataset_declared_in  # noqa: E402
from dokimos.engine.run import DecidedInTheRun, account_replayed  # noqa: E402
from dokimos.information.context import AFTER_EVERY_BAR, Context, ServedDataset  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402

DATA = ROOT / "archive" / "data"
FUND = "US:SPY@2021-01-04"
MOMENT = pl.Datetime("ns", "UTC")
NEW_YORK = ZoneInfo("America/New_York")
ONE_MINUTE = 60_000_000_000
COLUMNS = ["moment", "security", "units", "price", "decided_at", "received_at", "fee"]


def answer_from(window):
    return 1.0 if len(window) > 0 and window[-1] > pl.Series(window).mean() else 0.0


class AskedThroughTodaysContext:
    def __init__(self, interval, window):
        self.interval, self.window = interval, window

    def __call__(self, context):
        return {FUND: answer_from(context.bars(self.interval, values=("close",), subjects=[FUND], lookback=self.window)["close"].to_numpy())}


# The rows a strategy declared, loaded once: each close with the moment it became known, in that order. At a moment it
# hands the last closes known then, as a Context that had loaded them once would.
class RowsLoadedOnce:
    def __init__(self, closes, known_from):
        self.closes, self.known_from = np.ascontiguousarray(closes), list(known_from)

    def known_at(self, moment, most):
        known = bisect.bisect_right(self.known_from, moment)
        return self.closes[max(0, known - most): known]


class AskedWithRowsLoadedOnce:
    def __init__(self, rows, window):
        self.rows, self.window = rows, window

    def __call__(self, context):
        return {FUND: answer_from(self.rows.known_at(context.now, self.window))}


class AnswersNothing:
    def __call__(self, context):
        return {}


def as_a_list(moments, answers):
    return pl.DataFrame({"moment": moments, "security": [FUND] * len(moments), "share": answers}, schema={"moment": pl.Int64, "security": pl.String, "share": pl.Float64}).with_columns(pl.col("moment").cast(MOMENT))


def answers_in_one_pass(rows, moments, window):
    known_by_each = np.searchsorted(np.array(rows.known_from), np.array(moments), side="right")
    return [answer_from(rows.closes[max(0, known - window): known]) for known in known_by_each]


# One running average over every row, then each moment takes the value of the last row known at it.
def answers_over_the_whole_history(rows, moments, window):
    averages = pl.Series(rows.closes).rolling_mean(window, min_samples=1).to_numpy()
    known_by_each = np.searchsorted(np.array(rows.known_from), np.array(moments), side="right")
    return [1.0 if known > 0 and rows.closes[known - 1] > averages[known - 1] else 0.0 for known in known_by_each]


def timed(work, *given, **named):
    started = time.perf_counter()
    result = work(*given, **named)
    return result, time.perf_counter() - started


def run_four_ways(name, shares, profile, interval, window, moments, at, rows, until):
    print(f"{name}: {len(moments):,} decisions")
    replay = dict(filled_on=interval, valued_on="1day", until=until)
    account_replayed(shares, DecidedInTheRun(decide=AnswersNothing(), at=at[:3], securities=(FUND,)), profile, 10_000, **replay)
    nothing, nothing_took = timed(account_replayed, shares, DecidedInTheRun(decide=AnswersNothing(), at=at, securities=(FUND,)), profile, 10_000, **replay)
    print(f"   asked, and answering nothing (the least a question costs): {nothing_took:.3f} s, {nothing_took / len(moments) * 1e6:.0f} millionths of a second a decision")
    runs = {}
    runs["asked, today's Context"], took = timed(account_replayed, shares, DecidedInTheRun(decide=AskedThroughTodaysContext(interval, window), at=at, securities=(FUND,)), profile, 10_000, **replay)
    said = {"asked, today's Context": f"{took:.3f} s"}
    runs["asked, rows loaded once"], took = timed(account_replayed, shares, DecidedInTheRun(decide=AskedWithRowsLoadedOnce(rows, window), at=at, securities=(FUND,)), profile, 10_000, **replay)
    said["asked, rows loaded once"] = f"{took:.3f} s"
    for way, compute in (("one pass, then a list", answers_in_one_pass), ("over the whole history", answers_over_the_whole_history)):
        answers, computing_took = timed(compute, rows, moments, window)
        runs[way], took = timed(account_replayed, shares, as_a_list(moments, answers), profile, 10_000, **replay)
        said[way] = f"{computing_took + took:.3f} s ({computing_took:.3f} s for the answers, {took:.3f} s for the run)"
    first = runs["asked, today's Context"]
    for way, run in runs.items():
        same = run.fills.select(COLUMNS).equals(first.fills.select(COLUMNS)) and run.at_each_close.equals(first.at_each_close)
        print(f"   {way:24}: {said[way]:58} {run.fills.height:,} fills, 10,000 becomes {run.at_each_close['worth'][-1]:,.2f}; the very same as the first way: {same}")


def by_the_day(shares, profile):
    at = [datetime(day.year, day.month, day.day, 16, 15, tzinfo=NEW_YORK) for day in shares.days]
    moments = [pl.Series([moment]).dt.convert_time_zone("UTC").cast(MOMENT).dt.epoch("ns").item() for moment in at]
    hours_end_of_each_day = dict(zip(shares.sessions["day"].to_list(), shares.sessions["after_hours_end"].to_list()))
    bars = pl.read_parquet(sorted((DATA / "refined" / "sp500" / "bars_1day").glob("*.parquet")), columns=["security", "day", "close", "close_known_at"]).filter(pl.col("security") == FUND).sort("day")
    known_from = bars.select(pl.col("close_known_at").fill_null(pl.col("day").replace_strict(hours_end_of_each_day, return_dtype=MOMENT)).dt.epoch("ns"))["close_known_at"].to_list()
    run_four_ways("by the day", shares, profile, "1day", 200, moments, at, RowsLoadedOnce(bars["close"].to_numpy(), known_from), None)


def by_the_minute(shares, profile):
    in_march = shares.sessions.filter((pl.col("day") >= date(2021, 3, 1)) & (pl.col("day") < date(2021, 4, 1)))
    moments = []
    for start, end in in_march.select(pl.col("session_start").dt.epoch("ns"), pl.col("session_end").dt.epoch("ns")).rows():
        moments.extend(range(start + ONE_MINUTE, end + 1, ONE_MINUTE))
    at = pl.Series(moments, dtype=pl.Int64).cast(MOMENT).to_list()
    bars = Context([shares], AFTER_EVERY_BAR).bars("1min", values=("close",), subjects=[FUND], since=date(2021, 2, 22), until=date(2021, 4, 1))
    known_from = (bars["start"].dt.epoch("ns") + ONE_MINUTE).to_list()
    run_four_ways("by the minute", shares, profile, "1min", 30, moments, at, RowsLoadedOnce(bars["close"].to_numpy(), known_from), datetime(2021, 4, 1, 4, 0, tzinfo=ZoneInfo("UTC")))


def main():
    profile = BrokerProfile(name="any_fraction", fills_in={"regular": ["market"]}, ways={"units": "fractional", "event_cash": "as_the_day_starts"})
    with WorkingCopy(DATA) as working_copy:
        shares = ServedDataset(dataset_declared_in(ROOT / "development" / "configs" / "datasets" / "sp500.json"), DATA / "refined" / "sp500", working_copy)
        by_the_day(shares, profile)
        by_the_minute(shares, profile)


main()

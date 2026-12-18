# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/learning/a_strategy_that_runs_an_engine_of_its_own.py
#
# The question: can a strategy, inside itself, play time forward on the data it has been shown, with an engine of its
# own, while the engine that tests it knows nothing of it and is not disturbed by it?
#
# The strategy: hold SPY while its close is above the average of its last N closes. About every three months it chooses
# N again. To choose, it does not use a formula: it runs a whole backtest of its own for each N of 20, 50, 100 and 200,
# on the daily bars its Context has handed it, with the product's own core as its engine, and keeps the N that ended
# with the most money. Those inner runs happen inside one decision of the outer run.
#
# Three things are checked:
#   1. it runs: the core can be asked for a run from inside a decision of another run;
#   2. no inner run is handed a bar later than the day the outer run has reached: the strategy can only pass on what its
#      Context gave it;
#   3. the outer run is the very same as one in which the strategy gives the same answers and runs nothing inside.
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "development"))

from dokimos import _core  # noqa: E402
from dokimos.broker.profiles import BrokerProfile  # noqa: E402
from dokimos.data.declarations import dataset_declared_in  # noqa: E402
from dokimos.engine.run import DecidedInTheRun, account_replayed  # noqa: E402
from dokimos.information.context import ServedDataset  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402

DATA = ROOT / "archive" / "data"
FUND = "US:SPY@2021-01-04"
LENGTHS, DAYS_PLAYED, ASKED_BETWEEN_CHOICES = (20, 50, 100, 200), 250, 63
NEW_YORK = ZoneInfo("America/New_York")
MOMENT = pl.Datetime("ns", "UTC")
SIX_AND_A_HALF_HOURS = 23_400_000_000_000


def moment_on(day, hour, minute):
    return int(datetime(day.year, day.month, day.day, hour, minute, tzinfo=NEW_YORK).timestamp()) * 1_000_000_000


# The rule the inner run plays, asked by the inner engine after each of its days: all in while the last close is above
# the average of the last `length` closes, and out otherwise.
class HoldsAboveItsAverage:
    def __init__(self, closes, decided_after_each_day, length):
        self.closes, self.day_of_each_moment, self.length = closes, {moment: day for day, moment in enumerate(decided_after_each_day)}, length

    def __call__(self, *, moment, cash, receivable, units, worth_of_each_holding, fills_since_the_decision_before, orders_not_yet_filled):
        day = self.day_of_each_moment[moment]
        above = day + 1 >= self.length and self.closes[day] > np.mean(self.closes[day + 1 - self.length: day + 1])
        return {"shares": {0: 1.0 if above else 0.0}, "orders": [], "cancelled": []}


# One backtest of the strategy's own, on the rows it was handed: the money 10,000 becomes over the last days played.
def money_at_the_end_of_an_inner_run(rows, length):
    days = rows["day"].to_list()
    starts = [moment_on(day, 9, 30) for day in days]
    ends = [moment_on(day, 16, 0) for day in days]
    first_played = max(0, len(days) - DAYS_PLAYED)
    decided_after_each_day = [moment_on(day, 16, 15) for day in days]
    rule = HoldsAboveItsAverage(rows["close"].to_numpy(), decided_after_each_day, length)
    gives = _core.account_replayed(
        bars={
            "start": pl.Series(starts, dtype=pl.Int64).cast(MOMENT), "end": None, "length": SIX_AND_A_HALF_HOURS,
            "open": rows["open"], "high": rows["high"], "low": rows["low"], "close": rows["close"], "of_each_security": [len(days)],
        },
        official_prices={"end": pl.Series(ends, dtype=pl.Int64).cast(MOMENT), "known_from": pl.Series(ends, dtype=pl.Int64).cast(MOMENT), "known_step": 0, "price": rows["close"], "of_each_security": [len(days)]},
        events=[], decisions=[], moments_of_decision=decided_after_each_day[first_played:-1], decide=rule, finer=None,
        sessions={
            "pre_market_start": [moment_on(day, 4, 0) for day in days], "session_start": starts, "session_end": ends, "after_hours_end": [moment_on(day, 20, 0) for day in days],
        },
        starting_cash=10_000.0, fills_in={"regular": ["market"]}, ticks=[(0.0, 0.01)], ways=[("units", "fractional", [])], cash_rate=[],
    )
    worth = gives["at_each_close"]["worth"]
    return worth[-1] if len(worth) else 10_000.0


class LengthScoredByAnInnerRun:
    def __init__(self, rows):
        self.rows = rows

    def __call__(self, length):
        return money_at_the_end_of_an_inner_run(self.rows, length)


class ChoosesByRunningItsOwnBacktests:
    def __init__(self):
        self.chosen, self.inner_runs, self.answers, self.latest_day_handed_to_an_inner_run = [], 0, [], []

    def __call__(self, context):
        rows = context.bars("1day", values=("open", "high", "low", "close"), subjects=[FUND], lookback=DAYS_PLAYED + max(LENGTHS)).drop_nulls(["open", "high", "low", "close"])
        closes, note = rows["close"].to_numpy(), context.state
        if note.get("asked_since_it_chose", ASKED_BETWEEN_CHOICES) >= ASKED_BETWEEN_CHOICES and len(closes) > max(LENGTHS):
            note["length"] = max(LENGTHS, key=LengthScoredByAnInnerRun(rows))
            note["asked_since_it_chose"] = 0
            self.inner_runs += len(LENGTHS)
            self.chosen.append((rows["day"][-1], note["length"]))
            self.latest_day_handed_to_an_inner_run.append((context.now, rows["day"][-1]))
        note["asked_since_it_chose"] = note.get("asked_since_it_chose", ASKED_BETWEEN_CHOICES) + 1
        length = note.get("length", 200)
        answer = {FUND: 1.0 if len(closes) > 0 and closes[-1] > np.mean(closes[-length:]) else 0.0}
        self.answers.append(answer)
        return answer


# The same answers again, one after another, with nothing run inside.
class GivesTheSameAnswers:
    def __init__(self, answers):
        self.answers, self.asked = answers, 0

    def __call__(self, context):
        self.asked += 1
        return self.answers[self.asked - 1]


def main():
    profile = BrokerProfile(name="any_fraction", fills_in={"regular": ["market"]}, ways={"units": "fractional", "event_cash": "as_the_day_starts"})
    with WorkingCopy(DATA) as working_copy:
        shares = ServedDataset(dataset_declared_in(ROOT / "development" / "configs" / "datasets" / "sp500.json"), DATA / "refined" / "sp500", working_copy)
        at_16_15 = [datetime(day.year, day.month, day.day, 16, 15, tzinfo=NEW_YORK) for day in shares.days]
        strategy = ChoosesByRunningItsOwnBacktests()
        run = account_replayed(shares, DecidedInTheRun(decide=strategy, at=at_16_15, securities=(FUND,)), profile, 10_000, filled_on="1day", valued_on="1day")
        again = account_replayed(shares, DecidedInTheRun(decide=GivesTheSameAnswers(strategy.answers), at=at_16_15, securities=(FUND,)), profile, 10_000, filled_on="1day", valued_on="1day")
    print(f"1. the outer run asked the strategy at {len(at_16_15):,} moments; inside {len(strategy.chosen)} of them it ran {strategy.inner_runs} backtests of its own, with the same core")
    print("   what it chose each time (the last day it had been shown, and N): " + ", ".join(f"{day}: {length}" for day, length in strategy.chosen[:6]) + ", ...")
    later = [(now, day) for now, day in strategy.latest_day_handed_to_an_inner_run if day > datetime.fromtimestamp(now // 1_000_000_000, NEW_YORK).date()]
    print(f"2. inner runs handed a bar of a later day than the outer run had reached: {len(later)} of {len(strategy.latest_day_handed_to_an_inner_run)}")
    the_same = run.fills.equals(again.fills) and run.at_each_close.equals(again.at_each_close) and run.units_held.equals(again.units_held)
    print(f"3. the outer run, set against one with the same answers and nothing run inside: {'the very same' if the_same else 'DIFFERENT'} ({run.fills.height} fills; 10,000 becomes {run.at_each_close['worth'][-1]:,.2f})")
    print(f"   fills that break the time rule: {run.time_rule_broken.height}; closes where the account does not balance: {run.account_does_not_balance.height}")


if __name__ == "__main__":
    main()

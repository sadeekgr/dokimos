# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/learning/a_strategy_that_learns_by_itself.py
#
# The question: does the engine have to know that a strategy learns, or when? This runs a strategy that learns on
# today's engine, which holds no word about learning, and changes nothing in it.
#
# The strategy: hold SPY while its close is above the average of its last N closes. It does not fix N. About every
# three months (every 63rd time it is asked) it looks at the last 250 days it knows, works out which N of 20, 50, 100
# and 200 would have earned most over them, and uses that N until it learns again. What it learned it keeps in the note
# the engine hands back to it at each decision, which is its own to write in.
#
# The engine is given the 1,316 moments to ask at, and nothing else. It is not told which of them the strategy learns at.
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "development"))

from dokimos.broker.profiles import BrokerProfile  # noqa: E402
from dokimos.data.declarations import dataset_declared_in  # noqa: E402
from dokimos.engine.run import DecidedInTheRun, account_replayed  # noqa: E402
from dokimos.information.context import ServedDataset  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402

DATA = ROOT / "archive" / "data"
FUND = "US:SPY@2021-01-04"
LENGTHS, DAYS_LEARNED_FROM, ASKED_BETWEEN_LEARNINGS = (20, 50, 100, 200), 250, 63
NEW_YORK = ZoneInfo("America/New_York")


# What holding while the close is above the average of the last `length` closes would have earned over the last days
# known, each day's choice made on that day's close and paid the next day's change.
def earned_over_the_last_days(closes, length):
    earned = 0.0
    for day in range(max(length - 1, len(closes) - 1 - DAYS_LEARNED_FROM), len(closes) - 1):
        if closes[day] > np.mean(closes[day - length + 1: day + 1]):
            earned += np.log(closes[day + 1] / closes[day])
    return earned


class LearnsEveryThreeMonths:
    def __init__(self):
        self.learned = []

    def __call__(self, context):
        rows = context.bars("1day", values=("close",), subjects=[FUND], lookback=DAYS_LEARNED_FROM + max(LENGTHS))
        closes, note = rows["close"].to_numpy(), context.state
        if note.get("asked_since_it_learned", ASKED_BETWEEN_LEARNINGS) >= ASKED_BETWEEN_LEARNINGS and len(closes) > max(LENGTHS):
            note["length"] = max(LENGTHS, key=LengthScored(closes))
            note["asked_since_it_learned"] = 0
            self.learned.append((rows["day"][-1], note["length"]))
        note["asked_since_it_learned"] = note.get("asked_since_it_learned", ASKED_BETWEEN_LEARNINGS) + 1
        length = note.get("length", 200)
        return {FUND: 1.0 if len(closes) > 0 and closes[-1] > np.mean(closes[-length:]) else 0.0}


class LengthScored:
    def __init__(self, closes):
        self.closes = closes

    def __call__(self, length):
        return earned_over_the_last_days(self.closes, length)


def main():
    profile = BrokerProfile(name="any_fraction", fills_in={"regular": ["market"]}, ways={"units": "fractional", "event_cash": "as_the_day_starts"})
    with WorkingCopy(DATA) as working_copy:
        shares = ServedDataset(dataset_declared_in(ROOT / "development" / "configs" / "datasets" / "sp500.json"), DATA / "refined" / "sp500", working_copy)
        at_16_15 = [datetime(day.year, day.month, day.day, 16, 15, tzinfo=NEW_YORK) for day in shares.days]
        strategy = LearnsEveryThreeMonths()
        run = account_replayed(shares, DecidedInTheRun(decide=strategy, at=at_16_15, securities=(FUND,)), profile, 10_000, filled_on="1day", valued_on="1day")
        print(f"asked at {len(at_16_15):,} moments; it learned at {len(strategy.learned)} of them, by its own choice")
        print("what it learned each time (the day, and the number of closes it then averaged over):")
        print("   " + ", ".join(f"{day}: {length}" for day, length in strategy.learned))
        print(f"{run.fills.height} fills; 10,000 becomes {run.at_each_close['worth'][-1]:,.2f}; fills that break the time rule: {run.time_rule_broken.height}; closes where the account does not balance: {run.account_does_not_balance.height}")


main()

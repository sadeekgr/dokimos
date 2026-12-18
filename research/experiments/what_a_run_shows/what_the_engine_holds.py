# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/what_a_run_shows/what_the_engine_holds.py
#
# The question: is "now" a hard limit for everything in a run, or only for the strategy? A strategy reads through a
# Context made at the moment it decides. This looks at what the engine itself reads, and when.
#
# It makes the very reads the engine makes before a run starts (development/dokimos/engine/run.py, account_replayed),
# for a run on SPY's daily bars whose first decision is on the set's first day, and says what they hand over. Then it
# makes the read a strategy can make at that first decision, for comparison.
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "development"))

from dokimos.data.declarations import dataset_declared_in  # noqa: E402
from dokimos.engine.run import what_events_give  # noqa: E402
from dokimos.information.context import AFTER_EVERY_BAR, Context, ServedDataset  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402

DATA = ROOT / "archive" / "data"
FUND = "US:SPY@2021-01-04"
NEW_YORK = ZoneInfo("America/New_York")


def main():
    with WorkingCopy(DATA) as working_copy:
        shares = ServedDataset(dataset_declared_in(ROOT / "development" / "configs" / "datasets" / "sp500.json"), DATA / "refined" / "sp500", working_copy)
        first_day = shares.days[0]
        first_decision = datetime(first_day.year, first_day.month, first_day.day, 9, 0, tzinfo=NEW_YORK)
        table = shares.table_of_bars("1day")

        the_engine_s = Context([shares], AFTER_EVERY_BAR)
        bars = the_engine_s.rows_known(shares, table, ("open", "high", "low", "close"), [FUND], None, None, None)
        events = what_events_give(shares, the_engine_s, [FUND], AFTER_EVERY_BAR)
        print(f"the run's first decision: {first_decision:%Y-%m-%d %H:%M} New York")
        print(f"the engine's own Context is made at the moment {AFTER_EVERY_BAR:,}, which the code names 'after every bar'")
        print(f"before that first decision the engine is handed {bars.height:,} daily bars of SPY, from {bars['day'][0]} to {bars['day'][-1]}, and {len(events)} events to come")

        the_strategy_s = Context([shares], first_decision)
        seen = the_strategy_s.bars("1day", values=("open", "high", "low", "close"), subjects=[FUND])
        print(f"at that first decision a strategy's Context hands it {seen.height} daily bars of SPY")


main()

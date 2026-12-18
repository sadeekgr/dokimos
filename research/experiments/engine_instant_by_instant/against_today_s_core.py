# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_instant_by_instant/against_today_s_core.py [cases]
#
# The test engine set beside the product's own core, today's engine. Today's engine cannot be told when a price is
# known: it takes a bar's first price as known when the bar starts and its other prices when it ends. The test engine
# is handed the same cases with exactly those moments, and set to today's rules (what cannot be paid is dropped). If
# the test engine holds the product's rules for which price an order gets, the two must then write the very same fills
# and show every decision the same cash and units: the whole difference between today's engine and the design to be
# built is then in when a price is taken as known, and in the choices that are switched here.
import sys
from pathlib import Path

import polars as pl

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "engine_under_the_limit"))

import the_model  # noqa: E402,F401  (it puts the tests' helpers on the path)

import replays  # noqa: E402
from replays import moments  # noqa: E402

from against_the_second_model import CASH, AnswersBeforehand, by_the_test_engine  # noqa: E402
from dokimos import _core  # noqa: E402
from scenarios_drawn_by_chance import MINUTE, scenario_drawn  # noqa: E402


def by_today_s_core(bars_of_each, at_each_moment):
    every_bar = [bar for bars in bars_of_each for bar in bars]
    of_each_security = [len(bars) for bars in bars_of_each]
    decide = AnswersBeforehand(at_each_moment)
    gives = _core.account_replayed(
        bars={
            "start": moments(*[bar.start for bar in every_bar]), "end": None, "length": MINUTE,
            "open": pl.Series([bar.open for bar in every_bar], dtype=pl.Float64), "high": pl.Series([bar.high for bar in every_bar], dtype=pl.Float64),
            "low": pl.Series([bar.low for bar in every_bar], dtype=pl.Float64), "close": pl.Series([bar.close for bar in every_bar], dtype=pl.Float64),
            "of_each_security": of_each_security,
        },
        official_prices={
            "end": moments(*[bar.end for bar in every_bar]), "known_from": moments(*[bar.end for bar in every_bar]), "known_step": 0,
            "price": pl.Series([bar.close for bar in every_bar], dtype=pl.Float64), "of_each_security": of_each_security,
        },
        events=[], decisions=[], moments_of_decision=sorted(at_each_moment), decide=decide, finer=None, sessions=replays.SESSIONS, starting_cash=CASH,
        fills_in=replays.IN_THE_REGULAR_SESSION, ticks=list(replays.CENT), ways=[], cash_rate=[],
    )
    fills = pl.DataFrame(gives["fills"])
    rows = sorted(zip(fills["moment"], fills["security"], fills["units"], [round(price, 6) for price in fills["price"]], fills["number"]))
    return rows, decide.shown


def main():
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    the_same, fills_in_all, stopped, first_apart = 0, 0, 0, None
    for seed in range(cases):
        bars_of_each, at_each_moment = scenario_drawn(seed, how_known="as today's engine takes it")
        try:
            of_the_core, shown_by_the_core = by_today_s_core(bars_of_each, at_each_moment)
        except (ValueError, AssertionError):
            stopped += 1
            continue
        of_the_engine, shown_by_the_engine, run = by_the_test_engine(bars_of_each, at_each_moment)
        fills_in_all += len(of_the_engine)
        if of_the_core == of_the_engine and shown_by_the_core == shown_by_the_engine:
            the_same += 1
        elif first_apart is None:
            first_apart = seed
    print(f"today's core against the test engine handed the moments today's core takes for granted: the very same fills, and the same cash and units shown at every decision, in {the_same} of {cases} cases ({fills_in_all:,} fills); stopped: {stopped}; the first case apart: {first_apart}")


if __name__ == "__main__":
    main()

# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/a_strategy_s_side_in_python_or_rust/one_security_by_the_day.py
#
# One security by the day: SPY held in full while its last close is above the average of its last 200 closes, and out
# while it is not, or while fewer than 200 closes are known; decided at 16:15 New York on every session of 2021 to
# 2025, with 10,000 and units in fractions. Run as Python asked by the core at each moment, and as its own answers given
# to the core beforehand (both_ways.py says how, and what is timed); and once more as Python that turns its shares into
# market orders itself, in place of the engine.
import time
from datetime import date

import both_ways
from both_ways import ANY_FRACTION, DECIDING, FEATURES, FUND, ROWS, SharesTurnedIntoOrders, StrategyToRun, WayInPython

WINDOW = 200


# Holds the security while its last close is above the average of its last `window` closes of an interval, read through
# the Context at each moment.
class AboveItsAverage:
    def __init__(self, stopwatch, interval, window):
        self.stopwatch, self.interval, self.window = stopwatch, interval, window

    def __call__(self, context):
        started = time.perf_counter()
        closes = context.bars(self.interval, values=("close",), subjects=[FUND], lookback=self.window)["close"].to_numpy()
        read = time.perf_counter()
        known_in_full = len(closes) == self.window
        last, average = (closes[-1], closes.mean()) if known_in_full else (None, None)
        computed = time.perf_counter()
        answer = {FUND: 1.0 if known_in_full and last > average else 0.0}
        decided = time.perf_counter()
        self.stopwatch.add(ROWS, read - started)
        self.stopwatch.add(FEATURES, computed - read)
        self.stopwatch.add(DECIDING, decided - computed)
        return answer


def main():
    core = both_ways.product_timed()
    with both_ways.working_copy_opened() as working_copy:
        shares = both_ways.set_opened(working_copy)
        to_run = StrategyToRun(
            name="one security by the day: SPY above its 200-day average, 2021 to 2025", dataset=shares, way=WayInPython("A", AboveItsAverage, ("1day", WINDOW)),
            at=both_ways.at_16_15(shares, 2021, 2025), securities=(FUND,), profile=ANY_FRACTION, cash=10_000, filled_on="1day", valued_on="1day", until=date(2026, 1, 1),
            other_ways=(WayInPython("A, its orders made in Python", SharesTurnedIntoOrders, (AboveItsAverage, "1day", WINDOW)),),
        )
        both_ways.run_and_say(core, to_run)


if __name__ == "__main__":
    main()

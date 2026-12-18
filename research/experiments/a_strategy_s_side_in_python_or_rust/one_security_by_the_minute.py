# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/a_strategy_s_side_in_python_or_rust/one_security_by_the_minute.py
#
# One security by the minute: SPY held in full while its last one-minute close is above the average of its last 30
# one-minute closes (of any session, as the Context serves them), and out while it is not; decided as each minute of the
# regular session of 2023 ends, with 10,000 and units in fractions, filled on the one-minute bars. Run as Python asked by
# the core at each moment, as its own answers given to the core beforehand (both_ways.py), and once more as Python with
# its rows loaded once before the run and cut at each moment, as step 5 of the plan of changes would hand them.
import bisect
import time
from datetime import date

import both_ways
from both_ways import ANY_FRACTION, DECIDING, FEATURES, FUND, ONE_MINUTE, ROWS, StrategyToRun, WayInPython
from dokimos.information.context import AFTER_EVERY_BAR, Context
from one_security_by_the_day import AboveItsAverage

WINDOW = 30
FIRST_DAY_READ, AFTER_THE_LAST = date(2022, 12, 30), date(2024, 1, 1)


# The moment each minute of the regular session ends, on every session of a year.
def as_each_minute_of_the_session_ends(dataset, year):
    sessions = dataset.sessions.filter(dataset.sessions["day"].dt.year() == year).sort("day")
    moments = []
    for start, end in sessions.select(sessions["session_start"].dt.epoch("ns"), sessions["session_end"].dt.epoch("ns")).rows():
        moments.extend(range(start + ONE_MINUTE, end + 1, ONE_MINUTE))
    return moments


# The same rule, its closes read once through the Context, as known after every bar, on the first call: each close with
# the moment it became known, which is its minute's end by the table's rule. At each moment the last ones known then are
# cut out.
class AboveItsAverageRowsLoadedOnce:
    def __init__(self, stopwatch, dataset, window):
        self.stopwatch, self.dataset, self.window = stopwatch, dataset, window
        self.closes, self.known_from = None, None

    def __call__(self, context):
        started = time.perf_counter()
        if self.closes is None:
            bars = Context([self.dataset], AFTER_EVERY_BAR).bars("1min", values=("close",), subjects=[FUND], since=FIRST_DAY_READ, until=AFTER_THE_LAST).sort("start")
            self.closes = bars["close"].to_numpy()
            self.known_from = (bars["start"].dt.epoch("ns") + ONE_MINUTE).to_list()
        known = bisect.bisect_right(self.known_from, context.now)
        closes = self.closes[max(0, known - self.window): known].copy()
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
            name="one security by the minute: SPY above its 30-minute average, each minute of the regular session of 2023", dataset=shares,
            way=WayInPython("A", AboveItsAverage, ("1min", WINDOW)), at=as_each_minute_of_the_session_ends(shares, 2023), securities=(FUND,), profile=ANY_FRACTION,
            cash=10_000, filled_on="1min", valued_on="1day", until=AFTER_THE_LAST,
            other_ways=(WayInPython("A, rows loaded once", AboveItsAverageRowsLoadedOnce, (shares, WINDOW)),),
        )
        both_ways.run_and_say(core, to_run)


if __name__ == "__main__":
    main()

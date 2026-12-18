# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/a_strategy_s_side_in_python_or_rust/many_securities.py
#
# Many securities: at 16:15 New York on every session of 2023 to 2025, of the S&P 500's members at that moment (the
# product's point-in-time universe) with a daily bar that day, hold in equal parts the 20 with the highest return over
# the last 20 sessions, and sell whatever else is held. A return is read on the Context's total-return index, so that a
# split or a payout is no return. 10,000,000 to start, whole units, filled on the daily bars. The run may hold any of the
# set's securities, since the members change. Run as Python asked by the core at each moment, and as its own answers
# given to the core beforehand (both_ways.py says how, and what is timed); and once more as Python that turns its
# shares into market orders itself, in place of the engine.
import time
from datetime import date

import polars as pl

import both_ways
from both_ways import DECIDING, FEATURES, ROWS, WHOLE_UNITS, SharesTurnedIntoOrders, StrategyToRun, WayInPython
from dokimos.data.universes import universe_declared_in
from dokimos.information.context import TOTAL_RETURN_INDEX

HOW_MANY, SESSIONS_BACK = 20, 20


class HighestReturnsInEqualParts:
    def __init__(self, stopwatch, how_many, sessions_back):
        self.stopwatch, self.how_many, self.sessions_back = stopwatch, how_many, sessions_back

    def __call__(self, context):
        started = time.perf_counter()
        members = context.universe()
        index = context.total_return_index("1day", subjects=members, lookback=self.sessions_back + 1).sort("security", "day")
        read = time.perf_counter()
        days = index["day"].unique().sort()
        newest, sessions_back = days[-1], days[-1 - self.sessions_back]
        of_each = index.group_by("security", maintain_order=True).agg(
            pl.len().alias("rows"), pl.col("day").first().alias("first_day"), pl.col("day").last().alias("last_day"), pl.col(TOTAL_RETURN_INDEX).null_count().alias("not_told"),
            (pl.col(TOTAL_RETURN_INDEX).last() / pl.col(TOTAL_RETURN_INDEX).first() - 1.0).alias("return"),
        )
        with_a_bar_that_day = of_each.filter(
            (pl.col("rows") == self.sessions_back + 1) & (pl.col("first_day") == sessions_back) & (pl.col("last_day") == newest) & (pl.col("not_told") == 0) & pl.col("return").is_not_nan(),
        )
        computed = time.perf_counter()
        chosen = with_a_bar_that_day.sort(["return", "security"], descending=[True, False]).head(self.how_many)["security"].to_list()
        kept = set(chosen)
        answer = {security: 0.0 for security in sorted(context.portfolio.units) if security not in kept}
        for security in chosen:
            answer[security] = 1.0 / self.how_many
        decided = time.perf_counter()
        self.stopwatch.add(ROWS, read - started)
        self.stopwatch.add(FEATURES, computed - read)
        self.stopwatch.add(DECIDING, decided - computed)
        return answer


def main():
    core = both_ways.product_timed()
    with both_ways.working_copy_opened() as working_copy:
        shares = both_ways.set_opened(working_copy)
        members = universe_declared_in(both_ways.ROOT / "development" / "configs" / "universes" / "sp500_members.json")
        to_run = StrategyToRun(
            name="many securities: the 20 members with the highest 20-session return, in equal parts, each session of 2023 to 2025", dataset=shares,
            way=WayInPython("A", HighestReturnsInEqualParts, (HOW_MANY, SESSIONS_BACK)), at=both_ways.at_16_15(shares, 2023, 2025), securities=tuple(shares.name_of_each_code),
            profile=WHOLE_UNITS, cash=10_000_000, filled_on="1day", valued_on="1day", until=date(2026, 1, 1), universe=members, repeats=3,
            other_ways=(WayInPython("A, its orders made in Python", SharesTurnedIntoOrders, (HighestReturnsInEqualParts, HOW_MANY, SESSIONS_BACK)),),
        )
        both_ways.run_and_say(core, to_run)


if __name__ == "__main__":
    main()

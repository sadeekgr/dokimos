# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_instant_by_instant/exits_against_today_s_core.py [cases]
#
# A second hole found on 2026-12-02: the test engine's stop-loss and take-profit had never been set beside today's
# core either. The product settles the exits of a position bar by bar with rules of its own (broker/orders.rs): where
# in its bar the position was taken; an exit already beyond its level as the position is taken fills there and then;
# a bar that reaches both exits cannot tell which came first, and is settled by the profile's rule. The test engine
# holds something simpler: each exit is one more waiting order, which the broker has from the instant of the purchase.
#
# The same cases, purchases with a stop-loss and a take-profit on the moments today's core takes for granted, are run
# by today's core and by the test engine, and every fill is compared.
import random
import sys
from pathlib import Path

import polars as pl

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from each_order_ends_once import CASH, EXITS_OF_THE_CORE, Recorded, by_today_s_core, decisions_with_exits  # noqa: E402
from scenarios_drawn_by_chance import bars_drawn  # noqa: E402
from the_test_engine import Design, Run  # noqa: E402

AS_TODAY = dict(when_cash_is_short="the rest is dropped", a_market_order_tries_the_close_too=False, rounding="as the product: nothing forgiven")


def rows_of_the_core(gives):
    fills = pl.DataFrame(gives["fills"])
    if not fills.height:
        return [], 0
    rows = sorted(zip(fills["moment"], fills["security"], [round(each, 9) for each in fills["units"]], [round(price, 6) for price in fills["price"]]))
    return rows, fills.filter(pl.col("kind").is_in(EXITS_OF_THE_CORE)).height


def main():
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    for exits in ("one holding", "by lot"):
        the_same, exits_of_the_core, fills_of_the_core, stopped, first_apart, not_in_the_engine, taken_in_the_same_bar = 0, 0, 0, 0, None, 0, 0
        for seed in range(cases):
            chance = random.Random(seed)
            bars_of_each = bars_drawn(chance, 3, 60, 0.85, "as today's engine takes it")
            at_each_moment = decisions_with_exits(chance, bars_of_each, 60, 16)
            try:
                of_the_core, its_exits = rows_of_the_core(by_today_s_core(bars_of_each, at_each_moment))
            except (ValueError, AssertionError):
                stopped += 1
                continue
            run = Run(bars_of_each, Design(exits=exits, **AS_TODAY), CASH, Recorded(at_each_moment), list(at_each_moment)).replayed()
            of_the_engine = sorted((fill.moment, fill.security, round(fill.units, 9), round(fill.price, 6)) for fill in run.fills)
            exits_of_the_core += its_exits
            fills_of_the_core += len(of_the_core)
            if of_the_core == of_the_engine:
                the_same += 1
            else:
                only_the_core = [fill for fill in of_the_core if fill not in of_the_engine]
                only_the_engine = [fill for fill in of_the_engine if fill not in of_the_core]
                not_in_the_engine += len(only_the_core)
                # Where the first fill only today's core has falls: in the bar its position was taken in, or later.
                taken_in_the_same_bar += bool(only_the_core) and any(fill[0] == only_the_core[0][0] and fill[1] == only_the_core[0][1] and fill[2] > 0 for fill in of_the_core)
                if first_apart is None:
                    first_apart = (seed, only_the_core[:3], only_the_engine[:3])
        print(f"exits as {exits}: the very same fills as today's core in {the_same} of {cases - stopped} cases ({stopped} stopped by today's core); today's core made {fills_of_the_core:,} fills, {exits_of_the_core:,} of them by an exit; {not_in_the_engine} of its fills are not the test engine's; in {taken_in_the_same_bar} of the cases apart, the first such fill is an exit written at the very moment a purchase of its security is")
        if first_apart is not None and len(sys.argv) > 2:
            print("   the first case apart:", first_apart[0], "| only today's core:", first_apart[1], "| only the test engine:", first_apart[2])


if __name__ == "__main__":
    main()

# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_instant_by_instant/weights_against_today_s_core.py [cases]
#
# A hole found on 2026-12-02 while the engine was being written afresh: the test engine had been set beside today's
# core only on orders stated in units (`against_today_s_core.py`). Its weights had never been. A weight is "this part
# of my account's worth in this security", and turning it into an order takes three more rules of the product: what a
# holding is valued at, what a weight of nought sells, and how a sum of money is spent.
#
# Here the same cases are run with weights only, on the moments today's core takes for granted, by today's core and by
# the test engine twice: with the rules it had, and with the product's three rules switched on.
import random
import sys
from pathlib import Path

import polars as pl

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "engine_under_the_limit"))

import the_model  # noqa: E402,F401  (it puts the tests' helpers on the path)

import replays  # noqa: E402
from replays import moments  # noqa: E402

from dokimos import _core  # noqa: E402
from scenarios_drawn_by_chance import EIGHT_O_CLOCK, MINUTE, SECOND, bars_drawn  # noqa: E402
from the_test_engine import Decided, Design, Order, Run  # noqa: E402

CASH = 10_000.0
AS_IT_WAS = Design(when_cash_is_short="the rest is dropped", a_market_order_tries_the_close_too=False)
WITH_THE_PRODUCT_S_RULES = Design(
    when_cash_is_short="the rest is dropped", a_market_order_tries_the_close_too=False,
    a_holding_is_valued_at="its last close known, or its last fill", a_weight_of_nought="sells every unit", a_sum_is_spent="to the cent",
)
# The product rounds a number of whole units down as it is, and lets any sum above nought buy. The test engine forgives
# a billionth and trades no sum under a ten-thousandth of a cent. The third run takes the product's rounding too.
AND_ITS_ROUNDING = Design(
    when_cash_is_short="the rest is dropped", a_market_order_tries_the_close_too=False,
    a_holding_is_valued_at="its last close known, or its last fill", a_weight_of_nought="sells every unit", a_sum_is_spent="to the cent",
    rounding="as the product: nothing forgiven",
)


# Weights stated at moments 20 seconds to two minutes apart: for one to three securities, a part of the account each.
# Some are nought, and now and then the parts add up to more than the whole account, so that the cash runs short.
def weights_drawn(chance, securities, minutes, units):
    at_each_moment, number, moment = {}, 0, EIGHT_O_CLOCK + 5 * MINUTE
    while moment < EIGHT_O_CLOCK + minutes * MINUTE:
        orders = []
        for security in chance.sample(range(securities), chance.randint(1, securities)):
            number += 1
            orders.append(Order(number, security, share=chance.choice((0.0, 0.0, 0.1, 0.2, 0.3, 0.4, 0.5))))
        at_each_moment[moment] = Decided(tuple(orders))
        moment += chance.randrange(2, 13) * 10 * SECOND
    return at_each_moment


def case_drawn(seed, units):
    chance = random.Random(seed)
    bars_of_each = bars_drawn(chance, 3, 60, 0.85, "as today's engine takes it")
    return bars_of_each, weights_drawn(chance, 3, 50, units)


class AnswersBeforehand:
    def __init__(self, at_each_moment):
        self.at_each_moment, self.shown = at_each_moment, []

    def __call__(self, *, moment, cash, receivable, units, worth_of_each_holding, fills_since_the_decision_before, orders_not_yet_filled):
        self.shown.append((moment, round(cash, 6), tuple(round(each, 9) for each in units)))
        return {"shares": {order.security: order.share for order in self.at_each_moment[moment].orders}, "orders": [], "cancelled": []}


def by_today_s_core(bars_of_each, at_each_moment, units):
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
        fills_in=replays.IN_THE_REGULAR_SESSION, ticks=list(replays.CENT), ways=[("units", units, ())] if units != "whole" else [], cash_rate=[],
    )
    fills = pl.DataFrame(gives["fills"])
    rows = sorted(zip(fills["moment"], fills["security"], [round(each, 9) for each in fills["units"]], [round(price, 6) for price in fills["price"]])) if fills.height else []
    return rows, decide.shown


class Recorded:
    def __init__(self, at_each_moment):
        self.at_each_moment = at_each_moment

    def __call__(self, shown):
        return self.at_each_moment[shown.now]


def by_the_test_engine(bars_of_each, at_each_moment, design):
    run = Run(bars_of_each, design, CASH, Recorded(at_each_moment), list(at_each_moment)).replayed()
    rows = sorted((fill.moment, fill.security, round(fill.units, 9), round(fill.price, 6)) for fill in run.fills)
    shown = [(each.now, round(each.cash, 6), tuple(round(units, 9) for units in each.units)) for each in run.shown]
    return rows, shown


# The same, but for what floating-point arithmetic leaves: a fill of less than a millionth of a unit of money is left
# out on both sides, and cash and units may differ by less than a millionth. A sum that is nought on paper comes out as
# exactly nought on one side and as a ten-trillionth on the other, and the side that got the ten-trillionth trades it.
def alike_but_for_dust(of_the_core, of_the_engine, shown_by_the_core, shown_by_the_engine):
    one = [fill for fill in of_the_core if abs(fill[2] * fill[3]) >= 1e-6]
    other = [fill for fill in of_the_engine if abs(fill[2] * fill[3]) >= 1e-6]
    if len(one) != len(other) or len(shown_by_the_core) != len(shown_by_the_engine):
        return False
    for mine, its in zip(one, other):
        if mine[:2] != its[:2] or abs(mine[2] - its[2]) > 1e-6 or abs(mine[3] - its[3]) > 1e-6:
            return False
    for mine, its in zip(shown_by_the_core, shown_by_the_engine):
        if mine[0] != its[0] or abs(mine[1] - its[1]) > 1e-6:
            return False
        for held, held_too in zip(mine[2], its[2]):
            if abs(held - held_too) > 1e-6:
                return False
    return True


# The rows of two lists from the first place they differ at, three of each.
def where_they_part(one, other):
    for place in range(max(len(one), len(other))):
        if place >= len(one) or place >= len(other) or one[place] != other[place]:
            return one[max(0, place - 2): place + 3], other[max(0, place - 2): place + 3]
    return ()


def main():
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    from dataclasses import replace
    for units in ("whole", "fractional"):
        for name, design in (("with the rules it had", AS_IT_WAS), ("with the product's three rules", WITH_THE_PRODUCT_S_RULES), ("with those and the product's rounding", AND_ITS_ROUNDING)):
            design = replace(design, units=units)
            the_same, fills_in_all, stopped, first_apart, but_for_dust = 0, 0, 0, None, 0
            for seed in range(cases):
                bars_of_each, at_each_moment = case_drawn(seed, units)
                try:
                    of_the_core, shown_by_the_core = by_today_s_core(bars_of_each, at_each_moment, units)
                except (ValueError, AssertionError) as refused:
                    stopped += 1
                    if first_apart is None:
                        first_apart = (seed, "today's core stopped", str(refused)[:300])
                    continue
                of_the_engine, shown_by_the_engine = by_the_test_engine(bars_of_each, at_each_moment, design)
                fills_in_all += len(of_the_core)
                but_for_dust += alike_but_for_dust(of_the_core, of_the_engine, shown_by_the_core, shown_by_the_engine)
                if of_the_core == of_the_engine and shown_by_the_core == shown_by_the_engine:
                    the_same += 1
                elif first_apart is None:
                    first_apart = (seed, where_they_part(of_the_core, of_the_engine), where_they_part(shown_by_the_core, shown_by_the_engine), at_each_moment)
            print(f"{units} units, the test engine {name}: the very same fills, and the same cash and units shown at every decision, in {the_same} of {cases} cases ({fills_in_all:,} fills of today's core); the same but for fills of less than a millionth: {but_for_dust}; stopped: {stopped}")
            if first_apart is not None and len(sys.argv) > 2:
                print("   the first case apart:", first_apart[0])
                print("      fills, today's core then the test engine:", first_apart[1])
                print("      shown, today's core then the test engine:", first_apart[2])
                if isinstance(first_apart[3], dict):
                    for moment in sorted(first_apart[3]):
                        if first_apart[1] and abs(moment - first_apart[1][0][0][0]) < 6 * MINUTE:
                            print("        ", moment, [(order.security, order.share) for order in first_apart[3][moment].orders])


if __name__ == "__main__":
    main()

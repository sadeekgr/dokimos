# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_under_the_limit/an_order_that_bought_listed_as_trading_nothing.py
#
# A run gives a list named "orders that traded nothing": the orders a strategy placed that never bought or sold a unit,
# such as a limit order whose price was never reached. This shows today's core putting an order on that list although
# it bought ten units, in three cases on hourly bars.
#
# In all three, order 1 buys 10 units at eight o'clock, at 100, and states a stop-loss at 95: an instruction to sell the
# units if the price falls to 95.
#   A  the strategy cancels order 1 at 9:30, which cancels its stop-loss. Two hours later the price falls to 94.
#   B  the same, and the price never falls below 99.
#   C  nothing is cancelled. Order 2 sells the 10 units at nine o'clock. Two hours later the price falls to 94, and the
#      stop-loss finds nothing left to sell.
# Order 1 bought 10 units in all three, so it belongs on the list in none.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import the_model  # noqa: E402,F401  (it puts the tests' helpers on the path)

import replays  # noqa: E402
from replays import at, core_order, replayed_on_hourly_bars  # noqa: E402

A_FALL_TO_94, NO_FALL = 94.0, 99.0


def bars_with_a_low_at_eleven_of(low):
    return [(at(8), 100.0, 101.0, 99.0, 100.0), (at(9), 100.0, 101.0, 99.0, 100.0), (at(10), 100.0, 101.0, 99.0, 100.0), (at(11), 100.0, 100.0, low, 99.0), (at(12), 99.0, 100.0, 98.5, 99.0)]


class Decides:
    def __init__(self, at_each_moment):
        self.at_each_moment = at_each_moment

    def __call__(self, *, moment, cash, receivable, units, worth_of_each_holding, fills_since_the_decision_before, orders_not_yet_filled):
        answer = self.at_each_moment.get(moment, {})
        return {"shares": {}, "orders": answer.get("orders", []), "cancelled": answer.get("cancelled", [])}


def clock(moment):
    seconds = (moment - at(0)) // 1_000_000_000
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}"


def shown(name, low, at_each_moment):
    fills, valued_at, cash, worth, units_held, traded_nothing, *rest = replayed_on_hourly_bars(bars_with_a_low_at_eleven_of(low), Decides(at_each_moment), sorted(at_each_moment))
    print(name)
    for moment, security, units, price, *others in fills:
        print(f"   a fill at {clock(moment)}: {units:+g} units at {price:.2f}")
    listed = ", ".join(f"the order decided at {clock(decided_at)}" for decided_at, security in traded_nothing) or "none"
    print(f"   listed as having traded nothing: {listed}")


def main():
    the_purchase = core_order(units=10.0, stop_loss=95.0, number=1)
    shown("A. order 1 cancelled at 9:30; the price falls to 94 at eleven", A_FALL_TO_94, {at(8): {"orders": [the_purchase]}, at(9, 30): {"cancelled": [1]}})
    shown("B. order 1 cancelled at 9:30; the price never falls below 99", NO_FALL, {at(8): {"orders": [the_purchase]}, at(9, 30): {"cancelled": [1]}})
    shown("C. order 2 sells the 10 units at nine; the price falls to 94 at eleven", A_FALL_TO_94, {at(8): {"orders": [the_purchase]}, at(9): {"orders": [core_order(sells_every_unit=True, number=2)]}})


if __name__ == "__main__":
    main()

# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_instant_by_instant/closing_an_order.py [cases]
#
# Your remark of 2026-12-02: closing an order (selling what one order bought) may have to be told apart from plain
# selling. A purchase can state a stop-loss and a take-profit, its exits: orders that sell what it bought. Three ways
# to say which units an exit sells are run on the same cases:
#   "one holding"     the units of a security are one holding, as today and as at a real broker. An exit sells what is
#                     there, up to its own units, whoever bought them;
#   "closed by name"  the same, and a sale can name the order it closes: that order's exits end with it;
#   "by lot"          each purchase is a lot of its own. A sale takes the oldest lots, an exit only its own lot, and a
#                     lot sold by another sale ends its exits.
import random
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from each_order_ends_once import decisions_with_exits  # noqa: E402
from scenarios_drawn_by_chance import EIGHT_O_CLOCK, MINUTE, bars_drawn, stretches_of  # noqa: E402
from the_test_engine import Bar, Decided, Design, Order, Run  # noqa: E402

WAYS = ("one holding", "closed by name", "by lot")


class Recorded:
    def __init__(self, at_each_moment):
        self.at_each_moment = at_each_moment

    def __call__(self, shown):
        return self.at_each_moment.get(shown.now, Decided())


def minute(number, price, low=None):
    start = EIGHT_O_CLOCK + number * MINUTE
    return Bar(start, start + MINUTE, price, price, price if low is None else low, price if low is None else low, start + MINUTE, start + MINUTE)


def said(run):
    parts = []
    for fill in run.fills:
        who = f"order {fill.number}" + ("'s stop-loss" if fill.what == "stop exit" else "'s take-profit" if fill.what == "limit exit" else "")
        parts.append(f"{who} {'buys' if fill.units > 0 else 'sells'} {abs(fill.units):g} at {fill.price:.2f}")
    exits = [f"order {run.number_of_each_place[place][0]}'s exit: {outcomes[0]}" for place, outcomes in sorted(run.outcomes.items()) if run.number_of_each_place[place][1] and outcomes[0] != "filled"]
    return "; ".join(parts) + f". Units held at the end: {run.units[0]:g}." + (" " + "; ".join(sorted(set(exits))) + "." if exits else "")


def two_cases_by_hand():
    bars = [[minute(0, 100.0), minute(10, 100.0), minute(20, 100.0), minute(30, 100.0, low=94.0), minute(31, 94.0)]]
    before = EIGHT_O_CLOCK - MINUTE
    first = {before: Decided((Order(1, 0, 10.0, stop_loss=95.0),)), EIGHT_O_CLOCK + 9 * MINUTE: Decided((Order(2, 0, -10.0, closes=1),))}
    second = dict(first)
    second[EIGHT_O_CLOCK + 19 * MINUTE] = Decided((Order(3, 0, 10.0),))
    print("Case 1. Order 1 buys 10 units at 100 with a stop-loss at 95. Order 2 sells the 10 units, naming order 1. Later the price falls to 94.")
    for way in WAYS:
        run = Run(bars, Design(exits=way), 5_000.0, Recorded(first), list(first), stretches=(EIGHT_O_CLOCK, MINUTE, MINUTE)).replayed()
        print(f"   {way + ':':16} {said(run)}")
    print("Case 2. The same, and after order 2 has sold, order 3 buys 10 units with no stop-loss. Then the price falls to 94.")
    for way in WAYS:
        run = Run(bars, Design(exits=way), 5_000.0, Recorded(second), list(second), stretches=(EIGHT_O_CLOCK, MINUTE, MINUTE)).replayed()
        print(f"   {way + ':':16} {said(run)}")
    without_a_name = {moment: Decided(tuple(replace(order, closes=None) for order in decided.orders), decided.cancelled) for moment, decided in second.items()}
    run = Run(bars, Design(exits="closed by name"), 5_000.0, Recorded(without_a_name), list(without_a_name), stretches=(EIGHT_O_CLOCK, MINUTE, MINUTE)).replayed()
    print(f"   closed by name, where order 2 names no order: {said(run)}")


# The units each exit sold beyond what was left of its own order's purchase, with every purchase kept as a lot of its
# own and every other sale taking the oldest lots: units an exit sold that another order had bought.
def units_sold_by_an_exit_that_another_order_bought(run):
    lots, beyond, exits_that_did = [], 0.0, 0
    for fill in run.fills:
        if fill.units > 0:
            lots.append([fill.number, fill.security, fill.units])
            continue
        left = -fill.units
        if fill.what.endswith("exit"):
            for lot in lots:
                if lot[0] == fill.number and lot[1] == fill.security:
                    taken = min(left, lot[2])
                    lot[2] -= taken
                    left -= taken
            if left > 1e-9:
                beyond += left
                exits_that_did += 1
        for lot in lots:
            if lot[1] == fill.security and left > 1e-9:
                taken = min(left, lot[2])
                lot[2] -= taken
                left -= taken
    return beyond, exits_that_did


def drawn_by_chance(cases):
    print(f"{cases} cases drawn by chance: purchases with exits, plain sales (half of them name an earlier purchase), cancels")
    for way in WAYS:
        beyond_in_all, exits_that_did, found_nothing, exit_fills, cases_with_one = 0.0, 0, 0, 0, 0
        for seed in range(cases):
            chance = random.Random(seed)
            bars_of_each = bars_drawn(chance, 3, 60, 0.85, "as each bar ends")
            at_each_moment = decisions_with_exits(chance, bars_of_each, 60, 16)
            bought_so_far, named = [], {}
            for moment in sorted(at_each_moment):
                orders = []
                for order in at_each_moment[moment].orders:
                    if order.units < 0 and bought_so_far and chance.random() < 0.5:
                        candidates = [each for each in bought_so_far if each.security == order.security]
                        if candidates:
                            closed = chance.choice(candidates)
                            order = replace(order, closes=closed.number, units=-closed.units)
                    if order.units > 0:
                        bought_so_far.append(order)
                    orders.append(order)
                named[moment] = Decided(tuple(orders), at_each_moment[moment].cancelled)
            run = Run(bars_of_each, Design(exits=way), 5_000.0, Recorded(named), list(named), stretches=stretches_of("as each bar ends")).replayed()
            beyond, did = units_sold_by_an_exit_that_another_order_bought(run)
            beyond_in_all += beyond
            exits_that_did += did
            cases_with_one += did > 0
            exit_fills += sum(fill.what.endswith("exit") for fill in run.fills)
            found_nothing += sum(outcomes[0] == "traded nothing: nothing to sell" for place, outcomes in run.outcomes.items() if run.number_of_each_place[place][1])
        print(f"   {way + ':':16} {exit_fills:,} exits filled; {exits_that_did} of them sold units another order had bought ({beyond_in_all:,.0f} units, in {cases_with_one} cases); exits that found nothing to sell: {found_nothing}")


def main():
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    two_cases_by_hand()
    drawn_by_chance(cases)


if __name__ == "__main__":
    main()

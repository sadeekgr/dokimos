# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_instant_by_instant/a_split_with_a_bar_not_known.py [cases]
#
# A split changes a security's units at a moment: two for one makes every unit two, at half the price. Today's rule is
# that an order still waiting then is cancelled. The open question: what if a bar from before the split is not known
# yet as the split takes effect? An order may have filled in that bar, in the units of before.
#
# Each case: one security, a split of two for one at 8:30, and orders placed before it. The reference is the same case
# with every price known at once, where no bar can be unknown as the split comes. Then the prices are known late, at
# moments drawn, and three ways are set against the reference:
#   "the fill is adjusted"      the split takes effect at its moment. An order waiting then stays for the bars from
#                               before it only, and a fill found there is in the units and at the price of after it;
#   "its orders are cancelled"  as the split takes effect, whatever is still to become known;
#   "the run stops"             where an order waits in the security and a bar from before may still become known.
import random
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from scenarios_drawn_by_chance import EIGHT_O_CLOCK, MINUTE, SECOND, bars_drawn, cents, last_close_before, stretches_of  # noqa: E402
from the_test_engine import Decided, Design, Order, Run, Split, StopsTheRun  # noqa: E402

CASH = 50_000.0
THE_SPLIT = EIGHT_O_CLOCK + 30 * MINUTE


class Recorded:
    def __init__(self, at_each_moment):
        self.at_each_moment = at_each_moment

    def __call__(self, shown):
        return self.at_each_moment.get(shown.now, Decided())


def halved_from_the_split(bars):
    after = []
    for bar in bars:
        if bar.start >= THE_SPLIT:
            bar = replace(bar, open=bar.open / 2, high=bar.high / 2, low=bar.low / 2, close=bar.close / 2)
        after.append(bar)
    return after


def known_at_once(bars):
    return [replace(bar, first_price_known_at=bar.start, other_prices_known_at=bar.end) for bar in bars]


def orders_before_the_split(chance, bars):
    at_each_moment, number = {}, 0
    for _ in range(10):
        moment = EIGHT_O_CLOCK + chance.randrange(5 * 6, 30 * 6) * 10 * SECOND
        if moment in at_each_moment:
            continue
        number += 1
        buying = chance.random() < 0.65
        kind = chance.choice(("market", "limit", "limit", "stop"))
        price = None
        if kind != "market":
            near = last_close_before(bars, moment)
            away = chance.randint(0, 30) / 100
            comes_down = buying if kind == "limit" else not buying
            price = cents(near - away if comes_down else near + away)
        at_each_moment[moment] = Decided((Order(number, 0, float(chance.randint(1, 10) * 2 * (1 if buying else -1)), kind, price),))
    return at_each_moment


def at_the_end(run):
    return round(run.cash, 6), tuple(run.units), sorted((fill.number, round(fill.units * fill.price, 6)) for fill in run.fills)


def main():
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    split = (Split(THE_SPLIT, 0, 2.0),)
    the_same = {"the fill is adjusted": 0, "its orders are cancelled": 0, "the run stops": 0}
    stopped, fills_lost, with_a_late_bar = 0, 0, 0
    for seed in range(cases):
        chance = random.Random(seed)
        bars = halved_from_the_split(bars_drawn(chance, 1, 60, 0.85, "drawn")[0])
        at_each_moment = orders_before_the_split(chance, bars)
        reference = Run([known_at_once(bars)], Design(a_split_with_a_bar_not_known="its orders are cancelled"), CASH, Recorded(at_each_moment), list(at_each_moment), splits=split,
                        stretches=stretches_of("as today's engine takes it")).replayed()
        with_a_late_bar += any(bar.start < THE_SPLIT and max(bar.first_price_known_at, bar.other_prices_known_at) > THE_SPLIT for bar in bars)
        for way in the_same:
            try:
                run = Run([bars], Design(a_split_with_a_bar_not_known=way), CASH, Recorded(at_each_moment), list(at_each_moment), splits=split, stretches=stretches_of("drawn")).replayed()
            except StopsTheRun:
                stopped += 1
                continue
            the_same[way] += at_the_end(run) == at_the_end(reference)
            if way == "its orders are cancelled":
                fills_lost += len(reference.fills) - len(run.fills)
    print(f"{cases} cases; in {with_a_late_bar} of them a bar from before the split becomes known only after it. The account at the end and the money of every fill are those of the reference:")
    print(f"   the fill is adjusted:      {the_same['the fill is adjusted']} of {cases}")
    print(f"   its orders are cancelled:  {the_same['its orders are cancelled']} of {cases} ({fills_lost} fills of the reference are missing in all)")
    print(f"   the run stops:             {the_same['the run stops']} of {cases}; {stopped} runs stopped")


if __name__ == "__main__":
    main()

# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_instant_by_instant/one_delay_or_two.py [cases]
#
# Your question of 2026-12-02: there are two delays, one from the trader to the broker and one from the broker back to
# the trader. Does one delay of twice the length give the same results as the two?
#
# Three brokers are run on the same cases:
#   X  an order takes 20 seconds to reach the broker, and a fill takes 20 seconds to be reported back;
#   Y  an order takes 40 seconds, and a fill is reported at once;
#   Z  an order takes 20 seconds, and a fill is reported at once.
# The strategy reacts to what it is shown, or the report's delay could change nothing: it is asked every ten seconds,
# and for every purchase it is shown it places an order to sell those units ten cents higher. It also places the
# orders its case sets beforehand.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from scenarios_drawn_by_chance import EIGHT_O_CLOCK, MINUTE, SECOND, scenario_drawn, stretches_of  # noqa: E402
from the_test_engine import Bar, Decided, Design, Order, Run  # noqa: E402

BROKERS = (
    ("X: 20 seconds to the broker, 20 seconds back", Design(latency=20 * SECOND, report_delay=20 * SECOND)),
    ("Y: 40 seconds to the broker, none back", Design(latency=40 * SECOND)),
    ("Z: 20 seconds to the broker, none back", Design(latency=20 * SECOND)),
)


class SellsHigherWhatItIsShownItBought:
    def __init__(self, at_each_moment):
        self.at_each_moment, self.number = at_each_moment, 5_000

    def __call__(self, shown):
        answer = self.at_each_moment.get(shown.now, Decided())
        orders = list(answer.orders)
        for fill in shown.fills:
            if fill.units > 0 and fill.number < 5_000:
                self.number += 1
                orders.append(Order(self.number, fill.security, -fill.units, "limit", round(fill.price + 0.10, 2)))
        return Decided(tuple(orders), answer.cancelled)


def trades_of(run):
    return sorted((fill.security, fill.units, fill.price, fill.number) for fill in run.fills)


def clock(moment):
    seconds = (moment - EIGHT_O_CLOCK) // SECOND + 8 * 3600
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def one_order_by_hand():
    print("One order by hand. A security opens the minute from 8:01 at 100 and ends it at 101. A strategy decides at 8:00:30 to buy 1 unit at the market.")
    bars = [[Bar(EIGHT_O_CLOCK, EIGHT_O_CLOCK + MINUTE, 100.0, 100.0, 100.0, 100.0, EIGHT_O_CLOCK + MINUTE, EIGHT_O_CLOCK + MINUTE),
             Bar(EIGHT_O_CLOCK + MINUTE, EIGHT_O_CLOCK + 2 * MINUTE, 100.0, 101.0, 100.0, 101.0, EIGHT_O_CLOCK + 2 * MINUTE, EIGHT_O_CLOCK + 2 * MINUTE)]]
    decisions = {EIGHT_O_CLOCK + 30 * SECOND: Decided((Order(1, 0, 1.0),))}
    watched = EIGHT_O_CLOCK + MINUTE + 10 * SECOND
    for name, design in BROKERS:
        strategy = SellsHigherWhatItIsShownItBought(dict(decisions))
        run = Run(bars, design, 1_000.0, strategy, list(decisions) + [watched], stretches=(EIGHT_O_CLOCK, MINUTE, MINUTE)).replayed()
        fill = run.fills[0]
        shown_at_the_watched_moment = [each for each in run.shown if each.now == watched][0]
        seen = "it is shown the purchase" if shown_at_the_watched_moment.units[0] > 0 else "it is not shown a purchase"
        print(f"   {name}: the order reaches the broker at {clock(EIGHT_O_CLOCK + 30 * SECOND + design.latency)}, and buys at {fill.price:.2f} at {clock(fill.moment)}. Asked again at {clock(watched)}, {seen}")


def main():
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    one_order_by_hand()
    every_ten_seconds = [EIGHT_O_CLOCK + step * 10 * SECOND for step in range(6 * 62)]
    the_same = {("X", "Y"): 0, ("X", "Z"): 0}
    fills = 0
    for seed in range(cases):
        bars_of_each, at_each_moment = scenario_drawn(seed, kinds=("market", "market", "limit"), with_cancels=False)
        runs = {}
        for name, design in BROKERS:
            strategy = SellsHigherWhatItIsShownItBought(at_each_moment)
            runs[name[0]] = Run(bars_of_each, design, 3_000.0, strategy, sorted(set(every_ten_seconds) | set(at_each_moment)), stretches=stretches_of("as each bar ends")).replayed()
        fills += len(runs["X"].fills)
        for one, other in the_same:
            the_same[(one, other)] += trades_of(runs[one]) == trades_of(runs[other])
    print(f"{cases} cases drawn by chance ({fills:,} fills under X), the strategy asked every ten seconds:")
    print(f"   two delays of 20 seconds (X) against one of 40 (Y): the same trades in {the_same[('X', 'Y')]} of {cases} cases")
    print(f"   two delays of 20 seconds (X) against one of 20 and an instant report (Z): the same trades in {the_same[('X', 'Z')]} of {cases} cases")


if __name__ == "__main__":
    main()

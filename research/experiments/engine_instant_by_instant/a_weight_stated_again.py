# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_instant_by_instant/a_weight_stated_again.py [cases]
#
# A weight is the part of the account's worth a strategy wants in a security: 0.3 for 30%. The engine turns it into an
# order. The hard case is a weight stated again while the order of the earlier weight still waits: the engine cannot
# know yet whether that earlier order has traded. Three ways are run on the same cases:
#   "replaced"           today's rule. The earlier order is cancelled. Where it may still fill in a bar that started
#                        before the cancel, its money counts as already on its way.
#   "kept"               the earlier order is never cancelled. The new order asks for the difference only.
#   "sized as it fills"  an order carries the weight itself and is turned into a sum at the instant it fills, from the
#                        account as it stands then. The earlier order is cancelled.
# each with what cannot be paid dropped, and with it waiting.
#
# Measured on each case, after the last bar: how far each security's part of the account is from the last weight stated
# for it; how many fills it took; how much was traded in all. And the test on two worlds alike in what is known.
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nothing_before_it_is_known import another_world, up_to  # noqa: E402
from scenarios_drawn_by_chance import EIGHT_O_CLOCK, MINUTE, SECOND, bars_drawn, stretches_of  # noqa: E402
from the_test_engine import Decided, Design, Order, Run  # noqa: E402

CASH = 10_000.0
WAYS = ("replaced", "kept", "sized as it fills", "replaced, even where it may still fill")


class Recorded:
    def __init__(self, at_each_moment):
        self.at_each_moment = at_each_moment

    def __call__(self, shown):
        return self.at_each_moment.get(shown.now, Decided())


# Weights stated close together: every 20 to 120 seconds for half an hour, each time for one to three securities.
def weights_drawn(chance, securities, minutes):
    at_each_moment, number, moment = {}, 0, EIGHT_O_CLOCK + 5 * MINUTE
    while moment < EIGHT_O_CLOCK + minutes * MINUTE:
        orders, left = [], 1.0
        for security in chance.sample(range(securities), chance.randint(1, securities)):
            number += 1
            share = round(chance.choice((0.0, 0.1, 0.2, 0.3, 0.4)), 2)
            share = min(share, round(left, 2))
            left -= share
            orders.append(Order(number, security, share=share))
        at_each_moment[moment] = Decided(tuple(orders))
        moment += chance.randrange(2, 13) * 10 * SECOND
    return at_each_moment


def case_drawn(seed, how_known):
    chance = random.Random(seed)
    bars_of_each = bars_drawn(chance, 3, 60, 0.85, how_known)
    return bars_of_each, weights_drawn(chance, 3, 35)


def last_weights(at_each_moment):
    wanted = {}
    for moment in sorted(at_each_moment):
        for order in at_each_moment[moment].orders:
            wanted[order.security] = order.share
    return wanted


def measured(run, at_each_moment):
    worth = run.cash + sum(units * price for units, price in zip(run.units, run.last_prices) if units)
    apart = 0.0
    for security, share in last_weights(at_each_moment).items():
        held = run.units[security] * run.last_prices[security] if run.units[security] else 0.0
        apart += abs(held / worth - share)
    traded = sum(abs(fill.units * fill.price) for fill in run.fills)
    return apart, len(run.fills), traded, worth


def main():
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    for how_known in ("as each bar ends", "drawn"):
        print(f"{cases} cases, three securities, weights stated every 20 to 120 seconds; prices known {how_known}")
        print(f"   {'':46} {'apart from the weights':>24} {'fills':>8} {'traded':>12} {'worth at the end':>18} {'two worlds':>12}")
        for way in WAYS + ("sized as it fills, not waiting its turn",):
            for when_cash_is_short in ("the rest is dropped", "the rest waits"):
                design = Design(a_weight_stated_again=way, when_cash_is_short=when_cash_is_short, units="fractional")
                if way == "sized as it fills, not waiting its turn":
                    design = Design(a_weight_stated_again="sized as it fills", a_weight_sized_as_it_fills_waits_its_turn=False, when_cash_is_short=when_cash_is_short, units="fractional")
                apart_in_all, fills_in_all, traded_in_all, worth_in_all, the_same = 0.0, 0, 0.0, 0.0, 0
                for seed in range(cases):
                    bars_of_each, at_each_moment = case_drawn(seed, how_known)
                    run = Run(bars_of_each, design, CASH, Recorded(at_each_moment), list(at_each_moment), stretches=stretches_of(how_known)).replayed()
                    apart, fills, traded, worth = measured(run, at_each_moment)
                    apart_in_all, fills_in_all, traded_in_all, worth_in_all = apart_in_all + apart, fills_in_all + fills, traded_in_all + traded, worth_in_all + worth
                    chance = random.Random(2_000_000 + seed)
                    parting = sorted(at_each_moment)[chance.randrange(len(at_each_moment))]
                    its_bars = another_world(chance, bars_of_each, parting)
                    other = Run(its_bars, design, CASH, Recorded(at_each_moment), list(at_each_moment), stretches=stretches_of(how_known)).replayed()
                    the_same += up_to(parting, run) == up_to(parting, other)
                name = f"{way}; {when_cash_is_short}"
                print(f"   {name:46} {100 * apart_in_all / cases:>21.2f} % {fills_in_all / cases:>8.1f} {traded_in_all / cases:>12,.0f} {worth_in_all / cases:>18,.2f} {the_same:>6} of {cases}")


if __name__ == "__main__":
    main()

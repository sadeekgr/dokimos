# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_instant_by_instant/what_cannot_be_paid.py [cases]
#
# What a purchase does that the cash cannot pay in full, and in what order the broker checks its waiting orders inside
# one instant. Each way is run on the same cases and the results are set side by side.
#
# Part 1, three small cases, each a sale that should pay for a purchase:
#   A  one-minute bars; the sale's price becomes known four minutes after the purchase's (your case of 2026-12-02);
#   B  the same on hourly bars: when the sale's money comes, no new price of the security bought becomes known until
#      the hour ends;
#   C  both prices become known at the same instant, but the purchase was made at its minute's first price and the
#      sale at its minute's last: the sale came later in the minute than the purchase.
# Part 2, a chain inside one instant: a sale pays for a purchase, which gives the units another sale needs, which pays
# for another purchase. It needs more than one pass.
# Part 3, cases drawn by chance with the cash short: how often each choice changes what is traded.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from scenarios_drawn_by_chance import EIGHT_O_CLOCK, MINUTE, SECOND, scenario_drawn, stretches_of  # noqa: E402
from the_test_engine import Bar, Decided, Design, Order, Run  # noqa: E402

HOUR = 60 * MINUTE
WAYS_WHEN_CASH_IS_SHORT = ("the rest is dropped", "the rest waits", "the whole order waits", "refused")
ORDERS_OF_THE_CHECKS = ("the bars' order, then sales first", "all together, sales first", "as placed", "purchases first")
SOLD, BOUGHT = 0, 1


class Recorded:
    def __init__(self, at_each_moment):
        self.at_each_moment = at_each_moment

    def __call__(self, shown):
        return self.at_each_moment.get(shown.now, Decided())


def clock(moment):
    seconds = (moment - EIGHT_O_CLOCK) // SECOND + 8 * 3600
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def flat(start, length, known_after_start=None, price=100.0):
    known = start + (length if known_after_start is None else known_after_start)
    return Bar(start, start + length, price, price, price, price, known, max(known, start + length))


def in_words(run, names=("the one sold", "the one bought")):
    said = []
    for fill in run.fills:
        said.append(f"{'bought' if fill.units > 0 else 'sold'} {abs(fill.units):g} of {names[fill.security]} at {fill.price:.2f} at {clock(fill.moment)}")
    held = ", ".join(f"{units:g} of {names[security]}" for security, units in enumerate(run.units))
    return "; ".join(said) + f". At the end: cash {run.cash:,.2f}, {held}"


def held_first(units, length, start):
    return {start - length: Decided((Order(1, SOLD, units),))}


def case_a():
    ten = EIGHT_O_CLOCK + 2 * HOUR
    sold = [flat(ten - HOUR, MINUTE), flat(ten + 4 * MINUTE, MINUTE), flat(ten + 5 * MINUTE, MINUTE)]
    bought = [flat(ten - HOUR, MINUTE)] + [flat(ten + minute * MINUTE, MINUTE) for minute in range(7)]
    decisions = {ten - HOUR: Decided((Order(1, SOLD, 9.0),)), ten: Decided((Order(2, SOLD, -9.0), Order(3, BOUGHT, 9.0)))}
    return [sold, bought], decisions, (ten - HOUR, MINUTE, MINUTE)


def case_b():
    ten = EIGHT_O_CLOCK + 2 * HOUR
    sold = [flat(ten - HOUR, HOUR, MINUTE), flat(ten, HOUR, 5 * MINUTE)]
    bought = [flat(ten - HOUR, HOUR, MINUTE), flat(ten, HOUR, MINUTE)]
    decisions = {ten - HOUR: Decided((Order(1, SOLD, 9.0),)), ten: Decided((Order(2, SOLD, -9.0), Order(3, BOUGHT, 9.0)))}
    return [sold, bought], decisions, (ten - HOUR, HOUR, 5 * MINUTE)


def case_c():
    ten = EIGHT_O_CLOCK + 2 * HOUR
    sold = [flat(ten - HOUR, MINUTE), flat(ten, MINUTE), flat(ten + MINUTE, MINUTE)]
    rises_in_its_minute = Bar(ten, ten + MINUTE, 100.0, 101.0, 100.0, 101.0, ten + MINUTE, ten + MINUTE)
    bought = [flat(ten - HOUR, MINUTE), rises_in_its_minute, flat(ten + MINUTE, MINUTE, price=101.0), flat(ten + 2 * MINUTE, MINUTE, price=101.0)]
    decisions = {
        ten - HOUR: Decided((Order(1, SOLD, 9.0),)),
        ten - 10 * SECOND: Decided((Order(3, BOUGHT, 9.0),)),
        ten + 10 * SECOND: Decided((Order(2, SOLD, -9.0),)),
    }
    return [sold, bought], decisions, (ten - HOUR, MINUTE, MINUTE)


def three_small_cases():
    print("Part 1. A sale that should pay for a purchase. The account holds 9 units of one security and 100 of cash; both trade at 100.")
    cases = (
        ("A. One-minute bars. The sale's price is known at 10:05:00, the purchase's at 10:01:00", case_a),
        ("B. Hourly bars. The sale's first price is known at 10:05, the purchase's at 10:01; the hour's last prices at 11:00", case_b),
        ("C. One-minute bars. The security bought opens the minute from 10:00 at 100 and ends it at 101. The purchase is made at that first price, the sale at its own minute's last; all is known at 10:01:00", case_c),
    )
    for name, case in cases:
        bars, decisions, stretches = case()
        print(f"   {name}")
        for way in WAYS_WHEN_CASH_IS_SHORT:
            run = Run(bars, Design(when_cash_is_short=way), 1_000.0, Recorded(decisions), list(decisions), stretches=stretches).replayed()
            fills = [fill for fill in run.fills if fill.number != 1]
            run.fills = fills
            print(f"      {way + ':':24} {in_words(run)}")
        if case is case_c:
            for order in ORDERS_OF_THE_CHECKS:
                run = Run(bars, Design(in_one_instant=order), 1_000.0, Recorded(decisions), list(decisions), stretches=stretches).replayed()
                run.fills = [fill for fill in run.fills if fill.number != 1]
                print(f"      the rest waits, checks in the order \"{order}\": {in_words(run)}")
        if case is case_b:
            run = Run(bars, Design(a_market_order_tries_the_close_too=False), 1_000.0, Recorded(decisions), list(decisions), stretches=stretches).replayed()
            run.fills = [fill for fill in run.fills if fill.number != 1]
            print(f"      the rest waits, but only for a bar's first price: {in_words(run)}")


def a_chain():
    print("Part 2. A chain inside one instant. Four securities at 100; the account holds 5 units of the first and no cash. Placed in this order, all to fill at the same first prices:")
    print("        order 1 buys 5 of the second; order 2 sells 5 of the second; order 3 buys 5 of the third; order 4 sells 5 of the third; order 5 buys 5 of the fourth; order 6 sells 5 of the first.")
    print("        Each purchase can be paid only by the sale before it in the chain: 6 pays for 1, 1 gives 2 its units, 2 pays for 3, 3 gives 4 its units, 4 pays for 5.")
    start = EIGHT_O_CLOCK
    bars = [[flat(start - HOUR, MINUTE), flat(start, MINUTE)] for _ in range(4)]
    names = ("the first", "the second", "the third", "the fourth")
    decisions = {
        start - HOUR - MINUTE: Decided((Order(90, 0, 5.0),)),
        start - MINUTE: Decided((Order(1, 1, 5.0), Order(2, 1, -5.0), Order(3, 2, 5.0), Order(4, 2, -5.0), Order(5, 3, 5.0), Order(6, 0, -5.0))),
    }
    for order in ORDERS_OF_THE_CHECKS:
        for repeated in (True, False):
            run = Run(bars, Design(in_one_instant=order, repeated_until_nothing_trades=repeated), 500.0, Recorded(decisions), list(decisions), stretches=(start - HOUR, MINUTE, MINUTE)).replayed()
            traded = sorted(fill.number for fill in run.fills if fill.number != 90)
            held = ", ".join(f"{units:g} of {names[security]}" for security, units in enumerate(run.units) if units)
            print(f"      {order + ', ' + ('repeated until nothing trades' if repeated else 'one pass only') + ':':70} orders that traded: {traded}; passes: {run.passes_at_most}; at the end cash {run.cash:,.2f}, {held}")


def summed(run):
    bought = sum(fill.units for fill in run.fills if fill.units > 0)
    sold = -sum(fill.units for fill in run.fills if fill.units < 0)
    return bought, sold


def drawn_by_chance(cases):
    print(f"Part 3. {cases} cases drawn by chance, three securities on one-minute bars, the cash short, each price known as its minute ends")
    reference = Design(when_cash_is_short="the rest is dropped")
    print("   What a purchase does when the cash is short, set against \"the rest is dropped\" (today's rule):")
    for way in WAYS_WHEN_CASH_IS_SHORT:
        other_fills, bought_in_all, bought_by_the_reference, waiting_at_the_end = 0, 0.0, 0.0, 0
        for seed in range(cases):
            bars_of_each, at_each_moment = scenario_drawn(seed, most_units=25)
            one = Run(bars_of_each, reference, 3_000.0, Recorded(at_each_moment), list(at_each_moment), stretches=stretches_of("as each bar ends")).replayed()
            other = Run(bars_of_each, Design(when_cash_is_short=way), 3_000.0, Recorded(at_each_moment), list(at_each_moment), stretches=stretches_of("as each bar ends")).replayed()
            other_fills += sorted((fill.security, fill.units, fill.price, fill.number) for fill in one.fills) != sorted((fill.security, fill.units, fill.price, fill.number) for fill in other.fills)
            bought_in_all += summed(other)[0]
            bought_by_the_reference += summed(one)[0]
        print(f"      {way + ':':24} other trades in {other_fills} of {cases} cases; units bought in all: {bought_in_all:,.0f} (dropped: {bought_by_the_reference:,.0f})")
    print("   The order of the checks inside one instant, with \"the rest waits\", set against \"the bars' order, then sales first\":")
    for order in ORDERS_OF_THE_CHECKS:
        for repeated in (True, False):
            other_fills, most_passes = 0, 0
            for seed in range(cases):
                bars_of_each, at_each_moment = scenario_drawn(seed, most_units=25)
                one = Run(bars_of_each, Design(), 3_000.0, Recorded(at_each_moment), list(at_each_moment), stretches=stretches_of("as each bar ends")).replayed()
                other = Run(bars_of_each, Design(in_one_instant=order, repeated_until_nothing_trades=repeated), 3_000.0, Recorded(at_each_moment), list(at_each_moment), stretches=stretches_of("as each bar ends")).replayed()
                other_fills += sorted((fill.security, fill.units, fill.price, fill.number) for fill in one.fills) != sorted((fill.security, fill.units, fill.price, fill.number) for fill in other.fills)
                most_passes = max(most_passes, other.passes_at_most)
            print(f"      {order + ', ' + ('repeated' if repeated else 'one pass') + ':':52} other trades in {other_fills} of {cases} cases; the most passes one instant needed: {most_passes}")


def main():
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    three_small_cases()
    a_chain()
    drawn_by_chance(cases)


if __name__ == "__main__":
    main()

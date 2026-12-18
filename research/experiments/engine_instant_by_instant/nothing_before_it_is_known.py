# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_instant_by_instant/nothing_before_it_is_known.py [cases]
#
# The test of the rule itself, for every design of the test engine: can anything reach a decision, or the account,
# before the data says it is known?
#
# Two worlds are made for each case. They are the very same in everything known by one moment, the parting: every
# price of a bar known by then, and that the bar is there. Everything not known by then is drawn again in the second
# world: prices, and whether a bar is there at all, even for bars that started before the parting. A design that uses
# nothing early must show every decision up to the parting the very same in both worlds, and must have written the
# very same fills by then.
#
# The last row is the control: the engine is told what today's engine takes for granted (a first price known as its bar
# starts, the others as it ends) while the worlds are made by when prices are really known. It must fail, or the test
# sees nothing.
import random
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from scenarios_drawn_by_chance import SECOND, cents, scenario_drawn, stretches_of  # noqa: E402
from the_test_engine import Bar, Decided, Design, Run  # noqa: E402

CASH = 3_000.0


class Recorded:
    def __init__(self, at_each_moment):
        self.at_each_moment = at_each_moment

    def __call__(self, shown):
        return self.at_each_moment.get(shown.now, Decided())


# Another world: the same in what is published by the parting, drawn again in what is not. A bar whose first price is
# published by then is there in both worlds, with that price; its other prices are kept where they are published by
# then too. A bar with nothing published by then is drawn again, or left out.
def another_world(chance, bars_of_each, parting):
    other = []
    for bars in bars_of_each:
        again, price = [], 100.0
        for bar in bars:
            first, whole = bar.first_price_known_at, bar.other_prices_known_at
            if whole <= parting:
                again.append(bar)
                price = bar.close
            elif first <= parting:
                closes = cents(bar.open + chance.randint(-20, 20) / 100)
                high = cents(max(bar.open, closes) + chance.randint(0, 10) / 100)
                low = cents(min(bar.open, closes) - chance.randint(0, 10) / 100)
                again.append(replace(bar, high=high, low=low, close=closes))
                price = closes
            else:
                if chance.random() < 0.3:
                    continue
                opens = cents(price + chance.randint(-15, 15) / 100)
                closes = cents(opens + chance.randint(-20, 20) / 100)
                high = cents(max(opens, closes) + chance.randint(0, 10) / 100)
                low = cents(min(opens, closes) - chance.randint(0, 10) / 100)
                again.append(replace(bar, open=opens, high=high, low=low, close=closes))
                price = closes
        other.append(again)
    return other


def as_today_s_engine_takes_it(bars_of_each):
    return [[replace(bar, first_price_known_at=bar.start, other_prices_known_at=bar.end) for bar in bars] for bars in bars_of_each]


def up_to(parting, run):
    shown = [(each.now, round(each.cash, 6), each.units, each.fills, each.waiting, tuple(None if price != price else price for price in each.last_prices)) for each in run.shown if each.now <= parting]
    fills = [fill for fill in run.fills if fill.moment <= parting]
    return shown, fills


AS_STATED, NOT_STATED, AS_TODAY = "the table's clock is stated", "the table's clock is not stated", "as today's engine takes it"

DESIGNS = (
    ("as it is to be built", Design(), AS_STATED),
    ("the clock ticks every 10 seconds", Design(clock="ticks", tick=10 * SECOND), AS_STATED),
    ("all of an instant's prices together, sales first", Design(in_one_instant="all together, sales first"), AS_STATED),
    ("orders checked as placed", Design(in_one_instant="as placed"), AS_STATED),
    ("purchases first", Design(in_one_instant="purchases first"), AS_STATED),
    ("one pass only", Design(repeated_until_nothing_trades=False), AS_STATED),
    ("what cannot be paid is dropped", Design(when_cash_is_short="the rest is dropped"), AS_STATED),
    ("the whole order waits", Design(when_cash_is_short="the whole order waits"), AS_STATED),
    ("an order the cash cannot pay is refused", Design(when_cash_is_short="refused"), AS_STATED),
    ("a fill reported 20 seconds late", Design(report_delay=20 * SECOND), AS_STATED),
    ("an order 30 seconds on its way", Design(latency=30 * SECOND), AS_STATED),
    ("a first price to any order that came before it was known", Design(a_bar_s_first_price_goes_to="an order the broker had before that price was known"), AS_STATED),
    ("... the same, an order 30 seconds on its way", Design(a_bar_s_first_price_goes_to="an order the broker had before that price was known", latency=30 * SECOND), AS_STATED),
    ("a first price to an order of the bar's first half", Design(a_bar_s_first_price_goes_to="an order that came in the first half of the bar"), AS_STATED),
    ("a minute of grace after a bar starts", Design(grace=60 * SECOND, latency=30 * SECOND), AS_STATED),
    ("the broker told only an order's first price points", Design(the_broker_is_told="the first price points it can have", latency=30 * SECOND), AS_STATED),
    ("a sale's cash spent from a later place in the bars", Design(a_sale_s_cash_can_be_spent="from a later place in the bars"), AS_STATED),
    ("a sale's cash spent from a later bar", Design(a_sale_s_cash_can_be_spent="from a later bar"), AS_STATED),
    ("a sale's cash spent from the next instant", Design(a_sale_s_cash_can_be_spent="from the next instant"), AS_STATED),
    ("an empty minute is taken as known to be empty", Design(), NOT_STATED),
    ("each price takes effect just as it is published", Design(each_security_s_bars_in_order=False), NOT_STATED),
    ("the control: told what today's engine takes for granted", Design(), AS_TODAY),
)


def pair_of_worlds(seed):
    bars_of_each, at_each_moment = scenario_drawn(seed, how_known="drawn")
    chance = random.Random(1_000_000 + seed)
    parting = sorted(at_each_moment)[chance.randrange(len(at_each_moment))]
    return bars_of_each, another_world(chance, bars_of_each, parting), at_each_moment, parting


def main():
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    print(f"{cases} pairs of worlds for each design, prices known at moments drawn. Every decision up to the parting shown the very same in both worlds, and the same fills written by then:")
    for name, design, told in DESIGNS:
        the_same, decisions_watched, already_shown, fills = 0, 0, 0, 0
        for seed in range(cases):
            bars_of_each, its_bars, at_each_moment, parting = pair_of_worlds(seed)
            handed_one, handed_other = (as_today_s_engine_takes_it(bars_of_each), as_today_s_engine_takes_it(its_bars)) if told == AS_TODAY else (bars_of_each, its_bars)
            stretches = {AS_STATED: stretches_of("drawn"), NOT_STATED: None, AS_TODAY: stretches_of("as today's engine takes it")}[told]
            one = Run(handed_one, design, CASH, Recorded(at_each_moment), list(at_each_moment), stretches=stretches).replayed()
            other = Run(handed_other, design, CASH, Recorded(at_each_moment), list(at_each_moment), stretches=stretches).replayed()
            decisions_watched += len(up_to(parting, one)[0])
            the_same += up_to(parting, one) == up_to(parting, other)
            already_shown += one.fills_at_a_price_already_shown
            fills += len(one.fills)
        print(f"   {name + ':':62} {the_same} of {cases}; fills at a price its decision had been shown: {already_shown} of {fills:,}")


if __name__ == "__main__":
    main()

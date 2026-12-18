# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_instant_by_instant/each_order_ends_once.py [cases]
#
# Does every order end in exactly one way, and is an order that traded ever listed as having traded nothing?
#
# Cases are drawn with what makes the fault of today's engine show: purchases that state a stop-loss and a take-profit,
# cancels of orders that have already bought, and sales that empty a holding before its stop-loss is reached.
#
# Today's core is asked for its list of "orders that traded nothing" and its fills, and each listed order is looked up
# among the fills. The test engine writes down how each order ended, once, and its list is made from that; the same is
# checked of it, under each way of handling what cannot be paid.
import random
import sys
from pathlib import Path

import polars as pl

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "engine_under_the_limit"))

import the_model  # noqa: E402,F401  (it puts the tests' helpers on the path)

import replays  # noqa: E402
from replays import core_order, moments  # noqa: E402

from dokimos import _core  # noqa: E402
from scenarios_drawn_by_chance import EIGHT_O_CLOCK, MINUTE, SECOND, bars_drawn, cents, last_close_before, stretches_of  # noqa: E402
from the_test_engine import Decided, Design, Order, Run  # noqa: E402

CASH = 5_000.0
EXITS_OF_THE_CORE = ("stop loss", "take profit")


# At most one order for each security at one decision, so that a row of the core's list, which names a decision's
# moment and a security, names one order.
def decisions_with_exits(chance, bars_of_each, minutes, how_many):
    at_each_moment, number, placed = {}, 0, []
    for _ in range(how_many):
        moment = EIGHT_O_CLOCK + chance.randrange(minutes * 6) * 10 * SECOND
        if moment in at_each_moment:
            continue
        orders = []
        for security in chance.sample(range(len(bars_of_each)), chance.choice((0, 1, 1, 2))):
            number += 1
            near = last_close_before(bars_of_each[security], moment)
            if chance.random() < 0.7:
                kind = chance.choice(("market", "market", "limit"))
                price = cents(near - chance.randint(0, 20) / 100) if kind == "limit" else None
                exits = chance.random() < 0.7
                stop_loss = cents(near - chance.randint(20, 80) / 100) if exits else None
                take_profit = cents(near + chance.randint(20, 80) / 100) if exits else None
                orders.append(Order(number, security, float(chance.randint(1, 10)), kind, price, stop_loss=stop_loss, take_profit=take_profit))
            else:
                orders.append(Order(number, security, -float(chance.randint(1, 12))))
            placed.append(number)
        cancelled = (chance.choice(placed),) if placed and chance.random() < 0.35 else ()
        at_each_moment[moment] = Decided(tuple(orders), cancelled)
    return at_each_moment


class AnswersBeforehand:
    def __init__(self, at_each_moment):
        self.at_each_moment = at_each_moment

    def __call__(self, *, moment, cash, receivable, units, worth_of_each_holding, fills_since_the_decision_before, orders_not_yet_filled):
        decided = self.at_each_moment[moment]
        orders = []
        for order in decided.orders:
            orders.append(core_order(order.security, units=float(order.units), limit=order.price, stop_loss=order.stop_loss, take_profit=order.take_profit, number=order.number))
        return {"shares": {}, "orders": orders, "cancelled": list(decided.cancelled)}


def by_today_s_core(bars_of_each, at_each_moment):
    every_bar = [bar for bars in bars_of_each for bar in bars]
    of_each_security = [len(bars) for bars in bars_of_each]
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
        events=[], decisions=[], moments_of_decision=sorted(at_each_moment), decide=AnswersBeforehand(at_each_moment), finer=None, sessions=replays.SESSIONS,
        starting_cash=CASH, fills_in=replays.IN_THE_REGULAR_SESSION, ticks=list(replays.CENT), ways=[], cash_rate=[],
    )
    return gives


class Recorded:
    def __init__(self, at_each_moment):
        self.at_each_moment = at_each_moment

    def __call__(self, shown):
        return self.at_each_moment.get(shown.now, Decided())


def main():
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    listed_in_all, wrongly_listed, cases_with_one, orders_in_all, stopped = 0, 0, 0, 0, 0
    for seed in range(cases):
        chance = random.Random(seed)
        bars_of_each = bars_drawn(chance, 3, 60, 0.85, "as today's engine takes it")
        at_each_moment = decisions_with_exits(chance, bars_of_each, 60, 16)
        order_of = {}
        for moment, decided in at_each_moment.items():
            for order in decided.orders:
                order_of[(moment, order.security)] = order.number
        orders_in_all += len(order_of)
        try:
            gives = by_today_s_core(bars_of_each, at_each_moment)
        except (ValueError, AssertionError):
            stopped += 1
            continue
        fills, listed = pl.DataFrame(gives["fills"]), pl.DataFrame(gives["orders_that_traded_nothing"])
        bought_or_sold_itself = set(fills.filter(~pl.col("kind").is_in(EXITS_OF_THE_CORE))["number"].to_list())
        wrong_here = 0
        for decided_at, security in zip(listed["decided_at"], listed["security"]):
            listed_in_all += 1
            if order_of.get((decided_at, security)) in bought_or_sold_itself:
                wrong_here += 1
        wrongly_listed += wrong_here
        cases_with_one += wrong_here > 0
    print(f"today's core, {cases} cases, {orders_in_all:,} orders ({stopped} cases stopped): {listed_in_all:,} rows in its lists of orders that traded nothing; {wrongly_listed:,} of them name an order that bought or sold, in {cases_with_one} of the cases")

    for way in ("the rest is dropped", "the rest waits", "the whole order waits", "refused"):
        orders, ended_twice, ended_never, traded_and_listed, exits = 0, 0, 0, 0, 0
        for seed in range(cases):
            chance = random.Random(seed)
            bars_of_each = bars_drawn(chance, 3, 60, 0.85, "as today's engine takes it")
            at_each_moment = decisions_with_exits(chance, bars_of_each, 60, 16)
            run = Run(bars_of_each, Design(when_cash_is_short=way), CASH, Recorded(at_each_moment), list(at_each_moment), stretches=stretches_of("as today's engine takes it")).replayed()
            orders += len(run.orders_of_the_strategy)
            ended_twice += sum(len(outcomes) > 1 for outcomes in run.outcomes.values())
            ended_never += run.placed - len(run.outcomes)
            exits += run.placed - len(run.orders_of_the_strategy)
            traded = {fill.number for fill in run.fills if not fill.what.endswith("exit")}
            for number in run.orders_of_the_strategy:
                if number in traded and any(outcome.startswith("traded nothing") for place, outcomes in run.outcomes.items() for outcome in outcomes if run.number_of_each_place[place] == (number, False)):
                    traded_and_listed += 1
        print(f"the test engine, \"{way}\": {orders:,} orders and {exits:,} exits; ended in more than one way: {ended_twice}; ended in none: {ended_never}; traded and yet ended as \"traded nothing\": {traded_and_listed}")


if __name__ == "__main__":
    main()

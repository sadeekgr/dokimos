# An experiment, not the product. From the project's root, with the built model on one clock:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_instant_by_instant/against_the_second_model.py <the model on one clock> [cases]
#
# Is the test engine a faithful copy of the rules? It is set to the design of the second model (the bars' order inside
# an instant, sales first, what cannot be paid is dropped) and run on cases drawn by chance, beside the second model
# itself, which is the product's own Rust code for fills and for the account behind a gate. For each case the two are
# compared on every fill (its moment, security, units, price and order) and on the cash and the units each decision is
# shown. Three kinds of known times are drawn: all of a bar as its minute ends; as today's engine takes it; and drawn.
import sys
from pathlib import Path

import polars as pl

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "engine_under_the_limit"))

import the_model  # noqa: E402,F401  (it puts the tests' helpers on the path)
from the_model import model_loaded_from  # noqa: E402

import replays  # noqa: E402
from replays import core_order, moments  # noqa: E402

from scenarios_drawn_by_chance import MINUTE, scenario_drawn  # noqa: E402
from the_test_engine import Design, Run  # noqa: E402

AS_THE_SECOND_MODEL = Design(in_one_instant="the bars' order, then sales first", when_cash_is_short="the rest is dropped", a_market_order_tries_the_close_too=False)
CASH = 3_000.0


class AnswersBeforehand:
    def __init__(self, at_each_moment):
        self.at_each_moment, self.shown = at_each_moment, []

    def __call__(self, *, moment, cash, receivable, units, worth_of_each_holding, fills_since_the_decision_before, orders_not_yet_filled):
        self.shown.append((moment, round(cash, 6), tuple(units)))
        decided = self.at_each_moment[moment]
        orders = []
        for order in decided.orders:
            limit = order.price if order.kind == "limit" else None
            stop = order.price if order.kind == "stop" else None
            orders.append(core_order(order.security, units=float(order.units), limit=limit, stop=stop, number=order.number))
        return {"shares": {}, "orders": orders, "cancelled": list(decided.cancelled)}


def by_the_second_model(model, bars_of_each, at_each_moment):
    every_bar = [bar for bars in bars_of_each for bar in bars]
    of_each_security = [len(bars) for bars in bars_of_each]
    decide = AnswersBeforehand(at_each_moment)
    gives = model.account_replayed(
        bars={
            "start": moments(*[bar.start for bar in every_bar]), "end": None, "length": MINUTE,
            "open": pl.Series([bar.open for bar in every_bar], dtype=pl.Float64), "high": pl.Series([bar.high for bar in every_bar], dtype=pl.Float64),
            "low": pl.Series([bar.low for bar in every_bar], dtype=pl.Float64), "close": pl.Series([bar.close for bar in every_bar], dtype=pl.Float64),
            "of_each_security": of_each_security,
        },
        official_prices={
            "end": moments(*[bar.end for bar in every_bar]), "known_from": moments(*[bar.other_prices_known_at for bar in every_bar]), "known_step": 0,
            "price": pl.Series([bar.close for bar in every_bar], dtype=pl.Float64), "of_each_security": of_each_security,
        },
        events=[], decisions=[], moments_of_decision=sorted(at_each_moment), decide=decide, finer=None, sessions=replays.SESSIONS, starting_cash=CASH,
        fills_in=replays.IN_THE_REGULAR_SESSION, ticks=list(replays.CENT), ways=[], cash_rate=[],
        when_bars_are_known={
            "first_price_from": moments(*[bar.first_price_known_at for bar in every_bar]), "first_price_step": 0, "first_price_absent_by_the_end_of_the_day_s_hours": True,
            "other_prices_from": moments(*[bar.other_prices_known_at for bar in every_bar]), "other_prices_step": 0, "other_prices_absent_by_the_end_of_the_day_s_hours": True,
        },
    )
    fills = pl.DataFrame(gives["fills"])
    rows = sorted(zip(fills["moment"], fills["security"], fills["units"], [round(price, 6) for price in fills["price"]], fills["number"]))
    return rows, decide.shown


class Recorded:
    def __init__(self, at_each_moment):
        self.at_each_moment = at_each_moment

    def __call__(self, shown):
        return self.at_each_moment[shown.now]


def by_the_test_engine(bars_of_each, at_each_moment, design=AS_THE_SECOND_MODEL):
    run = Run(bars_of_each, design, CASH, Recorded(at_each_moment), list(at_each_moment)).replayed()
    rows = sorted((fill.moment, fill.security, fill.units, round(fill.price, 6), fill.number) for fill in run.fills)
    shown = [(each.now, round(each.cash, 6), each.units) for each in run.shown]
    return rows, shown, run


def main():
    model = model_loaded_from(sys.argv[1])
    cases = int(sys.argv[2]) if len(sys.argv) > 2 else 300
    for how_known in ("as each bar ends", "as today's engine takes it", "drawn"):
        the_same, fills_in_all, stopped, first_apart = 0, 0, 0, None
        for seed in range(cases):
            bars_of_each, at_each_moment = scenario_drawn(seed, how_known=how_known)
            try:
                of_the_model, shown_by_the_model = by_the_second_model(model, bars_of_each, at_each_moment)
            except (ValueError, AssertionError) as refused:
                stopped += 1
                if first_apart is None:
                    first_apart = (seed, "the second model stopped", str(refused)[:200])
                continue
            of_the_engine, shown_by_the_engine, run = by_the_test_engine(bars_of_each, at_each_moment)
            fills_in_all += len(of_the_engine)
            if of_the_model == of_the_engine and shown_by_the_model == shown_by_the_engine:
                the_same += 1
            elif first_apart is None:
                first_apart = (seed, of_the_model, of_the_engine, shown_by_the_model, shown_by_the_engine)
        print(f"prices known {how_known}: the very same fills, and the same cash and units shown at every decision, in {the_same} of {cases} cases ({fills_in_all:,} fills); stopped: {stopped}")
        if first_apart is not None:
            print("   the first case apart:", first_apart[0])
            for part in first_apart[1:]:
                print("     ", str(part)[:1500])


if __name__ == "__main__":
    main()

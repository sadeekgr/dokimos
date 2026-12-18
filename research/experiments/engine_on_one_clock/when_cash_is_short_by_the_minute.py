# An experiment, not the product. From the project's root, with the built model on one clock:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_on_one_clock/when_cash_is_short_by_the_minute.py <the model on one clock>
#
# The case of when_cash_is_short.py again, on one-minute bars, which is how the data is published: a bar for each minute
# in which a security traded, each known as its minute ends, and no bar for a minute with no trade.
#
# Two securities, both at 100. The account holds 9 units of the first and 100 of cash. At 10:00:00 it sends two orders:
# sell the 9 units, and buy 9 units of the second.
#   the second security trades in every minute from 10:00, so its bar of 10:00 is known at 10:01:00;
#   the first does not trade from 10:00 to 10:04. Its next bar is the minute from 10:04, known at 10:05:00.
# The account is shown to a decision at 10:00:30, at 10:03:00, at 10:04:30 and at 10:30:00.
import sys
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine_under_the_limit"))

import the_model  # noqa: E402,F401  (it puts the tests' helpers on the path)
from the_model import model_loaded_from  # noqa: E402

import replays  # noqa: E402
from replays import at, core_order, moments  # noqa: E402

from dokimos import _core  # noqa: E402

ONE_MINUTE, HALF_A_MINUTE = 60_000_000_000, 30_000_000_000
SOLD, BOUGHT = 0, 1
NAMES = {SOLD: "the security sold", BOUGHT: "the security bought"}
MINUTES_OF_THE_ONE_SOLD = (at(9, 0), at(9, 1), at(10, 4), at(10, 5), at(10, 6))
MINUTES_OF_THE_ONE_BOUGHT = (at(9, 0), at(10, 0), at(10, 1), at(10, 2), at(10, 3), at(10, 4), at(10, 5), at(10, 6))
WATCHED = (at(10, 0) + HALF_A_MINUTE, at(10, 3), at(10, 4) + HALF_A_MINUTE, at(10, 30))


def clock(moment):
    seconds = (moment - at(0)) // 1_000_000_000
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


class Decides:
    def __init__(self):
        self.shown = {}

    def __call__(self, *, moment, cash, receivable, units, worth_of_each_holding, fills_since_the_decision_before, orders_not_yet_filled):
        self.shown[moment] = (round(cash, 2), list(units), len(replays.rows(orders_not_yet_filled)))
        orders = []
        if moment == at(9, 0):
            orders = [core_order(SOLD, units=9, number=1)]
        if moment == at(10, 0):
            orders = [core_order(SOLD, sells_every_unit=True, number=2), core_order(BOUGHT, units=9, number=3)]
        return {"shares": {}, "orders": orders, "cancelled": []}


def replayed_by(core):
    starts = list(MINUTES_OF_THE_ONE_SOLD) + list(MINUTES_OF_THE_ONE_BOUGHT)
    flat = pl.Series([100.0] * len(starts), dtype=pl.Float64)
    ends = moments(*[start + ONE_MINUTE for start in starts])
    of_each_security = [len(MINUTES_OF_THE_ONE_SOLD), len(MINUTES_OF_THE_ONE_BOUGHT)]
    decide = Decides()
    gives = core.account_replayed(
        bars={"start": moments(*starts), "end": None, "length": ONE_MINUTE, "open": flat, "high": flat, "low": flat, "close": flat, "of_each_security": of_each_security},
        official_prices={"end": ends, "known_from": ends, "known_step": 0, "price": flat, "of_each_security": of_each_security},
        events=[], decisions=[], moments_of_decision=[at(9, 0), at(10, 0), *WATCHED], decide=decide, finer=None, sessions=replays.SESSIONS, starting_cash=1_000.0,
        fills_in=replays.IN_THE_REGULAR_SESSION, ticks=list(replays.CENT), ways=[], cash_rate=[],
    )
    return gives, decide.shown


def in_words(name, gives, shown):
    print(name)
    for fill in pl.DataFrame(gives["fills"]).iter_rows(named=True):
        print(f"   written at {clock(fill['moment'])}: {fill['units']:+g} units of {NAMES[fill['security']]} at {fill['price']:.2f}")
    for order in pl.DataFrame(gives["orders_that_traded_nothing"]).iter_rows(named=True):
        print(f"   traded nothing: the order decided at {clock(order['decided_at'])} for {NAMES[order['security']]}")
    for moment in WATCHED:
        cash, units, waiting = shown[moment]
        print(f"   a decision at {clock(moment)} is shown: cash {cash:,.2f}; {units[SOLD]:g} units of the one sold, {units[BOUGHT]:g} of the one bought; {waiting} orders waiting")


def main():
    on_one_clock = model_loaded_from(sys.argv[1])
    in_words("today's core", *replayed_by(_core))
    in_words("the model on one clock, each bar known as its minute ends", *replayed_by(on_one_clock))


if __name__ == "__main__":
    main()

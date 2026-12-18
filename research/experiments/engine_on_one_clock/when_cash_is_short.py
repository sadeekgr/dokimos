# An experiment, not the product. From the project's root, with the two built models:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_on_one_clock/when_cash_is_short.py <the model under the limit> <the model on one clock>
#
# One small case, replayed by the product's core and by the two models. It asks one thing: can a purchase be paid with
# the money of a sale whose price is not known yet?
#
# Two securities, both at 100 all day, on hourly bars. The account starts with 1,000 and, as the hour from nine starts,
# buys 9 units of the first. As the hour from ten starts it decides to sell them all and to buy 9 units of the second.
# With 100 of cash left, the purchase cannot be paid without the sale.
# The first price of every bar is known one minute after its bar starts, but for one: the first price of the hour from
# ten of the security that is sold is known five minutes after. So the purchase's price is known at 10:01 and the
# sale's at 10:05.
#
# Today's core and the first model date both fills at ten, the start of their bar, and let the sale pay for the purchase
# (PLAN §22.3, rule 4: at one moment sales fill before purchases): 9 units bought, with money that is in the account
# five minutes before the sale's price is known. The model on one clock lets each fill take effect as its price is
# known: at 10:01 there is 100 of cash, so 1 unit is bought, and the sale's money comes at 10:05. The second is right:
# no broker pays for a purchase with the money of a sale that has not gone through.
import sys
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine_under_the_limit"))

import the_model  # noqa: E402
from the_model import model_loaded_from  # noqa: E402

import replays  # noqa: E402
from replays import ONE_HOUR, at, core_order, moments  # noqa: E402

from dokimos import _core  # noqa: E402

ONE_MINUTE = 60_000_000_000
STARTS = (at(8), at(9), at(10), at(11))
SOLD, BOUGHT = 0, 1
NAMES = {SOLD: "the security sold", BOUGHT: "the security bought"}


def clock(moment):
    seconds = (moment - at(0)) // 1_000_000_000
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}"


class Decides:
    def __init__(self):
        self.shown = {}

    def __call__(self, *, moment, cash, receivable, units, worth_of_each_holding, fills_since_the_decision_before, orders_not_yet_filled):
        self.shown[moment] = (round(cash, 2), list(units))
        orders = []
        if moment == at(9):
            orders = [core_order(SOLD, units=9, number=1)]
        if moment == at(10):
            orders = [core_order(SOLD, sells_every_unit=True, number=2), core_order(BOUGHT, units=9, number=3)]
        return {"shares": {}, "orders": orders, "cancelled": []}


def replayed_by(core, told):
    starts = list(STARTS) + list(STARTS)
    flat = pl.Series([100.0] * len(starts), dtype=pl.Float64)
    first_price_known = [start + ONE_MINUTE for start in starts]
    first_price_known[2] = at(10, 5)
    other_prices_known = [start + ONE_HOUR for start in starts]
    stated = {}
    if told:
        stated["when_bars_are_known"] = {
            "first_price_from": moments(*first_price_known), "first_price_step": 0, "first_price_absent_by_the_end_of_the_day_s_hours": True,
            "other_prices_from": moments(*other_prices_known), "other_prices_step": 0, "other_prices_absent_by_the_end_of_the_day_s_hours": True,
        }
    decide = Decides()
    gives = core.account_replayed(
        bars={"start": moments(*starts), "end": None, "length": ONE_HOUR, "open": flat, "high": flat, "low": flat, "close": flat, "of_each_security": [len(STARTS), len(STARTS)]},
        official_prices={"end": moments(*[start + ONE_HOUR for start in starts]), "known_from": moments(*other_prices_known), "known_step": 0, "price": flat, "of_each_security": [len(STARTS), len(STARTS)]},
        events=[], decisions=[], moments_of_decision=[at(9), at(10), at(10, 3), at(10, 30)], decide=decide, finer=None, sessions=replays.SESSIONS, starting_cash=1_000.0,
        fills_in=replays.IN_THE_REGULAR_SESSION, ticks=list(replays.CENT), ways=[], cash_rate=[], **stated,
    )
    return gives, decide.shown


def in_words(name, gives, shown):
    print(name)
    fills = pl.DataFrame(gives["fills"])
    cash, held = 1_000.0, {SOLD: 0.0, BOUGHT: 0.0}
    for fill in fills.iter_rows(named=True):
        cash -= fill["units"] * fill["price"] + fill["fee"]
        held[fill["security"]] += fill["units"]
        print(f"   recorded at {clock(fill['moment'])}: {fill['units']:+g} units of {NAMES[fill['security']]} at {fill['price']:.2f}, order {fill['number']}")
    traded_nothing = pl.DataFrame(gives["orders_that_traded_nothing"])
    for order in traded_nothing.iter_rows(named=True):
        print(f"   traded nothing: the order decided at {clock(order['decided_at'])} for {NAMES[order['security']]}")
    print(f"   at the end: cash {cash:,.2f}, {held[SOLD]:g} units of {NAMES[SOLD]}, {held[BOUGHT]:g} units of {NAMES[BOUGHT]}")
    for moment in (at(10, 3), at(10, 30)):
        seen_cash, seen_units = shown[moment]
        print(f"   the decision at {clock(moment)} is shown: cash {seen_cash:,.2f}, units {seen_units}")


def main():
    under_the_limit, on_one_clock = model_loaded_from(sys.argv[1]), model_loaded_from(sys.argv[2])
    in_words("the product's core (it cannot be told when a price is known)", *replayed_by(_core, False))
    in_words("the model under the limit: the market in its own order, never further than known", *replayed_by(under_the_limit, True))
    in_words("the model on one clock: everything takes effect as it becomes known", *replayed_by(on_one_clock, True))


if __name__ == "__main__":
    main()

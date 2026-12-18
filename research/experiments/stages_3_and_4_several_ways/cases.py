# An experiment, not the product. The cases every build of this folder is run on, and the paths its scripts share.
#
# A case is drawn by chance from a seed: three securities on one-minute bars for an hour, some minutes with no bar,
# prices that wander by cents; and a strategy whose answers are fixed beforehand. The answers use everything an order
# can be: units or a sum of money, at the market, with a limit or with a stop, a purchase with a stop-loss and a
# take-profit, a weight, a weight of nought, a cancel. Some cases split a security in two halfway, and some pay
# dividends. The cash is short on purpose.
import random
import sys
from dataclasses import dataclass, replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
for folder in (HERE / "engine", HERE / "strategy", HERE.parent / "engine_instant_by_instant"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

from scenarios_drawn_by_chance import EIGHT_O_CLOCK, MINUTE, SECOND, bars_drawn, cents, last_close_before  # noqa: E402
from the_test_engine import Decided, Order  # noqa: E402

HOW_KNOWN = ("as each bar ends", "as today's engine takes it", "drawn")
# How long after a stretch starts it is known to be empty where no bar of it is known: what each kind of table promises.
KNOWN_WITHIN = {"as each bar ends": MINUTE, "as today's engine takes it": 0, "drawn": 5 * MINUTE}


@dataclass(frozen=True)
class Case:
    bars_of_each: list
    at_each_moment: dict
    splits: tuple
    dividends: tuple
    cash: float
    how_known: str


@dataclass(frozen=True)
class SplitDrawn:
    moment: int
    security: int
    units_for_each_held: float


@dataclass(frozen=True)
class DividendDrawn:
    moment: int
    security: int
    cash_for_each_unit: float


def halved_from(bars, moment):
    return [replace(bar, open=bar.open / 2, high=bar.high / 2, low=bar.low / 2, close=bar.close / 2) if bar.start >= moment else bar for bar in bars]


def order_drawn(chance, number, bars_of_each, moment, what):
    security = chance.randrange(len(bars_of_each))
    near = last_close_before(bars_of_each[security], moment)
    buying = chance.random() < 0.6
    if what == "weight":
        return Order(number, security, share=chance.choice((0.0, 0.0, 0.1, 0.2, 0.3, 0.4, 0.5)))
    if what == "with exits":
        kind = chance.choice(("market", "market", "limit"))
        price = cents(near - chance.randint(0, 20) / 100) if kind == "limit" else None
        return Order(number, security, float(chance.randint(1, 10)), kind, price, stop_loss=cents(near - chance.randint(20, 80) / 100), take_profit=cents(near + chance.randint(20, 80) / 100))
    kind = chance.choice(("market", "market", "limit", "limit", "stop"))
    price = None
    if kind != "market":
        away = chance.randint(-5, 30) / 100
        comes_down = buying if kind == "limit" else not buying
        price = cents(near - away if comes_down else near + away)
    if what == "a sum":
        return Order(number, security, kind=kind, price=price, money=float(chance.randint(200, 1500) * (1 if buying else -1)))
    return Order(number, security, float(chance.randint(1, 15) * (1 if buying else -1)), kind, price)


# What a case's orders are drawn from: "units" as the cases of 2026-12-02 were; the others add to them.
MIXES = {
    "units": ("units",),
    "sums": ("units", "a sum", "a sum"),
    "exits": ("units", "with exits", "with exits"),
    "weights": ("weight",),
    "everything": ("units", "units", "a sum", "with exits", "weight", "weight"),
}


def case_drawn(seed, how_known="as each bar ends", mix="everything", with_a_split=None, with_dividends=None, decisions=16):
    chance = random.Random(seed)
    bars_of_each = bars_drawn(chance, 3, 60, 0.8, how_known)
    splits, dividends = [], []
    if with_a_split or (with_a_split is None and chance.random() < 0.3):
        moment, security = EIGHT_O_CLOCK + chance.randrange(15, 45) * MINUTE, chance.randrange(3)
        bars_of_each[security] = halved_from(bars_of_each[security], moment)
        splits.append(SplitDrawn(moment, security, 2.0))
    if with_dividends or (with_dividends is None and chance.random() < 0.5):
        for _ in range(chance.randint(1, 2)):
            dividends.append(DividendDrawn(EIGHT_O_CLOCK + chance.randrange(5, 55) * MINUTE, chance.randrange(3), chance.randint(5, 100) / 100))
    at_each_moment, number, placed = {}, 0, []
    for _ in range(decisions):
        if chance.random() < 0.4:
            moment = EIGHT_O_CLOCK + chance.randrange(60) * MINUTE
        else:
            moment = EIGHT_O_CLOCK + chance.randrange(360) * 10 * SECOND
        if moment in at_each_moment:
            continue
        orders = []
        for _ in range(chance.choice((0, 1, 1, 2, 3))):
            number += 1
            orders.append(order_drawn(chance, number, bars_of_each, moment, chance.choice(MIXES[mix])))
            placed.append(number)
        cancelled = (chance.choice(placed),) if placed and chance.random() < 0.25 else ()
        at_each_moment[moment] = Decided(tuple(orders), cancelled)
    return Case(bars_of_each, at_each_moment, tuple(splits), tuple(dividends), float(chance.choice((3_000, 5_000, 10_000))), how_known)


# A strategy whose answers were fixed beforehand.
class AnswersFixedBeforehand:
    def __init__(self, at_each_moment):
        self.at_each_moment = at_each_moment

    def __call__(self, shown):
        return self.at_each_moment.get(shown.now, Decided())

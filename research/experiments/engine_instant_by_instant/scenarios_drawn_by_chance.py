# An experiment, not the product. Cases drawn by chance for the test engine: a few securities on one-minute bars, some
# minutes with no bar, prices that wander by cents around 100, and a strategy that sends orders at moments drawn on a
# grid of ten seconds: at the market, with a limit or with a stop, to buy or to sell, and cancels some. The cash is
# short on purpose, so that purchases often cannot be paid in full.
import random
from datetime import datetime, timezone

from the_test_engine import Bar, Decided, Order

SECOND = 1_000_000_000
MINUTE = 60 * SECOND
EIGHT_O_CLOCK = int(datetime(2021, 11, 22, 8, tzinfo=timezone.utc).timestamp()) * SECOND

# When a bar's prices are known:
#   "as each bar ends"            all of a bar's prices as its minute ends, as the real one-minute bars state
#   "as today's engine takes it"  the first price as the bar starts, the others as it ends
#   "drawn"                       the first price ten seconds to five minutes after the bar starts, the others up to
#                                 five minutes after it ends
FIRST_PRICE_KNOWN_AFTER = (10 * SECOND, 30 * SECOND, MINUTE, MINUTE, 2 * MINUTE, 5 * MINUTE)
OTHER_PRICES_KNOWN_AFTER_THE_END = (0, 0, 0, MINUTE, 5 * MINUTE)


def cents(price):
    return round(price * 100) / 100


# The clock of the table of bars a case is drawn on: where its first stretch starts, how long a stretch is, and how long
# after a stretch starts it is known to be empty where no bar of it is known. That last time is what the table promises
# of its first prices: at the bar's start where they are known at once, a minute after where a bar is known as it ends,
# five minutes after where they are drawn.
def stretches_of(how_known, start=None):
    absent_after = {"as each bar ends": MINUTE, "as today's engine takes it": 0, "drawn": 5 * MINUTE}[how_known]
    return (EIGHT_O_CLOCK if start is None else start, MINUTE, absent_after)


def bars_drawn(chance, securities, minutes, chance_of_a_bar, how_known, start=EIGHT_O_CLOCK):
    bars_of_each = []
    for security in range(securities):
        price, bars = 100.0 + 5 * security, []
        for minute in range(minutes):
            if chance.random() > chance_of_a_bar:
                continue
            opens = cents(price + chance.randint(-15, 15) / 100)
            closes = cents(opens + chance.randint(-20, 20) / 100)
            high = cents(max(opens, closes) + chance.randint(0, 10) / 100)
            low = cents(min(opens, closes) - chance.randint(0, 10) / 100)
            begins = start + minute * MINUTE
            ends = begins + MINUTE
            if how_known == "as each bar ends":
                first_known, others_known = ends, ends
            elif how_known == "as today's engine takes it":
                first_known, others_known = begins, ends
            else:
                first_known = begins + chance.choice(FIRST_PRICE_KNOWN_AFTER)
                others_known = max(first_known, ends + chance.choice(OTHER_PRICES_KNOWN_AFTER_THE_END))
            bars.append(Bar(begins, ends, opens, high, low, closes, first_known, others_known))
            price = closes
        bars_of_each.append(bars)
    return bars_of_each


def last_close_before(bars, moment):
    price = 100.0
    for bar in bars:
        if bar.end > moment:
            break
        price = bar.close
    return price


# The decisions of one case: at each of its moments, the orders placed and the numbers cancelled.
def decisions_drawn(chance, bars_of_each, minutes, how_many, start=EIGHT_O_CLOCK, with_cancels=True, kinds=("market", "market", "limit", "limit", "stop"), most_units=15):
    at_each_moment, number, placed = {}, 0, []
    for _ in range(how_many):
        if chance.random() < 0.4:
            moment = start + chance.randrange(minutes) * MINUTE
        else:
            moment = start + chance.randrange(minutes * 6) * 10 * SECOND
        if moment in at_each_moment:
            continue
        orders = []
        for _ in range(chance.choice((0, 1, 1, 2, 3))):
            number += 1
            security = chance.randrange(len(bars_of_each))
            buying = chance.random() < 0.6
            units = chance.randint(1, most_units) * (1 if buying else -1)
            kind = chance.choice(kinds)
            price = None
            if kind != "market":
                near = last_close_before(bars_of_each[security], moment)
                away = chance.randint(-5, 30) / 100
                comes_down = buying if kind == "limit" else not buying
                price = cents(near - away if comes_down else near + away)
            orders.append(Order(number, security, units, kind, price))
            placed.append(number)
        cancelled = ()
        if with_cancels and placed and chance.random() < 0.25:
            cancelled = (chance.choice(placed),)
        at_each_moment[moment] = Decided(tuple(orders), cancelled)
    return at_each_moment


def scenario_drawn(seed, securities=3, minutes=60, chance_of_a_bar=0.8, how_known="as each bar ends", decisions=14, with_cancels=True, kinds=("market", "market", "limit", "limit", "stop"), most_units=15):
    chance = random.Random(seed)
    bars_of_each = bars_drawn(chance, securities, minutes, chance_of_a_bar, how_known)
    at_each_moment = decisions_drawn(chance, bars_of_each, minutes, decisions, with_cancels=with_cancels, kinds=kinds, most_units=most_units)
    return bars_of_each, at_each_moment

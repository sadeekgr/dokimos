"""Property tests of the account (§7.9): many replays drawn by chance, each with its own bars, orders, exits, costs and
events. Each keeps the time rule and balances with what it recorded, as every replay of the broker's tests does
(replays.py); and since nothing is sold short or bought on margin, its units and its cash never fall below nought."""

import random

import polars as pl

from dokimos.broker.account import CHANGES_BY_EVENTS, FILLS, INTEREST_PAID, where_the_account_does_not_balance
from replays import ONE_HOUR, at, core_order, event, replayed_on_hourly_bars, rows

SCENARIOS = 300
BAR_STARTS = [at(hour) for hour in range(8, 16)] + [at(hour, day=23) for hour in range(8, 16)]
EXPIRIES = ("when cancelled", "at the end of the day", "after bars")


# The orders of one replay, placed at the moments drawn for them, with the share of the account wanted and the numbers of
# the orders cancelled then. It keeps what each decision is shown: the moment, the cash, the cash owed, the units, the
# worth of each holding, the fills since the decision before and the orders not yet filled, each row with no number
# as None.
class OrdersDrawn:
    def __init__(self, orders_at_each_moment, shares_at_each_moment=None, cancelled_at_each_moment=None):
        self.orders_at_each_moment, self.shares_at_each_moment = orders_at_each_moment, shares_at_each_moment or {}
        self.cancelled_at_each_moment, self.shown = cancelled_at_each_moment or {}, []

    def __call__(self, *, moment, cash, receivable, units, worth_of_each_holding, fills_since_the_decision_before, orders_not_yet_filled):
        as_shown = (moment, cash, receivable, list(units), list(worth_of_each_holding), rows(fills_since_the_decision_before), rows(orders_not_yet_filled))
        self.shown.append(without_numbers_that_are_none(as_shown))
        return {"shares": self.shares_at_each_moment.get(moment, {}), "orders": self.orders_at_each_moment.get(moment, []), "cancelled": self.cancelled_at_each_moment.get(moment, [])}


def without_numbers_that_are_none(value):
    if isinstance(value, (list, tuple)):
        return tuple(without_numbers_that_are_none(each) for each in value)
    return None if value != value else value


# Hourly bars of a price that wanders from 100, each (start, open, high, low, close), on the cent.
def bars_drawn(chance):
    bars, price = [], 100.0
    for start in BAR_STARTS:
        opened = round(price * (1 + chance.gauss(0, 0.01)), 2)
        closed = round(opened * (1 + chance.gauss(0, 0.01)), 2)
        high = round(max(opened, closed) * (1 + abs(chance.gauss(0, 0.005))), 2)
        low = round(min(opened, closed) * (1 - abs(chance.gauss(0, 0.005))), 2)
        bars.append((start, opened, high, low, closed))
        price = closed
    return bars


# One order drawn by chance: a purchase or a sale, of units, money or every unit held; at the market, at a limit or a
# stop near the price; how long it waits; and, for a purchase, exits around the price, or none.
def order_drawn(chance, number, price):
    buying = chance.random() < 0.6
    sized = chance.choice(("units", "money", "every unit")) if not buying else chance.choice(("units", "money"))
    size = {"units": {"units": chance.randint(1, 20) * (1 if buying else -1)}, "money": {"money": chance.uniform(100, 3000) * (1 if buying else -1)}, "every unit": {"sells_every_unit": True}}[sized]
    near = round(price * (1 + chance.uniform(-0.02, 0.02)), 2)
    kind = chance.choice(("market", "limit", "stop"))
    level = {} if kind == "market" else {kind: near}
    expires = chance.choice(EXPIRIES)
    waits = {"after_bars": chance.randint(1, 4)} if expires == "after bars" else {}
    exits = {}
    if buying and chance.random() < 0.5:
        exits = {"stop_loss": round(price * (1 - chance.uniform(0.003, 0.03)), 2), "take_profit": round(price * (1 + chance.uniform(0.003, 0.03)), 2)}
    return core_order(**size, **level, expires=expires, **waits, **exits, number=number)


# The broker's ways of one replay: its latency, whole units or fractions, its costs, its penetration and its rule for a
# bar that cannot tell.
def ways_drawn(chance):
    return [
        ("latency", "fixed", [("seconds", chance.choice((0.0, 1.0, 600.0, 1800.0)))]),
        ("units", chance.choice(("whole", "fractional")), []),
        ("fees", "by_parts", [("per_order", chance.choice((0.0, 1.0))), ("per_unit", chance.choice((0.0, 0.005))), ("least", chance.choice((0.0, 1.0))), ("share_of_the_trade", chance.choice((0.0, 0.0005)))]),
        ("spread", "fixed", [("half_spread", chance.choice((0.0, 0.0001, 0.001)))]),
        ("slippage", "by_order_kind", [("market", chance.choice((0.0, 0.0002))), ("stop", chance.choice((0.0, 0.0005)))]),
        ("penetration", "distance", [("price", chance.choice((0.0, 0.01)))]),
        ("resolver", chance.choice(("cautious", "optimistic")), []),
        ("event_cash", chance.choice(("on_the_pay_date", "as_the_day_starts")), []),
    ]


# Splits, reverse splits and dividends at bar starts drawn by chance, each dividend paid an hour or a day later.
def events_drawn(chance):
    given = []
    for start in chance.sample(BAR_STARTS[1:], chance.randint(0, 3)):
        if chance.random() < 0.5:
            given.append(event(start, units_for_each_held=chance.choice((2.0, 3.0, 0.5))))
        else:
            given.append(event(start, cash_for_each_held=chance.uniform(0.1, 2.0), cash_paid_on=start + chance.choice((ONE_HOUR, 24 * ONE_HOUR))))
    return sorted(given, key=moment_of)


def moment_of(given):
    return given["moment"]


# The decisions of one replay drawn by chance, at moments on the minute: at each, one to three orders near the price of
# the bar then; now and then a share of the account wanted, and orders placed before cancelled.
def decisions_drawn(chance, price_at):
    moments = sorted(chance.sample(range(BAR_STARTS[0] - ONE_HOUR, BAR_STARTS[-1] + ONE_HOUR, 60_000_000_000), chance.randint(1, 6)))
    moments += [chance.choice(BAR_STARTS) for _ in range(chance.randint(0, 3))]
    orders_at_each_moment, shares_at_each_moment, cancelled_at_each_moment, number = {}, {}, {}, 0
    for moment in sorted(set(moments)):
        if number and chance.random() < 0.3:
            cancelled_at_each_moment[moment] = chance.sample(range(1, number + 1), chance.randint(1, min(number, 2)))
        if chance.random() < 0.3:
            shares_at_each_moment[moment] = {0: chance.choice((0.0, 0.3, 0.5, 1.0))}
        orders = []
        for _ in range(chance.randint(1, 3)):
            number += 1
            orders.append(order_drawn(chance, number, price_at(moment)))
        orders_at_each_moment[moment] = orders
    return OrdersDrawn(orders_at_each_moment, shares_at_each_moment, cancelled_at_each_moment), sorted(orders_at_each_moment)


# The close of the hourly bar a moment falls in, or of the first or the last bar where it falls before or after them.
class PriceOfTheHour:
    def __init__(self, bars):
        self.bars = bars

    def __call__(self, moment):
        return self.bars[max(0, min(len(self.bars) - 1, (moment - BAR_STARTS[0]) // ONE_HOUR))][4]


def test_drawn_by_chance_every_replay_keeps_the_time_rule_balances_and_never_sells_short_or_borrows():
    fills_in_all = 0
    for seed in range(SCENARIOS):
        chance = random.Random(seed)
        bars = bars_drawn(chance)
        decide, moments = decisions_drawn(chance, PriceOfTheHour(bars))
        replayed = replayed_on_hourly_bars(bars, decide, moments, ways_drawn(chance), cash=chance.choice((1_000.0, 10_000.0)), events=events_drawn(chance))
        fills, valued_at, cash, worth, units_held = replayed[:5]
        never_short = all(units >= -1e-9 for moment, security, units in units_held)
        never_borrowed = all(each >= 0.0 for each in cash)
        assert never_short and never_borrowed, (seed, units_held, cash, fills)
        fills_in_all += len(fills)
    assert fills_in_all > SCENARIOS


ONE_MINUTE = 60_000_000_000


# Bars by the minute of a price that wanders from 100, each (start, open, high, low, close), on the cent, for each
# minute of the hours of BAR_STARTS from `start` on, from the price given.
def minutes_drawn(chance, start, price):
    minutes = []
    for hour in BAR_STARTS:
        for minute in range(60):
            moment = hour + minute * ONE_MINUTE
            if moment < start:
                continue
            opened = round(price * (1 + chance.gauss(0, 0.0005)), 2)
            closed = round(opened * (1 + chance.gauss(0, 0.002)), 2)
            high = round(max(opened, closed) * (1 + abs(chance.gauss(0, 0.001))), 2)
            low = round(min(opened, closed) * (1 - abs(chance.gauss(0, 0.001))), 2)
            minutes.append((moment, opened, high, low, closed))
            price = closed
    return minutes


# The hourly bars the minutes make: each hour's first open, highest high, lowest low and last close.
def hours_of(minutes):
    hours = {}
    for moment, opened, high, low, closed in minutes:
        start = moment - (moment - BAR_STARTS[0]) % ONE_HOUR
        hours.setdefault(start, []).append((opened, high, low, closed))
    return [(start, each[0][0], max(one[1] for one in each), min(one[2] for one in each), each[-1][3]) for start, each in sorted(hours.items())]


# The minutes of one world, handed out as a run's finer bars.
class FinerMinutes:
    def __init__(self, minutes):
        self.minutes = minutes

    def __call__(self, *, security, start, end):
        inside = [minute for minute in self.minutes if start <= minute[0] < end]
        return {"start": [each[0] for each in inside], "length": ONE_MINUTE, **{price: [each[place] for each in inside] for place, price in enumerate(("open", "high", "low", "close"), start=1)}}


# Two worlds that agree up to a moment of decision and part after it: from that minute on, the second world's prices
# are drawn again, and now and then its bars stop some hours later, as for a share that stops trading. Each world is
# replayed with the same decisions, settled on its own minutes. What every decision up to that moment is shown, the
# account and the orders not yet filled, is the same in both.
def test_drawn_by_chance_what_a_decision_is_shown_never_depends_on_what_comes_after_it():
    parted_after_a_fill = 0
    for seed in range(SCENARIOS // 3):
        chance = random.Random(seed)
        minutes = minutes_drawn(chance, BAR_STARTS[0], 100.0)
        decide, moments = decisions_drawn(chance, PriceOfTheHour(hours_of(minutes)))
        ways, cash, events = ways_drawn(chance), chance.choice((1_000.0, 10_000.0)), events_drawn(chance)
        parting = chance.choice([moment for moment in moments if BAR_STARTS[0] <= moment < BAR_STARTS[-1]] or [BAR_STARTS[4]])
        other = random.Random(10_000 + seed)
        then = [minute for minute in minutes if minute[0] < parting]
        afterwards = minutes_drawn(other, parting, then[-1][4] if then else 100.0)
        if other.random() < 0.3:
            afterwards = [minute for minute in afterwards if minute[0] < parting + other.randint(1, 6) * ONE_HOUR]
        shown = []
        for world in (minutes, then + afterwards):
            decide.shown = []
            replayed_on_hourly_bars(hours_of(world), decide, moments, ways, cash=cash, events=events, finer=FinerMinutes(world))
            shown.append([each for each in decide.shown if each[0] <= parting])
        assert shown[0] == shown[1], (seed, parting)
        parted_after_a_fill += any(each[5] for each in shown[0])
    assert parted_after_a_fill > SCENARIOS // 10


# Bars from three and from four o'clock, the second after the session, with one official close, at four. Ten units
# bought at the open of the bar from four come after that close's valuing, and the replay values the account once more
# as it ends, at four too: the account balances at both valuings.
def test_an_account_valued_twice_at_one_moment_balances_at_each_valuing():
    bars = [(at(15), 100.0, 100.0, 100.0, 100.0), (at(16), 100.0, 100.0, 100.0, 100.0)]
    bought_as_the_close_is_made = OrdersDrawn({at(16): [core_order(units=10.0)]})
    after_hours_too = {"regular": ["market"], "after-hours": ["market"]}
    fills, valued_at, cash, worth, units_held = replayed_on_hourly_bars(bars, bought_as_the_close_is_made, [at(16)], fills_in=after_hours_too, official=[(at(16), 100.0)])[:5]
    assert [fill[0] for fill in fills] == [at(16)] and valued_at == [at(16), at(16)] and cash == [10_000.0, 9_000.0]


# 1,000 in cash; five units bought at 100 with a fee of 1, at a bar's close at ten; a dividend of 2 for each unit paid
# as eleven starts; one unit sold at 110 at the open of the bar that starts at twelve. The account is valued at ten,
# eleven and twelve, and once more as the replay ends: what ends at a moment comes before a valuing then, and what
# starts at it after, so the dividend shows at twelve and the sale only in the last valuing.
def balance_found(cash_at_each_valuing, units_at_each_valuing):
    fills = pl.DataFrame(
        [(10, 0, 5.0, 100.0, 9, 9, "market", 1.0, 100.0, 1, "close"), (12, 0, -1.0, 110.0, 11, 11, "market", 0.0, 110.0, 2, "open")], schema=FILLS, orient="row",
    )
    changes = pl.DataFrame([(11, 0, 0.0, 10.0)], schema=CHANGES_BY_EVENTS, orient="row")
    moments = [10, 11, 12, 12]
    at_each_valuing = pl.DataFrame({"moment": moments, "cash": cash_at_each_valuing, "worth": [0.0] * 4})
    units_held = pl.DataFrame({"moment": moments, "security": [0] * 4, "units": units_at_each_valuing}, schema={"moment": pl.Int64, "security": pl.UInt32, "units": pl.Float64})
    no_interest = pl.DataFrame(schema=INTEREST_PAID)
    return where_the_account_does_not_balance(fills, changes, no_interest, at_each_valuing, units_held, 1_000.0).select("moment", "what", "recorded", "from_the_changes").rows()


# 1,000 in cash; a thousand million paid as eleven starts, all of it spent at twelve on ten million units at 100, and
# one unit sold at 100 at fourteen. Adding and taking away sums that size can leave a remainder of a few
# hundred-millionths, so a cash a hundred-millionth off at the last valuing is no break; a cent off is.
def cash_off_at_the_last_valuing_by(off):
    fills = pl.DataFrame(
        [(12, 0, 10_000_000.0, 100.0, 11, 11, "market", 0.0, 100.0, 1, "close"), (14, 0, -1.0, 100.0, 13, 13, "market", 0.0, 100.0, 2, "close")], schema=FILLS, orient="row",
    )
    changes = pl.DataFrame([(10, 0, 0.0, 1e9)], schema=CHANGES_BY_EVENTS, orient="row")
    at_each_valuing = pl.DataFrame({"moment": [11, 13, 15], "cash": [1e9 + 1_000.0, 1_000.0, 1_100.0 + off], "worth": [0.0] * 3})
    units_held = pl.DataFrame({"moment": [13, 15], "security": [0, 0], "units": [10_000_000.0, 9_999_999.0]}, schema={"moment": pl.Int64, "security": pl.UInt32, "units": pl.Float64})
    return where_the_account_does_not_balance(fills, changes, pl.DataFrame(schema=INTEREST_PAID), at_each_valuing, units_held, 1_000.0).select("moment", "what").rows()


def test_the_account_allows_what_rounding_can_do_to_the_largest_sum_in_play_and_no_more():
    assert cash_off_at_the_last_valuing_by(1e-8) == [] and cash_off_at_the_last_valuing_by(0.01) == [(15, "cash")]


def test_the_account_balances_with_what_the_run_recorded_and_a_change_left_out_is_found():
    each_change_counts_where_the_clock_puts_it = balance_found([499.0, 499.0, 509.0, 619.0], [5.0, 5.0, 5.0, 4.0]) == []
    assert each_change_counts_where_the_clock_puts_it
    a_dividend_never_paid_and_a_unit_lost = balance_found([499.0, 499.0, 499.0, 609.0], [5.0, 5.0, 5.0, 3.0])
    assert a_dividend_never_paid_and_a_unit_lost == [(12, "cash", 499.0, 509.0), (12, "cash", 609.0, 619.0), (12, "units", 3.0, 4.0)]

import random

import polars as pl

from dokimos import _core
from dokimos.broker.account import AFTER_THE_VALUING_OF_ITS_INSTANT, BORROW_FEES_PAID, CHANGES_BY_EVENTS, FILLS, INTEREST_PAID, Lot, OrderWaiting, Portfolio, where_the_account_does_not_balance
from dokimos.decision.execution.market_orders_for_weights import MarketOrdersForWeights
from replays import (
    AS_ITS_SLOT_ENDS, CENT, IN_THE_REGULAR_SESSION, ONE_HOUR, ONE_MINUTE, SESSIONS, Placer, at, bars_by_the_hour, core_order, event, moments, official_prices, prices,
    replayed_on_hourly_bars,
)

SCENARIOS = 300
BAR_STARTS = [at(hour) for hour in range(8, 16)] + [at(hour, day=23) for hour in range(8, 16)]
EXPIRIES = ("when cancelled", "at the end of the day", "after bars")
DRAWN = "drawn"
NAMES = pl.Series("security", [DRAWN])


# The core order of what the default execution policy places, for the one security of the run.
def as_the_core_takes_it(order):
    order_type, settings, it_waits_for_a_level = order.type_in_full
    return {
        "security": None if order.security is None else 0, "lot": order.lot, "units": order.units, "money": order.money, "every_unit": order.every_unit, "order_type": order_type,
        "settings": settings, "expires": order.expires, "after_bars": order.after_bars, "before": None, "stop_loss": order.stop_loss, "take_profit": order.take_profit,
        "fractions": order.fractions,
    }


# The lots a close can name, oldest first, each (its id, whether it is sold short): those the account has, and those an
# order still waiting opens.
def lots_a_close_can_name(shown):
    lots, orders = shown["lots"], shown["orders"]
    sold_short = {lot: units < 0 for lot, units in zip(lots["lot"], lots["units"])}
    for order, lot, units, money in zip(orders["order"], orders["lot"], orders["units"], orders["money"]):
        if lot is None:
            sold_short[order] = (money if units is None else units) < 0
    return sorted(sold_short.items())


# A close is drawn with its units above nought: a lot held is closed by selling them, a lot sold short by buying them.
def close_of(lot, sold_short, stated):
    if "units" in stated:
        stated = {**stated, "units": stated["units"] if sold_short else -stated["units"]}
    return core_order(lot=lot, **stated)


# Drawn before the run, at each moment: a weight or none, orders that open a lot, closes and cancels. A close is (pick,
# what it states): the lot it names is found as the run goes, `pick` placing it among the lots a close can name then,
# and it takes the side of that lot; a close with no lot to name is not placed. A cancel picks among the orders placed
# so far. `closes_of_lots_sold_short`: the ids of the closes placed that name a lot sold short, an order's id being its
# place among the orders placed.
class DecisionsDrawn:
    def __init__(self, drawn, fractions):
        self.drawn, self.policy, self.placed, self.closes_of_lots_sold_short = drawn, MarketOrdersForWeights(fractions=fractions), 0, set()

    def __call__(self, moment, shown, run):
        weight, opening, closes, cancels = self.drawn[moment]
        orders = []
        if weight is not None:
            orders.extend(as_the_core_takes_it(order) for order in self.policy.orders_for({DRAWN: weight}, Portfolio(run, NAMES)))
        orders.extend(opening)
        lots = lots_a_close_can_name(shown)
        for pick, stated in closes if lots else ():
            lot, sold_short = lots[int(pick * len(lots))]
            orders.append(close_of(lot, sold_short, stated))
            if sold_short:
                self.closes_of_lots_sold_short.add(self.placed + len(orders))
        cancelled = sorted({1 + int(pick * self.placed) for pick in cancels}) if self.placed else []
        self.placed += len(orders)
        return orders, cancelled


def without_numbers_that_are_none(value):
    if isinstance(value, dict):
        return tuple((name, without_numbers_that_are_none(each)) for name, each in value.items())
    if isinstance(value, (list, tuple)):
        return tuple(without_numbers_that_are_none(each) for each in value)
    return None if value != value else value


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


def kind_drawn(chance, price):
    near = round(price * (1 + chance.uniform(-0.02, 0.02)), 2)
    kind = chance.choice(("market", "limit", "stop"))
    level = {} if kind == "market" else {kind: near}
    expires = chance.choice(EXPIRIES)
    waits = {"after_bars": chance.randint(1, 4)} if expires == "after bars" else {}
    return {**level, "expires": expires, **waits}


# A purchase, or a short sale where `sells_short`: for units or for a sum, in thousandths of a unit only where the
# broker trades them. Its stop-loss lies on the side of the price it loses on, its take-profit on the other.
def order_that_opens_a_lot_drawn(chance, price, fractions, sells_short=False):
    in_fractions = fractions and chance.random() < 0.5
    units = chance.randint(1, 20_000) / 1_000 if in_fractions else chance.randint(1, 20)
    side = -1 if sells_short else 1
    size = {"units": side * units} if chance.random() < 0.5 else {"money": side * chance.uniform(100, 3000)}
    closing_orders = {}
    if chance.random() < 0.5:
        closing_orders = {"stop_loss": round(price * (1 - side * chance.uniform(0.003, 0.03)), 2), "take_profit": round(price * (1 + side * chance.uniform(0.003, 0.03)), 2)}
    return core_order(**size, **kind_drawn(chance, price), **closing_orders, fractions=in_fractions)


# Units in thousandths now and then, which a lot that trades in whole units refuses as it fills.
def close_drawn(chance, price):
    if chance.random() < 0.5:
        size = {"every_unit": True}
    else:
        size = {"units": chance.randint(1, 20_000) / 1_000 if chance.random() < 0.3 else chance.randint(1, 20)}
    return chance.random(), {**size, **kind_drawn(chance, price)}


def models_drawn(chance):
    return [
        ("latency", "fixed", [("seconds", chance.choice((0.0, 1.0, 600.0, 1800.0)))]),
        ("units", chance.choice(("whole", "fractional")), []),
        ("fees", "by_parts", [("per_order", chance.choice((0.0, 1.0))), ("per_unit", chance.choice((0.0, 0.005))), ("least", chance.choice((0.0, 1.0))), ("percentage_of_value_traded", chance.choice((0.0, 0.05)))]),
        ("spread", "fixed", [("half_spread_percentage_of_price", chance.choice((0.0, 0.01, 0.1)))]),
        ("slippage", "by_order_kind", [("market_percentage_of_price", chance.choice((0.0, 0.02))), ("stop_percentage_of_price", chance.choice((0.0, 0.05)))]),
        ("penetration", "distance", [("price", chance.choice((0.0, 0.01)))]),
        ("resolver", chance.choice(("cautious", "optimistic")), []),
        ("event_cash", chance.choice(("on_the_pay_date", "as_the_day_starts")), []),
    ]


def it_trades_fractions(models):
    return dict((question, model) for question, model, values in models)["units"] == "fractional"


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


# Where `sells_short`, half of the weights are below nought and half of the orders that open a lot sell short.
def decisions_drawn(chance, price_at, fractions, sells_short=False):
    moments_drawn = sorted(chance.sample(range(BAR_STARTS[0] - ONE_HOUR, BAR_STARTS[-1] + ONE_HOUR, ONE_MINUTE), chance.randint(1, 6)))
    moments_drawn += [chance.choice(BAR_STARTS) for _ in range(chance.randint(0, 3))]
    drawn = {}
    for moment in sorted(set(moments_drawn)):
        cancels = [chance.random() for _ in range(chance.randint(1, 2))] if chance.random() < 0.3 else []
        weight = chance.choice((0.0, 0.3, 0.5, 1.0)) if chance.random() < 0.3 else None
        if sells_short and weight and chance.random() < 0.5:
            weight = -weight
        opening, closes = [], []
        for _ in range(chance.randint(1, 3)):
            if chance.random() < 0.6:
                opening.append(order_that_opens_a_lot_drawn(chance, price_at(moment), fractions, sells_short and chance.random() < 0.5))
            else:
                closes.append(close_drawn(chance, price_at(moment)))
        drawn[moment] = (weight, opening, closes, cancels)
    return drawn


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
        models = models_drawn(chance)
        drawn = decisions_drawn(chance, PriceOfTheHour(bars), it_trades_fractions(models))
        cash = chance.choice((1_000.0, 10_000.0))
        replay = replayed_on_hourly_bars(bars, DecisionsDrawn(drawn, it_trades_fractions(models)), sorted(drawn), models, cash=cash, events=events_drawn(chance))
        never_short = all(units >= -1e-9 for moment, security, units in replay.units_held)
        never_borrowed = all(each >= 0.0 for each in replay.cash)
        assert never_short and never_borrowed, (seed, replay.units_held, replay.cash, replay.fills)
        fills_in_all += len(replay.fills)
    assert fills_in_all > SCENARIOS


def lending_drawn(chance):
    for_a_purchase = chance.choice((50.0, 25.0, 10.0))
    margin = ("margin", "by_percentage", [("percentage_for_a_purchase", for_a_purchase), ("percentage_while_held", for_a_purchase / 2), ("least_own_money_to_borrow", chance.choice((0.0, 2_000.0)))])
    at_the_rate = ("loan_interest", "at_the_rate", [("added_percentage_a_year", chance.choice((0.0, 1.5)))])
    return [margin, chance.choice((("loan_interest", "nothing", []), at_the_rate))]


# The same replays at a broker that lends: it requires a half, a quarter or a tenth of a purchase, with or without a
# least own money to borrow, and a loan costs nothing, or the rate of 5% a year and what the broker adds. Every replay
# keeps the time rule and balances, with what its loans cost; none sells short.
def test_drawn_by_chance_at_a_broker_that_lends_every_replay_keeps_the_time_rule_balances_and_never_sells_short():
    borrowed, charged = 0, 0
    for seed in range(SCENARIOS):
        chance = random.Random(seed)
        bars = bars_drawn(chance)
        models = models_drawn(chance)
        drawn = decisions_drawn(chance, PriceOfTheHour(bars), it_trades_fractions(models))
        cash = chance.choice((1_000.0, 10_000.0))
        lending = lending_drawn(chance)
        decisions = DecisionsDrawn(drawn, it_trades_fractions(models))
        replay = replayed_on_hourly_bars(bars, decisions, sorted(drawn), models + lending, cash=cash, events=events_drawn(chance), cash_rate=[(at(0), 0.05)])
        assert all(units >= -1e-9 for moment, security, units in replay.units_held), (seed, replay.units_held)
        borrowed += any(each < 0.0 for each in replay.cash)
        charged += any(paid < 0.0 for moment, paid in replay.interest_paid)
    assert borrowed > SCENARIOS // 10 and charged > SCENARIOS // 50, (borrowed, charged)


# A broker that sells short, and lends: of a short sale it requires one and a half times its sum, the whole, a half or
# three tenths, with or without a least own money to sell short; it lets a lot sold short stand beside a lot held of
# the same security, or not; and what is short costs nothing, or 3.6% a year.
def short_selling_drawn(chance):
    for_a_purchase, for_a_short_sale = chance.choice((100.0, 50.0, 25.0)), chance.choice((150.0, 100.0, 50.0, 30.0))
    margin = ("margin", "by_percentage", [
        ("percentage_for_a_purchase", for_a_purchase), ("percentage_while_held", for_a_purchase / 2), ("least_own_money_to_borrow", chance.choice((0.0, 2_000.0))),
        ("percentage_for_a_short_sale", for_a_short_sale), ("percentage_while_short", for_a_short_sale * 0.6), ("least_own_money_to_sell_short", chance.choice((0.0, 2_000.0))),
    ])
    at_the_rate = ("loan_interest", "at_the_rate", [("added_percentage_a_year", chance.choice((0.0, 1.5)))])
    return [
        margin, chance.choice((("loan_interest", "nothing", []), at_the_rate)), ("short_selling", "always", []),
        ("held_and_short_together", chance.choice(("never", "always")), []), chance.choice((("borrow_fee", "nothing", []), ("borrow_fee", "fixed", [("percentage_a_year", 3.6)]))),
    ]


CLOSING_ORDERS = ("stop loss", "take profit")
REFUSED_FOR_THE_OTHER_SIDE = (
    "refused: its security is held, and a sale of what is held names its lot", "refused: its security is sold short, and a purchase that closes a short names its lot",
)


# The same replays at a broker that sells short, with short sales among their orders, each with its stop-loss above its
# price and its take-profit below, closes that buy back, and weights below nought. Every replay keeps the time rule and
# balances, with what its loans and its shorts cost.
def test_drawn_by_chance_at_a_broker_that_sells_short_every_replay_keeps_the_time_rule_and_balances():
    short_at_a_valuing, bought_back_by_a_closing_order, bought_back_by_a_close, charged_for_a_short, refused_for_the_other_side = 0, 0, 0, 0, 0
    for seed in range(SCENARIOS):
        chance = random.Random(seed)
        bars = bars_drawn(chance)
        models = models_drawn(chance)
        selling_short = short_selling_drawn(chance)
        drawn = decisions_drawn(chance, PriceOfTheHour(bars), it_trades_fractions(models), sells_short=True)
        cash = chance.choice((1_000.0, 10_000.0))
        decisions = DecisionsDrawn(drawn, it_trades_fractions(models))
        replay = replayed_on_hourly_bars(bars, decisions, sorted(drawn), models + selling_short, cash=cash, events=events_drawn(chance), cash_rate=[(at(0), 0.05)])
        short_at_a_valuing += any(units < 0.0 for moment, security, units in replay.units_held)
        units_its_order_traded = {}
        for moment, security, units, price, decided_at, received_at, kind, fee, shown, order, in_its_bar in replay.fills:
            if kind not in CLOSING_ORDERS:
                units_its_order_traded[order] = units
                bought_back_by_a_close += order in decisions.closes_of_lots_sold_short
                assert order not in decisions.closes_of_lots_sold_short or units > 0.0, (seed, order)
        # A closing order has the id of its lot, which is that of the order that opened it.
        for moment, security, units, price, decided_at, received_at, kind, fee, shown, order, in_its_bar in replay.fills:
            if kind in CLOSING_ORDERS:
                it_buys, its_lot_was_sold_short = units > 0.0, units_its_order_traded[order] < 0.0
                assert it_buys == its_lot_was_sold_short, (seed, order)
                bought_back_by_a_closing_order += it_buys
        charged_for_a_short += bool(replay.borrow_fees_paid)
        refused_for_the_other_side += sum(ending[3] in REFUSED_FOR_THE_OTHER_SIDE for ending in replay.endings)
    counted = (short_at_a_valuing, bought_back_by_a_closing_order, bought_back_by_a_close, charged_for_a_short, refused_for_the_other_side)
    assert short_at_a_valuing > SCENARIOS // 3 and bought_back_by_a_closing_order > SCENARIOS // 3 and bought_back_by_a_close > SCENARIOS // 6, counted
    assert charged_for_a_short > SCENARIOS // 15 and refused_for_the_other_side > SCENARIOS // 3, counted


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


def hours_of(minutes):
    hours = {}
    for moment, opened, high, low, closed in minutes:
        start = moment - (moment - BAR_STARTS[0]) % ONE_HOUR
        hours.setdefault(start, []).append((opened, high, low, closed))
    return [(start, each[0][0], max(one[1] for one in each), min(one[2] for one in each), each[-1][3]) for start, each in sorted(hours.items())]


# The minutes as the clock holds finer bars, each (start, open, high, low, close).
def finer_minutes(minutes):
    columns = list(zip(*minutes))
    return {
        "start": moments(*columns[0]), "length": ONE_MINUTE, "open": prices(*columns[1]), "high": prices(*columns[2]), "low": prices(*columns[3]), "close": prices(*columns[4]),
        "of_each_security": [len(minutes)],
    }


# A second world, the same as `minutes` before `parting`: from the parting on its minutes are drawn again, and now and
# then stop some hours later, as for a share that stops trading.
def world_that_parts_at(parting, minutes, seed):
    other = random.Random(10_000 + seed)
    then = [minute for minute in minutes if minute[0] < parting]
    afterwards = minutes_drawn(other, parting, then[-1][4] if then else 100.0)
    if other.random() < 0.3:
        afterwards = [minute for minute in afterwards if minute[0] < parting + other.randint(1, 6) * ONE_HOUR]
    return then + afterwards


# What each decision up to `parting` is shown, in each world.
def shown_up_to_the_parting(worlds, parting, drawn, models, cash, events, rates):
    shown = []
    for world in worlds:
        decisions = DecisionsDrawn(drawn, it_trades_fractions(models))
        replay = replayed_on_hourly_bars(hours_of(world), decisions, sorted(drawn), models, cash=cash, events=events, finer=finer_minutes(world), cash_rate=rates)
        shown.append([each for each in replay.shown if each["moment"] <= parting])
    return shown


# Each pair of worlds is replayed twice: at a broker that lends nothing, and with 1,000 of cash at one that lends,
# where a loan costs the rate of 5% a year.
def test_drawn_by_chance_what_a_decision_is_shown_never_depends_on_what_comes_after_it():
    parted_after_a_fill, parted_on_a_loan = 0, 0
    for seed in range(SCENARIOS // 3):
        chance = random.Random(seed)
        minutes = minutes_drawn(chance, BAR_STARTS[0], 100.0)
        models = models_drawn(chance)
        drawn = decisions_drawn(chance, PriceOfTheHour(hours_of(minutes)), it_trades_fractions(models))
        cash, events = chance.choice((1_000.0, 10_000.0)), events_drawn(chance)
        parting = chance.choice([moment for moment in drawn if BAR_STARTS[0] <= moment < BAR_STARTS[-1]] or [BAR_STARTS[4]])
        lending = lending_drawn(chance)
        worlds = (minutes, world_that_parts_at(parting, minutes, seed))
        for its_models, its_cash, rates in ((models, cash, []), (models + lending, 1_000.0, [(at(0), 0.05)])):
            shown = shown_up_to_the_parting(worlds, parting, drawn, its_models, its_cash, events, rates)
            assert without_numbers_that_are_none(shown[0]) == without_numbers_that_are_none(shown[1]), (seed, parting)
            parted_after_a_fill += any(each["fills"]["order"] for each in shown[0])
            parted_on_a_loan += any(each["cash"] < 0.0 for each in shown[0])
    assert parted_after_a_fill > SCENARIOS // 10 and parted_on_a_loan > SCENARIOS // 50, (parted_after_a_fill, parted_on_a_loan)


# The same at a broker that sells short, with 10,000 of cash, and with short sales, closes that buy back and weights
# below nought among the decisions. The parting is drawn among the later half of the decisions, so that more of them
# come after a short sale. What is shown is the same in both worlds, lots sold short, what they require, the room to
# sell short and what they have cost among it.
def test_drawn_by_chance_at_a_broker_that_sells_short_what_a_decision_is_shown_never_depends_on_what_comes_after_it():
    parted_while_short, parted_after_a_short_was_bought_back, parted_after_a_charge = 0, 0, 0
    for seed in range(SCENARIOS):
        chance = random.Random(seed)
        minutes = minutes_drawn(chance, BAR_STARTS[0], 100.0)
        models = models_drawn(chance) + short_selling_drawn(chance)
        drawn = decisions_drawn(chance, PriceOfTheHour(hours_of(minutes)), it_trades_fractions(models), sells_short=True)
        events = events_drawn(chance)
        while_the_bars_last = [moment for moment in sorted(drawn) if BAR_STARTS[0] <= moment < BAR_STARTS[-1]]
        parting = chance.choice(while_the_bars_last[len(while_the_bars_last) // 2:] or [BAR_STARTS[4]])
        worlds = (minutes, world_that_parts_at(parting, minutes, seed))
        shown = shown_up_to_the_parting(worlds, parting, drawn, models, 10_000.0, events, [(at(0), 0.05)])
        assert without_numbers_that_are_none(shown[0]) == without_numbers_that_are_none(shown[1]), (seed, parting)
        short_when_shown = [any(units < 0.0 for units in each["lots"]["units"]) for each in shown[0]]
        parted_while_short += any(short_when_shown)
        parted_after_a_short_was_bought_back += any(was and not still for was, still in zip(short_when_shown, short_when_shown[1:]))
        parted_after_a_charge += any(each["shorts have cost"] > 0.0 for each in shown[0])
    counted = (parted_while_short, parted_after_a_short_was_bought_back, parted_after_a_charge)
    assert parted_while_short > SCENARIOS // 3 and parted_after_a_short_was_bought_back > SCENARIOS // 15 and parted_after_a_charge > SCENARIOS // 50, counted


# The bar from four is after the session. Ten units bought at its open, a price made as the decision is, come after the
# valuing at the official close at four, and the replay values the account once more as it ends, at four too.
def test_an_account_valued_twice_at_one_moment_balances_at_each_valuing():
    bars = [(at(15), 100.0, 100.0, 100.0, 100.0), (at(16), 100.0, 100.0, 100.0, 100.0)]
    bought_as_the_close_is_made = Placer({at(16): [core_order(units=10.0)]})
    after_hours_too = {"regular": ["market"], "after-hours": ["market"]}
    replay = replayed_on_hourly_bars(bars, bought_as_the_close_is_made, bought_as_the_close_is_made.moments, fills_in=after_hours_too, official=[(at(16), 100.0)])
    assert [fill[0] for fill in replay.fills] == [at(16)] and replay.valued_at == [at(16), at(16)] and replay.cash == [10_000.0, 9_000.0]


# 1,000 in cash; five units bought at 100 with a fee of 1, at a bar's close at ten; a dividend of 2 for each unit paid
# as eleven starts; one unit sold at 110 at the first price of the bar that starts at twelve, a price made and known
# at that very moment, so after the valuing then. The account is valued at ten, eleven and twelve, and once more as the
# replay ends: the dividend shows at twelve and the sale only in the last valuing.
def balance_found(cash_at_each_valuing, units_at_each_valuing):
    fills = pl.DataFrame(
        [(10, 0, 5.0, 100.0, 9, 9, "market", 1.0, 100.0, 1, "close"), (12, 0, -1.0, 110.0, 11, 11, "market", 0.0, 110.0, 2, "open")], schema=FILLS, orient="row",
    ).with_columns(pl.Series(AFTER_THE_VALUING_OF_ITS_INSTANT, [False, True]))
    changes = pl.DataFrame([(11, 0, 0.0, 10.0)], schema=CHANGES_BY_EVENTS, orient="row")
    valued_at = [10, 11, 12, 12]
    at_each_valuing = pl.DataFrame({"moment": valued_at, "cash": cash_at_each_valuing, "worth": [0.0] * 4})
    units_held = pl.DataFrame({"moment": valued_at, "security": [0] * 4, "units": units_at_each_valuing}, schema={"moment": pl.Int64, "security": pl.UInt32, "units": pl.Float64})
    no_interest = pl.DataFrame(schema=INTEREST_PAID)
    return where_the_account_does_not_balance(fills, changes, no_interest, pl.DataFrame(schema=BORROW_FEES_PAID), at_each_valuing, units_held, 1_000.0).select("moment", "what", "recorded", "from_the_changes").rows()


# 1,000 in cash; a thousand million paid as eleven starts, all of it spent at twelve on ten million units at 100, and
# one unit sold at 100 at fourteen. Adding and taking away sums that size can leave a remainder of a few
# hundred-millionths, so a cash a hundred-millionth off at the last valuing is no break; a cent off is.
def cash_off_at_the_last_valuing_by(off):
    fills = pl.DataFrame(
        [(12, 0, 10_000_000.0, 100.0, 11, 11, "market", 0.0, 100.0, 1, "close"), (14, 0, -1.0, 100.0, 13, 13, "market", 0.0, 100.0, 2, "close")], schema=FILLS, orient="row",
    ).with_columns(pl.Series(AFTER_THE_VALUING_OF_ITS_INSTANT, [False, False]))
    changes = pl.DataFrame([(10, 0, 0.0, 1e9)], schema=CHANGES_BY_EVENTS, orient="row")
    at_each_valuing = pl.DataFrame({"moment": [11, 13, 15], "cash": [1e9 + 1_000.0, 1_000.0, 1_100.0 + off], "worth": [0.0] * 3})
    units_held = pl.DataFrame({"moment": [13, 15], "security": [0, 0], "units": [10_000_000.0, 9_999_999.0]}, schema={"moment": pl.Int64, "security": pl.UInt32, "units": pl.Float64})
    return where_the_account_does_not_balance(fills, changes, pl.DataFrame(schema=INTEREST_PAID), pl.DataFrame(schema=BORROW_FEES_PAID), at_each_valuing, units_held, 1_000.0).select("moment", "what").rows()


def test_the_account_allows_what_rounding_can_do_to_the_largest_sum_in_play_and_no_more():
    assert cash_off_at_the_last_valuing_by(1e-8) == [] and cash_off_at_the_last_valuing_by(0.01) == [(15, "cash")]


def test_the_account_balances_with_what_the_run_recorded_and_a_change_left_out_is_found():
    each_change_counts_where_the_clock_puts_it = balance_found([499.0, 499.0, 509.0, 619.0], [5.0, 5.0, 5.0, 4.0]) == []
    assert each_change_counts_where_the_clock_puts_it
    a_dividend_never_paid_and_a_unit_lost = balance_found([499.0, 499.0, 499.0, 609.0], [5.0, 5.0, 5.0, 3.0])
    assert a_dividend_never_paid_and_a_unit_lost == [(12, "cash", 499.0, 509.0), (12, "cash", 609.0, 619.0), (12, "units", 3.0, 4.0)]


# The hour from nine opens at 100 and ends at 100.50, which is the official price known at ten; the hour from ten is
# under way at 10:30. The strategy decides at 8:59 and at 10:30.
def run_of_two_hours():
    bars = [(at(9), 100.0, 101.0, 99.0, 100.5), (at(10), 101.0, 103.0, 100.0, 102.0)]
    return _core.Run(
        bars=bars_by_the_hour(bars), official_prices=official_prices([(at(10), 100.5), (at(11), 102.0)]), finer=None, slot_length=ONE_HOUR, deadline=AS_ITS_SLOT_ENDS, events=[],
        moments_of_decision=[at(8, 59), at(10, 30)], sessions=SESSIONS, starting_cash=10_000.0, fills_in=IN_THE_REGULAR_SESSION, ticks=list(CENT), models=[],
    )


TEN_UNITS_WITH_CLOSING_ORDERS_AND_A_LIMIT_AT_80 = [core_order(units=10.0, stop_loss=90.0, take_profit=120.0), core_order(limit=80.0, units=5.0)]


# One account for the run, asked at each of the two decisions. At 8:59 no price is known and nothing is held. It buys
# 10 units at the market, with a stop-loss at 90 and a take-profit at 120, and places a limit at 80 for 5 units. At
# 10:30 the 10 units, bought at 100, are lot 1, worth 1,005 at the official 100.50, and the limit still waits.
def test_the_account_says_the_account_as_it_stands_by_the_run_s_clock():
    run = run_of_two_hours()
    account = Portfolio(run, NAMES)
    assert run.forward_to_the_next_decision() == at(8, 59)
    nothing_yet = (account.cash, account.receivable, account.prices, account.units, account.worth_of_each_holding, account.worth, account.lots, account.orders_waiting)
    assert nothing_yet == (10_000.0, 0.0, {DRAWN: None}, {}, {}, 10_000.0, (), ()) and account.fills.height == 0
    assert run.decided(orders=TEN_UNITS_WITH_CLOSING_ORDERS_AND_A_LIMIT_AT_80, cancelled=[]) == [1, 2]
    assert [(order.order, order.kind, order.at_the_broker) for order in account.orders_waiting] == [(1, "market", True), (2, "limit", True)]
    assert run.forward_to_the_next_decision() == at(10, 30)
    assert (account.cash, account.prices, account.units, account.worth_of_each_holding, account.worth) == (9_000.0, {DRAWN: 100.5}, {DRAWN: 10.0}, {DRAWN: 1_005.0}, 10_005.0)
    lot_1 = Lot(lot=1, security=DRAWN, units=10.0, step=1.0, over_whole_steps=0.0, stop_loss=90.0, take_profit=120.0)
    assert account.lots == (lot_1,) and account.lots_of(DRAWN) == (lot_1,) and account.lots_of("not of this run") == ()
    limit_at_80 = OrderWaiting(order=2, decided_at=at(8, 59), security=DRAWN, kind="limit", price=80.0, money=None, units=5.0, every_unit=False, lot=None, at_the_broker=True)
    assert account.orders_waiting == (limit_at_80,)
    assert account.fills.select("security", "order", "units", "price").rows() == [(DRAWN, 1, 10.0, 100.0)]


# 10,000 of cash at a broker that lends half of a purchase and requires a quarter of what is held; a loan costs the
# rate, 5% a year, and 1% more. Monday's hour from eight opens and ends at 100, Tuesday's at `on_tuesday`. The strategy
# decides at 7:30 and at 9:00 on Monday, and at 9:00 on Tuesday.
def run_at_a_broker_that_lends_half(on_tuesday):
    bars = [(at(8), 100.0, 101.0, 99.0, 100.0), (at(8, day=23), on_tuesday, on_tuesday + 1.0, on_tuesday - 1.0, on_tuesday)]
    lends_half = ("margin", "by_percentage", [("percentage_for_a_purchase", 50.0), ("percentage_while_held", 25.0)])
    return _core.Run(
        bars=bars_by_the_hour(bars), official_prices=official_prices([(at(9), 100.0), (at(9, day=23), on_tuesday)]), finer=None, slot_length=ONE_HOUR, deadline=AS_ITS_SLOT_ENDS, events=[],
        moments_of_decision=[at(7, 30), at(9), at(9, day=23)], sessions=SESSIONS, starting_cash=10_000.0, fills_in=IN_THE_REGULAR_SESSION, ticks=list(CENT),
        models=[lends_half, ("loan_interest", "at_the_rate", [("added_percentage_a_year", 1.0)])], cash_rate=[(at(0), 0.05)],
    )


def what_it_carries(account):
    return tuple(round(value, 6) for value in (account.cash, account.borrowed, account.worth, account.required, account.room, account.loans_have_cost))


# With nothing held it may spend 20,000, twice its own money. It buys 200 units at Monday's open of 100: a loan of
# 10,000. Its 20,000 held require 5,000 of its own money while held, and all 10,000 of it as a purchase is made: no
# room is left. The loan costs 10,000 x 0.06 x 23.5 / 8,640 = 1.631944 as Tuesday starts, for the 23 and a half hours
# since the first decision. On Tuesday the units are worth 22,000, which require 5,500; its own money of 11,998.368056
# carries twice that, 23,996.736111, so 1,996.736111 more. Had they fallen to 80 each, 16,000 would require 4,000; its
# own money of 5,998.368056 would carry 11,996.736111, less than it holds, and the room is nought, never below it.
def test_the_account_says_what_it_has_borrowed_what_is_required_the_room_left_and_what_its_loans_have_cost():
    for on_tuesday, carried_then in ((110.0, (-10_001.631944, 10_001.631944, 11_998.368056, 5_500.0, 1_996.736111, 1.631944)), (80.0, (-10_001.631944, 10_001.631944, 5_998.368056, 4_000.0, 0.0, 1.631944))):
        run = run_at_a_broker_that_lends_half(on_tuesday)
        account = Portfolio(run, NAMES)
        assert run.forward_to_the_next_decision() == at(7, 30)
        assert what_it_carries(account) == (10_000.0, 0.0, 10_000.0, 0.0, 20_000.0, 0.0)
        run.decided(orders=[core_order(units=200.0)], cancelled=[])
        assert run.forward_to_the_next_decision() == at(9)
        assert what_it_carries(account) == (-10_000.0, 10_000.0, 10_000.0, 5_000.0, 0.0, 0.0)
        run.decided(orders=[], cancelled=[])
        assert run.forward_to_the_next_decision() == at(9, day=23)
        assert what_it_carries(account) == carried_then


# The same account buys nothing. Its 10,000 earn the rate of 5% for the 23 and a half hours to Tuesday's start:
# 10,000 x 0.05 x 23.5 / 8,640 = 1.359954. What cash earns is no cost of a loan, and takes nothing off one.
def test_what_cash_earns_is_no_part_of_what_loans_have_cost():
    run = run_at_a_broker_that_lends_half(110.0)
    account = Portfolio(run, NAMES)
    for moment in (at(7, 30), at(9)):
        assert run.forward_to_the_next_decision() == moment
        run.decided(orders=[], cancelled=[])
    assert run.forward_to_the_next_decision() == at(9, day=23)
    assert what_it_carries(account) == (10_001.359954, 0.0, 10_001.359954, 0.0, 20_002.719907, 0.0)


# 10,000 of cash at a broker that asks half of a purchase and of a short sale, and 30% of what is short while it is,
# and charges 3.6% a year for what is short. With nothing held it may buy, or sell short, for 20,000. It sells 100
# units short at 100: its cash is 20,000, and its worth still 10,000. The 10,000 it is short of require 3,000 while
# short and tie up 15,000 as a lot is opened, the sum itself and half of it: 5,000 are left, for 10,000 more either
# way. On Tuesday the fee of 0.979167 is paid and the units are worth 11,000: 3,300 are required, 16,500 tied up, and
# the 3,499.020833 left carry 6,998.041667.
def test_the_account_says_what_it_is_short_of_what_that_requires_and_what_it_has_cost():
    bars = [(at(8), 100.0, 101.0, 99.0, 100.0), (at(8, day=23), 110.0, 111.0, 109.0, 110.0)]
    margin = ("margin", "by_percentage", [("percentage_for_a_purchase", 50.0), ("percentage_for_a_short_sale", 50.0), ("percentage_while_short", 30.0)])
    run = _core.Run(
        bars=bars_by_the_hour(bars), official_prices=official_prices([(at(9), 100.0), (at(9, day=23), 110.0)]), finer=None, slot_length=ONE_HOUR, deadline=AS_ITS_SLOT_ENDS, events=[],
        moments_of_decision=[at(7, 30), at(9), at(9, day=23)], sessions=SESSIONS, starting_cash=10_000.0, fills_in=IN_THE_REGULAR_SESSION, ticks=list(CENT),
        models=[margin, ("short_selling", "always", []), ("loan_interest", "nothing", []), ("borrow_fee", "fixed", [("percentage_a_year", 3.6)])],
    )
    account, seen = Portfolio(run, NAMES), []
    for orders in ([core_order(units=-100.0)], [], []):
        run.forward_to_the_next_decision()
        seen.append(tuple(round(value, 6) for value in (account.cash, account.worth, account.required, account.room, account.room_to_sell_short, account.shorts_have_cost)))
        units_and_lots = (account.units, [(lot.lot, lot.units) for lot in account.lots])
        run.decided(orders=orders, cancelled=[])
    assert seen == [
        (10_000.0, 10_000.0, 0.0, 20_000.0, 20_000.0, 0.0), (20_000.0, 10_000.0, 3_000.0, 10_000.0, 10_000.0, 0.0), (19_999.020833, 8_999.020833, 3_300.0, 6_998.041667, 6_998.041667, 0.979167),
    ]
    assert units_and_lots == ({DRAWN: -100.0}, [(1, -100.0)]) and account.borrowed == 0.0


# A broker that lends nothing requires all of what is held, and the room is the cash.
def test_at_a_broker_that_lends_nothing_the_room_is_the_cash_and_all_that_is_held_is_required():
    run = run_of_two_hours()
    account = Portfolio(run, NAMES)
    run.forward_to_the_next_decision()
    assert what_it_carries(account) == (10_000.0, 0.0, 10_000.0, 0.0, 10_000.0, 0.0)
    run.decided(orders=TEN_UNITS_WITH_CLOSING_ORDERS_AND_A_LIMIT_AT_80, cancelled=[])
    run.forward_to_the_next_decision()
    assert what_it_carries(account) == (9_000.0, 0.0, 10_005.0, 1_005.0, 9_000.0, 0.0)


# Hands every question on to the run, and lists each but the one that asks how often the run has moved on.
class RunThatListsWhatItIsAsked:
    def __init__(self, run):
        self.run, self.asked = run, []

    def __getattr__(self, question):
        if question != "times_moved_on":
            self.asked.append(question)
        return getattr(self.run, question)


# The same two decisions. A decision that reads nothing asks the run nothing. Its worth, its units and what each
# holding is worth ask for the holdings once between them, what is required and the room left ask once between them,
# and its lots are asked for once however often they are read. Once the run has taken the answer of 8:59, and again
# once it has moved on to 10:30, the account says what stands then, with nobody telling it to forget; what the
# strategy read at 8:59 stays its own.
def test_the_account_reads_only_what_is_asked_for_and_keeps_it_only_while_the_run_stands_still():
    run = RunThatListsWhatItIsAsked(run_of_two_hours())
    account = Portfolio(run, NAMES)
    run.run.forward_to_the_next_decision()
    assert run.asked == []
    read = (account.worth, account.worth, account.units, account.worth_of_each_holding, account.lots, account.lots, account.lots_of(DRAWN), account.lots_of(DRAWN))
    assert read == (10_000.0, 10_000.0, {}, {}, (), (), (), ())
    assert (account.required, account.room, account.required) == (0.0, 10_000.0, 0.0)
    assert run.asked == ["cash", "receivable", "holdings", "lots", "lots_of", "what_it_carries"]
    lots_read_at_8_59, orders_read_at_8_59 = account.lots, account.orders_waiting
    run.run.decided(orders=TEN_UNITS_WITH_CLOSING_ORDERS_AND_A_LIMIT_AT_80, cancelled=[])
    assert [order.order for order in account.orders_waiting] == [1, 2] and orders_read_at_8_59 == ()
    run.run.forward_to_the_next_decision()
    assert [lot.lot for lot in account.lots] == [1] and lots_read_at_8_59 == ()
    assert run.asked == ["cash", "receivable", "holdings", "lots", "lots_of", "what_it_carries", "orders", "orders", "lots"]

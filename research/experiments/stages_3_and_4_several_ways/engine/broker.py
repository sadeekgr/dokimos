# An experiment, not the product. Stage 3 written afresh, part 5: the broker.
#
# The broker holds the list of waiting orders and the account. It is told things, in the order the loop tells them:
#   orders_arrive     an order reaches it after its delay: its first price points are worked out, once
#   check             prices have become known: every waiting order is checked against them, and all that can trade does
#   units_change, cash_is_paid   a split, a dividend
#   what_is_shown     the strategy is about to be asked: the account as it stands, with the fills since it was last asked
#   take              the strategy has answered: its cancels and its orders
# It reads the bars through `KnownBars`, which answers as of the run's clock and cannot move it. It never asks for a
# price: it is handed the price points that have just become known, and looks at nothing else. So an order is checked
# only at the instant its price becomes known, and never against a price older than that instant.
#
# The rules, each with the rule of step 0.1 of research/plan_of_changes.md it is:
#   - a fill takes effect at the instant its price is known: cash and units change then, and it is shown then (rule 6);
#   - what cannot be paid waits. A whole number of units is bought unit by unit, as many as the cash pays, and the
#     rest stays on the list. A quantity with a fraction, or a sum where units come in fractions, is bought in one
#     piece or not at all. The other answer, today's, drops what cannot be paid. It is a setting (rule 7);
#   - at one instant: prices in the order they were made (all that can trade at a first price, then what is left at a
#     last price), and at one of them sales first, then purchases in the order they were placed, again and again until
#     a pass trades nothing. A sale short of units waits inside the instant while a purchase of its security may still
#     trade ("How a run goes", 3 and 4);
#   - a weight is no order: the strategy turns it into one (rule 12, PLAN D28). `weights_in_the_engine.py` holds the
#     rule today's product has in its engine, for setting this engine beside it;
#   - the cash of a sale can pay for a purchase at once (rule 8);
#   - the broker is told an order's first price points, not the moment it arrived (rule 5), and an order never gets a
#     price that had become known before it arrived, or that its decision had been shown (rule 4). Every fill is
#     counted against that;
#   - a bar's first price goes to an order the broker had as the bar started, and to no other (rule 3);
#   - an order that waits as its security splits is cancelled, and so are the exits of what is held. The broker acts on
#     what is known at that instant: a bar that becomes known later finds no order, and nothing is worked out again
#     (rule 15);
#   - a stop-loss and a take-profit sell from the security's one holding, or each from the lot it came with (rule 10);
#   - each order ends in exactly one outcome (rule 16).
import heapq
import math
from dataclasses import dataclass

from held_bars import FIRST_PRICE, OTHER_PRICES, Bar
from price_an_order_gets import BILLIONTH, price_it_gets
from waiting_orders import NEVER, Order

MOST_PASSES = 10_000


@dataclass(frozen=True)
class BrokerSettings:
    latency: int = 0
    units: str = "whole"
    penetration: float = 0.01
    when_cash_is_short: str = "the rest waits"
    exits: str = "by lot"


@dataclass(frozen=True)
class Fill:
    moment: int
    security: int
    units: float
    price: float
    number: int
    what: str


@dataclass
class Lot:
    number: int
    security: int
    units: float


# What a strategy is shown as it is asked: the account as it stands, the fills since it was last asked, its orders the
# broker still has, each security's last price known, and what each holding is worth at the price it is valued at.
@dataclass(frozen=True)
class Shown:
    now: int
    cash: float
    units: tuple
    fills: tuple
    waiting: tuple
    last_prices: tuple
    worth_of_each_holding: tuple = ()


class NotAnOrder(Exception):
    pass


@dataclass(frozen=True)
class Decided:
    orders: tuple = ()
    cancelled: tuple = ()


class Broker:
    # The order of the checks at one place in the bars, written apart so that another order can take its place
    # (rule 8): the sides in turn, and whether the turn is taken again until a whole pass trades nothing.
    sides_in_turn = ("sales", "purchases", "sales")
    again_until_nothing_trades = True

    def __init__(self, known, orders, account, settings=BrokerSettings()):
        self.known, self.orders, self.account, self.settings = known, orders, account, settings
        securities = known.securities()
        self.last_prices, self.last_closes, self.last_fill_prices = [math.nan] * securities, [math.nan] * securities, [math.nan] * securities
        self.changes_of_units = [[] for _ in range(securities)]
        self.fills, self.not_yet_shown, self.shown, self.lots, self.on_their_way = [], [], [], [], []
        self.orders_of_the_strategy, self.changes_by_events = [], []
        # A count that goes up each time prices are settled and each time the strategy is asked. A price point settled
        # at a lower count than an order was decided at had been shown to that order's decision.
        self.count, self.settled_at_count, self.fills_at_a_price_already_shown = 0, {}, 0
        self.passes_at_most, self.checks, self.purchases_the_cash_could_not_pay = 0, 0, set()
        self.looked_at = set()

    # ---- orders reach the broker ---------------------------------------------------------------------------------

    def next_arrival(self):
        return self.on_their_way[0][0] if self.on_their_way else None

    def orders_arrive(self, instant):
        while self.on_their_way and self.on_their_way[0][0] <= instant:
            arrived = heapq.heappop(self.on_their_way)[2]
            arrived.arrived = True
            self.note_its_first_price_points(arrived)

    def placed(self, order, decided_at, received_at, **what):
        waiting = self.orders.added(order, decided_at, received_at, self.count, **what)
        if received_at <= self.known.now():
            self.note_its_first_price_points(waiting)
        else:
            waiting.arrived = False
            heapq.heappush(self.on_their_way, (received_at, waiting.place, waiting))
        return waiting

    # An order's first price points, worked out once, at the instant it reaches the broker, from the table's clock:
    # the stretch before which no bar can fill it, and the first stretch whose first price it can have. An order that
    # arrives inside a stretch can have that stretch's last price, and first prices from the next stretch on.
    def note_its_first_price_points(self, waiting):
        table_clock, arrived_at = self.known.table_clock(), waiting.received_at
        inside = table_clock.inside(arrived_at)
        waiting.opens_from = table_clock.at_or_after(arrived_at)
        waiting.not_before = inside if inside is not None else waiting.opens_from

    # ---- the check of the waiting orders against what became known -----------------------------------------------

    def check(self, points, valued=()):
        for security, official in valued:
            self.last_closes[security] = official.price / self.units_one_has_become(security, official.made_at, True)
        if not points:
            return
        points = sorted(points)
        for point in points:
            bar = self.in_the_units_of_now(self.known.bar(point.security, point.bar_number), point.security)
            self.last_prices[point.security] = bar.open if point.kind == FIRST_PRICE else bar.close
            if point.kind == OTHER_PRICES and self.known.is_valued_on_its_bars():
                self.last_closes[point.security] = bar.close
        together = []
        for point in points:
            if together and (together[0].happened_at, together[0].kind) != (point.happened_at, point.kind):
                self.settle(together)
                together = []
            together.append(point)
        self.settle(together)

    # The price points of one place in the bars are settled together. The waiting orders of their securities are gone
    # through, sales, then purchases, then sales again, and all of it again until a whole pass trades nothing: a sale
    # can pay for a purchase, and a purchase can give a sale its units.
    def settle(self, points):
        of_each_security = {}
        for point in points:
            of_each_security.setdefault(point.security, []).append(point)
            self.settled_at_count.setdefault((point.security, point.bar_number, point.kind), self.count)
        self.count += 1
        self.looked_at = set()
        passes = 0
        while True:
            passes += 1
            traded = False
            for side in self.sides_in_turn:
                for waiting in self.orders.placed_in(of_each_security):
                    if not waiting.done and self.trade_where_it_can(waiting, of_each_security, side, False):
                        traded = True
            if not traded or not self.again_until_nothing_trades:
                break
            if passes > MOST_PASSES:
                raise RuntimeError("the checks of one instant do not come to an end")
        # Nothing more trades: a sale that was waiting for units sells what there is.
        for waiting in self.orders.placed_in(of_each_security):
            if not waiting.done and not waiting.buys():
                self.trade_where_it_can(waiting, of_each_security, "sales", True)
        self.passes_at_most = max(self.passes_at_most, passes)

    def trade_where_it_can(self, waiting, points_of_each_security, side, nothing_more_will_trade):
        self.checks += 1
        found = self.price_point(waiting, points_of_each_security[waiting.order.security])
        if found is None:
            return False
        point, price = found
        buying = waiting.buys()
        if buying != (side == "purchases"):
            return False
        if not buying and not nothing_more_will_trade:
            wanted = -waiting.remaining if waiting.money_left is None else -waiting.money_left / price
            if (waiting.every_unit or wanted > self.units_it_can_sell(waiting, price) + BILLIONTH) and self.a_purchase_of_it_may_still_trade(waiting.order.security, points_of_each_security):
                return False
        units = self.buy(waiting, price, point) if buying else self.sell(waiting, price, point)
        return units != 0.0

    def a_purchase_of_it_may_still_trade(self, security, points_of_each_security):
        for other in self.orders.of(security):
            if not other.done and other.buys() and self.price_point(other, points_of_each_security[security]) is not None:
                return True
        return False

    # The first of the price points an order can trade at, and the price it gets there. `looked_at` holds the points an
    # order has nothing more to do with while these are settled.
    def price_point(self, waiting, points):
        if not waiting.arrived:
            return None
        for point in points:
            mark = (waiting.place, point.bar_number, point.kind)
            if mark in self.looked_at:
                continue
            bar = self.known.bar(point.security, point.bar_number)
            if bar.start < waiting.not_before:
                self.looked_at.add(mark)
                continue
            if bar.start >= waiting.no_bar_from:
                self.orders.ended(waiting, "cancelled" + (" after trading in part" if waiting.traded else ""))
                return None
            price = price_it_gets(waiting.order.kind, waiting.buys(), waiting.level, self.settings.penetration, bar, point.kind, bar.start >= waiting.opens_from)
            if price is None:
                self.looked_at.add(mark)
                continue
            return point, price
        return None

    def whole(self, units):
        return math.floor(units + BILLIONTH) if self.settings.units == "whole" else units

    # A purchase buys what its order states. Where the cash does not pay all of it:
    #   - a whole number of units is bought unit by unit, each on its own: as many as the cash pays;
    #   - a quantity with a fraction, or a sum where units come in fractions, is bought in one piece or not at all.
    # So nobody who asks for one unit is handed half of one, and nothing is ever left over to be spent again.
    def buy(self, waiting, price, point):
        security, mark = waiting.order.security, (waiting.place, point.bar_number, point.kind)
        wanted = waiting.remaining if waiting.money_left is None else waiting.money_left / price
        can_be_spent = self.account.most_a_purchase_can_spend(security, price, self)
        the_cash_pays = can_be_spent / price if can_be_spent > 0.0 else 0.0
        if wanted * price <= 0.0:
            self.looked_at.add(mark)
            self.orders.ended(waiting, "filled" if waiting.traded else "traded nothing: too little to buy a unit")
            return 0.0
        short = wanted > the_cash_pays + BILLIONTH
        if short:
            self.purchases_the_cash_could_not_pay.add(waiting.place)
        in_one_piece = self.settings.units == "fractional" and (waiting.money_left is not None or abs(wanted - round(wanted)) > BILLIONTH)
        if not short:
            units = self.whole(wanted)
        else:
            units = 0.0 if in_one_piece else float(math.floor(the_cash_pays + BILLIONTH))
        if units > 0.0:
            # A sum is spent to the cent: the cash is lowered by the sum itself, not by the units times their price.
            spent = units * price
            if not short and waiting.money_left is not None and units == wanted:
                spent = waiting.money_left
            elif short and units == the_cash_pays:
                spent = can_be_spent
            self.account.bought(security, units, spent)
            if waiting.money_left is None:
                waiting.remaining -= units
            else:
                waiting.money_left -= spent
            self.record(waiting, units, price, point)
            if self.settings.exits == "by lot":
                self.lots.append(Lot(waiting.order.number, security, units))
            self.place_its_exits(waiting, units)
        if not short:
            self.looked_at.add(mark)
            self.orders.ended(waiting, "filled" if waiting.traded else "traded nothing: too little to buy a unit")
        elif self.settings.when_cash_is_short == "the rest is dropped":
            self.looked_at.add(mark)
            self.orders.ended(waiting, "filled in part, the rest dropped" if waiting.traded else "traded nothing: no cash")
        return units

    def units_it_can_sell(self, waiting, price):
        if self.settings.exits == "by lot" and waiting.exit_of is not None:
            return waiting.lot.units if waiting.lot is not None else 0.0
        return self.account.most_units_a_sale_can_sell(waiting.order.security, price, self)

    def sell(self, waiting, price, point):
        security = waiting.order.security
        wanted = -waiting.remaining if waiting.money_left is None else -waiting.money_left / price
        units = self.whole(min(wanted, self.units_it_can_sell(waiting, price)))
        if waiting.every_unit:
            wanted = units = self.account.units[security]
        self.looked_at.add((waiting.place, point.bar_number, point.kind))
        if units > 0.0:
            self.account.sold(security, units, units * price)
            if waiting.money_left is None:
                waiting.remaining += units
            self.take_from_the_lots(waiting, units)
            self.record(waiting, -units, price, point)
            if waiting.other_exit is not None:
                self.orders.ended(waiting.other_exit, "the other exit filled", it_may_have_ended=True)
        if units >= wanted - BILLIONTH and not (waiting.every_unit and units == 0.0):
            self.orders.ended(waiting, "filled")
        else:
            self.orders.ended(waiting, "filled in part, the rest dropped" if units > 0.0 else "traded nothing: nothing to sell")
        return units

    def record(self, waiting, units, price, point):
        waiting.traded += abs(units)
        self.last_fill_prices[waiting.order.security] = price
        if self.settled_at_count.get((point.security, point.bar_number, point.kind), self.count) < waiting.asked:
            self.fills_at_a_price_already_shown += 1
        fill = Fill(self.known.now(), waiting.order.security, units, price, waiting.order.number, waiting.order.kind if waiting.exit_of is None else waiting.order.kind + " exit")
        self.fills.append(fill)
        self.not_yet_shown.append(fill)

    # ---- exits ---------------------------------------------------------------------------------------------------

    # The exits of a purchase are sales of the units it bought, which the broker has from the instant of the purchase:
    # a stop at the stop-loss, a limit at the take-profit. Where one fills, the other is over.
    def place_its_exits(self, waiting, units):
        order, exits = waiting.order, []
        lot = self.lots[-1] if self.settings.exits == "by lot" and self.lots else None
        for level, kind in ((order.stop_loss, "stop"), (order.take_profit, "limit")):
            if level is not None:
                exits.append(self.placed(Order(order.number, order.security, -units, kind, level), waiting.decided_at, self.known.now(), remaining=-units, exit_of=order.number, lot=lot))
                # An exit is part of the order that set it: it was decided when that order was.
                exits[-1].asked = waiting.asked
        if len(exits) == 2:
            exits[0].other_exit, exits[1].other_exit = exits[1], exits[0]

    # By lot: a sale takes units from the oldest lots, an exit from its own. A lot emptied by another sale ends its
    # exits.
    def take_from_the_lots(self, waiting, units):
        if self.settings.exits != "by lot":
            return
        left = units
        if waiting.exit_of is not None and waiting.lot is not None:
            lots = [waiting.lot]
        else:
            lots = [lot for lot in self.lots if lot.security == waiting.order.security and lot.units > BILLIONTH]
        for lot in lots:
            taken = min(left, lot.units)
            lot.units -= taken
            left -= taken
            if lot.units <= BILLIONTH:
                for other in self.orders.of(waiting.order.security):
                    if other.lot is lot and other is not waiting and not other.done and other is not waiting.other_exit:
                        self.orders.ended(other, "its lot was sold")
            if left <= BILLIONTH:
                break

    # ---- a split, a dividend -------------------------------------------------------------------------------------

    # A bar from before a split that has taken effect, in the units of now.
    def units_one_has_become(self, security, moment, made_by_then):
        become = 1.0
        for changed_at, units_for_each_held in self.changes_of_units[security]:
            if moment < changed_at or (made_by_then and moment == changed_at):
                become *= units_for_each_held
        return become

    def in_the_units_of_now(self, bar, security):
        become = self.units_one_has_become(security, bar.start, False)
        if become == 1.0:
            return bar
        return Bar(bar.start, bar.end, bar.open / become, bar.high / become, bar.low / become, bar.close / become, 0, 0)

    def units_change(self, moment, security, units_for_each_held):
        waits_in_it = [waiting for waiting in self.orders.of(security) if not waiting.done]
        self.changes_of_units[security].append((moment, units_for_each_held))
        self.changes_by_events.append((moment, security, self.account.units[security] * (units_for_each_held - 1.0), 0.0))
        self.account.each_unit_becomes(security, units_for_each_held)
        self.last_prices[security] /= units_for_each_held
        self.last_closes[security] /= units_for_each_held
        self.last_fill_prices[security] /= units_for_each_held
        for lot in self.lots:
            if lot.security == security:
                lot.units *= units_for_each_held
        for waiting in waits_in_it:
            self.orders.ended(waiting, "cancelled: its security's units changed" + (" after trading in part" if waiting.traded else ""))

    def cash_is_paid(self, security, cash_for_each_unit):
        self.changes_by_events.append((self.known.now(), security, 0.0, self.account.units[security] * cash_for_each_unit))
        self.account.paid(self.account.units[security] * cash_for_each_unit)

    # ---- what the strategy is shown, and what it answers ---------------------------------------------------------

    def what_is_shown(self, set_for):
        waiting = tuple((each.order.number, each.order.security, each.remaining if each.money_left is None else each.money_left) for each in self.orders.every() if not each.done)
        worth = tuple(self.held_in(security) for security in range(len(self.account.units)))
        shown = Shown(set_for, self.account.cash, tuple(self.account.units), tuple(self.not_yet_shown), waiting, tuple(self.last_prices), worth)
        self.not_yet_shown = []
        self.shown.append(shown)
        self.count += 1
        return shown

    def take(self, decided, instant):
        received_at = instant + self.settings.latency
        for number in decided.cancelled:
            for each in self.orders.numbered(number):
                if not each.done:
                    each.no_bar_from = min(each.no_bar_from, received_at)
        for order in decided.orders:
            self.orders_of_the_strategy.append(order.number)
            if order.share is not None:
                self.weight_placed(order, instant, received_at)
            elif order.money is not None:
                self.placed(order, instant, received_at, money_left=order.money)
            elif self.settings.units == "whole" and abs(order.units - round(order.units)) > BILLIONTH:
                # An order for a fraction of a unit, where the broker trades whole units, is refused as it is stated.
                refused = self.orders.added(order, instant, received_at, self.count, remaining=order.units)
                self.orders.ended(refused, "refused: a fraction of a unit, and this broker trades whole units")
            else:
                self.placed(order, instant, received_at, remaining=order.units)

    def instant_is_over(self):
        self.orders.without_those_that_ended()

    def end(self):
        for waiting in self.orders.every():
            if not waiting.done:
                why = "cancelled" if waiting.no_bar_from < NEVER else "still waiting as the data ends"
                self.orders.ended(waiting, why + (" after trading in part" if waiting.traded else ""))

    # ---- what a holding is valued at -----------------------------------------------------------------------------

    # The price a holding is valued at: its last official price known, and where none is known yet, the price of the
    # account's last fill of it.
    def price_to_value(self, security):
        return self.last_closes[security] if not math.isnan(self.last_closes[security]) else self.last_fill_prices[security]

    def held_in(self, security):
        price, units = self.price_to_value(security), self.account.units[security]
        return 0.0 if math.isnan(price) or units == 0.0 else units * price

    # A weight is no order. A strategy turns what it wants to hold into orders itself: a sum of money or a number of
    # units, at the market or with a limit, as it chooses (PLAN D28). The broker is handed orders and nothing else.
    def weight_placed(self, order, decided_at, received_at):
        raise NotAnOrder("a part of the account is no order: the strategy states a sum of money or a number of units")

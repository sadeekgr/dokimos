import math
from dataclasses import dataclass

from dokimos.broker.account import most_it_opens
from dokimos.engine.run import Order

OLDEST, NEWEST = "oldest", "newest"
WHOLE, THOUSANDTH = 1_000, 1


# In thousandths of a unit: of the amounts a lot trades in, whole steps with or without what is over them, up to all it
# holds, the one closest to `wanted`; the smaller where two are as close.
def closest_it_trades_in(wanted, held, step, over_whole_steps):
    candidates = {0, held} if held < math.inf else {0}
    for base in {0, over_whole_steps}:
        if wanted <= base:
            candidates.add(base)
            continue
        below = base + math.floor((wanted - base) / step) * step
        candidates.update((below, below + step))
    closest = 0
    for candidate in sorted(candidates):
        if candidate <= held and abs(candidate - wanted) < abs(closest - wanted):
            closest = candidate
    return closest


# In thousandths of a unit, in steps of `step`: a sum pays what costs no more than a billionth beyond it.
def thousandths_a_sum_pays(sum_to_spend, price, step):
    if sum_to_spend <= 0.0:
        return 0
    return math.floor(sum_to_spend * (1.0 + 1e-9) * 1_000 / price / step) * step


# Market orders for weights. A weight is the part of the account's worth wanted in a security: above one where the
# rest is borrowed, below nought where it is sold short. The units wanted are the weight times the worth at the price
# the strategy is shown, less the units it has, those sold short counting below nought, and less what its own waiting
# orders still have on their way; the order is for the amount closest to that the security trades in. Nothing is
# carried from one decision to the next, and nothing is cancelled. Too many units are closed from the security's lots
# on that side, `lots_closed_first`. A lot is opened only once every lot on the other side is closed whole: in whole
# units unless `fractions`, in the order the weights are given, each for no more than the account's own money still
# carries at the prices shown. A weight of nought closes every lot whole; a security with no price shown gets nothing
# else, since its units cannot be sized.
@dataclass(frozen=True)
class MarketOrdersForWeights:
    lots_closed_first: str = OLDEST
    fractions: bool = False

    def __post_init__(self):
        if self.lots_closed_first not in (OLDEST, NEWEST):
            raise ValueError(f"lots are closed {OLDEST} or {NEWEST} first, not {self.lots_closed_first!r}")

    def orders_for(self, weights, account):
        waiting = account.orders_waiting
        closed_by_an_order_waiting = {order.lot for order in waiting if order.lot is not None}
        carried = account.what_it_carries
        for_a_purchase, for_a_short_sale = carried.part_for_a_purchase, carried.part_for_a_short_sale
        # Opening a lot ties up the part of its sum that must be the account's own money; closing one frees as much.
        not_tied_up = carried.not_tied_up + own_money_freed_by_orders_waiting(waiting, account, carried)
        closes, to_open = [], []
        for security, weight in weights.items():
            if not -math.inf < weight < math.inf:
                raise ValueError(f"a weight is a number: {security} is given {weight}")
            if weight == 0.0:
                closes.extend([Order(lot=lot.lot, every_unit=True) for lot in self.lots_to_close_from(account, security, closed_by_an_order_waiting)])
                continue
            price = account.prices.get(security)
            if price is None:
                continue
            worth, units = account.worth, account.units.get(security, 0.0)
            wanted = weight * worth / price - units - units_on_their_way(waiting, security, price, account)
            if wanted == 0.0:
                continue
            # Its lots are read only where one may be closed: more units buy back a lot only where the security is
            # short on the whole.
            closed, none_is_left_on_the_other_side = 0, True
            if wanted < 0.0 or units < 0.0:
                its_lots = self.lots_to_close_from(account, security, closed_by_an_order_waiting)
                orders, closed, none_is_left_on_the_other_side = closes_of(its_lots, abs(wanted) * 1_000, wanted > 0.0)
                closes.extend(orders)
                not_tied_up += (for_a_short_sale if wanted > 0.0 else for_a_purchase) * (closed / 1_000 * price)
            left = abs(wanted) * 1_000 - closed
            if left > 0.0 and none_is_left_on_the_other_side:
                to_open.append((security, left, wanted > 0.0, price))
        step, opened = THOUSANDTH if self.fractions else WHOLE, []
        for security, wanted, buying, price in to_open:
            part = for_a_purchase if buying else for_a_short_sale
            most = most_it_opens(not_tied_up, part) if buying or carried.it_may_sell_short else 0.0
            thousandths = min(closest_it_trades_in(wanted, math.inf, step, 0), thousandths_a_sum_pays(most, price, step))
            if thousandths > 0:
                opened.append(Order(security=security, units=(thousandths if buying else -thousandths) / 1_000, fractions=self.fractions))
                not_tied_up -= part * (thousandths / 1_000 * price)
        return [*closes, *opened]

    # The lots of `security` no waiting order closes already, in the order they are closed in.
    def lots_to_close_from(self, account, security, closed_by_an_order_waiting):
        its_lots = [lot for lot in account.lots_of(security) if lot.lot not in closed_by_an_order_waiting]
        if self.lots_closed_first == NEWEST:
            its_lots.reverse()
        return its_lots


# The units of the lot a waiting order closes, below nought where it is sold short, nought where that lot is not held.
def units_of_the_lot_it_closes(order, account):
    for lot in account.lots_of(order.security):
        if lot.lot == order.lot:
            return lot.units
    return 0.0


# What the strategy's waiting orders of `security` will add to what it holds, at `price`: above nought to buy, below
# to sell.
def units_on_their_way(waiting, security, price, account):
    total = 0.0
    for order in waiting:
        if order.security != security:
            continue
        if order.money is not None:
            total += order.money / price
        elif order.every_unit:
            total -= units_of_the_lot_it_closes(order, account)
        else:
            total += order.units
    return total


# What the strategy's waiting orders will free of the account's own money, less what they will tie up, at the prices
# shown. An order in units of a security with no price shown is left out.
def own_money_freed_by_orders_waiting(waiting, account, carried):
    total = 0.0
    for order in waiting:
        if order.money is not None:
            bought = order.money
        else:
            price = account.prices.get(order.security)
            if price is None:
                continue
            bought = (-units_of_the_lot_it_closes(order, account) if order.every_unit else order.units) * price
        opens = order.lot is None
        if bought > 0.0:
            total += (-carried.part_for_a_purchase if opens else carried.part_for_a_short_sale) * bought
        else:
            total += (carried.part_for_a_short_sale if opens else -carried.part_for_a_purchase) * bought
    return total


# The closes nearest to `wanted` thousandths of a unit, from each lot in turn of those sold short, or of those held;
# what they close, in thousandths; and whether every such lot was closed whole with less than `wanted` closed.
def closes_of(lots, wanted, sold_short):
    orders, closed = [], 0
    for lot in lots:
        if (lot.units < 0.0) != sold_short:
            continue
        size = abs(round(lot.units * 1_000))
        amount = closest_it_trades_in(wanted - closed, size, round(lot.step * 1_000), round(lot.over_whole_steps * 1_000))
        if amount == 0:
            return orders, closed, False
        orders.append(Order(lot=lot.lot, every_unit=True) if amount == size else Order(lot=lot.lot, units=(amount if sold_short else -amount) / 1_000))
        closed += amount
        if amount < size or closed >= wanted:
            return orders, closed, False
    return orders, closed, True

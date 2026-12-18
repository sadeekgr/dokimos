# An experiment, not the product. Stage 3 written afresh, part 2: the broker's list of waiting orders.
#
# An order is on the list from the moment the strategy states it until it ends, and it ends in exactly one outcome,
# written once: `ended` refuses a second ending. The list knows nothing of prices or of the clock.
#
# How the list is kept is built in two ways, which must give the same orders in the same order:
#   OrdersInOneList     every order in one list, gone through whole at each check
#   OrdersBySecurity    one list for each security, so that a check looks only at the securities that have a new price
from dataclasses import dataclass

NEVER = 1 << 62


# An order as a strategy states it. Units above nought buy, below nought sell. A limit or a stop states its price.
# `money` in place of units states a sum to spend (above nought) or to raise. `share` makes it a weight: the part of the
# account's worth wanted in the security. A purchase may state a stop-loss and a take-profit: prices at which what it
# bought is sold again.
@dataclass(frozen=True)
class Order:
    number: int
    security: int
    units: float = 0.0
    kind: str = "market"
    price: float = None
    money: float = None
    share: float = None
    stop_loss: float = None
    take_profit: float = None


# An order as the broker holds it.
#   remaining, money_left  what it still has to trade: units, or a sum of money
#   every_unit             it sells whatever is held as it fills (a weight of nought)
#   not_before, opens_from its first price points, worked out once as it arrives: no bar that starts before `not_before`
#                          can fill it, and it can have the first price of a bar that starts at `opens_from` or later
#   no_bar_from            no bar that starts at this moment or later can fill it: set by a cancel
#   asked                  how many questions the strategy had been asked as it was decided: a fill must never come at
#                          a price shown at or before that question
@dataclass
class Waiting:
    place: int
    order: Order
    decided_at: int
    received_at: int
    asked: int
    remaining: float = 0.0
    money_left: float = None
    every_unit: bool = False
    level: float = None
    arrived: bool = True
    not_before: int = None
    opens_from: int = None
    no_bar_from: int = NEVER
    traded: float = 0.0
    exit_of: int = None
    other_exit: object = None
    lot: object = None
    done: bool = False

    def buys(self):
        if self.every_unit:
            return False
        return self.money_left > 0.0 if self.money_left is not None else self.remaining > 0.0


class EndedTwice(Exception):
    pass


def place_of(waiting):
    return waiting.place


class OrdersInOneList:
    def __init__(self, securities):
        self.waiting, self.placed, self.outcome_of_each_place, self.number_of_each_place = [], 0, {}, {}

    def added(self, order, decided_at, received_at, asked, **what):
        self.placed += 1
        self.number_of_each_place[self.placed] = (order.number, what.get("exit_of") is not None)
        waiting = Waiting(self.placed, order, decided_at, received_at, asked, level=order.price, **what)
        self.keep(waiting)
        return waiting

    def keep(self, waiting):
        self.waiting.append(waiting)

    # An order ends, in one outcome. Where two things end an order at one instant, the first stands: `already` says
    # that the caller knows it may have ended, as an exit whose other exit has just filled.
    def ended(self, waiting, outcome, it_may_have_ended=False):
        if waiting.done:
            if not it_may_have_ended:
                raise EndedTwice(f"order {waiting.order.number} ended as '{self.outcome_of_each_place[waiting.place]}' and then as '{outcome}'")
            return
        waiting.done = True
        self.outcome_of_each_place[waiting.place] = outcome

    # The orders of some securities, in the order they were placed. A new list each time: orders are added while it is
    # gone through.
    def placed_in(self, securities):
        return [waiting for waiting in self.waiting if waiting.order.security in securities]

    def of(self, security):
        return [waiting for waiting in self.waiting if waiting.order.security == security]

    def every(self):
        return list(self.waiting)

    def numbered(self, number):
        return [waiting for waiting in self.waiting if waiting.order.number == number]

    # Once an instant is over, the orders that ended in it leave the list.
    def without_those_that_ended(self):
        self.waiting = [waiting for waiting in self.waiting if not waiting.done]


class OrdersBySecurity(OrdersInOneList):
    def __init__(self, securities):
        super().__init__(securities)
        self.of_each_security, self.of_each_number, self.with_one_that_ended = [[] for _ in range(securities)], {}, set()

    def keep(self, waiting):
        self.of_each_security[waiting.order.security].append(waiting)
        self.of_each_number.setdefault(waiting.order.number, []).append(waiting)

    def ended(self, waiting, outcome, it_may_have_ended=False):
        super().ended(waiting, outcome, it_may_have_ended)
        self.with_one_that_ended.add(waiting.order.security)

    def placed_in(self, securities):
        if len(securities) == 1:
            for security in securities:
                return list(self.of_each_security[security])
        together = []
        for security in securities:
            together.extend(self.of_each_security[security])
        together.sort(key=place_of)
        return together

    def of(self, security):
        return list(self.of_each_security[security])

    def every(self):
        return self.placed_in(range(len(self.of_each_security)))

    def numbered(self, number):
        return [waiting for waiting in self.of_each_number.get(number, ()) if not waiting.done]

    def without_those_that_ended(self):
        for security in self.with_one_that_ended:
            for waiting in self.of_each_security[security]:
                if waiting.done and waiting.order.number in self.of_each_number:
                    still = [other for other in self.of_each_number[waiting.order.number] if not other.done]
                    if still:
                        self.of_each_number[waiting.order.number] = still
                    else:
                        del self.of_each_number[waiting.order.number]
            self.of_each_security[security] = [waiting for waiting in self.of_each_security[security] if not waiting.done]
        self.with_one_that_ended = set()

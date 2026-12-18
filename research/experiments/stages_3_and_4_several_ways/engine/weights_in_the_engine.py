# An experiment, not the product. A broker that takes a weight as if it were an order, as today's product does.
#
# It is not how the engine is to be built: a strategy turns what it wants to hold into orders itself (PLAN D28, and
# your word of 2026-12-02). It is kept for two things only: to set this engine beside the reference, whose cases state
# weights, and beside today's product, whose engine sizes them. The rule is the product's (PLAN §22.3, rule 6), with
# what the engine cannot know taken out: an earlier weight order is cancelled unless it may still fill as far as is
# known.
from broker import Broker


class BrokerThatTakesWeights(Broker):
    # A weight becomes a market order stated in money: the part wanted of the account's worth, less what is held in the
    # security, less what earlier weight orders of it still have on their way. A weight of nought sells every unit.
    def weight_placed(self, order, decided_at, received_at):
        on_its_way, buys_on_its_way, sells_every_unit_on_its_way = 0.0, False, False
        for earlier in self.orders.of(order.security):
            if earlier.done or earlier.order.share is None:
                continue
            if self.known.a_bar_from_before_may_still_come(order.security, received_at):
                if earlier.every_unit:
                    on_its_way -= self.held_in(order.security)
                    sells_every_unit_on_its_way = True
                else:
                    on_its_way += earlier.money_left
                    buys_on_its_way = buys_on_its_way or earlier.money_left > 0.0
                continue
            earlier.no_bar_from = min(earlier.no_bar_from, received_at)
            self.orders.ended(earlier, "replaced by a weight stated again" + (" after trading in part" if earlier.traded else ""))
        if order.share == 0.0:
            if buys_on_its_way or (self.account.units[order.security] > 0.0 and not sells_every_unit_on_its_way):
                self.placed(order, decided_at, received_at, every_unit=True)
            return
        placed = self.placed(order, decided_at, received_at)
        held_in_the_others = 0.0
        for security in range(len(self.account.units)):
            if security != order.security:
                held_in_the_others += self.held_in(security)
        # Written as the product writes it, so that a weight of one spends the cash to the cent.
        placed.money_left = order.share * (self.account.cash + held_in_the_others) - (1.0 - order.share) * self.held_in(order.security) - on_its_way
        if placed.money_left == 0.0:
            self.orders.ended(placed, "nothing to trade")

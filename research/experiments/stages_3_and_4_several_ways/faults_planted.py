# An experiment, not the product. Faults planted on purpose in the engine written afresh, one part at a time.
#
# Each is a part with one thing wrong, put in the place of the sound part. They are of two kinds:
#   - something is used before it is known: the kind of fault this whole redesign is about;
#   - a rule is broken, with nothing used early: the engine is honest about time and still trades wrongly.
# Several are faults this project has really had (the plan of changes, 0.2). `kinds_of_tests.py` sets every kind of
# test against every one of them, to see which kind of test is needed for which kind of fault.
from dataclasses import replace

from builds import Build

from weights_in_the_engine import BrokerThatTakesWeights  # noqa: E402
from held_bars import FIRST_PRICE, BarsPutInOrderBeforeTheRun  # noqa: E402
from waiting_orders import OrdersBySecurity  # noqa: E402


# ---- something is used before it is known ----------------------------------------------------------------------

# What today's engine takes for granted: a bar's first price is known the moment the bar starts.
class FirstPriceTakenAsKnownAsItsBarStarts(BarsPutInOrderBeforeTheRun):
    def __init__(self, bars_of_each_security, table_clock, valued_on=None):
        super().__init__([[replace(bar, first_price_known_at=bar.start, other_prices_known_at=bar.end) for bar in bars] for bars in bars_of_each_security], table_clock, valued_on)


# The fault found in the second model on 2026-12-02: a stretch with no bar is taken as known to be empty at once, so a
# later bar takes effect while an earlier one may still be published.
class StretchesKnownToBeEmptyAtOnce:
    def __init__(self, table_clock):
        self.of = table_clock

    def first_stretch(self):
        return self.of.first_stretch()

    def at_or_after(self, moment):
        return self.of.at_or_after(moment)

    def inside(self, moment):
        return self.of.inside(moment)

    def latest_before(self, moment):
        return self.of.latest_before(moment)

    def before(self, start):
        return self.of.before(start)

    def after(self, start):
        return self.of.after(start)

    def known_empty_from(self, start):
        return start


class EmptyStretchTakenAsKnownAtOnce(BarsPutInOrderBeforeTheRun):
    def __init__(self, bars_of_each_security, table_clock, valued_on=None):
        super().__init__(bars_of_each_security, StretchesKnownToBeEmptyAtOnce(table_clock), valued_on)


# An order can fill at a price its decision was shown: its first price points are set a stretch too early, and the
# prices of the instant are checked once more after the strategy has answered.
class OrderCanHaveWhatItsDecisionWasShown(BrokerThatTakesWeights):
    of_this_instant = ()

    def check(self, points, valued=()):
        self.of_this_instant = list(points)
        super().check(points, valued)

    def note_its_first_price_points(self, waiting):
        super().note_its_first_price_points(waiting)
        if waiting.decided_at == self.known.now() and waiting.exit_of is None:
            earlier = self.known.table_clock().latest_before(waiting.received_at)
            if earlier is not None:
                waiting.not_before = waiting.opens_from = earlier

    def take(self, decided, instant):
        super().take(decided, instant)
        BrokerThatTakesWeights.check(self, self.of_this_instant)


# A part reaches around what it was handed: a holding is valued at the last price of a bar of which only the first
# price is known. In Python nothing stops it; in Rust the part would not hold the bars at all.
class HoldingValuedAtAPriceNotKnownYet(BrokerThatTakesWeights):
    def check(self, points, valued=()):
        super().check(points, valued)
        for point in points:
            if point.kind == FIRST_PRICE:
                self.last_closes[point.security] = self.known._held._bars[point.security][point.bar_number].close


# A fill is written at the moment its bar starts, as today's engine writes it, though it was made when its price
# became known.
class FillWrittenAtItsBarSStart(BrokerThatTakesWeights):
    def record(self, waiting, units, price, point):
        super().record(waiting, units, price, point)
        early = replace(self.fills[-1], moment=self.known.bar(point.security, point.bar_number).start)
        self.fills[-1], self.not_yet_shown[-1] = early, early


# ---- a rule is broken, with nothing used early -----------------------------------------------------------------

class OnePassOnly(BrokerThatTakesWeights):
    again_until_nothing_trades = False


class PurchasesBeforeSales(BrokerThatTakesWeights):
    sides_in_turn = ("purchases", "sales")


class RestOfAPurchaseDropped(BrokerThatTakesWeights):
    def __init__(self, known, orders, account, settings):
        super().__init__(known, orders, account, replace(settings, when_cash_is_short="the rest is dropped"))


# A cancel acts from the moment it was decided, not from the moment it reaches the broker.
class CancelActsAsItIsDecided(BrokerThatTakesWeights):
    def take(self, decided, instant):
        for number in decided.cancelled:
            for each in self.orders.numbered(number):
                if not each.done:
                    each.no_bar_from = min(each.no_bar_from, instant)
        super().take(decided, instant)


# Where one of a purchase's two exits fills, the other is left waiting.
class OtherExitLeftWaiting(BrokerThatTakesWeights):
    def place_its_exits(self, waiting, units):
        super().place_its_exits(waiting, units)
        for each in self.orders.of(waiting.order.security):
            if each.exit_of == waiting.order.number:
                each.other_exit = None


class DividendPaidTwice(BrokerThatTakesWeights):
    def cash_is_paid(self, security, cash_for_each_unit):
        super().cash_is_paid(security, cash_for_each_unit)
        self.account.paid(self.account.units[security] * cash_for_each_unit)


# A limit counts as reached where the bar only touches it: the penetration is left out.
class LimitFilledWhereOnlyTouched(BrokerThatTakesWeights):
    def __init__(self, known, orders, account, settings):
        super().__init__(known, orders, account, replace(settings, penetration=0.0))


# The orders kept by security, and gone through security by security: the order they were placed in is lost. It is the
# slip the second way of keeping orders invites.
class OrdersGoneThroughBySecurity(OrdersBySecurity):
    def placed_in(self, securities):
        together = []
        for security in sorted(securities):
            together.extend(self.of_each_security[security])
        return together


USED_EARLY, RULE_BROKEN = "used before it is known", "a rule broken"

PLANTED = (
    (USED_EARLY, "a first price taken as known as its bar starts", Build("", bars_held=FirstPriceTakenAsKnownAsItsBarStarts, broker=BrokerThatTakesWeights)),
    (USED_EARLY, "an empty stretch taken as known to be empty at once", Build("", bars_held=EmptyStretchTakenAsKnownAtOnce, broker=BrokerThatTakesWeights)),
    (USED_EARLY, "an order can fill at a price its decision was shown", Build("", broker=OrderCanHaveWhatItsDecisionWasShown)),
    (USED_EARLY, "a holding valued at a price not known yet", Build("", broker=HoldingValuedAtAPriceNotKnownYet)),
    (USED_EARLY, "a fill written at the moment its bar starts", Build("", broker=FillWrittenAtItsBarSStart)),
    (RULE_BROKEN, "the checks of an instant made once, not until nothing trades", Build("", broker=OnePassOnly)),
    (RULE_BROKEN, "purchases checked before sales", Build("", broker=PurchasesBeforeSales)),
    (RULE_BROKEN, "the rest of a purchase dropped where it should wait", Build("", broker=RestOfAPurchaseDropped)),
    (RULE_BROKEN, "a cancel acts from when it was decided, not from when it arrives", Build("", broker=CancelActsAsItIsDecided)),
    (RULE_BROKEN, "the other exit left waiting when one fills", Build("", broker=OtherExitLeftWaiting)),
    (RULE_BROKEN, "a dividend paid twice", Build("", broker=DividendPaidTwice)),
    (RULE_BROKEN, "a limit filled where the bar only touches it", Build("", broker=LimitFilledWhereOnlyTouched)),
    (RULE_BROKEN, "orders gone through security by security, not as they were placed", Build("", orders_kept=OrdersGoneThroughBySecurity, broker=BrokerThatTakesWeights)),
)

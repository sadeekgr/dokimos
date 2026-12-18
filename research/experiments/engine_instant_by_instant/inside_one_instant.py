# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_instant_by_instant/inside_one_instant.py [cases]
#
# Your questions of 2026-12-03 about what happens inside one instant, once the strategy has answered.
#
# 1. Can an order decided at an instant fill "in that same instant"? The only prices there are at that instant are the
#    ones that became known at it, and the strategy has just been shown them. Three engines are run on the real set, on
#    a strategy that reacts to the day it has just been shown: each day at 16:15 it puts the account, in equal parts,
#    into the five securities of thirty that rose most from their first price to their last that day.
#      right:    an order goes to the next price made after it was decided: the next day's first price;
#      wrong:    a new order is filled at once at the last price it has just been shown, that day's last;
#      absurd:   a new order is filled at once at the first price of the day it has just been shown.
#    And the same three with the five that fell most. Every fill is also checked: did it come at a price that had been
#    shown before its order was decided?
# 2. Should the strategy be asked again inside the instant, after what it ordered has filled? It can only matter on a
#    table whose first price is known the very moment its bar starts. There the strategy is asked, its order fills at
#    that first price, it is asked again, and the order it then sends is checked once more against the same price.
# 3. When can the cash of a sale pay for a purchase? Four ways, on the cases drawn with the cash short and on the real
#    set with the fully invested strategy of on_the_real_set.py.
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from on_the_real_set import CASH, EqualWeights, as_today_s_engine_takes_it, daily_bars_of, minute_bars_of, moment_on, securities_with_every_day_and_no_split  # noqa: E402
from scenarios_drawn_by_chance import MINUTE, scenario_drawn, stretches_of  # noqa: E402
from the_test_engine import FIRST_PRICE, WHOLE_BAR, Decided, Design, Order, Run, Thing  # noqa: E402

WAYS_A_SALE_S_CASH_CAN_BE_SPENT = ("at once", "from a later place in the bars", "from a later bar", "from the next instant")


class Recorded:
    def __init__(self, at_each_moment):
        self.at_each_moment = at_each_moment

    def __call__(self, shown):
        return self.at_each_moment.get(shown.now, Decided())


# ---- 1. an order filled at a price it has just been shown ----------------------------------------------------------

# The account in equal parts in the five securities that moved most on the last day shown, up or down. It reads the
# bars a decision can know: those whose last price is known by the moment it is asked.
class FollowsTheDayItWasShown:
    def __init__(self, bars_of_each, the_five_that, days):
        self.bars_of_each, self.the_five_that, self.number = bars_of_each, the_five_that, 0
        self.day_of_each_moment = {moment_on(day, 16, 15): place for place, day in enumerate(days)}

    def __call__(self, shown):
        day, moved = self.day_of_each_moment[shown.now], []
        for security, bars in enumerate(self.bars_of_each):
            bar = bars[day]
            if bar.other_prices_known_at <= shown.now:
                moved.append(((bar.close - bar.open) / bar.open, security))
        moved.sort(reverse=self.the_five_that == "rose most")
        chosen = {security for move, security in moved[:5]}
        orders = []
        for security in range(len(self.bars_of_each)):
            self.number += 1
            orders.append(Order(self.number, security, share=0.2 if security in chosen else 0.0))
        return Decided(tuple(orders))


# An engine with one mistake planted: an order just placed is checked at once against the last bar already known of its
# security, as if the broker had had it before that bar's last price, or before its first.
class FillsAtAPriceAlreadyShown(Run):
    def ask(self, set_for, instant):
        before = len(self.waiting)
        Run.ask(self, set_for, instant)
        new = [waiting for waiting in self.waiting[before:] if not waiting.done]
        things = []
        for security in sorted({waiting.order.security for waiting in new}):
            number = self.last_bar_known_whole(security)
            if number is None:
                continue
            bar = self.gate.bar(security, number)
            things.append(Thing(bar.start, FIRST_PRICE, security, number) if self.at_its == "first price" else Thing(bar.end, WHOLE_BAR, security, number))
            for waiting in new:
                if waiting.order.security == security:
                    waiting.received_at = bar.start if self.at_its == "first price" else bar.start + 1
        if things:
            self.settle(things)
        for waiting in new:
            waiting.received_at = instant
            waiting.used_up.clear()

    def last_bar_known_whole(self, security):
        known = None
        for number in range(self.bars_handed[security]):
            if self.gate.bar(security, number).close == self.gate.bar(security, number).close:
                known = number
            else:
                break
        return known


def an_order_filled_at_what_it_was_shown():
    securities, days_in_all = securities_with_every_day_and_no_split(30)
    bars_of_each, days = daily_bars_of(securities)
    asked_at = [moment_on(day, 16, 15) for day in days[:-1]]
    print(f"1. On the real set: {len(securities)} securities, {days_in_all:,} days, 1,000,000 to start. Each day at 16:15 the account goes, in equal parts, into five securities chosen by the day just shown.")
    print(f"   {'':66} {'worth at the end':>18} {'fills at a price already shown':>32}")
    for the_five_that in ("rose most", "fell most"):
        for name, at_its in (("right: filled at the next day's first price", None), ("wrong: filled at once at the last price just shown", "last price"), ("absurd: filled at once at the first price of the day just shown", "first price")):
            strategy = FollowsTheDayItWasShown(bars_of_each, the_five_that, days)
            if at_its is None:
                run = Run(bars_of_each, Design(units="fractional"), CASH, strategy, asked_at)
            else:
                run = FillsAtAPriceAlreadyShown(bars_of_each, Design(units="fractional"), CASH, strategy, asked_at)
                run.at_its, run.bars_handed = at_its, [len(bars) for bars in bars_of_each]
            run.replayed()
            worth = run.cash + sum(units * price for units, price in zip(run.units, run.last_prices) if units)
            print(f"   the five that {the_five_that}; {name + ':':52} {worth:>18,.0f} {run.fills_at_a_price_already_shown:>14,} of {len(run.fills):,}")


# ---- 2. the strategy asked again inside the instant ----------------------------------------------------------------

# Buys one more unit of whatever it is shown it bought, once for each purchase it was first shown.
class BuysMoreOfWhatItWasShownItBought:
    def __init__(self, at_each_moment):
        self.at_each_moment, self.number, self.answered = at_each_moment, 9_000, set()

    def __call__(self, shown):
        orders = []
        if shown.now not in self.answered:
            self.answered.add(shown.now)
            orders.extend(self.at_each_moment.get(shown.now, Decided()).orders)
        for fill in shown.fills:
            if fill.units > 0 and fill.number < 9_000:
                self.number += 1
                orders.append(Order(self.number, fill.security, 1.0))
        return Decided(tuple(orders))


# An engine that asks the strategy again inside an instant, after the first prices of the bars that start at that
# instant have filled what it ordered, and then checks its new orders against those same first prices.
class AsksAgainInsideTheInstant(Run):
    def at(self, instant):
        self.gate.advance_to(instant)
        self.instants += 1
        things = self.gate.newly_known()
        opens_of_bars_that_start_now = [thing for thing in things if thing.kind == FIRST_PRICE and thing.happened_at == instant]
        self.check([thing for thing in things if not (thing.kind == FIRST_PRICE and thing.happened_at == instant)])
        self.reports_due(instant)
        asked = False
        while self.decisions_asked < len(self.moments_of_decision) and self.moments_of_decision[self.decisions_asked] <= instant:
            self.ask(self.moments_of_decision[self.decisions_asked], instant)
            self.decisions_asked += 1
            asked = True
        fills_before = len(self.fills)
        self.check(opens_of_bars_that_start_now)
        self.reports_due(instant)
        if asked and len(self.fills) > fills_before:
            self.asked_again += 1
            self.ask(instant, instant)
            for waiting in self.waiting:
                waiting.used_up.clear()
            self.check(opens_of_bars_that_start_now)
            self.reports_due(instant)
        for waiting in self.waiting:
            waiting.used_up.clear()
        self.waiting = [waiting for waiting in self.waiting if not waiting.done]


def asked_again_inside_the_instant(cases):
    print(f"2. The strategy asked again inside the instant, after its order has filled ({cases} cases for each row; it buys one more unit of whatever it is shown it bought):")
    for how_known in ("as each bar ends", "as today's engine takes it"):
        the_same, asked_again, already_shown, fills = 0, 0, 0, 0
        for seed in range(cases):
            bars_of_each, at_each_moment = scenario_drawn(seed, how_known=how_known, kinds=("market",), with_cancels=False)
            once = Run(bars_of_each, Design(), 3_000.0, BuysMoreOfWhatItWasShownItBought(at_each_moment), list(at_each_moment), stretches=stretches_of(how_known)).replayed()
            again = AsksAgainInsideTheInstant(bars_of_each, Design(), 3_000.0, BuysMoreOfWhatItWasShownItBought(at_each_moment), list(at_each_moment), stretches=stretches_of(how_known))
            again.asked_again = 0
            again.replayed()
            the_same += [(fill.moment, fill.security, fill.units, fill.price) for fill in once.fills] == [(fill.moment, fill.security, fill.units, fill.price) for fill in again.fills]
            asked_again += again.asked_again
            already_shown += again.fills_at_a_price_already_shown
            fills += len(again.fills)
        print(f"   prices known {how_known}: asked again {asked_again:,} times; the same fills as when asked once in {the_same} of {cases} cases; fills at a price already shown: {already_shown:,} of {fills:,}")


# ---- 3. when the cash of a sale can pay for a purchase -------------------------------------------------------------

def when_a_sale_s_cash_can_be_spent(cases):
    print(f"3. When the cash of a sale can pay for a purchase. {cases} cases drawn with the cash short, each price known as its minute ends, set against \"at once\":")
    for way in WAYS_A_SALE_S_CASH_CAN_BE_SPENT:
        other_trades, bought = 0, 0.0
        for seed in range(cases):
            bars_of_each, at_each_moment = scenario_drawn(seed, most_units=25)
            at_once = Run(bars_of_each, Design(), 3_000.0, Recorded(at_each_moment), list(at_each_moment), stretches=stretches_of("as each bar ends")).replayed()
            other = Run(bars_of_each, Design(a_sale_s_cash_can_be_spent=way), 3_000.0, Recorded(at_each_moment), list(at_each_moment), stretches=stretches_of("as each bar ends")).replayed()
            other_trades += sorted((fill.security, fill.units, fill.price, fill.number) for fill in at_once.fills) != sorted((fill.security, fill.units, fill.price, fill.number) for fill in other.fills)
            bought += sum(fill.units for fill in other.fills if fill.units > 0)
        print(f"      {way + ':':34} other trades in {other_trades} of {cases} cases; units bought in all: {bought:,.0f}")

    securities, days_in_all = securities_with_every_day_and_no_split(30)
    bars_of_each, days = daily_bars_of(securities)
    asked_at = [moment_on(day, 16, 15) for day in days[:-1]]
    print(f"   On the real set by the day: {len(securities)} securities, equal weights stated every fifth session, fully invested, 1,000,000 to start:")
    print(f"      {'':34} {'worth at the end':>18} {'in cash on average':>20} {'at the most':>12}")
    for way in WAYS_A_SALE_S_CASH_CAN_BE_SPENT:
        strategy = EqualWeights(len(bars_of_each), asked_at[::5])
        run = Run(bars_of_each, Design(a_sale_s_cash_can_be_spent=way), CASH, strategy, asked_at).replayed()
        worth = run.cash + sum(units * price for units, price in zip(run.units, run.last_prices) if units)
        in_cash = strategy.part_in_cash[len(strategy.part_in_cash) // 10:]
        print(f"      {way + ':':34} {worth:>18,.2f} {100 * sum(in_cash) / len(in_cash):>18.3f} % {100 * max(in_cash):>10.2f} %")
    few = securities[:5]
    bars_of_each, days = minute_bars_of(few, "2022-05")
    asked_at = []
    for day in days:
        asked_at.extend(moment_on(day, 9, 30) + half_hour * 30 * MINUTE for half_hour in range(13))
    first = min(bars[0].start for bars in bars_of_each)
    print(f"   On the real set by the minute: {len(few)} securities over May 2022, equal weights stated every half hour:")
    for way in WAYS_A_SALE_S_CASH_CAN_BE_SPENT:
        strategy = EqualWeights(len(bars_of_each), asked_at)
        run = Run(bars_of_each, Design(a_sale_s_cash_can_be_spent=way), CASH, strategy, asked_at, stretches=(first, MINUTE, MINUTE)).replayed()
        worth = run.cash + sum(units * price for units, price in zip(run.units, run.last_prices) if units)
        in_cash = strategy.part_in_cash[len(strategy.part_in_cash) // 10:]
        print(f"      {way + ':':34} {worth:>18,.2f} {100 * sum(in_cash) / len(in_cash):>18.3f} % {100 * max(in_cash):>10.2f} %")


def main():
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    an_order_filled_at_what_it_was_shown()
    asked_again_inside_the_instant(cases)
    when_a_sale_s_cash_can_be_spent(cases)


if __name__ == "__main__":
    main()

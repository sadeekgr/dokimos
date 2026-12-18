# An experiment, not the product. Cases worked out by hand: each states a rule of "How a run goes, instant by instant"
# in the smallest run that shows it, with the fills it must give written down beforehand. They are worked out from the
# rules as the plan of changes words them, not from any engine's output.
#
# Times are written as minutes and seconds after ten o'clock. A bar is stated with the moments its prices become known.
from dataclasses import dataclass

import cases
from cases import EIGHT_O_CLOCK, MINUTE, SECOND

from broker import BrokerSettings, Decided  # noqa: E402
from held_bars import Bar  # noqa: E402
from run import Dividend, Split  # noqa: E402
from table_clock import StretchesOfOneLength  # noqa: E402
from waiting_orders import Order  # noqa: E402

TEN = EIGHT_O_CLOCK + 120 * MINUTE
HOUR = 60 * MINUTE


def at(minutes, seconds=0):
    return TEN + minutes * MINUTE + seconds * SECOND


# A one-minute bar that starts `minute` minutes after ten. Its prices are known as its minute ends, unless stated.
def bar(minute, opens, high, low, closes, first_known=None, others_known=None):
    return Bar(at(minute), at(minute + 1), opens, high, low, closes, at(minute + 1) if first_known is None else first_known, at(minute + 1) if others_known is None else others_known)


def flat(minute, price=100.0):
    return bar(minute, price, price, price, price)


@dataclass(frozen=True)
class ByHand:
    name: str
    rule: str
    bars_of_each: list
    table_clock: object
    cash: float
    at_each_moment: dict
    fills: tuple
    settings: object = BrokerSettings()
    splits: tuple = ()
    dividends: tuple = ()
    cash_at_the_end: float = None
    ended: dict = None


def what_cannot_be_paid_waits():
    bought = [flat(minute) for minute in range(-10, 11)]
    sold = [flat(minute) for minute in range(-10, 0)] + [flat(minute) for minute in range(4, 11)]
    return ByHand(
        "what cannot be paid waits, and a sale pays for it at once",
        "The account holds 9 units of one security and 100 of cash. At ten it sells the 9 and buys 9 of another, both at 100. The one sold has no bar until the minute from 10:04, known at 10:05. "
        "The purchase buys 1 unit at 10:01, when its first price is known; the sale is made at 10:05; the other 8 are bought at 10:05 too, with the sale's money.",
        [bought, sold], StretchesOfOneLength(at(-10), MINUTE, MINUTE), 1_000.0,
        {at(-10): Decided((Order(1, 1, 9.0),)), at(0): Decided((Order(2, 0, 9.0), Order(3, 1, -9.0)))},
        ((at(-9), 1, 9.0, 100.0, 1), (at(1), 0, 1.0, 100.0, 2), (at(5), 1, -9.0, 100.0, 3), (at(5), 0, 8.0, 100.0, 2)), cash_at_the_end=100.0,
    )


def hourly_bars():
    return [[Bar(at(0), at(60), 100.0, 104.0, 100.0, 104.0, at(1), at(60)), Bar(at(60), at(120), 105.0, 106.0, 105.0, 106.0, at(61), at(120))]]


def which_price_between_two_price_points():
    return ByHand(
        "which price an order gets, by when the broker has it",
        "Hourly bars; the hour from ten opens at 100 and ends at 104, the hour from eleven opens at 105; a first price is known a minute after its bar starts. An order the broker has before the bar "
        "starts, or as it starts, gets the first price, at 10:01 when that is known. An order sent at 10:30 gets the hour's last price, at 11:00. An order sent at 11:00 gets 105, at 11:01.",
        hourly_bars(), StretchesOfOneLength(at(0), HOUR, MINUTE), 10_000.0,
        {at(0, -10): Decided((Order(1, 0, 1.0),)), at(0): Decided((Order(2, 0, 1.0),)), at(30): Decided((Order(3, 0, 1.0),)), at(60): Decided((Order(4, 0, 1.0),))},
        ((at(1), 0, 1.0, 100.0, 1), (at(1), 0, 1.0, 100.0, 2), (at(60), 0, 1.0, 104.0, 3), (at(61), 0, 1.0, 105.0, 4)),
    )


def two_seconds_late_under_today_s_rule():
    return ByHand(
        "an order that reaches the broker two seconds into a bar gets its last price",
        "The same hourly bars; an order sent at ten is two seconds on its way. A first price goes only to an order the broker had as the bar started, so it gets the hour's last price, 104, at 11:00.",
        hourly_bars(), StretchesOfOneLength(at(0), HOUR, MINUTE), 10_000.0, {at(0): Decided((Order(1, 0, 1.0),))}, ((at(60), 0, 1.0, 104.0, 1),), settings=BrokerSettings(latency=2 * SECOND),
    )


def one_bar_with_nothing_finer():
    bars = [[Bar(at(0), at(60), 100.0, 103.0, 97.0, 102.0, at(60), at(60)), Bar(at(60), at(120), 102.2, 102.4, 101.9, 102.3, at(120), at(120))]]
    return ByHand(
        "an order the broker has by a bar's start can use the whole bar; one that comes inside it, its last price only",
        "Hourly bars with nothing finer: every price of an hour is known as the hour ends. The hour from ten opens at 100, goes down to 97 and up to 103, and ends at 102. "
        "Sent at 9:59: a market order gets 100; a purchase with a limit at 98 gets 98, since the hour went through it; a purchase with a stop at 102.50 gets 102.50. Sent at ten sharp: a market "
        "order gets 100 too. Sent at 10:01: a market order gets the hour's last price, 102; the limit at 98 and the stop at 102.50 get nothing, since the 97 and the 103 may have come before "
        "them; a limit at 102.50 gets 102, the last price. All six fills are written at eleven, those at the first price before the others. The hour from eleven reaches neither 98 nor 102.50.",
        bars, StretchesOfOneLength(at(0), HOUR, HOUR), 10_000.0,
        {
            at(-1): Decided((Order(1, 0, 1.0), Order(2, 0, 1.0, "limit", 98.0), Order(3, 0, 1.0, "stop", 102.5))),
            at(0): Decided((Order(4, 0, 1.0),)),
            at(1): Decided((Order(5, 0, 1.0), Order(6, 0, 1.0, "limit", 98.0), Order(7, 0, 1.0, "stop", 102.5), Order(8, 0, 1.0, "limit", 102.5))),
        },
        ((at(60), 0, 1.0, 100.0, 1), (at(60), 0, 1.0, 100.0, 4), (at(60), 0, 1.0, 98.0, 2), (at(60), 0, 1.0, 102.5, 3), (at(60), 0, 1.0, 102.0, 5), (at(60), 0, 1.0, 102.0, 8)),
        ended={6: "still waiting as the data ends", 7: "still waiting as the data ends"}, cash_at_the_end=10_000.0 - 604.5,
    )


def a_limit_and_a_stop():
    bars = [bar(0, 100.0, 100.2, 99.6, 99.9), bar(1, 99.8, 99.9, 99.4, 99.7), bar(2, 100.6, 100.9, 100.5, 100.8), flat(3, 100.8)]
    return ByHand(
        "a limit fills at its own price, a stop at the open that jumps over it",
        "A purchase with a limit at 99.50: the first minute's lowest price is 99.60, so nothing; the second's is 99.40, a cent or more through the limit, so it fills at 99.50 as that minute ends. "
        "A purchase with a stop at 100.50: the third minute opens at 100.60, beyond the stop, so it fills at 100.60.",
        [bars], StretchesOfOneLength(at(0), MINUTE, MINUTE), 10_000.0, {at(0): Decided((Order(1, 0, 10.0, "limit", 99.5), Order(2, 0, 10.0, "stop", 100.5)))},
        ((at(2), 0, 10.0, 99.5, 1), (at(3), 0, 10.0, 100.6, 2)),
    )


def a_stop_loss_and_a_take_profit():
    bars = [bar(0, 100.0, 100.3, 99.8, 100.1), bar(1, 100.1, 101.2, 100.0, 101.1), flat(2, 101.1)]
    return ByHand(
        "of a stop-loss and a take-profit one fills, and the other is over",
        "5 units are bought at 100, with a stop-loss at 99 and a take-profit at 101. The next minute reaches 101.20: the take-profit sells the 5 at 101, and the stop-loss ends without trading.",
        [bars], StretchesOfOneLength(at(0), MINUTE, MINUTE), 10_000.0, {at(0): Decided((Order(1, 0, 5.0, stop_loss=99.0, take_profit=101.0),))},
        ((at(1), 0, 5.0, 100.0, 1), (at(2), 0, -5.0, 101.0, 1)), ended={1: "filled", 2: "the other exit filled", 3: "filled"},
    )


def cancel_bars():
    return [[bar(0, 100.0, 100.2, 99.8, 100.0), bar(1, 100.0, 100.1, 99.4, 99.6), bar(2, 99.6, 99.7, 99.3, 99.5)]]


def a_cancel_inside_a_bar():
    return ByHand(
        "a cancel that reaches the broker inside a bar leaves that bar what it does",
        "A purchase with a limit at 99.50. The cancel reaches the broker at 10:01:30, inside the minute from 10:01, whose lowest price is 99.40. That minute still fills the order, at 99.50.",
        cancel_bars(), StretchesOfOneLength(at(0), MINUTE, MINUTE), 10_000.0, {at(0): Decided((Order(1, 0, 10.0, "limit", 99.5),)), at(1, 30): Decided((), (1,))}, ((at(2), 0, 10.0, 99.5, 1),),
    )


def a_cancel_as_a_bar_starts():
    return ByHand(
        "a cancel that reaches the broker as a bar starts ends the order before that bar",
        "The same order. The cancel reaches the broker at 10:01:00, as the minute from 10:01 starts: that minute can no longer fill it, and the order ends having traded nothing.",
        cancel_bars(), StretchesOfOneLength(at(0), MINUTE, MINUTE), 10_000.0, {at(0): Decided((Order(1, 0, 10.0, "limit", 99.5),)), at(1): Decided((), (1,))}, (), ended={1: "cancelled"},
    )


def a_weight_stated_twice():
    bars = [bar(0, 100.0, 102.0, 100.0, 102.0), flat(1, 102.0), flat(2, 102.0)]
    return ByHand(
        "a weight is a sum of money, worked out from the account as it is known",
        "10,000 of cash, units in fractions. Half the account is wanted in a security: 5,000 buys 50 units at 100. The minute ends at 102, so the holding is worth 5,100 against 5,000 of cash. "
        "Half is wanted again: 50 of money is sold, which is 50/102 of a unit at the next first price, 102.",
        [bars], StretchesOfOneLength(at(0), MINUTE, MINUTE), 10_000.0, {at(0): Decided((Order(1, 0, share=0.5),)), at(1): Decided((Order(2, 0, share=0.5),))},
        ((at(1), 0, 50.0, 100.0, 1), (at(2), 0, -50.0 / 102.0, 102.0, 2)), settings=BrokerSettings(units="fractional"),
    )


def an_order_waiting_at_a_split():
    bars = [bar(0, 100.0, 101.0, 99.8, 100.0), flat(1, 100.0)] + [flat(minute, 50.0) for minute in range(2, 6)]
    return ByHand(
        "an order that waits as its security splits is cancelled",
        "A purchase of 10 units with a limit at 99.50 waits. At 10:02 the security splits two for one, and trades at 50 from then. The order was stated in the old shares and the old prices: "
        "left as it was, it would buy 10 of the new shares at 50. It is cancelled as the split takes effect, and the strategy is told.",
        [bars], StretchesOfOneLength(at(0), MINUTE, MINUTE), 2_000.0, {at(-1): Decided((Order(1, 0, 10.0, "limit", 99.5),))}, (),
        splits=(Split(at(2), 0, 2.0),), cash_at_the_end=2_000.0, ended={1: "cancelled: its security's units changed"},
    )


def exits_at_a_split():
    bars = [flat(0, 100.0), flat(1, 100.0)] + [flat(minute, 50.0) for minute in range(2, 6)]
    return ByHand(
        "the stop-loss and the take-profit of shares held are cancelled as their security splits",
        "10 units are bought at 100, with a stop-loss at 95 and a take-profit at 110. At 10:02 the security splits two for one: 20 units are held, at 50. The stop-loss at 95 was stated in "
        "the old prices and would sell at once. Both exits are cancelled as the split takes effect; the 20 units stay.",
        [bars], StretchesOfOneLength(at(0), MINUTE, MINUTE), 10_000.0, {at(0): Decided((Order(1, 0, 10.0, stop_loss=95.0, take_profit=110.0),))}, ((at(1), 0, 10.0, 100.0, 1),),
        splits=(Split(at(2), 0, 2.0),), cash_at_the_end=9_000.0, ended={2: "cancelled: its security's units changed", 3: "cancelled: its security's units changed"},
    )


def a_dividend():
    return ByHand(
        "a dividend is paid in cash for each unit held as it takes effect",
        "10 units bought at 100. A dividend of 0.50 a unit takes effect at 10:05: the cash goes up by 5.",
        [[flat(minute) for minute in range(0, 11)]], StretchesOfOneLength(at(0), MINUTE, MINUTE), 10_000.0, {at(0): Decided((Order(1, 0, 10.0),))}, ((at(1), 0, 10.0, 100.0, 1),),
        dividends=(Dividend(at(5), 0, 0.5),), cash_at_the_end=9_005.0,
    )


def a_sale_waits_for_its_units():
    return ByHand(
        "a sale short of units waits inside the instant for a purchase of its security",
        "The account holds nothing. At ten it states a sale of 5 units and then a purchase of 5, both filled at the same first price. Sales are checked first, and this one has nothing to sell: it "
        "waits while the purchase may still trade, the purchase buys 5, and the sale then sells them.",
        [[flat(minute) for minute in range(0, 4)]], StretchesOfOneLength(at(0), MINUTE, MINUTE), 10_000.0, {at(0): Decided((Order(1, 0, -5.0), Order(2, 0, 5.0)))},
        ((at(1), 0, 5.0, 100.0, 2), (at(1), 0, -5.0, 100.0, 1)), cash_at_the_end=10_000.0,
    )


def a_bar_waits_for_an_empty_stretch():
    bars = [bar(0, 100.0, 100.0, 100.0, 100.0, at(0, 10), at(1)), bar(2, 101.0, 101.0, 101.0, 101.0, at(2, 10), at(3)), bar(3, 101.0, 101.0, 101.0, 101.0, at(3, 10), at(4))]
    return ByHand(
        "a bar takes effect only once every stretch before it holds a known bar or is known to be empty",
        "A first price is known ten seconds after its bar starts, and the table promises every price within five minutes. The minute from 10:01 has no bar. That is known only at 10:06: until "
        "then a bar of it could still be published. An order sent at 10:01:30 gets the first price of the minute from 10:02, 101, and gets it at 10:06, not at 10:02:10.",
        [bars], StretchesOfOneLength(at(0), MINUTE, 5 * MINUTE), 10_000.0, {at(1, 30): Decided((Order(1, 0, 1.0),))}, ((at(6), 0, 1.0, 101.0, 1),),
    )


def a_limit_only_touched():
    bars = [bar(0, 100.0, 100.2, 99.5, 99.9), bar(1, 99.9, 100.0, 99.49, 99.8), flat(2, 99.8)]
    return ByHand(
        "a limit that is only touched does not fill",
        "A purchase with a limit at 99.50. The first minute's lowest price is 99.50 itself: touched, not gone through by a cent, so nothing. The second's is 99.49: it fills at 99.50.",
        [bars], StretchesOfOneLength(at(0), MINUTE, MINUTE), 10_000.0, {at(0): Decided((Order(1, 0, 10.0, "limit", 99.5),))}, ((at(2), 0, 10.0, 99.5, 1),),
    )


def a_cancel_on_its_way():
    return ByHand(
        "a cancel acts from the moment it reaches the broker, not from the moment it was decided",
        "Orders and cancels are 30 seconds on their way. A cancel decided at 10:00:45 reaches the broker at 10:01:15, inside the minute from 10:01: that minute still fills the order, at 99.50. "
        "Had it acted as it was decided, the minute from 10:01 could not have filled it.",
        cancel_bars(), StretchesOfOneLength(at(0), MINUTE, MINUTE), 10_000.0, {at(-1): Decided((Order(1, 0, 10.0, "limit", 99.5),)), at(0, 45): Decided((), (1,))}, ((at(2), 0, 10.0, 99.5, 1),),
        settings=BrokerSettings(latency=30 * SECOND),
    )


def rising(minute):
    return bar(minute, 100.0, 101.0, 100.0, 101.0)


def checked_again_until_nothing_trades():
    return ByHand(
        "the checks of one price point are made again until nothing more trades",
        "500 of cash. At ten: buy 5 of one security, sell 5 of it, and buy 5 of another, all at a first price of 100. The first purchase takes the cash. The sale waits for it, then sells, and "
        "the cash is back. Only a second round can then make the last purchase, at 100. Made once only, the checks would leave it for the minute's last price, 101.",
        [[rising(0), flat(1, 101.0)], [rising(0), flat(1, 101.0)]], StretchesOfOneLength(at(0), MINUTE, MINUTE), 500.0,
        {at(0): Decided((Order(1, 0, 5.0), Order(2, 0, -5.0), Order(3, 1, 5.0)))}, ((at(1), 0, 5.0, 100.0, 1), (at(1), 0, -5.0, 100.0, 2), (at(1), 1, 5.0, 100.0, 3)), cash_at_the_end=0.0,
    )


def sales_before_purchases():
    held, other = [flat(minute) for minute in range(-5, 6)], [flat(minute) for minute in range(-5, 6)]
    return ByHand(
        "at one price point sales are checked before purchases",
        "The account holds 5 units of one security and 300 of cash. At ten it states a purchase of 6 of another, and then the sale of the 5, all at 100. The sale is made first, so the purchase "
        "is paid in one piece: 6 units. Checked first, the purchase would buy 3, and 3 more after the sale.",
        [held, other], StretchesOfOneLength(at(-5), MINUTE, MINUTE), 800.0, {at(-5): Decided((Order(1, 0, 5.0),)), at(0): Decided((Order(2, 1, 6.0), Order(3, 0, -5.0)))},
        ((at(-4), 0, 5.0, 100.0, 1), (at(1), 0, -5.0, 100.0, 3), (at(1), 1, 6.0, 100.0, 2)), cash_at_the_end=200.0,
    )


def a_cancel_too_late_leaves_the_exits():
    bars = [bar(0, 100.0, 100.2, 99.8, 100.0), bar(1, 100.0, 100.1, 99.4, 99.6), bar(2, 99.6, 100.6, 99.5, 100.5), flat(3, 100.5)]
    return ByHand(
        "a cancel that comes too late is void, and the purchase keeps its stop-loss and take-profit",
        "A purchase of 10 with a limit at 99.50, a stop-loss at 98 and a take-profit at 100.50. The cancel reaches the broker at 10:01:30, inside the minute that fills the order at 99.50. The "
        "order went through, so the cancel is void: the stop-loss and the take-profit are there. The next minute reaches 100.60, and the take-profit sells the 10 at 100.50.",
        [bars], StretchesOfOneLength(at(0), MINUTE, MINUTE), 10_000.0, {at(0): Decided((Order(1, 0, 10.0, "limit", 99.5, stop_loss=98.0, take_profit=100.5),)), at(1, 30): Decided((), (1,))},
        ((at(2), 0, 10.0, 99.5, 1), (at(3), 0, -10.0, 100.5, 1)),
    )


def a_fraction_where_units_are_whole():
    return ByHand(
        "an order for a fraction of a unit is refused where the broker trades whole units",
        "Fractions are off. An order for 9.6 units is refused as it is stated, and nothing is bought: it is not rounded down to 9.",
        [[flat(minute) for minute in range(0, 4)]], StretchesOfOneLength(at(0), MINUTE, MINUTE), 10_000.0, {at(0): Decided((Order(1, 0, 9.6),))}, (),
        ended={1: "refused: a fraction of a unit, and this broker trades whole units"}, cash_at_the_end=10_000.0,
    )


def a_fraction_in_one_piece():
    return ByHand(
        "where fractions are on, a quantity with a fraction is bought in one piece or waits; a whole number is bought unit by unit",
        "Fractions are on, 500 of cash, a price of 100. An order for 9.6 units buys nothing: the cash pays 5, and it is not handed 5. An order for 9 units, stated after it, buys 5 of them, each "
        "unit on its own. The first waits whole.",
        [[flat(minute) for minute in range(0, 3)]], StretchesOfOneLength(at(0), MINUTE, MINUTE), 500.0, {at(0): Decided((Order(1, 0, 9.6), Order(2, 0, 9.0)))},
        ((at(1), 0, 5.0, 100.0, 2),), settings=BrokerSettings(units="fractional"), cash_at_the_end=0.0,
    )


BY_HAND = (
    a_cancel_too_late_leaves_the_exits, a_fraction_where_units_are_whole, a_fraction_in_one_piece,
    what_cannot_be_paid_waits, which_price_between_two_price_points, two_seconds_late_under_today_s_rule, one_bar_with_nothing_finer, a_limit_and_a_stop,
    a_stop_loss_and_a_take_profit, a_cancel_inside_a_bar, a_cancel_as_a_bar_starts, a_weight_stated_twice, an_order_waiting_at_a_split, exits_at_a_split, a_dividend, a_sale_waits_for_its_units,
    a_bar_waits_for_an_empty_stretch, a_limit_only_touched, a_cancel_on_its_way, checked_again_until_nothing_trades, sales_before_purchases,
)


# What a build gives on one case by hand, against what was written down: none where they agree, else what differs.
def where_a_build_parts_from(by_hand, build):
    case = by_hand()
    run = build.replayed(case.bars_of_each, case.table_clock, case.cash, cases.AnswersFixedBeforehand(case.at_each_moment), list(case.at_each_moment), case.settings, case.splits, case.dividends)
    broker = run.broker
    fills = tuple((fill.moment, fill.security, fill.units, fill.price, fill.number) for fill in broker.fills)
    if len(fills) != len(case.fills):
        return f"{len(fills)} fills, and {len(case.fills)} were written down: {[(fill[0] - TEN, *fill[1:]) for fill in fills]}"
    for given, written in zip(fills, case.fills):
        if given[:2] != written[:2] or given[4] != written[4] or abs(given[2] - written[2]) > 1e-9 or abs(given[3] - written[3]) > 1e-9:
            return f"a fill {(given[0] - TEN, *given[1:])} where {(written[0] - TEN, *written[1:])} was written down (the moment in nanoseconds after ten)"
    if case.cash_at_the_end is not None and abs(broker.account.cash - case.cash_at_the_end) > 1e-6:
        return f"cash of {broker.account.cash} at the end, and {case.cash_at_the_end} was written down"
    if case.ended is not None:
        for place, ended in case.ended.items():
            if broker.orders.outcome_of_each_place.get(place) != ended:
                return f"order {place} ended as {broker.orders.outcome_of_each_place.get(place)!r}, and {ended!r} was written down"
    return None

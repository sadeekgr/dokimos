import math

import polars as pl
import pytest

from dokimos.broker.account import Portfolio
from dokimos.decision.execution.market_orders_for_weights import NEWEST, MarketOrdersForWeights, closest_it_trades_in, thousandths_a_sum_pays
from dokimos.engine.run import Order

NAMES = pl.Series("security", ["A", "B"])


# What a run says of its account, made by hand, and each question it is asked, in `asked`. Lots, each (lot, security's
# place, units, step, units over whole steps), with no closing orders; orders waiting, each (order, security's place,
# money, units, every unit, lot), at the market. Its broker requires `part_required` of what is held to be the
# account's own money: all of it, where it lends nothing. It sells short where `part_of_a_short` is given: that part
# of what is short must be the account's own money.
class RunMadeByHand:
    def __init__(self, cash, prices, lots, waiting, receivable, part_required, part_of_a_short):
        self.its_cash, self.its_prices, self.its_lots, self.waiting, self.owed, self.asked = cash, prices, sorted(lots), waiting, receivable, []
        self.part_required, self.part_of_a_short = part_required, part_of_a_short

    def times_moved_on(self):
        return 0

    def cash(self):
        self.asked.append("cash")
        return self.its_cash

    def receivable(self):
        self.asked.append("receivable")
        return self.owed

    def what_it_carries(self):
        self.asked.append("required and room")
        worth_of_each = [units * self.its_prices[place] for lot, place, units, step, over in self.its_lots if self.its_prices[place] is not None]
        held, short = sum(worth for worth in worth_of_each if worth > 0.0), -sum(worth for worth in worth_of_each if worth < 0.0)
        part_of_a_short = 1.0 if self.part_of_a_short is None else self.part_of_a_short
        not_tied_up = self.its_cash + held * (1.0 - self.part_required) - short * (1.0 + part_of_a_short)
        return self.part_required * held + part_of_a_short * short, not_tied_up, self.part_required, part_of_a_short, self.part_of_a_short is not None

    def prices(self):
        self.asked.append("prices")
        return list(self.its_prices)

    def holdings(self):
        self.asked.append("holdings")
        thousandths = {}
        for lot, place, units, step, over in self.its_lots:
            thousandths[place] = thousandths.get(place, 0) + round(units * 1_000)
        return [(place, thousandths[place] / 1_000, self.its_prices[place]) for place in sorted(thousandths)]

    def as_columns(self, lots):
        lot, place, units, step, over = [list(column) for column in zip(*lots)] if lots else [[], [], [], [], []]
        return {"lot": lot, "security": place, "units": units, "step": step, "over_whole_steps": over, "stop_loss": [None] * len(lot), "take_profit": [None] * len(lot)}

    def lots(self):
        self.asked.append("lots")
        return self.as_columns(self.its_lots)

    def lots_of(self, security):
        self.asked.append(("lots of", security))
        return self.as_columns([lot for lot in self.its_lots if lot[1] == security])

    def orders(self):
        self.asked.append("orders")
        order, place, money, units, every_unit, lot = [list(column) for column in zip(*self.waiting)] if self.waiting else [[], [], [], [], [], []]
        return {
            "order": order, "decided_at": [0] * len(order), "security": place, "kind": ["market"] * len(order), "price": [None] * len(order), "money": money, "units": units,
            "every_unit": every_unit, "lot": lot, "at_the_broker": [True] * len(order),
        }


def account(cash, prices, lots=(), waiting=(), receivable=0.0, part_required=1.0, part_of_a_short=None):
    return Portfolio(RunMadeByHand(cash, prices, lots, waiting, receivable, part_required, part_of_a_short), NAMES)


A, B = 0, 1
WHOLE, THOUSANDTH = 1.0, 0.001
IN_WHOLE_UNITS, IN_FRACTIONS = MarketOrdersForWeights(), MarketOrdersForWeights(fractions=True)


# The units wanted are the weight of the account's worth at the price shown, less what is held; the order buys the
# closest amount the security trades in, the smaller where two are as close.
def test_a_weight_buys_the_units_closest_to_it():
    nothing_held = account(1000.0, [100.0, 50.0])
    assert IN_WHOLE_UNITS.orders_for({"A": 1.0}, nothing_held) == [Order(security="A", units=10.0)]
    two_point_one_buys_two_and_two_point_six_three = [IN_WHOLE_UNITS.orders_for({"A": weight}, nothing_held) for weight in (0.21, 0.26, 0.25)]
    assert two_point_one_buys_two_and_two_point_six_three == [[Order(security="A", units=2.0)], [Order(security="A", units=3.0)], [Order(security="A", units=2.0)]]
    # 500 / 30 = 16.667: 17 whole units, or 16.667 in fractions.
    at_thirty = account(1000.0, [30.0, 50.0])
    assert IN_WHOLE_UNITS.orders_for({"A": 0.5}, at_thirty) == [Order(security="A", units=17.0)]
    assert IN_FRACTIONS.orders_for({"A": 0.5}, at_thirty) == [Order(security="A", units=16.667, fractions=True)]
    # 0.6 * 1,000 / 100 - 4
    some_held = account(600.0, [100.0, 50.0], lots=[(1, A, 4.0, WHOLE, 0.0)])
    assert IN_WHOLE_UNITS.orders_for({"A": 0.6}, some_held) == [Order(security="A", units=2.0)]
    wanting_what_it_holds_is_no_order = IN_WHOLE_UNITS.orders_for({"A": 1.0}, account(0.0, [100.0, 50.0], lots=[(1, A, 10.0, WHOLE, 0.0)]))
    wanting_nothing_of_what_it_does_not_hold_is_no_order = IN_WHOLE_UNITS.orders_for({"A": 0.0}, nothing_held)
    assert wanting_what_it_holds_is_no_order == [] and wanting_nothing_of_what_it_does_not_hold_is_no_order == []
    # 0.29 of cash beside 27.048 units at 369.71: 0.00078 of a unit more wanted, closest to a thousandth, which costs
    # 0.37: nothing is ordered, now or at any decision after.
    cents_a_thousandth_cannot_buy = account(0.29, [369.71, 50.0], lots=[(1, A, 27.048, THOUSANDTH, 0.0)])
    assert IN_FRACTIONS.orders_for({"A": 1.0}, cents_a_thousandth_cannot_buy) == []


# Purchases spend no more than the cash at the prices shown, in the order the weights are given.
def test_purchases_take_no_more_than_the_cash_pays():
    # Worth 200 + 100 owed + 10 * 70 = 1,000: 5 units of A wanted, of which the 200 of cash pays 2.
    owed_and_held_in_another = account(200.0, [100.0, 70.0], lots=[(1, B, 10.0, WHOLE, 0.0)], receivable=100.0)
    assert IN_WHOLE_UNITS.orders_for({"A": 0.5}, owed_and_held_in_another) == [Order(security="A", units=2.0)]
    # 5.6 of A rounds to 6, for 600; 8.8 of B rounds to 9, but the 400 left pays 8.
    nothing_held = account(1000.0, [100.0, 50.0])
    assert IN_WHOLE_UNITS.orders_for({"A": 0.56, "B": 0.44}, nothing_held) == [Order(security="A", units=6.0), Order(security="B", units=8.0)]
    assert IN_WHOLE_UNITS.orders_for({"B": 0.44, "A": 0.56}, nothing_held) == [Order(security="B", units=9.0), Order(security="A", units=5.0)]
    # Half of 1,000 out of A pays for 10 of B.
    closes_pay_for_purchases = account(0.0, [100.0, 50.0], lots=[(1, A, 10.0, WHOLE, 0.0)])
    assert IN_WHOLE_UNITS.orders_for({"A": 0.5, "B": 0.5}, closes_pay_for_purchases) == [Order(lot=1, units=-5.0), Order(security="B", units=10.0)]


# The broker lends half of what is held. 1,000 of cash and nothing held may spend 2,000: a weight of two buys 20 units
# of A at 100. Then, a loan of 1,000 against those 20 units. Shown at 110 they are worth 2,200 and the account 1,200:
# twice that is 2,400, so 1.818 units more are wanted, and the room is 200, which pays 1.818 units, or one whole unit
# and not the two closest to 1.818. Shown at 90 the account is worth 800, twice that is 1,600, and 2.222 units too many
# are held: 2 are closed. With no cash and 1,000 held of B, a weight of three in A wants 30 units, and the room of 1,000
# pays 10.
def test_at_a_broker_that_lends_a_weight_above_one_borrows_and_purchases_take_no_more_than_the_room_left():
    assert IN_WHOLE_UNITS.orders_for({"A": 2.0}, account(1000.0, [100.0, 50.0], part_required=0.5)) == [Order(security="A", units=20.0)]
    twenty_units_on_a_loan = {"lots": [(1, A, 20.0, WHOLE, 0.0)], "part_required": 0.5}
    assert IN_WHOLE_UNITS.orders_for({"A": 2.0}, account(-1000.0, [110.0, 50.0], **twenty_units_on_a_loan)) == [Order(security="A", units=1.0)]
    assert IN_FRACTIONS.orders_for({"A": 2.0}, account(-1000.0, [110.0, 50.0], **twenty_units_on_a_loan)) == [Order(security="A", units=1.818, fractions=True)]
    assert IN_WHOLE_UNITS.orders_for({"A": 2.0}, account(-1000.0, [90.0, 50.0], **twenty_units_on_a_loan)) == [Order(lot=1, units=-2.0)]
    held_in_another = account(0.0, [100.0, 50.0], lots=[(1, B, 20.0, WHOLE, 0.0)], part_required=0.5)
    assert IN_WHOLE_UNITS.orders_for({"A": 3.0}, held_in_another) == [Order(security="A", units=10.0)]


# A broker that sells short, A shown at 100. With 1,000 and all of a short required, a weight of minus one sells 10
# units short; with half required, minus two sells 20. Holding 10 units and no cash, minus a half wants 15 fewer: the
# lot is closed whole, which frees its 1,000, and 5 are sold short. Short of 10 units, with 2,000 of cash, the account
# is worth 1,000: minus a half wants 5 bought back; minus 0.76 wants 2.4 bought back and buys 2, with no purchase
# beside the lot still short; a half wants 15 more, so the lot is bought back whole and 5 are bought; nought closes it.
def test_a_weight_below_nought_sells_short_and_a_lot_is_opened_only_once_every_lot_on_the_other_side_is_closed():
    assert IN_WHOLE_UNITS.orders_for({"A": -1.0}, account(1000.0, [100.0, 50.0], part_of_a_short=1.0)) == [Order(security="A", units=-10.0)]
    assert IN_WHOLE_UNITS.orders_for({"A": -2.0}, account(1000.0, [100.0, 50.0], part_of_a_short=0.5)) == [Order(security="A", units=-20.0)]
    assert IN_WHOLE_UNITS.orders_for({"A": -2.0}, account(1000.0, [100.0, 50.0], part_of_a_short=1.0)) == [Order(security="A", units=-10.0)]
    holding_ten = account(0.0, [100.0, 50.0], lots=[(1, A, 10.0, WHOLE, 0.0)], part_of_a_short=1.0)
    assert IN_WHOLE_UNITS.orders_for({"A": -0.5}, holding_ten) == [Order(lot=1, every_unit=True), Order(security="A", units=-5.0)]
    short_of_ten = {"lots": [(1, A, -10.0, WHOLE, 0.0)], "part_of_a_short": 1.0}
    assert account(2000.0, [100.0, 50.0], **short_of_ten).worth == 1000.0
    assert IN_WHOLE_UNITS.orders_for({"A": -0.5}, account(2000.0, [100.0, 50.0], **short_of_ten)) == [Order(lot=1, units=5.0)]
    assert IN_WHOLE_UNITS.orders_for({"A": -0.76}, account(2000.0, [100.0, 50.0], **short_of_ten)) == [Order(lot=1, units=2.0)]
    assert IN_WHOLE_UNITS.orders_for({"A": 0.5}, account(2000.0, [100.0, 50.0], **short_of_ten)) == [Order(lot=1, every_unit=True), Order(security="A", units=5.0)]
    assert IN_WHOLE_UNITS.orders_for({"A": 0.0}, account(2000.0, [100.0, 50.0], **short_of_ten)) == [Order(lot=1, every_unit=True)]


# A of 6 units in lot 1 and 4 in lot 3, shown at 110 with no cash: worth 1,100. A weight of a half wants 5 units less.
def test_too_much_held_is_closed_from_the_oldest_lots_or_the_newest_by_the_closest_amount_each_trades_in():
    two_lots = account(0.0, [110.0, 50.0], lots=[(1, A, 6.0, WHOLE, 0.0), (3, A, 4.0, WHOLE, 0.0)])
    assert IN_WHOLE_UNITS.orders_for({"A": 0.5}, two_lots) == [Order(lot=1, units=-5.0)]
    newest_first = MarketOrdersForWeights(lots_closed_first=NEWEST).orders_for({"A": 0.5}, two_lots)
    assert newest_first == [Order(lot=3, every_unit=True), Order(lot=1, units=-1.0)]
    # 10 units at 100 and no cash: a weight of 0.54 wants 4.6 units less, the closest whole amount 5.
    assert IN_WHOLE_UNITS.orders_for({"A": 0.54}, account(0.0, [100.0, 50.0], lots=[(1, A, 10.0, WHOLE, 0.0)])) == [Order(lot=1, units=-5.0)]
    assert IN_WHOLE_UNITS.orders_for({"A": 0.54}, account(0.0, [100.0, 50.0], lots=[(1, A, 10.0, THOUSANDTH, 0.0)])) == [Order(lot=1, units=-4.6)]
    # Cash 22 and 2.78 units at 100, an event having left 0.78 over whole steps: worth 300. It trades 0, 0.78, 1,
    # 1.78, 2 or 2.78. A weight of 0.6 wants 0.98 less: 1; 0.4 wants 1.58 less: 1.78; 0.2 wants 2.18 less: 2.
    left_over_by_an_event = account(22.0, [100.0, 50.0], lots=[(1, A, 2.78, WHOLE, 0.78)])
    each_closest = [IN_WHOLE_UNITS.orders_for({"A": weight}, left_over_by_an_event) for weight in (0.6, 0.4, 0.2)]
    assert each_closest == [[Order(lot=1, units=-1.0)], [Order(lot=1, units=-1.78)], [Order(lot=1, units=-2.0)]]


def test_a_weight_of_nought_closes_every_lot_whole_but_one_a_waiting_order_already_closes():
    three_lots = account(0.0, [100.0, 50.0], lots=[(1, A, 6.0, WHOLE, 0.0), (2, B, 5.0, WHOLE, 0.0), (3, A, 4.0, WHOLE, 0.0)], waiting=[(4, A, None, -2.0, False, 3)])
    assert IN_WHOLE_UNITS.orders_for({"A": 0.0}, three_lots) == [Order(lot=1, every_unit=True)]
    with_no_price_known = account(0.0, [None, 50.0], lots=[(1, A, 6.0, WHOLE, 0.0)])
    assert IN_WHOLE_UNITS.orders_for({"A": 0.0}, with_no_price_known) == [Order(lot=1, every_unit=True)]


# What the strategy's waiting orders of a security will trade is counted as done, at the price it is shown, and so is
# the cash they bring in or spend.
def test_orders_still_waiting_count_as_on_their_way():
    half_already_on_its_way = account(1000.0, [100.0, 50.0], waiting=[(1, A, 500.0, None, False, None)])
    assert IN_WHOLE_UNITS.orders_for({"A": 0.5}, half_already_on_its_way) == []
    three_units_on_their_way = account(1000.0, [100.0, 50.0], waiting=[(1, A, None, 3.0, False, None)])
    assert IN_WHOLE_UNITS.orders_for({"A": 0.5}, three_units_on_their_way) == [Order(security="A", units=2.0)]
    # Once lot 1 is closed: cash 1,000, nothing held, 5 units wanted.
    lot_on_its_way_out = account(400.0, [100.0, 50.0], lots=[(1, A, 6.0, WHOLE, 0.0)], waiting=[(2, A, None, None, True, 1)])
    assert IN_WHOLE_UNITS.orders_for({"A": 0.5}, lot_on_its_way_out) == [Order(security="A", units=5.0)]
    # Once two units are closed: cash 600, 4 held, 5 wanted.
    part_on_its_way_out = account(400.0, [100.0, 50.0], lots=[(1, A, 6.0, WHOLE, 0.0)], waiting=[(2, A, None, -2.0, False, 1)])
    assert IN_WHOLE_UNITS.orders_for({"A": 0.5}, part_on_its_way_out) == [Order(security="A", units=1.0)]
    # 900 of B on its way leaves 100 of the cash for A.
    cash_already_spoken_for = account(1000.0, [100.0, 50.0], waiting=[(1, B, 900.0, None, False, None)])
    assert IN_WHOLE_UNITS.orders_for({"A": 0.5}, cash_already_spoken_for) == [Order(security="A", units=1.0)]


# 5 units of A with no price of A known yet: worth nothing to a decision, and no units of A can be sized.
def test_a_security_with_no_price_shown_gets_nothing_but_the_closes_of_a_weight_of_nought():
    held_with_no_price = account(1000.0, [None, 50.0], lots=[(1, A, 5.0, WHOLE, 0.0)])
    assert held_with_no_price.worth_of_each_holding == {"A": None}
    assert IN_WHOLE_UNITS.orders_for({"A": 0.5, "B": 0.5}, held_with_no_price) == [Order(security="B", units=10.0)]


# A, lots 1 and 3, 10 units at 100, and B, lot 2, 5 units at 50, with no order waiting. With 1,000 of cash the account
# is worth 2,250: nine tenths in A want 10.25 units more, and buy 10. A weight that buys asks for no lot at all. With no
# cash it is worth 1,250: four tenths in A want 5 units less, and none of B closes lot 2. A weight that closes asks for
# the lots of its own security, once; the lots of the whole account are never asked for.
def test_it_reads_the_lots_of_the_securities_it_closes_and_no_others():
    held = [(1, A, 6.0, WHOLE, 0.0), (2, B, 5.0, WHOLE, 0.0), (3, A, 4.0, WHOLE, 0.0)]
    buying = account(1000.0, [100.0, 50.0], lots=held)
    assert IN_WHOLE_UNITS.orders_for({"A": 0.9}, buying) == [Order(security="A", units=10.0)]
    assert buying.run.asked == ["orders", "required and room", "prices", "cash", "receivable", "holdings"]
    closing = account(0.0, [100.0, 50.0], lots=held)
    assert IN_WHOLE_UNITS.orders_for({"A": 0.4, "B": 0.0}, closing) == [Order(lot=1, units=-5.0), Order(lot=2, every_unit=True)]
    assert closing.run.asked == ["orders", "required and room", "prices", "cash", "receivable", "holdings", ("lots of", A), ("lots of", B)]


def test_the_closest_amount_a_lot_trades_in_and_what_a_sum_pays_are_counted_in_thousandths():
    in_whole_steps = [closest_it_trades_in(wanted, 10_000, 1_000, 0) for wanted in (4_500, 4_600, 400, 12_000)]
    with_780_over = [closest_it_trades_in(wanted, 2_780, 1_000, 780) for wanted in (300, 500, 900, 1_500, 2_500, 3_000)]
    assert in_whole_steps == [4_000, 5_000, 0, 10_000] and with_780_over == [0, 780, 1_000, 1_780, 2_780, 2_780]
    assert [closest_it_trades_in(wanted, math.inf, 1, 0) for wanted in (1_234.5, 1_234.6)] == [1_234, 1_235]
    assert thousandths_a_sum_pays(1000.0, 30.0, 1_000) == 33_000 and thousandths_a_sum_pays(0.29, 369.71, 1) == 0


# At a broker that lends nothing and sells nothing short, a weight of one and a half wants 15 units at 100, and the
# 1,000 of cash pays 10; a weight below nought sells what is held, 4 units, and nothing more.
def test_lots_are_closed_oldest_or_newest_first_and_a_weight_is_a_number():
    with pytest.raises(ValueError, match="lots are closed oldest or newest first, not 'middle'"):
        MarketOrdersForWeights(lots_closed_first="middle")
    for no_weight in (math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError, match=f"a weight is a number: A is given {no_weight}"):
            IN_WHOLE_UNITS.orders_for({"A": no_weight}, account(1000.0, [100.0, 50.0]))
    assert IN_WHOLE_UNITS.orders_for({"A": 1.5}, account(1000.0, [100.0, 50.0])) == [Order(security="A", units=10.0)]
    assert IN_WHOLE_UNITS.orders_for({"A": -0.5}, account(1000.0, [100.0, 50.0])) == []
    assert IN_WHOLE_UNITS.orders_for({"A": -0.5}, account(600.0, [100.0, 50.0], lots=[(1, A, 4.0, WHOLE, 0.0)])) == [Order(lot=1, every_unit=True)]

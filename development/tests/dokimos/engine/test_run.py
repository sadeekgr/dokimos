import polars as pl
import pytest

from dokimos import _core
from dokimos.core.sessions import ALWAYS_OPEN
from dokimos.broker.profiles import BrokerProfile

HOUR = 3_600_000_000_000
SPY = 0
PROFILE = BrokerProfile(name="every_type_always", currency="USD", fills_in={ALWAYS_OPEN: ["market", "limit", "stop"]}, models={"penetration": {"distance": {"price": 0.0}}})
SELLS_SHORT = BrokerProfile(
    name="sells_short", currency="USD", fills_in={ALWAYS_OPEN: ["market", "limit", "stop"]},
    models={"penetration": {"distance": {"price": 0.0}}, "short_selling": "always", "loan_interest": "nothing"},
)
AFTER_ITS_START, AFTER_ITS_END = {"after_its_start": 0, "after_its_end": None, "at_each": None}, {"after_its_start": None, "after_its_end": 0, "at_each": None}


def at(hour, minute=0):
    return hour * HOUR + minute * HOUR // 60


def moments(values):
    return pl.Series(values, dtype=pl.Int64).cast(pl.Datetime("ns", "UTC"))


def prices(values):
    return pl.Series(values, dtype=pl.Float64)


# Each (moment it starts, open, high, low, close), an hour long: its first price known as it starts, its other prices
# as it ends.
def hours(bars):
    columns = list(zip(*bars)) if bars else [[], [], [], [], []]
    return {
        "start": moments(columns[0]), "end": None, "length": HOUR, "open": prices(columns[1]), "high": prices(columns[2]), "low": prices(columns[3]),
        "close": prices(columns[4]), "first_price_known": AFTER_ITS_START, "other_prices_known": AFTER_ITS_END, "of_each_security": [len(bars)],
    }


# Each (moment it is made, price), known as it is made.
def official(made):
    columns = list(zip(*made)) if made else [[], []]
    return {"made_at": moments(columns[0]), "known": AFTER_ITS_END, "price": prices(columns[1]), "of_each_security": [len(made)]}


def run_of(bars, made, moments_of_decision, events=(), profile=PROFILE):
    return _core.Run(
        bars=hours(bars), official_prices=official(made), finer=None, slot_length=HOUR, deadline={"after_its_end": 0, "at_the_end_of_its_days_hours": False},
        events=list(events), moments_of_decision=moments_of_decision, sessions=ALWAYS_OPEN, starting_cash=10_000.0, fills_in=profile.fills_in, ticks=[],
        models=list(profile.models_as_the_core_takes_them()),
    )


def order(**stated):
    return {
        "security": SPY, "lot": None, "units": None, "money": None, "every_unit": False, "order_type": "market", "settings": [], "expires": "when cancelled", "after_bars": None,
        "before": None, "stop_loss": None, "take_profit": None, "fractions": False, **stated,
    }


# SPY's hour from ten opens at 100 and ends at 100.50; its hour from eleven ends at 102, the official prices of 11:00
# and 12:00, after one of 99 made at 9:00. Python holds the run: at 9:59 it is shown 10,000 of cash and the price of
# 9:00, and buys 10 units, which take id 1. At 11:30 it is shown lot 1, 10 whole units with no closing orders, the
# price of 11:00 and the fill of 10:00, at 100. The account is worth 10,005 at 11:00 and 10,020 at 12:00.
def test_python_holds_a_run_and_moves_it_forward_from_one_decision_to_the_next():
    run = run_of([(at(10), 100.0, 101.0, 99.0, 100.5), (at(11), 101.0, 103.0, 100.0, 102.0)], [(at(9), 99.0), (at(11), 100.5), (at(12), 102.0)], [at(9, 59), at(11, 30)])
    assert run.forward_to_the_next_decision() == at(9, 59)
    assert (run.now(), run.cash(), run.receivable(), run.prices(), run.holdings(), run.lots()["lot"], run.fills()["order"]) == (at(9, 59), 10_000.0, 0.0, [99.0], [], [], [])
    assert run.decided(orders=[order(units=10.0)], cancelled=[]) == [1]
    assert run.forward_to_the_next_decision() == at(11, 30)
    lots = run.lots()
    assert (lots["lot"], lots["security"], lots["units"], lots["step"], lots["over_whole_steps"]) == ([1], [SPY], [10.0], [1.0], [0.0])
    assert (lots["stop_loss"], lots["take_profit"]) == ([None], [None])
    assert (run.lots_of(SPY), run.holdings()) == (lots, [(SPY, 10.0, 100.5)])
    assert (run.cash(), run.prices(), run.fills()["order"], run.fills()["price"]) == (9_000.0, [100.5], [1], [100.0])
    assert run.decided(orders=[], cancelled=[]) == []
    assert run.forward_to_the_next_decision() is None
    gives = run.replayed()
    assert (gives["fills"]["moment"], gives["fills"]["in_its_bar"]) == ([at(10)], ["open"])
    assert (gives["at_each_close"]["moment"], gives["at_each_close"]["worth"]) == ([at(11), at(12)], [10_005.0, 10_020.0])
    assert (gives["endings"]["order"], gives["endings"]["ending"], gives["endings"]["traded"]) == ([1], ["filled"], [True])


# SPY and AAPL, their rows handed over one after the other, cut by security. Their official prices of 11:00 become
# known at a moment each: SPY's at 11:00, AAPL's at 11:30. 50 AAPL bought at 9:59 fill at AAPL's first price, 50: at
# 11:15, with no official price of AAPL known yet, the strategy is shown its fill's price; at 11:45, the official 50.50.
def test_the_rows_handed_over_are_cut_by_security():
    bars = hours([(at(10), 100.0, 101.0, 99.0, 100.5), (at(11), 101.0, 103.0, 100.0, 102.0), (at(10), 50.0, 51.0, 49.0, 50.5)])
    made = official([(at(11), 100.5), (at(12), 102.0), (at(11), 50.5)])
    made["known"] = {"after_its_start": None, "after_its_end": None, "at_each": moments([at(11), at(12), at(11, 30)])}
    run = _core.Run(
        bars={**bars, "of_each_security": [2, 1]}, official_prices={**made, "of_each_security": [2, 1]}, finer=None, slot_length=HOUR,
        deadline={"after_its_end": 0, "at_the_end_of_its_days_hours": False}, events=[], moments_of_decision=[at(9, 59), at(11, 15), at(11, 45)], sessions=ALWAYS_OPEN,
        starting_cash=10_000.0, fills_in=PROFILE.fills_in, ticks=[], models=list(PROFILE.models_as_the_core_takes_them()),
    )
    run.forward_to_the_next_decision()
    run.decided(orders=[order(security=1, units=50.0)], cancelled=[])
    seen = []
    while run.forward_to_the_next_decision() is not None:
        seen.append(run.prices())
        run.decided(orders=[], cancelled=[])
    assert seen == [[100.5, 50.0], [100.5, 50.5]]
    lots_of_each_and_what_is_held = (run.lots_of(SPY)["lot"], run.lots_of(1)["lot"], run.lots_of(1)["units"], run.holdings())
    assert lots_of_each_and_what_is_held == ([], [1], [50.0], [(1, 50.0, 50.5)])
    fills = run.replayed()["fills"]
    assert (fills["security"], fills["price"], fills["moment"]) == ([1], [50.0], [at(10)])


# 10 SPY sold short at ten at 100, with a stop-loss at 105. At 10:30 Python is shown lot 1, short of 10, with that
# stop-loss, and states its closing orders again: a stop-loss at 102 and a take-profit at 90, which take id 2. At 11:30
# it is shown the lot with both. The hour from twelve goes up to 103: the 10 are bought back at 102, and of its 10,000
# the account has 9,980.
def test_python_states_the_closing_orders_of_a_lot_sold_short_again():
    bars = [(at(10), 100.0, 101.0, 99.0, 99.5), (at(11), 100.0, 101.0, 99.5, 100.5), (at(12), 100.5, 103.0, 100.0, 101.0)]
    run = run_of(bars, [], [at(9, 59), at(10, 30), at(11, 30)], profile=SELLS_SHORT)
    run.forward_to_the_next_decision()
    assert run.decided(orders=[order(units=-10.0, stop_loss=105.0)], cancelled=[]) == [1]
    run.forward_to_the_next_decision()
    lots = run.lots()
    assert (lots["units"], lots["stop_loss"], lots["take_profit"], run.holdings()) == ([-10.0], [105.0], [None], [(SPY, -10.0, 100.0)])
    assert run.decided(orders=[], cancelled=[], closing_orders=[{"lot": 1, "stop_loss": 102.0, "take_profit": 90.0, "units": None}]) == [2]
    run.forward_to_the_next_decision()
    lots = run.lots()
    assert (lots["units"], lots["stop_loss"], lots["take_profit"]) == ([-10.0], [102.0], [90.0])
    run.decided(orders=[], cancelled=[])
    assert run.forward_to_the_next_decision() is None
    gives = run.replayed()
    fills = gives["fills"]
    assert (fills["units"], fills["price"], fills["kind"], fills["moment"]) == ([-10.0, 10.0], [100.0, 102.0], ["market", "stop loss"], [at(10), at(13)])
    assert (gives["endings"]["ending"], run.cash()) == (["filled", "stated again", "closing orders stated", "the stop-loss filled"], 9_980.0)
    assert gives["time_rule_broken"]["moment"] == []


# A limit decided at 9:59 waits at the broker: at 10:30 it is shown there, with its price and units.
def test_the_strategy_is_shown_its_orders_at_the_broker():
    run = run_of([(at(10), 100.0, 101.0, 99.0, 100.5)], [], [at(9, 59), at(10, 30)])
    run.forward_to_the_next_decision()
    run.decided(orders=[order(units=10.0, order_type="limit", settings=[("price", 90.0)])], cancelled=[])
    run.forward_to_the_next_decision()
    orders = run.orders()
    assert (orders["order"], orders["kind"], orders["price"], orders["units"], orders["lot"], orders["at_the_broker"]) == ([1], ["limit"], [90.0], [10.0], [None], [True])


# A decision the broker does not take, and a cancel of an order never placed, are refused in the broker's words; the
# decision is still due, and the run does not move on.
def test_a_decision_the_run_refuses_reaches_python_as_an_error():
    run = run_of([(at(10), 100.0, 101.0, 99.0, 100.5)], [], [at(9, 59)])
    run.forward_to_the_next_decision()
    with pytest.raises(ValueError, match="order 1 trades in fractions, and this broker trades whole units only"):
        run.decided(orders=[order(units=2.5, fractions=True)], cancelled=[])
    with pytest.raises(ValueError, match="no order 3 was placed before this decision"):
        run.decided(orders=[], cancelled=[3])
    assert run.forward_to_the_next_decision() == at(9, 59)


# 10 SPY bought at 10:00; as the next day starts, an event gives the holders something the dataset leaves empty: the
# run stops, naming the security and the moment.
def test_a_run_that_stops_says_why_where_and_when():
    tomorrow = at(28)
    cannot_be_taken = {
        "moment": tomorrow, "security": SPY, "units_for_each_held": 1.0, "cash_for_each_held": 0.0, "cash_known_from": 0, "unit_is_given_up": False, "units_of_another": 0.0,
        "other": None, "price_of_one_of_them": float("nan"), "price_known_from": 0, "account_cannot_take_it": True, "cash_paid_on": None,
    }
    run = run_of([(at(10), 100.0, 101.0, 99.0, 100.5)], [], [at(9, 59)], [cannot_be_taken])
    run.forward_to_the_next_decision()
    run.decided(orders=[order(units=10.0)], cancelled=[])
    with pytest.raises(ValueError) as stopped:
        run.forward_to_the_next_decision()
    assert stopped.value.args == ("given what the account cannot take", SPY, tomorrow)


def test_what_python_hands_the_run_is_checked_as_it_is_handed():
    both = {"after_its_start": 0, "after_its_end": 0, "at_each": None}
    with pytest.raises(ValueError, match="the bars' first prices are known after a bar's start, after its end, or at a moment each: one of them"):
        _core.Run(
            bars={**hours([(at(10), 100.0, 101.0, 99.0, 100.5)]), "first_price_known": both}, official_prices=official([]), finer=None, slot_length=HOUR,
            deadline={"after_its_end": 0, "at_the_end_of_its_days_hours": False}, events=[], moments_of_decision=[at(9)], sessions=ALWAYS_OPEN, starting_cash=10_000.0,
            fills_in=PROFILE.fills_in, ticks=[], models=list(PROFILE.models_as_the_core_takes_them()),
        )
    with pytest.raises(ValueError, match="the bars handed over are 1, and their closes 2"):
        _core.Run(
            bars={**hours([(at(10), 100.0, 101.0, 99.0, 100.5)]), "close": prices([100.5, 101.0])}, official_prices=official([]), finer=None, slot_length=HOUR,
            deadline={"after_its_end": 0, "at_the_end_of_its_days_hours": False}, events=[], moments_of_decision=[at(9)], sessions=ALWAYS_OPEN, starting_cash=10_000.0,
            fills_in=PROFILE.fills_in, ticks=[], models=list(PROFILE.models_as_the_core_takes_them()),
        )

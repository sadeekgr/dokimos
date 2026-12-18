# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/what_a_run_shows/a_weight_an_order_and_a_bar_a_later_trade_makes.py
#
# Two questions about the engine as it is built, each answered by running it on hourly bars made here.
#
# 1. What does a strategy's answer look like? It can answer in two ways. It can state an order in full (its type, its
#    price, how long it waits, its exits). Or it can state only a weight: "half of my account in this security". For a
#    weight the engine works out the money and makes the order itself, and that order is always at the market.
#
# 2. Does anything a decision is shown rest on what comes after it? The engine's own test of this (two histories alike
#    up to a decision, different after it) always keeps the bar that is under way at the decision in both histories. Here
#    the two histories differ in exactly that: the hour from nine has a bar in one and none in the other, as when the
#    hour's only trade came late in it. A decision at 9:30 is asked what it sees.
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "development"))
sys.path.insert(0, str(ROOT / "development" / "tests" / "dokimos" / "broker"))

from replays import at, core_order, replayed_on_hourly_bars, rows  # noqa: E402

# Each (start, open, high, low, close). The hour from nine is the one a history may lack.
EIGHT, NINE, TEN, ELEVEN = (at(8), 100.0, 101.0, 99.0, 100.0), (at(9), 100.0, 102.0, 98.0, 101.0), (at(10), 101.0, 103.0, 100.0, 102.0), (at(11), 102.0, 104.0, 101.0, 103.0)
WITH_THE_HOUR_FROM_NINE, WITHOUT_IT = [EIGHT, NINE, TEN, ELEVEN], [EIGHT, TEN, ELEVEN]


def clock(moment):
    seconds = (moment - at(0)) // 1_000_000_000
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}"


# The answers of one replay, each at its moment, and what each decision was shown.
class Answers:
    def __init__(self, at_each_moment):
        self.at_each_moment, self.shown = at_each_moment, {}

    def __call__(self, *, moment, cash, receivable, units, worth_of_each_holding, fills_since_the_decision_before, orders_not_yet_filled):
        shown = {"cash": round(cash, 2), "units": list(units), "fills": rows(fills_since_the_decision_before), "orders waiting": rows(orders_not_yet_filled)}
        self.shown[moment] = with_none_for_no_number(shown)
        answer = self.at_each_moment.get(moment, {})
        return {"shares": answer.get("weights", {}), "orders": answer.get("orders", []), "cancelled": answer.get("cancelled", [])}


# The same, with None where a number is not stated: "not a number" never equals itself, so two rows that hold it
# would never compare as the same.
def with_none_for_no_number(value):
    if isinstance(value, dict):
        return {name: with_none_for_no_number(each) for name, each in value.items()}
    if isinstance(value, (list, tuple)):
        return tuple(with_none_for_no_number(each) for each in value)
    return None if value != value else value


def fills_in_words(fills):
    return "; ".join(f"{units:+.2f} units at {price:.2f}, recorded at {clock(moment)}, kind '{kind}'" for moment, security, units, price, decided_at, received_at, kind, *rest in fills) or "none"


def orders_in_words(waiting):
    said = []
    for number, decided_at, security, kind, price, money, units, sells_every_unit in waiting:
        size = f"{money:,.2f} of money" if money is not None else f"{units:g} units"
        said.append(f"a '{kind}' order of {clock(decided_at)} for {size}" + ("" if price is None else f" at {price:.2f}"))
    return "; ".join(said) or "none"


def a_weight_and_an_order():
    print("1. One decision at 7:30, before the first bar, answered three ways on the same bars:")
    answers = (
        ("a weight of 0.5 and nothing else", {"weights": {0: 0.5}}),
        ("an order in full: 5,000 of money at the market", {"orders": [core_order(money=5_000.0)]}),
        ("an order in full: 50 units at a limit of 99.50, until the end of the day", {"orders": [core_order(units=50, limit=99.5, expires="at the end of the day")]}),
    )
    for said, answer in answers:
        fills = replayed_on_hourly_bars(WITH_THE_HOUR_FROM_NINE, Answers({at(7, 30): answer}), [at(7, 30)])[0]
        print(f"   {said:75} -> {fills_in_words(fills)}")


def what_a_decision_at_half_past_nine_is_shown(said, at_each_moment):
    print(f"   {said}")
    seen = []
    for name, bars in (("the hour from nine has a bar", WITH_THE_HOUR_FROM_NINE), ("the hour from nine has no bar", WITHOUT_IT)):
        answers = Answers(at_each_moment)
        replayed_on_hourly_bars(bars, answers, sorted({*at_each_moment, at(9, 30)}))
        shown = answers.shown[at(9, 30)]
        seen.append(shown)
        print(f"      {name:31}: units {shown['units'][0]:g}, cash {shown['cash']:,.2f}; fills: {fills_in_words(shown['fills'])}; orders waiting: {orders_in_words(shown['orders waiting'])}")
    print(f"      the decision at 9:30 is shown the very same in both: {seen[0] == seen[1]}")


def a_bar_a_later_trade_makes():
    print("2. Two histories, the same but for the bar of the hour from nine. What the decision at 9:30 is shown:")
    what_a_decision_at_half_past_nine_is_shown(
        "a limit for 10 units at 90 placed at 8:30, never reached, and cancelled at 9:20",
        {at(8, 30): {"orders": [core_order(units=10, limit=90.0, number=1)]}, at(9, 20): {"cancelled": [1]}},
    )
    what_a_decision_at_half_past_nine_is_shown("10 units at the market, decided at 9:00 as the hour starts", {at(9): {"orders": [core_order(units=10, number=1)]}})
    what_a_decision_at_half_past_nine_is_shown("a weight of 0.5 wanted at 8:30, and a weight of 1.0 at 9:20", {at(8, 30): {"weights": {0: 0.5}}, at(9, 20): {"weights": {0: 1.0}}})
    what_a_decision_at_half_past_nine_is_shown("a weight of 0.5 wanted at 9:10, and a weight of 1.0 at 9:20, both inside the hour from nine", {at(9, 10): {"weights": {0: 0.5}}, at(9, 20): {"weights": {0: 1.0}}})


a_weight_and_an_order()
a_bar_a_later_trade_makes()

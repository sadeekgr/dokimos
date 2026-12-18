# An experiment, not the product. From the project's root, with the built model's path:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_under_the_limit/on_two_histories.py <the model>
#
# Two histories of hourly bars, the same but for one thing: the hour from nine has a bar in one and none in the other,
# as when that hour's only trade came late in it. A decision that cannot yet know which history it is in must be shown
# the very same in both. Five cases, each replayed by the product's core and by the model.
#
# In the first four the decision watched is at 9:30, inside the hour that differs: it can tell the histories apart only
# if the hour's first price counts as known from nine, which is what the product's core takes for granted of every bar.
# In the fifth the decision watched is at 8:55, before that hour starts: nothing can tell the histories apart there,
# whatever is taken for granted.
import sys

import the_model
from the_model import TheModelInPlaceOfTheCore, model_loaded_from

import replays  # noqa: E402
from replays import at, core_order, replayed_on_hourly_bars, rows  # noqa: E402

EIGHT, NINE, TEN, ELEVEN = (at(8), 100.0, 101.0, 99.0, 100.0), (at(9), 100.0, 102.0, 98.0, 101.0), (at(10), 101.0, 103.0, 100.0, 102.0), (at(11), 102.0, 104.0, 101.0, 103.0)
WITH_THE_HOUR_FROM_NINE, WITHOUT_IT = [EIGHT, NINE, TEN, ELEVEN], [EIGHT, TEN, ELEVEN]
AT_ONCE, HALF_AN_HOUR_LATER = (), (("latency", "fixed", [("seconds", 1800.0)]),)
CASES = (
    ("a limit for 10 units at 90 placed at 8:30, never reached, and cancelled at 9:20", {at(8, 30): {"orders": [core_order(units=10, limit=90.0, number=1)]}, at(9, 20): {"cancelled": [1]}}, AT_ONCE, at(9, 30)),
    ("10 units at the market, decided at 9:00 as the hour starts", {at(9): {"orders": [core_order(units=10, number=1)]}}, AT_ONCE, at(9, 30)),
    ("a weight of 0.5 wanted at 8:30, and a weight of 1.0 at 9:20", {at(8, 30): {"weights": {0: 0.5}}, at(9, 20): {"weights": {0: 1.0}}}, AT_ONCE, at(9, 30)),
    ("a weight of 0.5 wanted at 9:10, and a weight of 1.0 at 9:20", {at(9, 10): {"weights": {0: 0.5}}, at(9, 20): {"weights": {0: 1.0}}}, AT_ONCE, at(9, 30)),
    (
        "a weight of 0.5 wanted at 8:40, and a weight of 1.0 at 8:50, with a broker that has each order half an hour after it is decided",
        {at(8, 40): {"weights": {0: 0.5}}, at(8, 50): {"weights": {0: 1.0}}}, HALF_AN_HOUR_LATER, at(8, 55),
    ),
)


def clock(moment):
    seconds = (moment - at(0)) // 1_000_000_000
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}"


def with_none_for_no_number(value):
    if isinstance(value, dict):
        return {name: with_none_for_no_number(each) for name, each in value.items()}
    if isinstance(value, (list, tuple)):
        return tuple(with_none_for_no_number(each) for each in value)
    return None if value != value else value


class Answers:
    def __init__(self, at_each_moment):
        self.at_each_moment, self.shown = at_each_moment, {}

    def __call__(self, *, moment, cash, receivable, units, worth_of_each_holding, fills_since_the_decision_before, orders_not_yet_filled):
        shown = {"cash": round(cash, 2), "units": list(units), "fills": rows(fills_since_the_decision_before), "orders waiting": rows(orders_not_yet_filled)}
        self.shown[moment] = with_none_for_no_number(shown)
        answer = self.at_each_moment.get(moment, {})
        return {"shares": answer.get("weights", {}), "orders": answer.get("orders", []), "cancelled": answer.get("cancelled", [])}


def in_words(shown):
    fills = "; ".join(f"{units:+g} units at {price:.2f}" for moment, security, units, price, *rest in shown["fills"]) or "none"
    waiting = []
    for number, decided_at, security, kind, price, money, units, sells_every_unit in shown["orders waiting"]:
        size = f"{money:,.0f} of money" if money is not None else f"{units:g} units"
        waiting.append(f"'{kind}' of {clock(decided_at)} for {size}")
    return f"units {shown['units'][0]:g}, cash {shown['cash']:,.0f}; fills: {fills}; waiting: {'; '.join(waiting) or 'none'}"


# What the decision watched is shown, and the decision at 11:30, after everything.
def what_is_shown(at_each_moment, bars, ways, watched):
    answers = Answers(at_each_moment)
    replayed_on_hourly_bars(bars, answers, sorted({*at_each_moment, watched, at(11, 30)}), ways)
    return answers.shown[watched], answers.shown[at(11, 30)]


def in_both_histories(at_each_moment, ways, watched):
    return what_is_shown(at_each_moment, WITH_THE_HOUR_FROM_NINE, ways, watched), what_is_shown(at_each_moment, WITHOUT_IT, ways, watched)


def main():
    model = model_loaded_from(sys.argv[1])
    for said, at_each_moment, ways, watched in CASES:
        print(said)
        for name, in_place in (("the product's core", None), ("the model", TheModelInPlaceOfTheCore(model, replays))):
            if in_place is None:
                with_it, without_it = in_both_histories(at_each_moment, ways, watched)
            else:
                with in_place:
                    with_it, without_it = in_both_histories(at_each_moment, ways, watched)
            print(f"   {name}: at {clock(watched)} the two histories are shown the very same: {with_it[0] == without_it[0]}")
            print(f"      with a bar in the hour from nine: {in_words(with_it[0])}")
            print(f"      with none:                        {in_words(without_it[0])}")
            print(f"      at 11:30, with a bar: {in_words(with_it[1])}")
            print(f"      at 11:30, with none:  {in_words(without_it[1])}")


if __name__ == "__main__":
    main()

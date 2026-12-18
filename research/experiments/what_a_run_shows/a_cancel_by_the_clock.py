# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/what_a_run_shows/a_cancel_by_the_clock.py
#
# When a cancel reaches the broker, the engine asks: is a bar under way right now? Today it answers by looking whether
# that bar is in the data. Where it is, the cancel acts as the bar ends; where it is not, the cancel acts at once. But
# whether an hour, a minute or a day will have a bar is only known once it is over.
#
# The fix tried here: ask the clock, not the data. An hour is under way because bars are an hour long, whether or not
# this one has a bar. So a cancel that arrives inside an hour always acts as that hour ends.
#
# Two things are checked, with today's engine and nothing changed in it. The fixed rule is stood in for by sending the
# cancel later, so that it arrives exactly as its hour ends.
#   1. Does the fix change any trade? Replays drawn by chance, on hourly bars where about one hour in three has no bar,
#      with orders of every kind and cancels at moments drawn by chance. Each is replayed twice: as today, and with every
#      cancel that arrives inside an hour with no bar acting as that hour ends.
#   2. Does it close the gap? The two histories of a_weight_an_order_and_a_bar_a_later_trade_makes.py, one with a bar in
#      the hour from nine and one without, and what a decision at 9:30 is shown in each.
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "development"))
sys.path.insert(0, str(ROOT / "development" / "tests" / "dokimos" / "broker"))

import test_account as drawn  # noqa: E402
from replays import ONE_HOUR, at, core_order, replayed_on_hourly_bars, rows  # noqa: E402

SCENARIOS, ONE_SECOND = 400, 1_000_000_000


def latency_of(ways):
    for concept, way, parameters in ways:
        if concept == "latency":
            return int(dict(parameters)["seconds"] * ONE_SECOND)
    return 0


# The cancels of a replay, each moved to where the clock would have it act: one that arrives inside an hour with no bar
# is sent so that it arrives as that hour ends. It gives the cancels, and how many were moved.
def cancels_by_the_clock(cancelled_at_each_moment, hours_with_a_bar, latency):
    by_the_clock, moved = {}, 0
    for moment, numbers in cancelled_at_each_moment.items():
        arrives = moment + latency
        hour = arrives - arrives % ONE_HOUR
        inside_an_hour_with_no_bar = arrives > hour and hour not in hours_with_a_bar
        acts_from = hour + ONE_HOUR - latency if inside_an_hour_with_no_bar else moment
        moved += len(numbers) if inside_an_hour_with_no_bar else 0
        by_the_clock.setdefault(acts_from, []).extend(numbers)
    return by_the_clock, moved


# A replay's results with the orders that traded nothing put in order. That list is written as things happen, and a
# cancelled order is listed when its cancel acts, so a cancel that acts later can change the order of its rows.
def with_that_list_in_order(replayed):
    return (*replayed[:5], tuple(sorted(replayed[5])), *replayed[6:])


def no_trade_changes():
    cancels, moved_in_all, replays_with_one_moved, differ, only_in_the_order_of_a_list, fills_in_all = 0, 0, 0, 0, 0, 0
    for seed in range(SCENARIOS):
        chance = random.Random(seed)
        every_hour = drawn.bars_drawn(chance)
        decide, moments = drawn.decisions_drawn(chance, drawn.PriceOfTheHour(every_hour))
        ways, cash, events = drawn.ways_drawn(chance), chance.choice((1_000.0, 10_000.0)), drawn.events_drawn(chance)
        bars = [bar for bar in every_hour if chance.random() > 0.35] or every_hour[:1]
        hours_with_a_bar = {bar[0] for bar in bars}
        as_today = drawn.without_numbers_that_are_none(replayed_on_hourly_bars(bars, decide, moments, ways, cash=cash, events=events))
        by_the_clock, moved = cancels_by_the_clock(decide.cancelled_at_each_moment, hours_with_a_bar, latency_of(ways))
        other = drawn.OrdersDrawn(decide.orders_at_each_moment, decide.shares_at_each_moment, by_the_clock)
        fixed = drawn.without_numbers_that_are_none(replayed_on_hourly_bars(bars, other, sorted({*moments, *by_the_clock}), ways, cash=cash, events=events))
        cancels += sum(len(numbers) for numbers in decide.cancelled_at_each_moment.values())
        moved_in_all += moved
        replays_with_one_moved += moved > 0
        differ += with_that_list_in_order(as_today) != with_that_list_in_order(fixed)
        only_in_the_order_of_a_list += as_today != fixed and with_that_list_in_order(as_today) == with_that_list_in_order(fixed)
        fills_in_all += len(as_today[0])
    print(f"1. {SCENARIOS} replays drawn by chance, {fills_in_all:,} fills in all; {cancels} cancels, of which {moved_in_all} arrive inside an hour with no bar, in {replays_with_one_moved} of the replays")
    print(f"   replays where a fill, the cash, the worth, the units held or the orders that traded nothing differ between today's rule and the clock's: {differ}")
    print(f"   replays where the orders that traded nothing are the same rows listed in another order: {only_in_the_order_of_a_list}")


class Answers:
    def __init__(self, at_each_moment):
        self.at_each_moment, self.shown = at_each_moment, {}

    def __call__(self, *, moment, cash, receivable, units, worth_of_each_holding, fills_since_the_decision_before, orders_not_yet_filled):
        self.shown[moment] = drawn.without_numbers_that_are_none((cash, list(units), rows(fills_since_the_decision_before), rows(orders_not_yet_filled)))
        answer = self.at_each_moment.get(moment, {})
        return {"shares": {}, "orders": answer.get("orders", []), "cancelled": answer.get("cancelled", [])}


def the_gap_closes():
    eight, nine, ten, eleven = (at(8), 100.0, 101.0, 99.0, 100.0), (at(9), 100.0, 102.0, 98.0, 101.0), (at(10), 101.0, 103.0, 100.0, 102.0), (at(11), 102.0, 104.0, 101.0, 103.0)
    limit_at_half_past_eight = {"orders": [core_order(units=10, limit=90.0, number=1)]}
    seen = {}
    for name, bars, cancelled_at in (("with a bar, today's rule", [eight, nine, ten, eleven], at(9, 20)), ("with no bar, today's rule", [eight, ten, eleven], at(9, 20)), ("with no bar, the clock's rule", [eight, ten, eleven], at(10))):
        answers = Answers({at(8, 30): limit_at_half_past_eight, cancelled_at: {"cancelled": [1]}})
        fills = replayed_on_hourly_bars(bars, answers, sorted({at(8, 30), at(9, 20), at(9, 30), at(10), at(10, 30)}))[0]
        seen[name] = (answers.shown[at(9, 30)], answers.shown[at(10, 30)], fills)
        print(f"   the hour from nine {name:30}: at 9:30 the order is {'still listed' if answers.shown[at(9, 30)][3] else 'gone'}; at 10:30 it is {'still listed' if answers.shown[at(10, 30)][3] else 'gone'}; fills: {len(fills)}")
    print(f"   at 9:30, the history with a bar and the one without are shown the very same: today {seen['with a bar, today' + chr(39) + 's rule'][0] == seen['with no bar, today' + chr(39) + 's rule'][0]}, by the clock {seen['with a bar, today' + chr(39) + 's rule'][0] == seen['with no bar, the clock' + chr(39) + 's rule'][0]}")


no_trade_changes()
print("2. A limit for 10 units at 90 placed at 8:30, never reached, and cancelled at 9:20:")
the_gap_closes()

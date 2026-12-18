# An experiment, not the product. From the project's root, with the built model's path:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_under_the_limit/on_replays_drawn_by_chance.py <the model> [seeds to show]
#
# Replays drawn by chance, as the product's own tests draw them (development/tests/dokimos/broker/test_account.py):
# hourly bars, orders of every kind with their exits, weights, cancels, splits and dividends, and the broker's ways
# drawn too. Each is replayed by the product's core and by the model, and everything the two give is set side by side.
#
# Three groups, 400 replays each:
#   on the hour             every decision is made as a bar ends, so no decision sits inside a bar;
#   inside the hour         decisions are made at any minute, as the tests draw them;
#   inside, with gaps       the same, and about one hour in three has no bar.
import random
import sys

import the_model
from the_model import TheModelInPlaceOfTheCore, model_loaded_from

import replays  # noqa: E402
import test_account as drawn  # noqa: E402
from replays import ONE_HOUR, replayed_on_hourly_bars  # noqa: E402

REPLAYS = 400
RESULTS = ("fills", "moments valued at", "cash at each close", "worth at each close", "units held", "orders that traded nothing", "handed out with no price", "bars that could not tell", "cash paid with no pay date", "interest paid")
LISTS_WRITTEN_AS_THINGS_ARE_FOUND = ("orders that traded nothing", "bars that could not tell")


# The decisions of a replay with every moment moved back to the start of its hour: orders, weights and cancels of the
# moments that meet are put together.
def moved_onto_the_hour(decide, moments):
    orders, shares, cancelled = {}, {}, {}
    for moment in moments:
        hour = moment - moment % ONE_HOUR
        orders.setdefault(hour, []).extend(decide.orders_at_each_moment.get(moment, []))
        shares.setdefault(hour, {}).update(decide.shares_at_each_moment.get(moment, {}))
        cancelled.setdefault(hour, []).extend(decide.cancelled_at_each_moment.get(moment, []))
    return drawn.OrdersDrawn(orders, shares, cancelled), sorted(orders)


def one_replay(seed, on_the_hour, with_gaps):
    chance = random.Random(seed)
    every_hour = drawn.bars_drawn(chance)
    decide, moments = drawn.decisions_drawn(chance, drawn.PriceOfTheHour(every_hour))
    ways, cash, events = drawn.ways_drawn(chance), chance.choice((1_000.0, 10_000.0)), drawn.events_drawn(chance)
    bars = every_hour
    if with_gaps:
        bars = [bar for bar in every_hour if chance.random() > 0.35] or every_hour[:1]
    if on_the_hour:
        decide, moments = moved_onto_the_hour(decide, moments)
    return bars, decide, moments, ways, cash, events


def replayed_and_shown(bars, decide, moments, ways, cash, events):
    decide.shown = []
    try:
        results = drawn.without_numbers_that_are_none(replayed_on_hourly_bars(bars, decide, moments, ways, cash=cash, events=events))
    except (ValueError, AssertionError) as stopped:
        return ("stopped", str(stopped)[:200]), list(decide.shown)
    return results, list(decide.shown)


def how_they_differ(of_the_core, of_the_model):
    if of_the_core[0] == "stopped" or of_the_model[0] == "stopped":
        return None if of_the_core == of_the_model else ["one of the two stopped"]
    differing = []
    for name, one, other in zip(RESULTS, of_the_core, of_the_model):
        if one == other:
            continue
        if name in LISTS_WRITTEN_AS_THINGS_ARE_FOUND and sorted(one, key=repr) == sorted(other, key=repr):
            continue
        differing.append(name)
    return differing


# Why the two differ in one replay, from the first decision that is shown something else by each.
#   an open inside its bar   the decision sits inside an hour, and the core shows it a fill made at that hour's first
#                            price, which the model shows only as the hour ends;
#   an hour with no bar      the decision sits inside an hour that has no bar, and the core has already acted on that;
#   an exit listed           every decision is shown the same, every fill is the same, and the core lists, among the
#                            orders that traded nothing, an order that traded: its cancelled exit would have filled later.
def why_they_differ(bars, of_the_core, of_the_model, shown_by_the_core, shown_by_the_model):
    hours_with_a_bar = {bar[0] for bar in bars}
    core_fills_so_far, model_fills_so_far = [], []
    for of_core, of_model in zip(shown_by_the_core, shown_by_the_model):
        core_fills_so_far.extend(of_core[5])
        model_fills_so_far.extend(of_model[5])
        if of_core == of_model:
            continue
        moment = of_core[0]
        hour = moment - moment % ONE_HOUR
        if moment != hour:
            opens_of_the_hour = [fill for fill in core_fills_so_far if fill[0] == hour and fill[10] == "open"]
            if any(fill not in model_fills_so_far for fill in opens_of_the_hour):
                return "an open inside its bar"
            if hour not in hours_with_a_bar:
                return "an hour with no bar"
        return f"something else, first at {drawn_clock(moment)}"
    if of_the_core[0] == "stopped" or of_the_model[0] == "stopped":
        return "one stopped"
    differing = how_they_differ(of_the_core, of_the_model)
    if differing == ["orders that traded nothing"]:
        left = list(of_the_core[5])
        for row in of_the_model[5]:
            if row in left:
                left.remove(row)
            else:
                return "something else in the orders that traded nothing"
        decided_at_of_orders_that_traded = {fill[4] for fill in of_the_core[0]}
        if left and all(row[0] in decided_at_of_orders_that_traded for row in left):
            return "an exit listed"
    return "something else"


def one_group(name, on_the_hour, with_gaps, model, to_show):
    in_place = TheModelInPlaceOfTheCore(model, replays)
    same_results, same_shown, fills, reasons = 0, 0, 0, {}
    for seed in range(REPLAYS):
        given = one_replay(seed, on_the_hour, with_gaps)
        of_the_core, shown_by_the_core = replayed_and_shown(*given)
        with in_place:
            of_the_model, shown_by_the_model = replayed_and_shown(*given)
        differing = how_they_differ(of_the_core, of_the_model)
        same_results += not differing
        same_shown += shown_by_the_core == shown_by_the_model
        fills += 0 if of_the_core[0] == "stopped" else len(of_the_core[0])
        if differing or shown_by_the_core != shown_by_the_model:
            reason = why_they_differ(given[0], of_the_core, of_the_model, shown_by_the_core, shown_by_the_model)
            reasons.setdefault(reason, []).append((seed, bool(differing)))
    print(f"{name}: {REPLAYS} replays, {fills:,} fills by the core; the two give the very same results in {same_results}; every decision is shown the very same in {same_shown}")
    for reason, seeds in sorted(reasons.items()):
        with_other_results = [seed for seed, results_differ in seeds if results_differ]
        print(f"   {reason}: {len(seeds)} replays, of which {len(with_other_results)} end with other results; seeds {[seed for seed, results_differ in seeds][:16]}")


def drawn_clock(moment):
    seconds = (moment - replays.at(0)) // 1_000_000_000
    return f"d{22 + seconds // 86400} {seconds % 86400 // 3600}:{seconds % 3600 // 60:02d}"


def decide_said(decide, moment):
    orders = [(order["number"], order["order_type"], order["units"], None if order["money"] is None else round(order["money"]), order["sells_every_unit"], order["expires"], order["stop_loss"], order["take_profit"]) for order in decide.orders_at_each_moment.get(moment, [])]
    return orders, decide.shares_at_each_moment.get(moment), decide.cancelled_at_each_moment.get(moment)


def main():
    model = model_loaded_from(sys.argv[1])
    to_show = {int(seed) for seed in sys.argv[2:]}
    one_group("on the hour", True, False, model, set())
    one_group("inside the hour", False, False, model, to_show)
    one_group("inside, with gaps", False, True, model, set())


if __name__ == "__main__":
    main()

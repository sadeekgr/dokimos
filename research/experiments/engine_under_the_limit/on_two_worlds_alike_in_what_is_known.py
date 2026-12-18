# An experiment, not the product. From the project's root, with the built model's path:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_under_the_limit/on_two_worlds_alike_in_what_is_known.py <the model> [as_the_core_takes_it] [densely] [seeds to show]
#
# The test of the rule itself: nothing is shown before its dataset says it is known.
#
# Each replay is drawn by chance as the product's own tests draw them (development/tests/dokimos/broker/test_account.py):
# hourly bars, orders of every type with their exits, weights, cancels, splits, dividends, and the broker's ways. Then
# each bar is given two known times, drawn by chance too: its first price is known from nought to sixty minutes after
# the bar starts, and its other prices from nought to ninety minutes after it ends.
#
# A second world is made that is alike in everything known by one of the decisions, the parting, and differs in what is
# not yet known then, even where it is dated before:
#   a bar known whole by the parting                     is the same in both;
#   a bar whose first price is known and no more         keeps that price, and its other prices are drawn again;
#   a bar whose first price is not yet known             is drawn again, or is not there at all.
# Both worlds are replayed with the same decisions. Every decision up to the parting must be shown the very same in
# both: its cash, its holdings and their worth, its fills and its orders still waiting.
#
# It is run with the model, told when each price is known, and with the product's core, which is told nothing of it.
# With `as_the_core_takes_it`, every first price counts as known as its bar starts and the other prices as it ends, which
# is what the product's core takes for granted: whatever the core then shows otherwise in the two worlds rests on what
# comes later even by its own rule.
# It also sets the model against the core on the first world: the fills, the account at each close and the units held.
import random
import sys

import polars as pl

import the_model
from the_model import model_loaded_from

import replays  # noqa: E402
import test_account as drawn  # noqa: E402
from replays import ONE_HOUR  # noqa: E402

from dokimos import _core as the_product_s_core  # noqa: E402

REPLAYS = 400
ONE_MINUTE = 60_000_000_000
MINUTES_UNTIL_A_FIRST_PRICE_IS_KNOWN = (0, 1, 5, 20, 40, 60)
MINUTES_UNTIL_THE_OTHER_PRICES_ARE_KNOWN = (0, 1, 5, 30, 90)


# For each bar, the moment its first price is known and the moment its other prices are: neither goes back from one bar
# to the next.
def known_times_drawn(chance, bars, until_a_first_price, until_the_others):
    first, others, others_so_far = [], [], 0
    for bar in bars:
        first.append(bar[0] + chance.choice(until_a_first_price) * ONE_MINUTE)
        others_so_far = max(others_so_far, bar[0] + ONE_HOUR + chance.choice(until_the_others) * ONE_MINUTE)
        others.append(others_so_far)
    return first, others


# Another world, alike in what is known by the parting and drawn again in what is not. It answers its bars, their known
# times, and whether anything dated at or before the parting differs.
def another_world(chance, parting, bars, first, others, until_a_first_price, until_the_others, left_out=0.3):
    its_bars, its_first, its_others, others_so_far, differs_before_the_parting, price = [], [], [], 0, False, 100.0
    for bar, first_known_at, others_known_at in zip(bars, first, others):
        start, opened, high, low, closed = bar
        if others_known_at <= parting:
            its_bars.append(bar)
            its_first.append(first_known_at)
            others_so_far = max(others_so_far, others_known_at)
            its_others.append(others_so_far)
            price = closed
            continue
        if first_known_at > parting:
            if chance.random() < left_out:
                differs_before_the_parting |= start <= parting
                continue
            opened = round(price * (1 + chance.gauss(0, 0.01)), 2)
            first_known_at = max(start + chance.choice(until_a_first_price) * ONE_MINUTE, parting + 1)
        closed = round(opened * (1 + chance.gauss(0, 0.01)), 2)
        high = round(max(opened, closed) * (1 + abs(chance.gauss(0, 0.005))), 2)
        low = round(min(opened, closed) * (1 - abs(chance.gauss(0, 0.005))), 2)
        differs_before_the_parting |= start <= parting
        its_bars.append((start, opened, high, low, closed))
        its_first.append(first_known_at)
        others_so_far = max(others_so_far, start + ONE_HOUR + chance.choice(until_the_others) * ONE_MINUTE, parting + 1)
        its_others.append(others_so_far)
        price = closed
    return its_bars, its_first, its_others, differs_before_the_parting


# One world replayed by a core. The model is told when each bar's prices are known; the product's core cannot be told.
# The price an account is valued at, a bar's last, is stated as known when the bar's other prices are, for both.
def replayed(core, told, bars, first, others, decide, moments_of_decision, ways, cash, events, absent_by_the_end_of_the_day_s_hours):
    opens, highs, lows, closes = [pl.Series([bar[place] for bar in bars], dtype=pl.Float64) for place in (1, 2, 3, 4)]
    stated = {}
    if told:
        stated["when_bars_are_known"] = {
            "first_price_from": replays.moments(*first), "first_price_step": 0, "first_price_absent_by_the_end_of_the_day_s_hours": absent_by_the_end_of_the_day_s_hours,
            "other_prices_from": replays.moments(*others), "other_prices_step": 0, "other_prices_absent_by_the_end_of_the_day_s_hours": absent_by_the_end_of_the_day_s_hours,
        }
    decide.shown = []
    try:
        gives = core.account_replayed(
            bars={"start": replays.moments(*[bar[0] for bar in bars]), "end": None, "length": ONE_HOUR, "open": opens, "high": highs, "low": lows, "close": closes, "of_each_security": [len(bars)]},
            official_prices={"end": replays.moments(*[bar[0] + ONE_HOUR for bar in bars]), "known_from": replays.moments(*others), "known_step": 0, "price": closes, "of_each_security": [len(bars)]},
            events=list(events), decisions=[], moments_of_decision=list(moments_of_decision), decide=decide, finer=None, sessions=replays.SESSIONS, starting_cash=cash,
            fills_in=replays.IN_THE_REGULAR_SESSION, ticks=list(replays.CENT), ways=list(ways), cash_rate=[], **stated,
        )
        results = drawn.without_numbers_that_are_none(replays.as_rows(gives, cash))
    except (ValueError, AssertionError) as stopped:
        return ("stopped", str(stopped)[:160]), list(decide.shown)
    return results, list(decide.shown)


# Decisions drawn close together: five to nine within three hours, a weight in most, a cancel in some, and nought to two
# orders at each. A weight stated again while its earlier order waits, and a cancel of an order just placed, are then
# drawn often, where the product's own draw makes them rare.
def decisions_drawn_densely(chance, price_at):
    from_here = chance.choice(drawn.BAR_STARTS[:-2]) - ONE_HOUR // 2
    moments = sorted({from_here + chance.randrange(0, 180) * ONE_MINUTE for _ in range(chance.randint(5, 9))})
    orders_at_each_moment, weights_at_each_moment, cancelled_at_each_moment, number = {}, {}, {}, 0
    for moment in moments:
        if number and chance.random() < 0.3:
            cancelled_at_each_moment[moment] = chance.sample(range(1, number + 1), 1)
        if chance.random() < 0.7:
            weights_at_each_moment[moment] = {0: chance.choice((0.0, 0.3, 0.5, 1.0))}
        orders = []
        for _ in range(chance.randint(0, 2)):
            number += 1
            orders.append(drawn.order_drawn(chance, number, price_at(moment)))
        orders_at_each_moment[moment] = orders
    return drawn.OrdersDrawn(orders_at_each_moment, weights_at_each_moment, cancelled_at_each_moment), moments


def one_replay(seed, until_a_first_price=MINUTES_UNTIL_A_FIRST_PRICE_IS_KNOWN, until_the_others=MINUTES_UNTIL_THE_OTHER_PRICES_ARE_KNOWN, densely=False):
    chance = random.Random(seed)
    bars = drawn.bars_drawn(chance)
    decide, moments = decisions_drawn_densely(chance, drawn.PriceOfTheHour(bars)) if densely else drawn.decisions_drawn(chance, drawn.PriceOfTheHour(bars))
    ways, cash, events = drawn.ways_drawn(chance), chance.choice((1_000.0, 10_000.0)), drawn.events_drawn(chance)
    first, others = known_times_drawn(chance, bars, until_a_first_price, until_the_others)
    parting = chance.choice(moments)
    return bars, first, others, decide, moments, ways, cash, events, parting, chance.random() < 0.5, random.Random(10_000 + seed)


def shown_up_to(parting, shown):
    return [each for each in shown if each[0] <= parting]


def clock(moment):
    seconds = (moment - replays.at(0)) // 1_000_000_000
    return f"d{22 + seconds // 86400} {seconds % 86400 // 3600}:{seconds % 3600 // 60:02d}"


def main():
    model = model_loaded_from(sys.argv[1])
    as_the_core_takes_it, densely = "as_the_core_takes_it" in sys.argv[2:], "densely" in sys.argv[2:]
    to_show = {int(seed) for seed in sys.argv[2:] if seed.isdigit()}
    pairs, left_out = (2_000, 0.5) if densely else (REPLAYS, 0.3)
    if densely:
        print("decisions drawn close together, a weight in most; half of the bars not yet known are left out of the second world")
    until_a_first_price, until_the_others = ((0,), (0,)) if as_the_core_takes_it else (MINUTES_UNTIL_A_FIRST_PRICE_IS_KNOWN, MINUTES_UNTIL_THE_OTHER_PRICES_ARE_KNOWN)
    if as_the_core_takes_it:
        print("every first price counts as known as its bar starts, and the other prices as it ends: what the product's core takes for granted")
    engines = (("the model, told when each price is known", model, True), ("the product's core, which is told nothing of it", the_product_s_core, False))
    shown_the_same, differ_in, worlds_that_differ_before_the_parting, stopped = {said: 0 for said, core, told in engines}, {said: [] for said, core, told in engines}, 0, 0
    same_results_as_the_core, with_weights_or_cancels, same_among_those_without = 0, 0, 0
    for seed in range(pairs):
        bars, first, others, decide, moments, ways, cash, events, parting, absent_by_the_end, another_chance = one_replay(seed, until_a_first_price, until_the_others, densely)
        its_bars, its_first, its_others, differs_before = another_world(another_chance, parting, bars, first, others, until_a_first_price, until_the_others, left_out)
        worlds_that_differ_before_the_parting += differs_before
        of_each = {}
        for said, core, told in engines:
            one, shown_in_one = replayed(core, told, bars, first, others, decide, moments, ways, cash, events, absent_by_the_end)
            other, shown_in_the_other = replayed(core, told, its_bars, its_first, its_others, decide, moments, ways, cash, events, absent_by_the_end)
            of_each[said] = one
            if shown_up_to(parting, shown_in_one) == shown_up_to(parting, shown_in_the_other):
                shown_the_same[said] += 1
            else:
                differ_in[said].append(seed)
                if seed in to_show:
                    print(f"seed {seed}, {said}: parting {clock(parting)}; bars known: {[(clock(bar[0]), clock(a), clock(b)) for bar, a, b in zip(bars, first, others)]}")
                    for in_one, in_the_other in zip(shown_up_to(parting, shown_in_one), shown_up_to(parting, shown_in_the_other)):
                        if in_one != in_the_other:
                            print(f"   at {clock(in_one[0])}:\n      one world:   {in_one[1:]}\n      the other:   {in_the_other[1:]}")
        of_the_model, of_the_core = of_each[engines[0][0]], of_each[engines[1][0]]
        if of_the_model[0] == "stopped" or of_the_core[0] == "stopped":
            stopped += 1
            continue
        the_same = of_the_model[:5] == of_the_core[:5]
        same_results_as_the_core += the_same
        engine_sizes_or_cancels = bool(decide.shares_at_each_moment) or bool(decide.cancelled_at_each_moment)
        with_weights_or_cancels += engine_sizes_or_cancels
        same_among_those_without += the_same and not engine_sizes_or_cancels
    print(f"{pairs} pairs of worlds; in {worlds_that_differ_before_the_parting} the second world differs in a bar that starts at or before the parting")
    for said, core, told in engines:
        print(f"   {said}: every decision up to the parting is shown the very same in {shown_the_same[said]} of {pairs}; not in seeds {differ_in[said][:24]}{' ...' if len(differ_in[said]) > 24 else ''}")
    compared = pairs - stopped
    print(f"the first world, the model against the core: fills, cash and worth at each close, and units held are the very same in {same_results_as_the_core} of {compared} ({stopped} stopped)")
    print(f"   of the {compared - with_weights_or_cancels} with no weight and no cancel, where nothing the engine does rests on what a decision is shown: the very same in {same_among_those_without}")


if __name__ == "__main__":
    main()

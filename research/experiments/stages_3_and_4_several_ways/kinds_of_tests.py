# An experiment, not the product. The kinds of test a build of the engine can be put to, each written once, so that
# every build, sound or with a fault planted, is put to every kind.
#
#   the same as the reference    the build and the reference run the same cases; everything a run gives is compared.
#                                It needs a second engine that is right.
#   two worlds                   two sets of bars, the same in everything known by a moment and drawn again in what is
#                                not: every decision up to that moment must be shown the same, and the same fills be
#                                written by then. It needs no second engine.
#   two histories                the kind today's tests are: two sets of bars, the same in every bar that started by a
#                                moment, and drawn again after it.
#   counts on every run          what can be counted on any run with no second run to compare with: the account
#                                balances with what the run lists; nothing goes below nought; every order ends once;
#                                no exit sells more than its order bought; no fill at a price its decision was shown;
#                                and no fill written before the table says its price was known.
#   cases by hand                small runs whose fills were written down beforehand.
#   the same run, changed        one build run twice: with every moment moved an hour on, with the securities numbered
#                                in another order, with one more security nobody trades. The fills must be the same.
#
# Each kind gives back in how many of its cases the build failed it.
import random
from dataclasses import replace

import cases
from cases import HOW_KNOWN, MINUTE, SECOND, case_drawn, cents

from broker import BrokerSettings  # noqa: E402
from cases_by_hand import BY_HAND, where_a_build_parts_from  # noqa: E402
from nothing_before_it_is_known import another_world  # noqa: E402
from table_clock import StretchesOfOneLength  # noqa: E402
from the_test_engine import Decided, Order  # noqa: E402
from what_a_run_gives import as_rows, as_shown, given_by_a_run, given_by_the_reference, run_by  # noqa: E402

SETTINGS = (BrokerSettings(), BrokerSettings(latency=7 * SECOND))
HOUR = 60 * MINUTE
of_the_reference = {}


class Stopped:
    def __init__(self, why):
        self.why = why


# A run of a build, or what stopped it: a build with a fault may stop where a part refuses what it is asked.
def run_or_what_stopped_it(build, case, settings, table_clock=None):
    try:
        return run_by(build, case, settings, table_clock)
    except Exception as stopped:  # noqa: BLE001  (whatever stops a faulty build counts as the fault being seen)
        return Stopped(f"{type(stopped).__name__}: {stopped}")


def every_case(how_many, mix="everything"):
    for seed in range(how_many):
        for how_known in HOW_KNOWN:
            for number, settings in enumerate(SETTINGS):
                yield (seed, how_known, number), case_drawn(seed, how_known, mix), settings


def the_same_as_the_reference(build, how_many):
    failed, of = 0, 0
    for key, case, settings in every_case(how_many):
        if key not in of_the_reference:
            of_the_reference[key] = given_by_the_reference(case, settings)
        run = run_or_what_stopped_it(build, case, settings)
        of += 1
        failed += isinstance(run, Stopped) or given_by_a_run(run) != of_the_reference[key]
    return failed, of


def up_to(parting, run):
    return [each for each in as_shown(run.broker.shown) if each[0] <= parting], [fill for fill in as_rows(run.broker.fills) if fill[0] <= parting]


def pairs_of_worlds(how_many, second_world):
    for seed in range(how_many):
        case = case_drawn(seed, "drawn", "everything", with_a_split=False)
        chance = random.Random(1_000_000 + seed)
        parting = sorted(case.at_each_moment)[chance.randrange(len(case.at_each_moment))]
        other = replace(case, bars_of_each=second_world(chance, case.bars_of_each, parting))
        for settings in SETTINGS:
            yield case, other, parting, settings


def alike_up_to_the_parting(build, how_many, second_world):
    failed, of = 0, 0
    for case, other, parting, settings in pairs_of_worlds(how_many, second_world):
        one, two = run_or_what_stopped_it(build, case, settings), run_or_what_stopped_it(build, other, settings)
        of += 1
        failed += isinstance(one, Stopped) or isinstance(two, Stopped) or up_to(parting, one) != up_to(parting, two)
    return failed, of


def two_worlds(build, how_many):
    return alike_up_to_the_parting(build, how_many, another_world)


# The second history of today's kind of test: every bar that started by the parting is kept whole, whatever of it was
# known by then, and the bars after it are drawn again or left out.
def later_bars_drawn_again(chance, bars_of_each, parting):
    other = []
    for bars in bars_of_each:
        again, price = [], 100.0
        for bar in bars:
            if bar.start <= parting:
                again.append(bar)
                price = bar.close
                continue
            if chance.random() < 0.3:
                continue
            opens = cents(price + chance.randint(-15, 15) / 100)
            closes = cents(opens + chance.randint(-20, 20) / 100)
            again.append(replace(bar, open=opens, high=cents(max(opens, closes) + chance.randint(0, 10) / 100), low=cents(min(opens, closes) - chance.randint(0, 10) / 100), close=closes))
            price = closes
        other.append(again)
    return other


def two_histories(build, how_many):
    return alike_up_to_the_parting(build, how_many, later_bars_drawn_again)


# What can be counted on one run alone. Each count names what it found wrong; an empty list is a clean run.
def counted_on(run, case):
    broker, wrong = run.broker, []
    cash, units = case.cash, [0.0] * len(case.bars_of_each)
    for fill in broker.fills:
        cash -= fill.units * fill.price
        units[fill.security] += fill.units
    for moment, security, units_changed, cash_paid in broker.changes_by_events:
        cash += cash_paid
        units[security] += units_changed
    if abs(cash - broker.account.cash) > 1e-6 or any(abs(mine - its) > 1e-6 for mine, its in zip(units, broker.account.units)):
        wrong.append("the account does not balance with the fills and the events the run lists")
    if any(shown.cash < -1e-9 or min(shown.units) < -1e-9 for shown in broker.shown) or broker.account.cash < -1e-9 or min(broker.account.units) < -1e-9:
        wrong.append("cash or units below nought")
    if set(broker.orders.outcome_of_each_place) != set(broker.orders.number_of_each_place):
        wrong.append("an order with no outcome")
    split = {each.security for each in case.splits}
    bought, sold_by_its_exits = {}, {}
    for fill in broker.fills:
        if fill.security in split:
            continue
        if fill.what.endswith(" exit"):
            sold_by_its_exits[fill.number] = sold_by_its_exits.get(fill.number, 0.0) - fill.units
        elif fill.units > 0.0:
            bought[fill.number] = bought.get(fill.number, 0.0) + fill.units
    if any(sold > bought.get(number, 0.0) + 1e-9 for number, sold in sold_by_its_exits.items()):
        wrong.append("the exits of an order sold more than it bought")
    if broker.fills_at_a_price_already_shown:
        wrong.append("a fill at a price its decision had been shown")
    if any(not a_bar_known_by_then_gives(case, fill) for fill in broker.fills):
        wrong.append("a fill written before the table says its price was known")
    return wrong


# The time rule, checked from outside the engine with the table's own columns: whether some bar of the fill's security
# gives its price and was known by the moment written on the fill. A split halves the prices of the bars before it.
def a_bar_known_by_then_gives(case, fill):
    halves = [1.0] + [each.units_for_each_held for each in case.splits if each.security == fill.security]
    for bar in case.bars_of_each[fill.security]:
        if bar.first_price_known_at > fill.moment:
            continue
        for become in halves:
            price = fill.price * become
            if abs(bar.open - price) < 1e-9:
                return True
            if bar.other_prices_known_at <= fill.moment and bar.low - 1e-9 <= price <= bar.high + 1e-9:
                return True
    return False


def counts_on_every_run(build, how_many):
    failed, of = 0, 0
    for key, case, settings in every_case(how_many):
        run = run_or_what_stopped_it(build, case, settings)
        of += 1
        failed += isinstance(run, Stopped) or bool(counted_on(run, case))
    return failed, of


def cases_by_hand(build, how_many):
    failed = 0
    for by_hand in BY_HAND:
        try:
            failed += where_a_build_parts_from(by_hand, build) is not None
        except Exception:  # noqa: BLE001
            failed += 1
    return failed, len(BY_HAND)


# ---- the same run, changed ------------------------------------------------------------------------------------

def later_by(case, by):
    bars = [[replace(bar, start=bar.start + by, end=bar.end + by, first_price_known_at=bar.first_price_known_at + by, other_prices_known_at=bar.other_prices_known_at + by) for bar in bars] for bars in case.bars_of_each]
    return replace(
        case, bars_of_each=bars, at_each_moment={moment + by: decided for moment, decided in case.at_each_moment.items()},
        splits=tuple(replace(each, moment=each.moment + by) for each in case.splits), dividends=tuple(replace(each, moment=each.moment + by) for each in case.dividends),
    )


def numbered_anew(case, new_of_each):
    bars = [None] * len(case.bars_of_each)
    for old, new in enumerate(new_of_each):
        bars[new] = case.bars_of_each[old]
    decisions = {moment: Decided(tuple(replace(order, security=new_of_each[order.security]) for order in decided.orders), decided.cancelled) for moment, decided in case.at_each_moment.items()}
    return replace(
        case, bars_of_each=bars, at_each_moment=decisions, splits=tuple(replace(each, security=new_of_each[each.security]) for each in case.splits),
        dividends=tuple(replace(each, security=new_of_each[each.security]) for each in case.dividends),
    )


def with_one_more_security(case, seed):
    chance = random.Random(2_000_000 + seed)
    return replace(case, bars_of_each=[*case.bars_of_each, cases.bars_drawn(chance, 1, 60, 0.8, case.how_known)[0]])


def fills_of(run):
    return [(fill.moment, fill.security, fill.units, fill.price, fill.number) for fill in run.broker.fills]


def the_same_run_changed(build, how_many):
    failed, of = 0, 0
    new_of_each = (2, 0, 1)
    old_of_each = {new: old for old, new in enumerate(new_of_each)}
    for key, case, settings in every_case(how_many):
        seed, how_known, number = key
        run = run_or_what_stopped_it(build, case, settings)
        later = run_or_what_stopped_it(build, later_by(case, HOUR), settings, StretchesOfOneLength(cases.EIGHT_O_CLOCK + HOUR, MINUTE, cases.KNOWN_WITHIN[how_known]))
        anew = run_or_what_stopped_it(build, numbered_anew(case, new_of_each), settings)
        more = run_or_what_stopped_it(build, with_one_more_security(case, seed), settings)
        of += 1
        if any(isinstance(each, Stopped) for each in (run, later, anew, more)):
            failed += 1
            continue
        fills = fills_of(run)
        moved_back = [(moment - HOUR, *rest) for moment, *rest in fills_of(later)]
        numbered_back = [(moment, old_of_each[security], *rest) for moment, security, *rest in fills_of(anew)]
        failed += fills != moved_back or sorted(fills) != sorted(numbered_back) or fills != fills_of(more)
    return failed, of


KINDS = (
    ("the same as the reference", the_same_as_the_reference),
    ("two worlds", two_worlds),
    ("two histories", two_histories),
    ("counts on every run", counts_on_every_run),
    ("cases by hand", cases_by_hand),
    ("the same run, changed", the_same_run_changed),
)

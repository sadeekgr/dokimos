# An experiment, not the product. Everything a run gives, in one form, for the reference and for a build of the engine
# written afresh, so that the two can be set side by side to the last digit.
import cases
from cases import EIGHT_O_CLOCK, KNOWN_WITHIN, MINUTE, AnswersFixedBeforehand

from run import Dividend, Split  # noqa: E402
from table_clock import StretchesOfOneLength  # noqa: E402
from the_test_engine import Design, Run  # noqa: E402


# The reference set to the design that was decided, with the settings of the broker handed to the builds.
def design_of(settings):
    return Design(
        the_broker_is_told="the first price points it can have", a_holding_is_valued_at="its last close known, or its last fill",
        a_weight_of_nought="sells every unit", a_sum_is_spent="to the cent",
        when_cash_is_short=settings.when_cash_is_short, latency=settings.latency, units=settings.units, penetration=settings.penetration, exits=settings.exits,
        a_fraction_short_of_cash="waits until it can buy all", a_split_with_a_bar_not_known="its orders are cancelled",
    )


def no_number_as_none(prices):
    return tuple(None if price != price else price for price in prices)


def as_rows(fills):
    return tuple((fill.moment, fill.security, fill.units, fill.price, fill.number, fill.what) for fill in fills)


def as_shown(shown):
    return [(each.now, each.cash, each.units, as_rows(each.fills), each.waiting, no_number_as_none(each.last_prices)) for each in shown]


def given_by_the_reference(case, settings):
    stretches = (EIGHT_O_CLOCK, MINUTE, KNOWN_WITHIN[case.how_known])
    run = Run(case.bars_of_each, design_of(settings), case.cash, AnswersFixedBeforehand(case.at_each_moment), list(case.at_each_moment), splits=case.splits, stretches=stretches, dividends=case.dividends).replayed()
    return {
        "fills": as_rows(run.fills), "shown": as_shown(run.shown), "how each order ended": {place: tuple(ended) for place, ended in run.outcomes.items()},
        "the orders": dict(run.number_of_each_place), "the account at the end": (run.cash, tuple(run.units)), "instants": run.instants,
        "fills at a price already shown": run.fills_at_a_price_already_shown,
    }


def table_clock_of(case):
    return StretchesOfOneLength(EIGHT_O_CLOCK, MINUTE, KNOWN_WITHIN[case.how_known])


def run_by(build, case, settings, table_clock=None):
    return build.replayed(
        case.bars_of_each, table_clock_of(case) if table_clock is None else table_clock, case.cash, AnswersFixedBeforehand(case.at_each_moment), list(case.at_each_moment), settings,
        splits=[Split(each.moment, each.security, each.units_for_each_held) for each in case.splits], dividends=[Dividend(each.moment, each.security, each.cash_for_each_unit) for each in case.dividends],
    )


def given_by_a_run(run):
    broker = run.broker
    return {
        "fills": as_rows(broker.fills), "shown": as_shown(broker.shown), "how each order ended": {place: (ended,) for place, ended in broker.orders.outcome_of_each_place.items()},
        "the orders": dict(broker.orders.number_of_each_place), "the account at the end": (broker.account.cash, tuple(broker.account.units)), "instants": run.instants,
        "fills at a price already shown": broker.fills_at_a_price_already_shown,
    }


def given_by(build, case, settings):
    return given_by_a_run(run_by(build, case, settings))


def first_thing_apart(one, other):
    for what in one:
        if one[what] != other[what]:
            mine, its = one[what], other[what]
            if isinstance(mine, (tuple, list)) and isinstance(its, (tuple, list)):
                for place in range(max(len(mine), len(its))):
                    if place >= len(mine) or place >= len(its) or mine[place] != its[place]:
                        return what, place, mine[place] if place < len(mine) else None, its[place] if place < len(its) else None
            if isinstance(mine, dict):
                for key in sorted(set(mine) | set(its)):
                    if mine.get(key) != its.get(key):
                        return what, key, mine.get(key), its.get(key)
            return what, None, mine, its
    return None

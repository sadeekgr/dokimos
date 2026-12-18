from dataclasses import dataclass

import polars as pl

from dokimos import _core
from dokimos.core.moments import MOMENT
from dokimos.engine.run import RunOfADataset
from dokimos.information.context import Context, nanoseconds_since_1970


# `orders` go to the broker as they are; `cancel` holds the ids of orders to cancel.
# `closing_orders`: those of lots, stated again.
@dataclass(frozen=True)
class Decided:
    orders: tuple = ()
    cancel: tuple = ()
    closing_orders: tuple = ()


# At each moment of `at`, `decide` is given the Context of that moment, with the account in it, and returns a Decided,
# or nothing. `securities` are all those it may come to name.
@dataclass(frozen=True)
class DecidedInTheRun:
    decide: object
    at: object
    securities: tuple
    universe: object = None
    also_reads: tuple = ()


# The run is held here, moved forward from one decision to the next, and handed the orders and cancels each decision
# answers with.
# `currency`: the one the account's cash is in, by its three-letter code.
def account_replayed(dataset, decisions, profile, starting_cash, currency, filled_on, valued_on, until=None, finer=None, cash_rate=None):
    moments_of_decision = [nanoseconds_since_1970(moment) for moment in decisions.at]
    run = RunOfADataset(dataset, set(decisions.securities), moments_of_decision, profile, starting_cash, currency, filled_on, valued_on, until, finer, cash_rate)
    read = [dataset, *decisions.also_reads]
    delays_of_each = dict(zip([each.name for each in read], _core.data_delays_of(list(profile.models_as_the_core_takes_them()), [each.name for each in read])))
    delays, state = {name: delay for name, delay in delays_of_each.items() if delay > 0}, {}
    moment = run.forward_to_the_next_decision()
    while moment is not None:
        decided = decisions.decide(Context(read, moment, universe=decisions.universe, portfolio=run.portfolio, state=state, delays=delays))
        if decided is None:
            decided = Decided()
        elif not isinstance(decided, Decided):
            when = pl.Series([moment], dtype=pl.Int64).cast(MOMENT).item()
            raise TypeError(f"the decision of {when} answers with a {type(decided).__name__}: a decision answers with a Decided, its orders and cancels, or nothing")
        run.decided(decided.orders, decided.cancel, moment, decided.closing_orders)
        moment = run.forward_to_the_next_decision()
    return run.replayed()

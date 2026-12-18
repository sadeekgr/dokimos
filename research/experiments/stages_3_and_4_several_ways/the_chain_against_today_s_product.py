# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/stages_3_and_4_several_ways/the_chain_against_today_s_product.py
#
# The whole chain written afresh (stage 3: the bars and the clock, the broker, the account, the loop; stage 4: the
# declared rows, the calculations, the rule, the strategy file, the runner) run on the real set, and set against
# today's product running the same strategy.
#
# The two strategies are those the plan of changes measured (step 6):
#   by the day     hold SPY while its close is above the average of its last 200 daily closes; asked each session at
#                  16:15 New York, 1,316 times; 10,000 to start; units in fractions; dividends paid as their day starts.
#   by the minute  hold SPY while its last one-minute close is above the average of its last 30; asked as each minute
#                  of the regular session ends, in March 2021.
#
# What must be the same: the orders, and for each fill its units and its price. What must differ, and only so: the
# moment written on a fill. Today's product writes the moment the bar starts; the chain written afresh writes the
# moment the price became known (rule 6 of step 0.1, research/plan_of_changes.md).
import bisect
import sys
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

import cases
import real_set
from real_set import FUND, MINUTE

sys.path.insert(0, str(cases.ROOT / "development"))

from dokimos.broker.profiles import BrokerProfile  # noqa: E402
from dokimos.data.declarations import dataset_declared_in  # noqa: E402
from dokimos.engine.run import DecidedInTheRun, account_replayed  # noqa: E402
from dokimos.information.context import ServedDataset  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402

from account import AccountHeldToOneTest, AccountWithThreeLimits  # noqa: E402
from broker import BrokerSettings  # noqa: E402
from declared_rows import RowsByTheRunSClock, RowsToldTheMoment  # noqa: E402
from held_bars import BarsMergedAsTheRunGoes, BarsPutInOrderBeforeTheRun, KnownBars  # noqa: E402
from parts import Parts  # noqa: E402
from run import RunSteppedFromOutside, RunTheEngineAsks, parts_put_together  # noqa: E402
from runner import RunnerOfNamedCalculations, RunnerOfNestedParts, strategy_read_from  # noqa: E402
from waiting_orders import OrdersBySecurity, OrdersInOneList  # noqa: E402

DATA = cases.ROOT / "archive" / "data"
STRATEGIES = cases.HERE / "strategy" / "strategies"
NEW_YORK = ZoneInfo("America/New_York")
MOMENT = pl.Datetime("ns", "UTC")
CASH = 10_000


# ---- today's product, running the strategy as code -------------------------------------------------------------

class RowsLoadedOnce:
    def __init__(self, closes, known_from):
        self.closes, self.known_from = np.ascontiguousarray(closes), list(known_from)

    def known_at(self, moment, most):
        known = bisect.bisect_right(self.known_from, moment)
        return self.closes[max(0, known - most): known]


class AboveItsAverageAsCode:
    def __init__(self, rows, window):
        self.rows, self.window = rows, window

    def __call__(self, context):
        window = self.rows.known_at(context.now, self.window)
        return {FUND: 1.0 if len(window) > 0 and window[-1] > float(window.mean()) else 0.0}


def by_today_s_product(shares, closes, window, at, interval, until):
    profile = BrokerProfile(name="any_fraction", fills_in={"regular": ["market"]}, ways={"units": "fractional", "event_cash": "as_the_day_starts"})
    rows = RowsLoadedOnce(closes[FUND]["close"], closes[FUND]["known_from"])
    started = time.perf_counter()
    run = account_replayed(shares, DecidedInTheRun(decide=AboveItsAverageAsCode(rows, window), at=at, securities=(FUND,)), profile, CASH, filled_on=interval, valued_on="1day", until=until)
    took = time.perf_counter() - started
    fills = run.fills.with_columns(pl.col("moment").dt.epoch("ns"))
    return [(moment, units, price) for moment, units, price in fills.select("moment", "units", "price").iter_rows()], run.at_each_close["worth"][-1], took, run


# ---- the chain written afresh ----------------------------------------------------------------------------------

BUILDS = (
    # name, who runs the loop, bars held, orders kept, account, runner, rows, how the cut is found, what is handed
    ("the engine asks; a file with named calculations; rows by the run's clock", "asks", BarsPutInOrderBeforeTheRun, OrdersInOneList, AccountWithThreeLimits, RunnerOfNamedCalculations, "the run's clock", "by bisection", "copies"),
    ("stepped from outside; calculations stated in place; rows by the run's clock", "stepped", BarsPutInOrderBeforeTheRun, OrdersInOneList, AccountWithThreeLimits, RunnerOfNestedParts, "the run's clock", "by bisection", "copies"),
    ("the engine asks; named; rows told the moment", "asks", BarsPutInOrderBeforeTheRun, OrdersInOneList, AccountWithThreeLimits, RunnerOfNamedCalculations, "told the moment", "by bisection", "copies"),
    ("the engine asks; named; the cut found by a place that only moves forward", "asks", BarsPutInOrderBeforeTheRun, OrdersInOneList, AccountWithThreeLimits, RunnerOfNamedCalculations, "the run's clock", "by a place that only moves forward", "copies"),
    ("the engine asks; named; cuts handed, not copies", "asks", BarsPutInOrderBeforeTheRun, OrdersInOneList, AccountWithThreeLimits, RunnerOfNamedCalculations, "the run's clock", "by bisection", "cuts"),
    ("stepped; in place; bars merged; orders by security; account by one test; a place that moves forward", "stepped", BarsMergedAsTheRunGoes, OrdersBySecurity, AccountHeldToOneTest, RunnerOfNestedParts, "the run's clock", "by a place that only moves forward", "copies"),
)


def by_the_chain(build, bars_of_each, table_clock, dividends, closes, calendar, named, in_place, back, when_cash_is_short="the rest waits"):
    name, loop, bars_held, orders_kept, account, runner_of, whose_moment, finds, hands = build
    settings = BrokerSettings(units="fractional", when_cash_is_short=when_cash_is_short)
    started = time.perf_counter()
    held, broker, scheduled = parts_put_together(bars_of_each, table_clock, CASH, settings=settings, bars_held=bars_held, orders_kept=orders_kept, account=account(CASH, len(bars_of_each)), dividends=dividends)
    rows = RowsByTheRunSClock(KnownBars(held), finds, hands) if whose_moment == "the run's clock" else RowsToldTheMoment(finds, hands)
    rows.declare("closes", closes, back)
    runner = runner_of(strategy_read_from(STRATEGIES / (in_place if runner_of is RunnerOfNestedParts else named)), rows, Parts())
    moments = runner.moments(calendar)
    if loop == "asks":
        run = RunTheEngineAsks(held, broker, scheduled, moments, runner).replayed()
    else:
        run = RunSteppedFromOutside(held, broker, scheduled, moments)
        shown = run.next_question()
        while shown is not None:
            run.answer(runner(shown))
            shown = run.next_question()
    took = time.perf_counter() - started
    worth = broker.account.cash + sum(units * price for units, price in zip(broker.account.units, broker.last_closes) if units)
    return [(fill.moment, fill.units, fill.price) for fill in broker.fills], worth, took, run


# Two lists of fills set side by side: whether they are as many, the largest difference in units and in price, and how
# much later each fill of the second is written.
def set_side_by_side(of_the_product, of_the_chain):
    if len(of_the_product) != len(of_the_chain):
        return f"{len(of_the_product)} fills against {len(of_the_chain)}"
    units_apart = max((abs(mine[1] - its[1]) / max(abs(mine[1]), 1e-12) for mine, its in zip(of_the_product, of_the_chain)), default=0.0)
    prices_apart = max((abs(mine[2] - its[2]) for mine, its in zip(of_the_product, of_the_chain)), default=0.0)
    later = sorted({(its[0] - mine[0]) // 1_000_000_000 for mine, its in zip(of_the_product, of_the_chain)})
    return f"{len(of_the_chain)} fills; units apart by at most {units_apart:.1e} of their size, prices by {prices_apart:.1e}; each fill written later by (seconds) {later}"


def calendar_of(days):
    return {
        "zone": "America/New_York", "days": days["day"].to_list(),
        "session_starts": days["session_start"].dt.epoch("ns").to_list(), "session_ends": days["session_end"].dt.epoch("ns").to_list(),
    }


def by_the_day(shares):
    days = real_set.sessions()
    closes = real_set.daily_closes([FUND])
    at = [datetime(day.year, day.month, day.day, 16, 15, tzinfo=NEW_YORK) for day in days["day"].to_list()]
    of_the_product, worth, took, _ = by_today_s_product(shares, closes, 200, at, "1day", None)
    print(f"By the day, {len(at):,} questions.")
    print(f"   today's product, the strategy as code: {len(of_the_product)} fills, {CASH:,} becomes {worth:,.2f}, {took:.3f} s")
    bars_of_each, table_clock = real_set.daily_bars([FUND])
    dividends = real_set.dividends([FUND])
    for build in BUILDS:
        of_the_chain, its_worth, took, run = by_the_chain(build, bars_of_each, table_clock, dividends, closes, calendar_of(days), "spy_above_its_200_day_average.json", "spy_above_its_200_day_average_in_place.json", 200)
        print(f"   {build[0]}:\n      {set_side_by_side(of_the_product, of_the_chain)}; becomes {its_worth:,.2f}; fills at a price already shown: {run.broker.fills_at_a_price_already_shown}; {took:.3f} s")
    of_the_chain, its_worth, took, run = by_the_chain(BUILDS[0], bars_of_each, table_clock, dividends, closes, calendar_of(days), "spy_above_its_200_day_average.json", "", 200, "the rest is dropped")
    print(f"   the first build, what cannot be paid dropped as today: {set_side_by_side(of_the_product, of_the_chain)}; becomes {its_worth:,.2f}")


def by_the_minute(shares):
    days = real_set.sessions().filter((pl.col("day") >= date(2021, 3, 1)) & (pl.col("day") < date(2021, 4, 1)))
    calendar = calendar_of(days)
    moments = []
    for start, end in zip(calendar["session_starts"], calendar["session_ends"]):
        moments.extend(range(start + MINUTE, end + 1, MINUTE))
    at = pl.Series(moments, dtype=pl.Int64).cast(MOMENT).to_list()
    closes = real_set.minute_closes([FUND], ["2021-02", "2021-03"])
    since = int(datetime(2021, 2, 22, tzinfo=ZoneInfo("UTC")).timestamp()) * 1_000_000_000
    kept = closes[FUND]["known_from"] > since + MINUTE - 1
    closes = {FUND: {"close": closes[FUND]["close"][kept], "known_from": closes[FUND]["known_from"][kept]}}
    of_the_product, worth, took, _ = by_today_s_product(shares, closes, 30, at, "1min", datetime(2021, 4, 1, 4, 0, tzinfo=ZoneInfo("UTC")))
    print(f"By the minute, March 2021, {len(at):,} questions.")
    print(f"   today's product, the strategy as code: {len(of_the_product)} fills, {CASH:,} becomes {worth:,.2f}, {took:.3f} s")
    bars_of_each, table_clock = real_set.minute_bars_of_the_regular_session([FUND], ["2021-03"])
    for build in BUILDS:
        of_the_chain, its_worth, took, run = by_the_chain(build, bars_of_each, table_clock, [], closes, calendar, "spy_above_its_30_minute_average.json", "spy_above_its_30_minute_average_in_place.json", 30)
        print(f"   {build[0]}:\n      {set_side_by_side(of_the_product, of_the_chain)}; becomes {its_worth:,.2f}; fills at a price already shown: {run.broker.fills_at_a_price_already_shown}; {took:.3f} s")


# ---- equal parts of thirty securities: the cash runs short, and what is held must be valued ----------------------

class EqualPartsAsCode:
    def __init__(self, securities):
        self.securities = securities

    def __call__(self, context):
        return {security: 1.0 / len(self.securities) for security in self.securities}


def as_today_s_engine_takes_them(bars_of_each):
    from dataclasses import replace
    return [[replace(bar, first_price_known_at=bar.start, other_prices_known_at=bar.end) for bar in bars] for bars in bars_of_each]


# The set states a day's first price as known when the first minute that traded ends. Here it counts from the moment
# that minute starts: a minute earlier, and never before the day's bar starts.
def from_the_start_of_the_first_minute(bars_of_each):
    from dataclasses import replace
    return [[replace(bar, first_price_known_at=max(bar.start, bar.first_price_known_at - MINUTE)) for bar in bars] for bars in bars_of_each]


# The prices an account is valued at, with the moment each became known: the daily closes, as the set states them.
def official_closes(bars_of_each):
    from held_bars import OfficialPrice
    return [[OfficialPrice(bar.other_prices_known_at, bar.end, bar.close) for bar in bars] for bars in bars_of_each]


def equal_parts_of_thirty(shares):
    securities = real_set.securities_with_every_day(30)
    days = real_set.sessions()
    cash = 1_000_000
    at = [datetime(day.year, day.month, day.day, 16, 15, tzinfo=NEW_YORK) for day in days["day"].to_list()][::5]
    profile = BrokerProfile(name="whole_units", fills_in={"regular": ["market"]}, ways={"event_cash": "as_the_day_starts"})
    started = time.perf_counter()
    product = account_replayed(shares, DecidedInTheRun(decide=EqualPartsAsCode(securities), at=at, securities=tuple(securities)), profile, cash, filled_on="1day", valued_on="1day")
    took = time.perf_counter() - started
    fills = product.fills.with_columns(pl.col("moment").dt.epoch("ns"))
    of_the_product = sorted((moment, securities.index(security), units, price) for moment, security, units, price in fills.select("moment", "security", "units", "price").iter_rows())
    print(f"Equal parts of {len(securities)} securities, stated every fifth session at 16:15, {len(at)} questions, {cash:,} to start, whole units.")
    print(f"   today's product, the strategy as code: {len(of_the_product):,} fills, becomes {product.at_each_close['worth'][-1]:,.2f}, {took:.2f} s")
    strategy = {
        "name": "equal parts of thirty", "securities": securities, "reads": {},
        "decides": {"each_session_at": {"hour": 16, "minute": 15, "every": 5}}, "holds": {"equal_parts": {}}, "orders": {"the_sum_at_the_market": {}},
    }
    bars_of_each, table_clock = real_set.daily_bars(securities)
    dividends = real_set.dividends(securities)
    rows = [
        ("prices as today's engine takes them, the rest dropped", as_today_s_engine_takes_them(bars_of_each), official_closes(bars_of_each), "the rest is dropped"),
        ("a first price from the start of the minute of its first trade, the rest dropped", from_the_start_of_the_first_minute(bars_of_each), None, "the rest is dropped"),
        ("prices when they are known, the rest dropped", bars_of_each, None, "the rest is dropped"),
        ("prices when they are known, the rest waits (as decided)", bars_of_each, None, "the rest waits"),
    ]
    for name, bars, valued_on, when_cash_is_short in rows:
        for build in (BUILDS[0], BUILDS[5]):
            settings = BrokerSettings(when_cash_is_short=when_cash_is_short)
            started = time.perf_counter()
            held, broker, scheduled = parts_put_together(bars, table_clock, cash, settings=settings, bars_held=build[2], orders_kept=build[3], account=build[4](cash, len(bars)), dividends=dividends, valued_on=valued_on)
            runner = build[5](strategy, RowsByTheRunSClock(KnownBars(held)), Parts())
            run = RunTheEngineAsks(held, broker, scheduled, runner.moments(calendar_of(days)), runner).replayed()
            took = time.perf_counter() - started
            of_the_chain = sorted((fill.moment, fill.security, fill.units, fill.price) for fill in broker.fills)
            worth = broker.account.cash + sum(units * price for units, price in zip(broker.account.units, broker.last_closes) if units)
            the_same = of_the_chain == of_the_product
            same_but_the_moments = sorted(fill[1:] for fill in of_the_chain) == sorted(fill[1:] for fill in of_the_product)
            print(f"   {name}; {'the first build' if build is BUILDS[0] else 'the last build'}: {len(of_the_chain):,} fills, becomes {worth:,.2f}; the very same fills as the product: {the_same}; the same but for their moments: {same_but_the_moments}; short of cash {len(broker.purchases_the_cash_could_not_pay)} times; {took:.2f} s")
            if not the_same and name.startswith("prices as today"):
                for mine, its in zip(of_the_product, of_the_chain):
                    if mine != its:
                        print("      the first fill apart, the product's then the chain's:", mine, its)
                        break


def main():
    with WorkingCopy(DATA) as working_copy:
        shares = ServedDataset(dataset_declared_in(cases.ROOT / "development" / "configs" / "datasets" / "sp500.json"), DATA / "refined" / "sp500", working_copy)
        by_the_day(shares)
        by_the_minute(shares)
        equal_parts_of_thirty(shares)


if __name__ == "__main__":
    main()

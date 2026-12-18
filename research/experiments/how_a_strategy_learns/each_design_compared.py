# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/how_a_strategy_learns/each_design_compared.py <a scratch folder>
#
# The question: how should a strategy learn? One strategy that learns, run each of several ways on today's engine and
# the real set, then compared: do ways that should agree give the very same decisions and trades; does any of them use
# what was not known yet; what does each cost; what can each do.
#
# The strategy, the same in every way: each day at 16:15 New York time, over the members of the S&P 500 that day, it
# reads each member's daily closes. Its features are each member's returns over 1, 5, 20 and 60 days, each turned into
# a z-score across the members of that day. What it learns is a least-squares fit (with a small ridge) that foresees
# the next day's return, less the average of that day's returns, from those features, over the last 250 days whose
# next day is already known. It holds the 10 members with the highest forecast, in equal parts, and nothing else.
#
# The ways:
#   in_the_run           A: the strategy learns inside the run, at its own moments: every 63rd decision it fits again
#                        on the rows it is handed then, and keeps what it learned in its own memory.
#   in_the_run_daily     A, fitting again at every decision.
#   models_made_ahead    C: a job outside the run fits at the same moments, each time on a Context of that moment, and
#                        keeps each fit with the moment it was made; in the run the strategy uses the latest fit made
#                        by its moment.
#   forecasts_made_ahead D: a job outside the run works out every forecast ahead, each on a Context of its moment, with
#                        the latest fit made by then; in the run the strategy only reads the forecasts of its moment.
#   trained_apart        B: trained once, apart from the run, on what was known at the last decision of 2023, then
#                        run unchanged from that moment on, never learning again.
#   trained_on_the_end   B done wrong: trained once on what was known at the set's last decision, and run unchanged
#                        over the whole set. It reads what comes after most of its decisions; the test of two worlds
#                        must catch it.
#
# Two worlds: the real set, and a copy in which every daily price from 2025-01-02 on is moved by a random factor of
# 0.9 to 1.1. A way that uses nothing early makes the very same decisions in both worlds before the first decision of
# 2025.
import shutil
import sys
import time
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "development"))

from dokimos.broker.profiles import BrokerProfile  # noqa: E402
from dokimos.data.declarations import dataset_declared_in  # noqa: E402
from dokimos.data.universes import universe_declared_in  # noqa: E402
from dokimos.engine.run import DecidedInTheRun, account_replayed  # noqa: E402
from dokimos.information.context import Context, ServedDataset, nanoseconds_since_1970  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402

DATA = ROOT / "archive" / "data"
DECLARATION = ROOT / "development" / "configs" / "datasets" / "sp500.json"
MEMBERS = ROOT / "development" / "configs" / "universes" / "sp500_members.json"
NEW_YORK = ZoneInfo("America/New_York")
SPY = "US:SPY@2021-01-04"
WINDOWS = (1, 5, 20, 60)
DAYS_LEARNED_FROM, LEARNS_EVERY, HELD, RIDGE = 250, 63, 10, 1.0
LOOKBACK = DAYS_LEARNED_FROM + max(WINDOWS) + 2
FIRST_FIT = LOOKBACK - 1
TRAINED_APART_ON = date(2023, 12, 29)
SECOND_WORLD_FROM = date(2025, 1, 2)
TABLES_A_RUN_READS = ("securities", "sessions", "sp500_membership", "splits", "spin_offs", "cash_dividends", "stock_dividends", "exits")
PROFILE = BrokerProfile(name="any_fraction", fills_in={"regular": ["market"]}, ways={"units": "fractional", "event_cash": "as_the_day_starts"})


def zscored(values):
    spread = np.nanstd(values)
    return (values - np.nanmean(values)) / spread if spread > 0 else values * np.nan


def logs_of_the_closes_known(context):
    rows = context.bars("1day", values=("close",), lookback=LOOKBACK)
    wide = rows.pivot(on="security", index="day", values="close").sort("day")
    securities = wide.columns[1:]
    return securities, np.log(wide.select(securities).to_numpy().astype(float))


def features_on(logs, row):
    empty = np.full(logs.shape[1], np.nan)
    return np.column_stack([zscored(logs[row] - logs[row - window]) if row - window >= 0 else empty for window in WINDOWS])


def samples_known(logs):
    last = logs.shape[0] - 1
    features, outcomes = [], []
    for row in range(max(max(WINDOWS), last - DAYS_LEARNED_FROM), last):
        taken = features_on(logs, row)
        after = logs[row + 1] - logs[row]
        outcome = after - np.nanmean(after)
        usable = ~np.isnan(taken).any(axis=1) & ~np.isnan(outcome)
        features.append(taken[usable])
        outcomes.append(outcome[usable])
    return np.vstack(features), np.concatenate(outcomes)


def fitted(features, outcomes):
    return np.linalg.solve(features.T @ features + RIDGE * np.eye(features.shape[1]), features.T @ outcomes)


def forecasts_now(securities, logs, weights_of_the_fit):
    taken = features_on(logs, logs.shape[0] - 1)
    usable = ~np.isnan(taken).any(axis=1)
    foreseen = taken[usable] @ weights_of_the_fit
    return dict(zip([security for security, kept in zip(securities, usable) if kept], foreseen.tolist()))


def highest_first(pair):
    return -pair[1], pair[0]


def wanted_from(forecasts, context):
    chosen = [security for security, _ in sorted(forecasts.items(), key=highest_first)[:HELD]]
    wanted = {security: 0.0 for security in context.portfolio.units if security not in chosen}
    wanted.update({security: 1.0 / HELD for security in chosen})
    return wanted


class Recorded:
    def __init__(self):
        self.decisions = []

    def kept(self, context, wanted):
        self.decisions.append((context.now, tuple(sorted((security, round(share, 12)) for security, share in wanted.items()))))
        return wanted


class LearnsInTheRun(Recorded):
    def __init__(self, every):
        super().__init__()
        self.every, self.fits = every, 0

    def __call__(self, context):
        memory = context.state
        asked = memory.get("asked", 0)
        memory["asked"] = asked + 1
        if asked < FIRST_FIT:
            return self.kept(context, wanted_from({}, context))
        securities, logs = logs_of_the_closes_known(context)
        if (asked - FIRST_FIT) % self.every == 0:
            memory["fit"] = fitted(*samples_known(logs))
            self.fits += 1
        return self.kept(context, wanted_from(forecasts_now(securities, logs, memory["fit"]), context))


def fits_made_ahead(dataset, universe, moments):
    made = []
    for row in range(FIRST_FIT, len(moments), LEARNS_EVERY):
        securities, logs = logs_of_the_closes_known(Context([dataset], moments[row], universe=universe))
        made.append((nanoseconds_since_1970(moments[row]), fitted(*samples_known(logs))))
    return made


def latest_fit_by(fits, moment):
    known = [fit for made_at, fit in fits if made_at <= moment]
    return known[-1] if known else None


class UsesTheLatestFitMadeAhead(Recorded):
    def __init__(self, fits):
        super().__init__()
        self.fits = fits

    def __call__(self, context):
        fit = latest_fit_by(self.fits, context.now)
        if fit is None:
            return self.kept(context, wanted_from({}, context))
        securities, logs = logs_of_the_closes_known(context)
        return self.kept(context, wanted_from(forecasts_now(securities, logs, fit), context))


def forecasts_made_ahead(dataset, universe, moments, fits):
    made = {}
    for row in range(FIRST_FIT, len(moments)):
        moment = nanoseconds_since_1970(moments[row])
        securities, logs = logs_of_the_closes_known(Context([dataset], moments[row], universe=universe))
        made[moment] = forecasts_now(securities, logs, latest_fit_by(fits, moment))
    return made


class ReadsTheForecastsMadeAhead(Recorded):
    def __init__(self, forecasts):
        super().__init__()
        self.forecasts = forecasts

    def __call__(self, context):
        return self.kept(context, wanted_from(self.forecasts.get(context.now, {}), context))


def trained_once(dataset, universe, moment):
    securities, logs = logs_of_the_closes_known(Context([dataset], moment, universe=universe))
    return fitted(*samples_known(logs))


class UsesOneFitFrom(Recorded):
    def __init__(self, fit, from_moment):
        super().__init__()
        self.fit, self.from_moment = fit, nanoseconds_since_1970(from_moment)

    def __call__(self, context):
        if context.now < self.from_moment:
            return self.kept(context, wanted_from({}, context))
        securities, logs = logs_of_the_closes_known(context)
        return self.kept(context, wanted_from(forecasts_now(securities, logs, self.fit), context))


def second_world_made_in(folder):
    source, target = DATA / "refined" / "sp500", folder / "refined" / "sp500"
    if folder.exists():
        shutil.rmtree(folder)
    (target / "bars_1day").mkdir(parents=True)
    for name in TABLES_A_RUN_READS:
        shutil.copy2(source / f"{name}.parquet", target / f"{name}.parquet")
    moved = np.random.default_rng(20261204)
    for path in sorted((source / "bars_1day").glob("*.parquet")):
        bars = pl.read_parquet(path)
        factor = pl.Series(np.where((bars["day"] >= SECOND_WORLD_FROM).to_numpy(), moved.uniform(0.9, 1.1, bars.height), 1.0))
        bars.with_columns([pl.col(price) * factor for price in ("open", "high", "low", "close")]).write_parquet(target / "bars_1day" / path.name)
    return folder


class World:
    def __init__(self, data_folder, working_copy):
        self.dataset = ServedDataset(dataset_declared_in(DECLARATION), data_folder / "refined" / "sp500", working_copy)
        self.universe = universe_declared_in(MEMBERS)
        self.moments = [datetime(day.year, day.month, day.day, 16, 15, tzinfo=NEW_YORK) for day in self.dataset.days]
        self.securities = tuple(self.dataset.name_of_each_code)

    def replayed(self, decide):
        started = time.perf_counter()
        decided = DecidedInTheRun(decide=decide, at=self.moments, securities=self.securities, universe=self.universe)
        replayed = account_replayed(self.dataset, decided, PROFILE, 1_000_000, filled_on="1day", valued_on="1day")
        return replayed, time.perf_counter() - started

    def moment_of(self, day):
        return self.moments[self.dataset.days.index(day)]


def timed(work, *arguments):
    started = time.perf_counter()
    result = work(*arguments)
    return result, time.perf_counter() - started


# Each way of one world: the jobs made ahead first, then one run each. What a way made ahead counts the fits and the
# forecasts it needed: the forecasts made ahead use the fits made ahead.
def every_way_in(world):
    ways, fits_made, seconds_ahead = {}, {}, {}
    ways["in_the_run"] = LearnsInTheRun(LEARNS_EVERY)
    ways["in_the_run_daily"] = LearnsInTheRun(1)
    fits, seconds_ahead["models_made_ahead"] = timed(fits_made_ahead, world.dataset, world.universe, world.moments)
    ways["models_made_ahead"], fits_made["models_made_ahead"] = UsesTheLatestFitMadeAhead(fits), len(fits)
    forecasts, seconds = timed(forecasts_made_ahead, world.dataset, world.universe, world.moments, fits)
    ways["forecasts_made_ahead"], fits_made["forecasts_made_ahead"] = ReadsTheForecastsMadeAhead(forecasts), len(fits)
    seconds_ahead["forecasts_made_ahead"] = seconds_ahead["models_made_ahead"] + seconds
    apart, seconds_ahead["trained_apart"] = timed(trained_once, world.dataset, world.universe, world.moment_of(TRAINED_APART_ON))
    ways["trained_apart"], fits_made["trained_apart"] = UsesOneFitFrom(apart, world.moment_of(TRAINED_APART_ON)), 1
    on_the_end, seconds_ahead["trained_on_the_end"] = timed(trained_once, world.dataset, world.universe, world.moments[-1])
    ways["trained_on_the_end"], fits_made["trained_on_the_end"] = UsesOneFitFrom(on_the_end, world.moments[FIRST_FIT]), 1
    results = {}
    for name, way in ways.items():
        replayed, seconds = world.replayed(way)
        fits = way.fits if isinstance(way, LearnsInTheRun) else fits_made[name]
        results[name] = Result(way, replayed, seconds, seconds_ahead.get(name, 0.0), fits)
        print(f"   {name}: {seconds:.1f} s in the run, {seconds_ahead.get(name, 0.0):.1f} s made ahead, {fits} fits", flush=True)
    return results


class Result:
    def __init__(self, way, replayed, seconds_in_the_run, seconds_ahead, fits):
        self.way, self.replayed, self.seconds_in_the_run, self.seconds_ahead, self.fits = way, replayed, seconds_in_the_run, seconds_ahead, fits


def decisions_before(way, moment):
    return [decision for decision in way.decisions if decision[0] < moment]


def fills_of(replayed):
    return replayed.fills.select("decided_at", "security", "units", "price")


def worth_at(replayed, moment):
    return replayed.at_each_close.filter(pl.col("moment").dt.epoch("ns") <= moment)["worth"].drop_nulls()[-1]


def held_on(decision):
    return {security for security, share in decision[1] if share > 0}


# How many of the ten held two ways share, on average, over their decisions from a moment on.
def overlap_from(one, other, moment):
    pairs = [(a, b) for a, b in zip(one.decisions, other.decisions) if a[0] >= moment]
    return sum(len(held_on(a) & held_on(b)) for a, b in pairs) / (HELD * len(pairs))


# What SPY, held with its payouts put back in, grew by from the close of a day to the set's last close.
def spy_growth(world, from_day):
    index = Context([world.dataset], world.moments[-1]).total_return_index("1day", subjects=[SPY])
    since_that_day = index.filter(pl.col("day") >= from_day)["total_return_index"]
    return since_that_day[-1] / since_that_day[0]


def decisions_as_a_table(results, world_name):
    rows = {"world": [], "way": [], "moment": [], "security": [], "share": []}
    for name, result in results.items():
        for moment, wanted in result.way.decisions:
            for security, share in wanted:
                for column, value in zip(rows, (world_name, name, moment, security, share)):
                    rows[column].append(value)
    return pl.DataFrame(rows)


def closes_as_a_table(results, world_name):
    tables = [result.replayed.at_each_close.with_columns(pl.lit(world_name).alias("world"), pl.lit(name).alias("way")) for name, result in results.items()]
    return pl.concat(tables)


def main():
    scratch = Path(sys.argv[1]).resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    print("the real set:", flush=True)
    with WorkingCopy(DATA) as working_copy:
        world = World(DATA, working_copy)
        first = every_way_in(world)
        apart_from = nanoseconds_since_1970(world.moment_of(TRAINED_APART_ON))
        first_fit = nanoseconds_since_1970(world.moments[FIRST_FIT])
        spy_from_the_first_fit = spy_growth(world, world.dataset.days[FIRST_FIT])
        spy_from_the_fit_apart = spy_growth(world, TRAINED_APART_ON)
    print("the second world:", flush=True)
    second_folder = second_world_made_in(scratch / "second_world")
    with WorkingCopy(second_folder) as working_copy:
        second_world = World(second_folder, working_copy)
        second = every_way_in(second_world)
        cut = nanoseconds_since_1970(second_world.moment_of(SECOND_WORLD_FROM))
    pl.concat([decisions_as_a_table(first, "real"), decisions_as_a_table(second, "second")]).write_parquet(scratch / "decisions.parquet")
    pl.concat([closes_as_a_table(first, "real"), closes_as_a_table(second, "second")]).write_parquet(scratch / "closes.parquet")
    print()
    print(f"{'way':<22}{'fits':>6}{'decisions':>11}{'fills':>8}{'grew, first fit on':>20}{'grew, 2024 on':>15}{'run s':>8}{'ahead s':>9}   same decisions as in_the_run   same decisions before 2025 in both worlds")
    reference = first["in_the_run"].way.decisions
    for name, result in first.items():
        way, replayed = result.way, result.replayed
        same_as_reference = "yes" if way.decisions == reference else f"no ({sum(a != b for a, b in zip(way.decisions, reference))} differ)"
        before_first, before_second = decisions_before(way, cut), decisions_before(second[name].way, cut)
        unmoved = "yes" if before_first == before_second else f"NO: {sum(a != b for a, b in zip(before_first, before_second))} of {len(before_first)} differ"
        end = replayed.at_each_close["worth"].drop_nulls()[-1]
        grew_from_the_first_fit, grew_from_2024 = end / worth_at(replayed, first_fit), end / worth_at(replayed, apart_from)
        print(f"{name:<22}{result.fits:>6}{len(way.decisions):>11,}{replayed.fills.height:>8,}{grew_from_the_first_fit:>20.4f}{grew_from_2024:>15.4f}{result.seconds_in_the_run:>8.1f}{result.seconds_ahead:>9.1f}   {same_as_reference:<30} {unmoved}")
    print(f"{'SPY, held':<22}{'':>6}{'':>11}{'':>8}{spy_from_the_first_fit:>20.4f}{spy_from_the_fit_apart:>15.4f}")
    print()
    for name in ("models_made_ahead", "forecasts_made_ahead"):
        same_fills = fills_of(first[name].replayed).equals(fills_of(first["in_the_run"].replayed))
        same_closes = first[name].replayed.at_each_close.equals(first["in_the_run"].replayed.at_each_close)
        print(f"{name}: fills the very same as in_the_run's: {same_fills}; worth at each close the very same: {same_closes}")
    for name in ("in_the_run_daily", "trained_apart", "trained_on_the_end"):
        print(f"{name}: of the ten held, the share also held by in_the_run, decision by decision from 2024 on: {overlap_from(first[name].way, first['in_the_run'].way, apart_from):.3f}")
    for name, result in first.items():
        print(f"{name}: fills that break the time rule {result.replayed.time_rule_broken.height}; closes where the account does not balance {result.replayed.account_does_not_balance.height}")
    print(f"first fit at {world.moments[FIRST_FIT]:%Y-%m-%d %H:%M}; the second world parts at {second_world.moment_of(SECOND_WORLD_FROM):%Y-%m-%d %H:%M}; decisions and closes kept in {scratch}")


if __name__ == "__main__":
    main()

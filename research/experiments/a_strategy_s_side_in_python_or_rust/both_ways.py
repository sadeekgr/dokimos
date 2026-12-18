# An experiment, not the product: what the five scripts of this folder share. It is not run by itself.
#
# Each script runs one strategy on the refined S&P 500 set with today's product, three ways:
#   A    the strategy as Python, asked by the core at each of its moments (decisions inside the run);
#   A0   the answers A gave, handed back at the same moments by Python that does nothing else: what asking Python at
#        each moment costs with no strategy behind it;
#   B    the answers A gave, handed to the core beforehand as a table: no Python is asked at any moment.
# A script may add other ways of A, set against the same answers. A first run of A, not timed, records the answers and
# builds the run's working copy; then each way is run several times, in turn, timed by the wall clock, and the middle
# time is reported. The parts of a run are timed inside it: the Python before the core is called (engine/run.py reads
# the bars and the events through the Context), the core, and the Python after it (the run's tables, the balance check);
# inside the core, the Python asked at each moment, and inside that the strategy's calls, which the strategy cuts into
# the rows it read, the features it computed and its deciding. Each run is then set against the first run of A, table
# by table, to the last digit.
#
# To time the parts, two of the product's names are swapped, in this process's memory only, for timed copies of
# themselves: the core as engine/run.py calls it, and DecisionsAsTheRunGoes. Nothing in development/ is changed.
import statistics
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "development"))

from dokimos.broker.profiles import BrokerProfile  # noqa: E402
from dokimos.data.declarations import dataset_declared_in  # noqa: E402
from dokimos.engine import run as engine_run  # noqa: E402
from dokimos.engine.run import Decided, DecidedInTheRun, DecisionsAsTheRunGoes, Order, account_replayed  # noqa: E402
from dokimos.information.context import ServedDataset  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402

DATA = ROOT / "archive" / "data"
FUND = "US:SPY@2021-01-04"
NEW_YORK = ZoneInfo("America/New_York")
MOMENT = pl.Datetime("ns", "UTC")
ONE_MINUTE = 60_000_000_000
ANY_FRACTION = BrokerProfile(name="any_fraction", fills_in={"regular": ["market"]}, ways={"units": "fractional", "event_cash": "as_the_day_starts"})
WHOLE_UNITS = BrokerProfile(name="whole_units", fills_in={"regular": ["market"]}, ways={"event_cash": "as_the_day_starts"})

# The parts a run's time is cut into.
WHOLE_RUN, BEFORE_THE_CORE, IN_THE_CORE, AFTER_THE_CORE = "whole run", "before the core", "in the core", "after the core"
ASKED_IN_PYTHON, STRATEGY = "Python asked at each moment", "the strategy's calls"
ROWS, FEATURES, LEARNING, DECIDING, ORDERS_BUILT = "rows read", "features computed", "learning", "deciding", "orders built from the shares"
INNER_RUNS, INNER_RULE = "inner runs, whole", "inner rule"
# Not seconds: the number of orders a way to order in Python made in a run.
ORDERS_MADE = "orders made in Python"
PARTS_OF_THE_STRATEGY = (ROWS, FEATURES, LEARNING, INNER_RUNS, DECIDING, ORDERS_BUILT)
# The tables of a run, each set against the same table of another run.
TABLES = (
    "fills", "at_each_close", "units_held", "orders_that_traded_nothing", "handed_out_with_no_price", "cases_that_cannot_be_told", "cash_paid_with_no_pay_date",
    "time_rule_broken", "changes_by_events", "account_does_not_balance", "interest_paid",
)


# The seconds spent in each part of one run.
class Stopwatch:
    def __init__(self):
        self.seconds = {}
        self.core_started, self.core_ended = None, None

    def add(self, part, seconds):
        self.seconds[part] = self.seconds.get(part, 0.0) + seconds

    def of(self, part):
        return self.seconds.get(part, 0.0)


# The core as engine/run.py calls it, the call that replays an account timed, everything else handed through.
class CoreTimed:
    def __init__(self, core):
        self.core, self.stopwatch = core, Stopwatch()

    def __getattr__(self, name):
        return getattr(self.core, name)

    def account_replayed(self, **given):
        self.stopwatch.core_started = time.perf_counter()
        gives = self.core.account_replayed(**given)
        self.stopwatch.core_ended = time.perf_counter()
        return gives


# The product's Python asked at each moment, timed: it builds the account and the Context, asks the strategy, checks its
# answer and turns it into what the core takes.
class DecisionsAsTheRunGoesTimed(DecisionsAsTheRunGoes):
    def decided_at(self, **account):
        started = time.perf_counter()
        answer = DecisionsAsTheRunGoes.decided_at(self, **account)
        self.decided.decide.stopwatch.add(ASKED_IN_PYTHON, time.perf_counter() - started)
        return answer


def product_timed():
    core = CoreTimed(engine_run._core)
    engine_run._core = core
    engine_run.DecisionsAsTheRunGoes = DecisionsAsTheRunGoesTimed
    return core


# A strategy's calls, timed, with each answer kept beside its moment.
class StrategyTimed:
    def __init__(self, strategy, stopwatch):
        self.strategy, self.stopwatch, self.answers = strategy, stopwatch, []

    def __call__(self, context):
        started = time.perf_counter()
        answer = self.strategy(context)
        self.stopwatch.add(STRATEGY, time.perf_counter() - started)
        self.answers.append((context.now, answer))
        return answer


# Answers given before, handed back at their moments.
class AnswersHandedBack:
    def __init__(self, stopwatch, answer_at_each_moment):
        self.answer_at_each_moment = answer_at_each_moment

    def __call__(self, context):
        return self.answer_at_each_moment[context.now]


# The money the engine moves for a share of the account's worth, by its own arithmetic (engine/run.rs, money_to_move),
# from what the strategy is shown: its cash, what it is owed, and the worth of each holding.
def money_to_move(account, security, share):
    held_in_it = account.worth_of_each_holding.get(security) or 0.0
    held_in_the_others = sum(worth for other, worth in account.worth_of_each_holding.items() if other != security and worth is not None)
    return share * (account.cash + account.receivable + held_in_the_others) - (1.0 - share) * held_in_it


# A strategy that answers shares, with a way to order of its own in Python in place of the engine's: each share, in the
# order the strategy names them, becomes a market order for the money missing or too much, and a share of nought a sale
# of every unit held. It reads none of its orders still waiting: decided after the close on daily bars, its orders
# have filled at the open before its next decision, unless a security had no bar.
class SharesTurnedIntoOrders:
    def __init__(self, stopwatch, kind, *arguments):
        self.rule, self.stopwatch = kind(stopwatch, *arguments), stopwatch

    def __call__(self, context):
        wanted = self.rule(context)
        started = time.perf_counter()
        account = context.portfolio
        orders = []
        for security, share in wanted.items():
            if share == 0.0:
                held = account.units.get(security, 0.0)
                if held > 0.0:
                    orders.append(Order(security=security, units=-held))
            else:
                money = money_to_move(account, security, share)
                if money != 0.0:
                    orders.append(Order(security=security, money=money))
        answer = Decided(orders=tuple(orders))
        self.stopwatch.add(ORDERS_BUILT, time.perf_counter() - started)
        self.stopwatch.add(ORDERS_MADE, len(orders))
        return answer


# One way to run a strategy as Python: its name, its class, made afresh for each run as kind(stopwatch, *arguments).
@dataclass(frozen=True)
class WayInPython:
    name: str
    kind: type
    arguments: tuple = ()


# A strategy to run: the way it is run as Python (A) and any other ways of it, when it is asked, what it may hold, its
# universe, its broker and its account, the bars its orders fill on and those it is valued on, and how far the replay
# reads.
@dataclass(frozen=True)
class StrategyToRun:
    name: str
    dataset: object
    way: WayInPython
    at: list
    securities: tuple
    profile: object
    cash: float
    filled_on: str
    valued_on: str
    until: object = None
    universe: object = None
    other_ways: tuple = ()
    repeats: int = 5


# What one run gives: the account replayed, its stopwatch, and the strategy as timed, with its answers.
@dataclass(frozen=True)
class RunTimed:
    replayed: object
    stopwatch: Stopwatch
    strategy: object


def set_opened(working_copy):
    return ServedDataset(dataset_declared_in(ROOT / "development" / "configs" / "datasets" / "sp500.json"), DATA / "refined" / "sp500", working_copy)


def working_copy_opened():
    return WorkingCopy(DATA)


# 16:15 New York on every session of the years asked, from the first to the last.
def at_16_15(dataset, first_year, last_year):
    return [datetime(day.year, day.month, day.day, 16, 15, tzinfo=NEW_YORK) for day in dataset.days if first_year <= day.year <= last_year]


def run_timed(core, to_run, kind, arguments, decisions_beforehand):
    stopwatch = Stopwatch()
    core.stopwatch = stopwatch
    strategy, decisions = None, decisions_beforehand
    if kind is not None:
        strategy = StrategyTimed(kind(stopwatch, *arguments), stopwatch)
        decisions = DecidedInTheRun(decide=strategy, at=to_run.at, securities=to_run.securities, universe=to_run.universe)
    started = time.perf_counter()
    replayed = account_replayed(to_run.dataset, decisions, to_run.profile, to_run.cash, filled_on=to_run.filled_on, valued_on=to_run.valued_on, until=to_run.until)
    ended = time.perf_counter()
    stopwatch.add(WHOLE_RUN, ended - started)
    stopwatch.add(BEFORE_THE_CORE, stopwatch.core_started - started)
    stopwatch.add(IN_THE_CORE, stopwatch.core_ended - stopwatch.core_started)
    stopwatch.add(AFTER_THE_CORE, ended - stopwatch.core_ended)
    return RunTimed(replayed, stopwatch, strategy)


# The answers of a run as the core takes them beforehand: a row for each security each answer names, in the order it
# names them. At the first moment every security the run may hold and the answer does not name is added with a share
# of nought, after those it names: a share of nought where nothing is held and nothing waits places no order, and so
# the replay holds the same securities as the run that was asked.
def table_of(answers, securities):
    moments, named, shares = [], [], []
    for moment, answer in answers:
        if not isinstance(answer, dict):
            raise ValueError(f"an answer at {moment} is not a mapping of shares, and only shares are given beforehand")
        for security, share in answer.items():
            moments.append(moment)
            named.append(security)
            shares.append(float(share))
    first_moment, first_answer = answers[0]
    for security in securities:
        if security not in first_answer:
            moments.append(first_moment)
            named.append(security)
            shares.append(0.0)
    table = pl.DataFrame({"moment": moments, "security": named, "share": shares}, schema={"moment": pl.Int64, "security": pl.String, "share": pl.Float64})
    return table.with_columns(pl.col("moment").cast(MOMENT))


def tables_apart(one, other):
    return [name for name in TABLES if not getattr(one, name).equals(getattr(other, name))]


def first_fill_apart(one, other):
    if one.fills.height != other.fills.height:
        return f"{one.fills.height:,} fills against {other.fills.height:,}"
    for number, (mine, its) in enumerate(zip(one.fills.iter_rows(), other.fills.iter_rows())):
        if mine != its:
            return f"fill {number}: {mine} against {its}"
    return "the fills are the same"


def as_the_core_ordered(answers):
    return [(moment, list(answer.items())) for moment, answer in answers]


# Each way's runs, in turn, each set against the first run of A.
class RunsOfEachWay:
    def __init__(self):
        self.runs, self.apart, self.answers_apart = {}, {}, {}

    # Its answers are set against those of the first run of A where they are shares, as A's are.
    def add(self, way, run, reference, reference_answers):
        self.runs.setdefault(way, []).append(run)
        self.apart.setdefault(way, set()).update(tables_apart(run.replayed, reference.replayed))
        if answers_compared(run):
            if as_the_core_ordered(run.strategy.answers) != reference_answers:
                self.answers_apart[way] = True

    def middle(self, way):
        ordered = sorted(self.runs[way], key=whole_run_of)
        return ordered[len(ordered) // 2]


def answers_compared(run):
    return run.strategy is not None and not isinstance(run.strategy.strategy, AnswersHandedBack) and isinstance(run.strategy.answers[0][1], dict)


def whole_run_of(run):
    return run.stopwatch.of(WHOLE_RUN)


def seconds(value):
    return f"{value:.3f} s"


def millionths_each(value, count):
    return f"{value / count * 1e6:,.1f} µs"


def share_of(part, whole):
    return f"{part / whole * 100:.1f}%"


def say_the_parts(run, decisions, indent):
    watch = run.stopwatch
    whole = watch.of(WHOLE_RUN)
    print(f"{indent}before the core (Python: engine/run.py reads the bars and the events through the Context): {seconds(watch.of(BEFORE_THE_CORE))}")
    print(f"{indent}in the core: {seconds(watch.of(IN_THE_CORE))}")
    if watch.of(ASKED_IN_PYTHON) > 0:
        print(f"{indent}   of which Python asked at each moment: {seconds(watch.of(ASKED_IN_PYTHON))}, {share_of(watch.of(ASKED_IN_PYTHON), whole)} of the run, {millionths_each(watch.of(ASKED_IN_PYTHON), decisions)} a decision")
        print(f"{indent}      of which the strategy's calls: {seconds(watch.of(STRATEGY))}, {share_of(watch.of(STRATEGY), whole)} of the run, {millionths_each(watch.of(STRATEGY), decisions)} a decision")
        for part in PARTS_OF_THE_STRATEGY:
            if part in watch.seconds:
                print(f"{indent}         {part}: {seconds(watch.of(part))}, {share_of(watch.of(part), whole)} of the run, {millionths_each(watch.of(part), decisions)} a decision")
        if ORDERS_MADE in watch.seconds:
            made = int(watch.of(ORDERS_MADE))
            print(f"{indent}            orders made in Python: {made:,}; the orders built, account read included: {millionths_each(watch.of(ORDERS_BUILT), max(made, 1))} an order")
        if INNER_RUNS in watch.seconds:
            print(f"{indent}            of the inner runs, the inner rule in Python: {seconds(watch.of(INNER_RULE))}; the inner core (Rust, with its crossings): {seconds(watch.of(INNER_RUNS) - watch.of(INNER_RULE))}")
        print(f"{indent}      the product's Python around the strategy (the account and the Context built, the answer checked and turned): {seconds(watch.of(ASKED_IN_PYTHON) - watch.of(STRATEGY))}, {millionths_each(watch.of(ASKED_IN_PYTHON) - watch.of(STRATEGY), decisions)} a decision")
        print(f"{indent}   the core's own work, with the crossings into Python and back: {seconds(watch.of(IN_THE_CORE) - watch.of(ASKED_IN_PYTHON))}")
    print(f"{indent}after the core (Python: the run's tables, the balance check): {seconds(watch.of(AFTER_THE_CORE))}")


# Runs a strategy each way, and says what each gave and what it took.
def run_and_say(core, to_run):
    print(f"\n=== {to_run.name}")
    first = run_timed(core, to_run, to_run.way.kind, to_run.way.arguments, None)
    reference_answers = as_the_core_ordered(first.strategy.answers)
    answer_at_each_moment = {moment: answer for moment, answer in first.strategy.answers}
    decisions = len(first.strategy.answers)
    table = table_of(first.strategy.answers, to_run.securities)
    ways = [("A", to_run.way.kind, to_run.way.arguments, None), ("A0", AnswersHandedBack, (answer_at_each_moment,), None), ("B", None, (), table)]
    ways += [(way.name, way.kind, way.arguments, None) for way in to_run.other_ways]
    runs = RunsOfEachWay()
    for repeat in range(to_run.repeats):
        for name, kind, arguments, beforehand in ways:
            runs.add(name, run_timed(core, to_run, kind, arguments, beforehand), first, reference_answers)
    replayed = first.replayed
    final = replayed.at_each_close.tail(1).row(0, named=True)
    print(f"{decisions:,} decisions asked; the table of B holds {table.height:,} rows; {replayed.fills.height:,} fills; {to_run.cash:,} becomes worth {final['worth']!r}, cash {final['cash']!r}, at {final['moment']}")
    print(f"fills that break the time rule: {replayed.time_rule_broken.height}; closes where the account does not balance: {replayed.account_does_not_balance.height}; orders that traded nothing: {replayed.orders_that_traded_nothing.height}")
    print(f"{to_run.repeats} repeats of each way, run in turn; the middle time, then each repeat's:")
    for name, kind, arguments, beforehand in ways:
        times = [whole_run_of(run) for run in runs.runs[name]]
        print(f"   {name:34} {seconds(statistics.median(times))}   [{', '.join(f'{each:.3f}' for each in times)}]")
    a, b = statistics.median([whole_run_of(run) for run in runs.runs["A"]]), statistics.median([whole_run_of(run) for run in runs.runs["B"]])
    print(f"   A less B, the most moving the strategy's side into the core could save: {seconds(a - b)}, {share_of(a - b, a)} of A")
    for name, kind, arguments, beforehand in ways:
        print(f"In the middle run of {name}:")
        say_the_parts(runs.middle(name), decisions, "   ")
    print("Set against the first run of A, table by table, to the last digit:")
    for name, kind, arguments, beforehand in ways:
        apart = sorted(runs.apart[name])
        said = "the very same tables" if not apart else f"tables apart: {', '.join(apart)}; {first_fill_apart(runs.runs[name][0].replayed, replayed)}"
        answers = f"; the very same answers in every repeat: {name not in runs.answers_apart}" if answers_compared(runs.runs[name][0]) else ""
        print(f"   {name:34} {said}{answers}")
    middle_a = runs.middle("A").stopwatch
    print(
        f"SUMMARY | {to_run.name} | decisions {decisions} | fills {replayed.fills.height} | A {a:.3f} | A0 {statistics.median([whole_run_of(run) for run in runs.runs['A0']]):.3f} | B {b:.3f}"
        f" | strategy {middle_a.of(STRATEGY):.3f} ({share_of(middle_a.of(STRATEGY), middle_a.of(WHOLE_RUN))}) | asked in Python {middle_a.of(ASKED_IN_PYTHON):.3f}"
        f" | strategy a decision {millionths_each(middle_a.of(STRATEGY), decisions)} | A and B the same: {'B' not in runs.apart or not runs.apart['B']}"
    )
    return first, runs

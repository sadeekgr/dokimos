"""The engine's two benchmarks on the refined set (§8.7, §26.4), kept with the tests so they hold on every change to the
core: brackets on a hundred shares every day of the set on the daily bars, and on ten shares every half hour of May
2022 on the minute bars, each with orders at the market and at limits, with exits. Each replay's results are pinned by
a fingerprint, and its time is printed: it informs and never fails a run (pytest -s shows it). Times are comparable
only on this PC, plugged in."""

import hashlib
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from dokimos.broker.profiles import BrokerProfile
from dokimos.data.declarations import dataset_declared_in
from dokimos.engine.run import AT_THE_END_OF_THE_DAY, Decided, DecidedInTheRun, Order, account_replayed
from dokimos.information.context import AFTER_EVERY_BAR, Context, ServedDataset, nanoseconds_since_1970
from dokimos.information.working_copy import WorkingCopy

DATA = Path(__file__).resolve().parents[4] / "archive" / "data"
CONFIGS = Path(__file__).resolve().parents[3] / "configs"
NEW_YORK = ZoneInfo("America/New_York")
TEN = ("US:SPY@2021-01-04", "US:AAPL@2021-01-04", "US:MSFT@2021-01-04", "US:AMZN@2021-01-04", "US:NVDA@2021-01-04", "US:GOOGL@2021-01-04", "US:FB@2021-01-04", "US:JPM@2021-01-04", "US:XOM@2021-01-04", "US:JNJ@2021-01-04")
HALF_HOURS = [(hour, minute) for hour in range(10, 16) for minute in (0, 30)]
PROFILE = BrokerProfile(name="benchmark", fills_in={"regular": ["market", "limit", "stop"]}, ways={
    "latency": {"fixed": {"seconds": 1}}, "fees": {"by_parts": {"per_unit": 0.005, "least": 1.0}}, "spread": {"fixed": {"half_spread": 0.0001}},
    "slippage": {"by_order_kind": {"market": 0.0002, "stop": 0.0005}}, "penetration": {"distance": {"price": 0.01}}, "resolver": "cautious", "event_cash": "as_the_day_starts",
})


@pytest.fixture(scope="module")
def real_set():
    if not (DATA / "refined" / "sp500" / "sessions.parquet").exists():
        pytest.skip(f"the refined set is not on this machine: {DATA / 'refined' / 'sp500'}")
    with WorkingCopy(DATA) as working_copy:
        yield ServedDataset(dataset_declared_in(CONFIGS / "datasets" / "sp500.json"), DATA / "refined" / "sp500", working_copy)


def in_new_york(day, hour, minute):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=NEW_YORK).astimezone(timezone.utc)


# The strategy: the orders worked out beforehand for each moment.
class OrdersOfEachMoment:
    def __init__(self, decided_at_each_moment):
        self.decided_at_each_moment = decided_at_each_moment

    def __call__(self, context):
        return self.decided_at_each_moment[context.now]


# The last close known at a moment of each security named, read through the information layer.
def last_closes_known(dataset, moment, interval, securities):
    rows = Context([dataset], moment).bars(interval, values=("close",), subjects=list(securities), lookback=1)
    return dict(zip(rows["security"].to_list(), rows["close"].to_list()))


# The first hundred shares, by name, that trade on the set's first day and on its last.
def first_hundred_held_throughout(dataset):
    rows = Context([dataset], AFTER_EVERY_BAR).bars("1day", values=("close",), subjects=dataset.name_of_each_code)
    days = rows.group_by("security").agg(pl.col("day").min().alias("first"), pl.col("day").max().alias("last"))
    return days.filter((pl.col("first") == dataset.days[0]) & (pl.col("last") == dataset.days[-1]))["security"].sort().to_list()[:100]


# Each day at nine, before the open, ten thousand dollars of each of the hundred at the market, with a stop 3% under
# its last close and a target 3% above.
def daily_brackets(dataset):
    securities = first_hundred_held_throughout(dataset)
    decided = {}
    for day in dataset.days[1:]:
        moment = in_new_york(day, 9, 0)
        closes = last_closes_known(dataset, moment, "1day", securities)
        orders = tuple(Order(security=security, money=10_000.0, stop_loss=round(close * 0.97, 2), take_profit=round(close * 1.03, 2)) for security, close in closes.items())
        decided[nanoseconds_since_1970(moment)] = Decided(orders=orders)
    return DecidedInTheRun(decide=OrdersOfEachMoment(decided), at=sorted(decided), securities=tuple(securities))


# Every half hour of May 2022, for each of ten shares: a bracket at the market, a limit for the day 0.2% under the last
# close, and a limit 2% under it with exits of its own.
def minute_orders(dataset):
    decided = {}
    for day in [day for day in dataset.days if day.year == 2022 and day.month == 5]:
        for hour, minute in HALF_HOURS:
            moment = in_new_york(day, hour, minute)
            orders = []
            for security, close in last_closes_known(dataset, moment, "1min", TEN).items():
                limit = round(close * 0.98, 2)
                orders.append(Order(security=security, money=5_000.0, stop_loss=round(close * 0.996, 2), take_profit=round(close * 1.004, 2)))
                orders.append(Order(security=security, units=5.0, order_type={"limit": {"price": round(close * 0.998, 2)}}, expires=AT_THE_END_OF_THE_DAY))
                orders.append(Order(security=security, units=5.0, order_type={"limit": {"price": limit}}, stop_loss=round(limit * 0.99, 2), take_profit=round(limit * 1.01, 2)))
            decided[nanoseconds_since_1970(moment)] = Decided(orders=tuple(orders))
    return DecidedInTheRun(decide=OrdersOfEachMoment(decided), at=sorted(decided), securities=TEN)


# A replay's results as one number: its fills, its bars that could not tell, its account at each close and its orders
# that traded nothing, each written as CSV with its header.
def fingerprint_of(replayed):
    digest = hashlib.sha256()
    for table in (replayed.fills, replayed.cases_that_cannot_be_told, replayed.at_each_close, replayed.orders_that_traded_nothing):
        digest.update(table.write_csv().encode("utf-8"))
    return digest.hexdigest()[:16]


def replayed_and_timed(name, dataset, decisions, cash, filled_on, until=None):
    started = time.perf_counter()
    replayed = account_replayed(dataset, decisions, PROFILE, cash, filled_on=filled_on, valued_on="1day", until=until)
    took = time.perf_counter() - started
    print(f"\n{name}: {took:.3f} s; {len(decisions.at):,} decisions; {replayed.fills.height:,} fills; {replayed.cases_that_cannot_be_told.height:,} bars that could not tell; fingerprint {fingerprint_of(replayed)}")
    return replayed


def test_the_daily_benchmark_gives_its_pinned_results(real_set):
    replayed = replayed_and_timed("daily brackets on a hundred shares", real_set, daily_brackets(real_set), 100_000_000, "1day")
    assert (replayed.fills.height, replayed.cases_that_cannot_be_told.height, replayed.orders_that_traded_nothing.height) == (262_738, 469, 0)
    assert replayed.time_rule_broken.height == 0 and replayed.account_does_not_balance.height == 0
    assert fingerprint_of(replayed) == "86c880cd8f05b469"


def test_the_minute_benchmark_gives_its_pinned_results(real_set):
    until = datetime(2022, 6, 1, 4, 0, tzinfo=timezone.utc)
    replayed = replayed_and_timed("orders on ten shares every half hour of May 2022, on the minute bars", real_set, minute_orders(real_set), 50_000_000, "1min", until)
    assert (replayed.fills.height, replayed.cases_that_cannot_be_told.height, replayed.orders_that_traded_nothing.height) == (10_797, 14, 1_089)
    assert replayed.time_rule_broken.height == 0 and replayed.account_does_not_balance.height == 0
    assert fingerprint_of(replayed) == "250c51b9b9217b6e"

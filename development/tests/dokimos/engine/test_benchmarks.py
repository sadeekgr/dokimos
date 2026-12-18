"""Times are printed (pytest -s), never fail a run, and compare only on this PC, plugged in."""

import hashlib
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from dokimos.broker.profiles import BrokerProfile
from dokimos.data.declarations import dataset_declared_in
from dokimos.decision.runner import Decided, DecidedInTheRun, account_replayed
from dokimos.engine.run import AT_THE_END_OF_THE_DAY, Order
from dokimos.information.context import AFTER_EVERY_BAR, Context, ServedDataset, nanoseconds_since_1970
from dokimos.information.working_copy import WorkingCopy

DATA = Path(__file__).resolve().parents[4] / "archive" / "data"
CONFIGS = Path(__file__).resolve().parents[3] / "configs"
NEW_YORK = ZoneInfo("America/New_York")
TEN = ("US:SPY@2021-01-04", "US:AAPL@2021-01-04", "US:MSFT@2021-01-04", "US:AMZN@2021-01-04", "US:NVDA@2021-01-04", "US:GOOGL@2021-01-04", "US:FB@2021-01-04", "US:JPM@2021-01-04", "US:XOM@2021-01-04", "US:JNJ@2021-01-04")
HALF_HOURS = [(hour, minute) for hour in range(10, 16) for minute in (0, 30)]
PROFILE = BrokerProfile(name="benchmark", currency="USD", fills_in={"regular": ["market", "limit", "stop"]}, models={
    "latency": {"fixed": {"seconds": 1}}, "fees": {"by_parts": {"per_unit": 0.005, "least": 1.0}}, "spread": {"fixed": {"half_spread_percentage_of_price": 0.01}},
    "slippage": {"by_order_kind": {"market_percentage_of_price": 0.02, "stop_percentage_of_price": 0.05}}, "penetration": {"distance": {"price": 0.01}}, "resolver": "cautious", "event_cash": "as_the_day_starts",
})


@pytest.fixture(scope="module")
def real_set():
    if not (DATA / "refined" / "sp500" / "sessions.parquet").exists():
        pytest.skip(f"the refined set is not on this machine: {DATA / 'refined' / 'sp500'}")
    with WorkingCopy(DATA) as working_copy:
        yield ServedDataset(dataset_declared_in(CONFIGS / "datasets" / "sp500.json"), DATA / "refined" / "sp500", working_copy)


def in_new_york(day, hour, minute):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=NEW_YORK).astimezone(timezone.utc)


class OrdersOfEachMoment:
    def __init__(self, decided_at_each_moment):
        self.decided_at_each_moment = decided_at_each_moment

    def __call__(self, context):
        return self.decided_at_each_moment[context.now]


def last_closes_known(dataset, moment, interval, securities):
    rows = Context([dataset], moment).bars(interval, values=("close",), subjects=list(securities), lookback=1)
    return dict(zip(rows["security"].to_list(), rows["close"].to_list()))


def first_hundred_held_throughout(dataset):
    rows = Context([dataset], AFTER_EVERY_BAR).bars("1day", values=("close",), subjects=dataset.name_of_each_code)
    days = rows.group_by("security").agg(pl.col("day").min().alias("first"), pl.col("day").max().alias("last"))
    return days.filter((pl.col("first") == dataset.days[0]) & (pl.col("last") == dataset.days[-1]))["security"].sort().to_list()[:100]


def daily_brackets(dataset):
    securities = first_hundred_held_throughout(dataset)
    decided = {}
    for day in dataset.days[1:]:
        moment = in_new_york(day, 9, 0)
        closes = last_closes_known(dataset, moment, "1day", securities)
        orders = tuple(Order(security=security, money=10_000.0, stop_loss=round(close * 0.97, 2), take_profit=round(close * 1.03, 2)) for security, close in closes.items())
        decided[nanoseconds_since_1970(moment)] = Decided(orders=orders)
    return DecidedInTheRun(decide=OrdersOfEachMoment(decided), at=sorted(decided), securities=tuple(securities))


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


def fingerprint_of(replayed):
    digest = hashlib.sha256()
    for table in (replayed.fills, replayed.cases_that_cannot_be_told, replayed.at_each_close, replayed.endings):
        digest.update(table.write_csv().encode("utf-8"))
    return digest.hexdigest()[:16]


def replayed_and_timed(name, dataset, decisions, cash, filled_on, until=None):
    started = time.perf_counter()
    replayed = account_replayed(dataset, decisions, PROFILE, cash, "USD", filled_on=filled_on, valued_on="1day", until=until)
    took = time.perf_counter() - started
    print(f"\n{name}: {took:.3f} s; {len(decisions.at):,} decisions; {replayed.fills.height:,} fills; {replayed.cases_that_cannot_be_told.height:,} bars that could not tell; fingerprint {fingerprint_of(replayed)}")
    return replayed


def test_the_daily_benchmark_gives_its_pinned_results(real_set):
    replayed = replayed_and_timed("daily brackets on a hundred shares", real_set, daily_brackets(real_set), 100_000_000, "1day")
    assert (replayed.fills.height, replayed.cases_that_cannot_be_told.height, replayed.endings.filter(~pl.col("traded")).height) == (262_738, 469, 262)
    assert replayed.time_rule_broken.height == 0 and replayed.account_does_not_balance.height == 0
    no_part_of_a_bar_comes_after_the_moment_its_table_says_it_is_known_by = replayed.late.height == 0
    assert no_part_of_a_bar_comes_after_the_moment_its_table_says_it_is_known_by
    assert fingerprint_of(replayed) == "fd0b3497182bb22b"


def test_the_minute_benchmark_gives_its_pinned_results(real_set):
    until = datetime(2022, 6, 1, 4, 0, tzinfo=timezone.utc)
    replayed = replayed_and_timed("orders on ten shares every half hour of May 2022, on the minute bars", real_set, minute_orders(real_set), 50_000_000, "1min", until)
    assert (replayed.fills.height, replayed.cases_that_cannot_be_told.height, replayed.endings.filter(~pl.col("traded")).height) == (10_796, 14, 1_098)
    assert replayed.time_rule_broken.height == 0 and replayed.account_does_not_balance.height == 0
    no_part_of_a_bar_comes_after_the_moment_its_table_says_it_is_known_by = replayed.late.height == 0
    assert no_part_of_a_bar_comes_after_the_moment_its_table_says_it_is_known_by
    assert fingerprint_of(replayed) == "62ae483520df96eb"

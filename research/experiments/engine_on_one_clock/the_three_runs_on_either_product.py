# An experiment, not the product. From the project's root, once for each product:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_on_one_clock/the_three_runs_on_either_product.py before <folder>
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_on_one_clock/the_three_runs_on_either_product.py now <folder>
# A third word names the broker's model of a purchase the cash does not pay in full, for the product now: `refused`,
# its default, or `trimmed`, which buys what the cash pays as the product before does.
#
# The three runs of step 0.1 on the real set, by the product before the step (its copy, kept unchanged in
# research/experiments/the_product_before_step_0_1/) or by the product now. Two products named `dokimos` cannot share
# one Python, so each runs in its own.
#   above_200_days   hold SPY while its close is above the average of its last 200 daily closes; asked at 16:15 New
#                    York each session; 10,000 to start; units in fractions; dividends paid as their day starts
#   above_30_minutes hold SPY while its last one-minute close is above the average of its last 30; asked as each minute
#                    of the regular session of March 2021 ends; the same broker
#   equal_parts      equal parts of 30 securities held every day of the set, none split; stated every fifth session at
#                    16:15; 1,000,000 to start; whole units
# Each run's fills, valuings and the orders that ended with nothing traded are written to the folder as Parquet files;
# its time, best of three, is printed.
import bisect
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl

ROOT = Path(__file__).resolve().parents[3]
PRODUCT = sys.argv[1]
OUT = Path(sys.argv[2])
if PRODUCT == "before":
    sys.path.insert(0, str(ROOT / "research" / "experiments" / "the_product_before_step_0_1" / "development"))
elif PRODUCT != "now":
    raise SystemExit("the product is before or now")

import dokimos._core  # noqa: E402
from dokimos.broker.profiles import BrokerProfile  # noqa: E402
from dokimos.data.declarations import dataset_declared_in  # noqa: E402
from dokimos.information.context import ServedDataset  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402

if PRODUCT == "before":
    from dokimos.engine.run import DecidedInTheRun, account_replayed  # noqa: E402
else:
    from dokimos.decision.execution.market_orders_for_weights import MarketOrdersForWeights  # noqa: E402
    from dokimos.decision.runner import Decided, DecidedInTheRun, account_replayed  # noqa: E402

DATA = ROOT / "archive" / "data"
SET = DATA / "refined" / "sp500"
NEW_YORK = ZoneInfo("America/New_York")
MOMENT = pl.Datetime("ns", "UTC")
MINUTE = 60_000_000_000
FUND = "US:SPY@2021-01-04"
SHORT_OF_CASH = {"not_enough_cash": sys.argv[3]} if len(sys.argv) > 3 else {}
# The product before calls a broker's models its ways, and states no currency: of a profile's fees, or of an account.
MODELS = "ways" if PRODUCT == "before" else "models"
IN_DOLLARS = {} if PRODUCT == "before" else {"currency": "USD"}
ANY_FRACTION = BrokerProfile(name="any_fraction", fills_in={"regular": ["market"]}, **IN_DOLLARS, **{MODELS: {"units": "fractional", "event_cash": "as_the_day_starts", **SHORT_OF_CASH}})
WHOLE_UNITS = BrokerProfile(name="whole_units", fills_in={"regular": ["market"]}, **IN_DOLLARS, **{MODELS: {"event_cash": "as_the_day_starts", **SHORT_OF_CASH}})


def nanoseconds(moment):
    return int(moment.timestamp()) * 1_000_000_000


def sessions():
    return pl.read_parquet(SET / "sessions.parquet").sort("day")


# A daily close counts from `close_known_at`, or, where the set states none, from the end of its day's hours.
def daily_closes_of_the_fund():
    rows = pl.read_parquet(sorted((SET / "bars_1day").glob("*.parquet")), columns=["security", "day", "close", "close_known_at"]).filter(pl.col("security") == FUND)
    rows = rows.join(sessions().select("day", "after_hours_end"), on="day").sort("day")
    return rows["close"].to_list(), rows.select(pl.coalesce("close_known_at", "after_hours_end").dt.epoch("ns"))["close_known_at"].to_list()


# A one-minute close counts from the end of its minute; from 2021-02-22, enough for 30 of them before March.
def minute_closes_of_the_fund():
    files = [SET / "bars_1min" / f"month={month}.parquet" for month in ("2021-02", "2021-03")]
    since = nanoseconds(datetime(2021, 2, 22, tzinfo=timezone.utc))
    rows = pl.read_parquet(files, columns=["security", "start", "close"]).filter(pl.col("security") == FUND).sort("start")
    rows = rows.with_columns((pl.col("start").dt.epoch("ns") + MINUTE).alias("known_from")).filter(pl.col("known_from") > since + MINUTE - 1)
    return rows["close"].to_list(), rows["known_from"].to_list()


def securities_with_every_day(how_many):
    daily = pl.read_parquet(sorted((SET / "bars_1day").glob("*.parquet")), columns=["security", "day"])
    days = daily["day"].n_unique()
    split = set(pl.read_parquet(SET / "splits.parquet")["security"].to_list())
    whole = daily.group_by("security").len().filter(pl.col("len") == days)["security"].sort().to_list()
    return [security for security in whole if security not in split][:how_many]


class AboveItsAverage:
    def __init__(self, closes, known_from, window):
        self.closes, self.known_from, self.window = closes, known_from, window

    def __call__(self, context):
        known = bisect.bisect_right(self.known_from, context.now)
        window = self.closes[max(0, known - self.window): known]
        return {FUND: 1.0 if window and window[-1] > sum(window) / len(window) else 0.0}


class EqualParts:
    def __init__(self, securities):
        self.securities = securities

    def __call__(self, context):
        return {security: 1.0 / len(self.securities) for security in self.securities}


# The product now takes orders only: a strategy of weights names the part that turns them into orders.
class WeightsIntoOrders:
    def __init__(self, weights_of, policy):
        self.weights_of, self.policy = weights_of, policy

    def __call__(self, context):
        return Decided(orders=tuple(self.policy.orders_for(self.weights_of(context), context.portfolio)))


def replayed(dataset, decisions, profile, cash, filled_on, until, fractions):
    if PRODUCT == "before":
        return account_replayed(dataset, decisions, profile, cash, filled_on=filled_on, valued_on="1day", until=until, **IN_DOLLARS)
    in_orders = DecidedInTheRun(decide=WeightsIntoOrders(decisions.decide, MarketOrdersForWeights(fractions=fractions)), at=decisions.at, securities=decisions.securities)
    return account_replayed(dataset, in_orders, profile, cash, filled_on=filled_on, valued_on="1day", until=until, **IN_DOLLARS)


def traded_nothing(run):
    if PRODUCT == "before":
        return run.orders_that_traded_nothing.select("decided_at", "security", pl.lit("traded nothing").alias("ending"))
    return run.endings.filter(~pl.col("traded")).select("decided_at", "security", "ending")


def written_and_timed(name, dataset, decisions, profile, cash, filled_on, until, fractions):
    took = []
    for _ in range(3):
        started = time.perf_counter()
        run = replayed(dataset, decisions, profile, cash, filled_on, until, fractions)
        took.append(time.perf_counter() - started)
    run.fills.select("moment", "security", "units", "price", "fee").write_parquet(OUT / f"{name}_{PRODUCT}_fills.parquet")
    run.at_each_close.write_parquet(OUT / f"{name}_{PRODUCT}_valuings.parquet")
    traded_nothing(run).write_parquet(OUT / f"{name}_{PRODUCT}_traded_nothing.parquet")
    print(f"{name}: {run.fills.height:,} fills; ends at {run.at_each_close['worth'][-1]:,.2f}; best of three {min(took):.3f} s")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    print(f"the product {PRODUCT}, its core {dokimos._core.__file__}")
    days = sessions()["day"].to_list()
    with WorkingCopy(DATA) as working_copy:
        dataset = ServedDataset(dataset_declared_in(ROOT / "development" / "configs" / "datasets" / "sp500.json"), SET, working_copy)
        at_16_15 = [datetime(day.year, day.month, day.day, 16, 15, tzinfo=NEW_YORK) for day in days]
        closes, known_from = daily_closes_of_the_fund()
        decisions = DecidedInTheRun(decide=AboveItsAverage(closes, known_from, 200), at=at_16_15, securities=(FUND,))
        written_and_timed("above_200_days", dataset, decisions, ANY_FRACTION, 10_000, "1day", None, True)

        march = sessions().filter((pl.col("day") >= date(2021, 3, 1)) & (pl.col("day") < date(2021, 4, 1)))
        each_minute = []
        for start, end in zip(march["session_start"].dt.epoch("ns").to_list(), march["session_end"].dt.epoch("ns").to_list()):
            each_minute.extend(range(start + MINUTE, end + 1, MINUTE))
        closes, known_from = minute_closes_of_the_fund()
        decisions = DecidedInTheRun(decide=AboveItsAverage(closes, known_from, 30), at=pl.Series(each_minute, dtype=pl.Int64).cast(MOMENT).to_list(), securities=(FUND,))
        written_and_timed("above_30_minutes", dataset, decisions, ANY_FRACTION, 10_000, "1min", datetime(2021, 4, 1, 4, 0, tzinfo=timezone.utc), True)

        securities = securities_with_every_day(30)
        decisions = DecidedInTheRun(decide=EqualParts(securities), at=at_16_15[::5], securities=tuple(securities))
        written_and_timed("equal_parts", dataset, decisions, WHOLE_UNITS, 1_000_000, "1day", None, False)


if __name__ == "__main__":
    main()

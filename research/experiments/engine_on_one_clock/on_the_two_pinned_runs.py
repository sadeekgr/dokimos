# An experiment, not the product. From the project's root, with the path of the built model on one clock:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_on_one_clock/on_the_two_pinned_runs.py <the model>
#
# The two pinned runs of the product's tests, replayed on the real set by the product's core and by the model on one
# clock, which is told what the dataset states: when each bar's first price is known, and when its other prices are.
# The model records each fill, and each valuing, at the moment its price is known, so its tables carry other moments
# than the core's. They are set side by side on what does not depend on that:
#   the trades          which order traded, of which security, how many units, at what price and fee;
#   the account         its cash and its worth at each valuing, one after another;
#   the units held      of each security at each valuing, one after another.
# And it says how far the moments lie apart, and times both, in turn, best of three.
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine_under_the_limit"))

import the_model  # noqa: E402
from the_model import ROOT, TheModelInPlaceOfTheCore, model_loaded_from  # noqa: E402

import test_benchmarks as pinned  # noqa: E402
from dokimos.broker import profiles  # noqa: E402
from dokimos.data.declarations import dataset_declared_in  # noqa: E402
from dokimos.engine import run  # noqa: E402
from dokimos.information.context import ServedDataset  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402

DATA = ROOT / "archive" / "data"
# A trade, apart from its two moments: the moment it is recorded at, and, for an exit, the moment it reached the broker,
# which is the moment its entry was recorded at.
A_TRADE = ("security", "order", "kind", "units", "price", "fee", "price_shown", "decided_at")
A_CENT = 0.01


def replayed_by(engine, core_in_place, dataset, decisions, cash, filled_on, until):
    started = time.perf_counter()
    if core_in_place is None:
        replayed = engine.account_replayed(dataset, decisions, pinned.PROFILE, cash, filled_on=filled_on, valued_on="1day", until=until)
    else:
        with core_in_place:
            replayed = engine.account_replayed(dataset, decisions, pinned.PROFILE, cash, filled_on=filled_on, valued_on="1day", until=until)
    return replayed, time.perf_counter() - started


def the_same(one, other):
    return "the very same" if one.equals(other) else f"DIFFERENT ({one.height:,} rows against {other.height:,})"


def compared(name, dataset, decisions, cash, filled_on, until, model, told):
    in_place = TheModelInPlaceOfTheCore(model, told, profiles)
    times = {"the product's core": [], "the model on one clock": []}
    for turn in range(3):
        of_the_core, took = replayed_by(run, None, dataset, decisions, cash, filled_on, until)
        times["the product's core"].append(took)
        of_the_model, took = replayed_by(told, in_place, dataset, decisions, cash, filled_on, until)
        times["the model on one clock"].append(took)
    print(f"{name}: {len(decisions.at):,} decisions, {of_the_core.fills.height:,} fills")
    for said, each in times.items():
        print(f"   {said + ':':24} best of three {min(each):.3f} s")
    trades_of_the_core, trades_of_the_model = of_the_core.fills.select(A_TRADE).sort(A_TRADE), of_the_model.fills.select(A_TRADE).sort(A_TRADE)
    print(f"   the trades, apart from their moments: {the_same(trades_of_the_core, trades_of_the_model)}")
    cash_apart = (of_the_model.at_each_close["cash"] - of_the_core.at_each_close["cash"]).abs()
    worth_apart = (of_the_model.at_each_close["worth"] - of_the_core.at_each_close["worth"]).abs()
    print(
        f"   valuings whose cash or worth is more than a cent apart: {((cash_apart > A_CENT) | (worth_apart > A_CENT)).sum():,} of {cash_apart.len():,}"
        f" (cash by {cash_apart.max():,.2f} at the most, worth by {worth_apart.max():,.2f}); at the last valuing, cash {cash_apart[-1]:,.2f} and worth {worth_apart[-1]:,.2f} apart"
    )
    held_by_the_core = of_the_core.units_held.with_columns(valuing=pl.col("moment").rank("dense")).select("valuing", "security", "units")
    held_by_the_model = of_the_model.units_held.with_columns(valuing=pl.col("moment").rank("dense")).select("valuing", "security", "units")
    side_by_side = held_by_the_core.join(held_by_the_model, on=["valuing", "security"], how="full", coalesce=True, suffix="_of_the_model")
    units_apart = side_by_side.filter(pl.col("units").is_null() | pl.col("units_of_the_model").is_null() | (pl.col("units") != pl.col("units_of_the_model")))
    print(f"   holdings that differ at a valuing: {units_apart.height:,} of {held_by_the_core.height:,}")
    for holding in units_apart.head(5).iter_rows(named=True):
        print(f"      valuing {holding['valuing']:,}, {holding['security']}: the core {holding['units']}, the model {holding['units_of_the_model']}")
    for table in ("cases_that_cannot_be_told", "orders_that_traded_nothing"):
        one, other = getattr(of_the_core, table), getattr(of_the_model, table)
        print(f"   {table}: the core {one.height:,} rows, the model {other.height:,}")
    print(f"   the time rule broken: {of_the_model.time_rule_broken.height:,} fills; closes where the account does not balance: {of_the_model.account_does_not_balance.height:,}")
    later = of_the_model.fills.sort(A_TRADE)["moment"] - of_the_core.fills.sort(A_TRADE)["moment"]
    seconds = later.dt.total_seconds()
    print(f"   a fill is recorded later than by the core: by nothing for {(seconds == 0).sum():,} fills; at the middle {seconds.median():,.0f} s; 99 in 100 within {seconds.quantile(0.99):,.0f} s; at the most {seconds.max():,.0f} s; earlier for {(seconds < 0).sum():,}")
    valued_later = (of_the_model.at_each_close["moment"] - of_the_core.at_each_close["moment"]).dt.total_seconds()
    print(f"   a valuing is recorded later: at the middle {valued_later.median():,.0f} s; at the most {valued_later.max():,.0f} s")


def main():
    model = model_loaded_from(sys.argv[1])
    told = the_model.the_model_s_run("the_model_s_run", beside=run)
    with WorkingCopy(DATA) as working_copy:
        real_set = ServedDataset(dataset_declared_in(ROOT / "development" / "configs" / "datasets" / "sp500.json"), DATA / "refined" / "sp500", working_copy)
        compared("daily brackets on a hundred shares", real_set, pinned.daily_brackets(real_set), 100_000_000, "1day", None, model, told)
        until = datetime(2022, 6, 1, 4, 0, tzinfo=timezone.utc)
        compared("orders on ten shares every half hour of May 2022, on the minute bars", real_set, pinned.minute_orders(real_set), 50_000_000, "1min", until, model, told)


if __name__ == "__main__":
    main()

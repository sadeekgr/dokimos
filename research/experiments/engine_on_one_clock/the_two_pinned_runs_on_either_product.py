# An experiment, not the product. From the project's root, once for each product:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_on_one_clock/the_two_pinned_runs_on_either_product.py before <folder>
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_on_one_clock/the_two_pinned_runs_on_either_product.py now <folder>
#
# The two pinned runs of the product's tests, by the product before step 0.1 or by the product now, each with the
# orders its own benchmark file states: brackets on a hundred shares each day, and orders on ten shares every half hour
# of May 2022 on the minute bars. Each run's fills, valuings and the orders that ended with nothing traded are written
# to the folder, as the_three_runs_set_side_by_side.py reads them; its time, best of three, is printed.
import importlib.util
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[3]
PRODUCT = sys.argv[1]
OUT = Path(sys.argv[2])
# The product before states no currency of an account.
IN_DOLLARS = {} if PRODUCT == "before" else {"currency": "USD"}
if PRODUCT == "before":
    PRODUCT_FOLDER = ROOT / "research" / "experiments" / "the_product_before_step_0_1" / "development"
    sys.path.insert(0, str(PRODUCT_FOLDER))
elif PRODUCT == "now":
    PRODUCT_FOLDER = ROOT / "development"
else:
    raise SystemExit("the product is before or now")

from dokimos.data.declarations import dataset_declared_in  # noqa: E402
from dokimos.information.context import ServedDataset  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402

if PRODUCT == "before":
    from dokimos.engine.run import account_replayed  # noqa: E402
else:
    from dokimos.decision.runner import account_replayed  # noqa: E402

DATA = ROOT / "archive" / "data"


def benchmarks_of_the_product():
    specification = importlib.util.spec_from_file_location("benchmarks", PRODUCT_FOLDER / "tests" / "dokimos" / "engine" / "test_benchmarks.py")
    benchmarks = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(benchmarks)
    return benchmarks


def traded_nothing(run):
    if PRODUCT == "before":
        return run.orders_that_traded_nothing.select("decided_at", "security", pl.lit("traded nothing").alias("ending"))
    return run.endings.filter(~pl.col("traded")).select("decided_at", "security", "ending")


def written_and_timed(name, dataset, decisions, profile, cash, filled_on, until):
    took = []
    for _ in range(3):
        started = time.perf_counter()
        run = account_replayed(dataset, decisions, profile, cash, filled_on=filled_on, valued_on="1day", until=until, **IN_DOLLARS)
        took.append(time.perf_counter() - started)
    run.fills.select("moment", "security", "units", "price", "fee").write_parquet(OUT / f"{name}_{PRODUCT}_fills.parquet")
    run.at_each_close.write_parquet(OUT / f"{name}_{PRODUCT}_valuings.parquet")
    traded_nothing(run).write_parquet(OUT / f"{name}_{PRODUCT}_traded_nothing.parquet")
    print(f"{name}: {run.fills.height:,} fills; ends at {run.at_each_close['worth'][-1]:,.2f}; best of three {min(took):.3f} s")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    benchmarks = benchmarks_of_the_product()
    with WorkingCopy(DATA) as working_copy:
        dataset = ServedDataset(dataset_declared_in(ROOT / "development" / "configs" / "datasets" / "sp500.json"), DATA / "refined" / "sp500", working_copy)
        written_and_timed("daily_brackets", dataset, benchmarks.daily_brackets(dataset), benchmarks.PROFILE, 100_000_000, "1day", None)
        written_and_timed("minute_orders", dataset, benchmarks.minute_orders(dataset), benchmarks.PROFILE, 50_000_000, "1min", datetime(2022, 6, 1, 4, 0, tzinfo=timezone.utc))


if __name__ == "__main__":
    main()

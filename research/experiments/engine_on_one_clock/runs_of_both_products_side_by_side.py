# An experiment, not the product. From the project's root, after the_three_runs_on_either_product.py, or
# the_two_pinned_runs_on_either_product.py, has written both products' tables to <folder>:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_on_one_clock/runs_of_both_products_side_by_side.py <folder> <run> ...
#
# Sets each run's fills side by side: on the day each was made, its security, its units and its price, since the
# product now writes a fill at the moment its price is known and the product before at its bar's start. Lists the fills
# only one product made, the first of each kind, and the orders that ended with nothing traded.
import sys
from pathlib import Path

import polars as pl

FOLDER = Path(sys.argv[1])
RUNS = sys.argv[2:]
SHOWN = 12


def fills_of(name, product):
    fills = pl.read_parquet(FOLDER / f"{name}_{product}_fills.parquet")
    day = pl.col("moment").dt.convert_time_zone("America/New_York").dt.date().alias("day")
    return fills.select(day, pl.col("moment").dt.convert_time_zone("America/New_York").dt.strftime("%H:%M").alias("at"), "security", "units", "price", "fee")


def set_side_by_side(name):
    before, now = fills_of(name, "before"), fills_of(name, "now")
    on = ["day", "security", "units", "price"]
    both = before.join(now.select(on), on=on, how="semi")
    only_before = before.join(now.select(on), on=on, how="anti")
    only_now = now.join(before.select(on), on=on, how="anti")
    print(f"\n{name}: {before.height:,} fills before, {now.height:,} now; {both.height:,} of those before made now on the same day, of the same units at the same price")
    worth_before = pl.read_parquet(FOLDER / f"{name}_before_valuings.parquet")["worth"][-1]
    worth_now = pl.read_parquet(FOLDER / f"{name}_now_valuings.parquet")["worth"][-1]
    print(f"   ends at {worth_before:,.2f} before and {worth_now:,.2f} now")
    print(f"   only before: {only_before.height:,}; only now: {only_now.height:,}")
    with pl.Config(tbl_rows=SHOWN, tbl_cols=8, tbl_width_chars=160):
        print(only_before.head(SHOWN))
        print(only_now.head(SHOWN))
    for product in ("before", "now"):
        ended = pl.read_parquet(FOLDER / f"{name}_{product}_traded_nothing.parquet")
        print(f"   ended with nothing traded, {product}: {ended.height:,}", ended.group_by("ending").len().sort("ending").rows())


def main():
    for name in RUNS:
        set_side_by_side(name)


if __name__ == "__main__":
    main()

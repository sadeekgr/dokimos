# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_instant_by_instant/published_in_order.py
#
# Your question of 2026-12-03: the refined set is sorted, so how can a later bar be known before an earlier one?
# A set is sorted by the time its bars are OF: a bar's day, or its start. The gap found on 2026-12-02 is about another
# time: when each price became KNOWN. A set can be sorted by the first and still hold a price that was published
# before a price of an earlier bar. This counts, on the whole refined set, whether that ever happens.
from pathlib import Path

import polars as pl

SET = Path(__file__).resolve().parents[3] / "archive" / "data" / "refined" / "sp500"


def main():
    sessions = pl.read_parquet(SET / "sessions.parquet")
    daily = pl.concat([pl.read_parquet(file, columns=["security", "day", "open_known_at", "close_known_at"]) for file in sorted((SET / "bars_1day").glob("*.parquet"))])
    daily = daily.join(sessions.select("day", "after_hours_end"), on="day").sort("security", "day").with_columns(
        first_known=pl.coalesce("open_known_at", "after_hours_end"), others_known=pl.coalesce("close_known_at", "after_hours_end"),
    )
    sorted_by_day = daily.with_columns(day_before=pl.col("day").shift(1).over("security")).filter(pl.col("day_before").is_not_null() & (pl.col("day") <= pl.col("day_before"))).height
    before_the_bar_before = daily.with_columns(
        whole_of_the_bar_before=pl.max_horizontal("first_known", "others_known").shift(1).over("security"),
    ).filter(pl.col("whole_of_the_bar_before").is_not_null() & (pl.col("first_known") < pl.col("whole_of_the_bar_before"))).height
    others_before_its_first = daily.filter(pl.col("others_known") < pl.col("first_known")).height
    no_moment_for_the_first = daily.filter(pl.col("open_known_at").is_null()).height
    print(f"daily bars: {daily.height:,} bars of {daily['security'].n_unique():,} securities")
    print(f"   bars out of order by their day, within a security:                                {sorted_by_day:,}")
    print(f"   bars whose first price is known before all of the bar before it is known:        {before_the_bar_before:,}")
    print(f"   bars whose other prices are known before their own first price:                   {others_before_its_first:,} ({no_moment_for_the_first:,} bars state no moment for their first price, which then counts from the end of the day's hours)")
    out_of_order, bars_in_all, months = 0, 0, 0
    for file in sorted((SET / "bars_1min").glob("*.parquet")):
        minutes = pl.read_parquet(file, columns=["security", "start"])
        out_of_order += minutes.with_columns(before=pl.col("start").shift(1).over("security")).filter(pl.col("before").is_not_null() & (pl.col("start") <= pl.col("before"))).height
        bars_in_all += minutes.height
        months += 1
    print(f"one-minute bars: {bars_in_all:,} bars in {months} months. Each is known as its minute ends, so a later bar is known before an earlier one only where the bars themselves are out of order: {out_of_order:,}")


if __name__ == "__main__":
    main()

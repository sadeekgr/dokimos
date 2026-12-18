# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/what_a_run_shows/how_often_a_bar_is_missing.py
#
# The engine takes a bar's first trade to come as the bar starts. Where a stretch of time has no bar at all, nothing
# traded in it. A decision made inside a stretch can be shown something that rests on a later trade only where that is
# in doubt: where a bar may or may not come. This counts how often a member of the index has no bar where it could have
# one, in the regular session:
#   by the day     session days from a security's first daily bar to its last with no daily bar;
#   by the minute  minutes of the regular session with no minute bar, on the days a security has a daily bar, in three
#                  months (June 2021, 2023 and 2025).
import sys
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[3]
SET = ROOT / "archive" / "data" / "refined" / "sp500"
MONTHS = ("2021-06", "2023-06", "2025-06")


def main():
    sessions = pl.read_parquet(SET / "sessions.parquet")
    print("the sessions table states:", sessions.columns)
    days = sessions["day"].sort()
    daily = pl.read_parquet(sorted((SET / "bars_1day").glob("*.parquet")), columns=["security", "day"])
    spans = daily.group_by("security").agg(pl.col("day").min().alias("first"), pl.col("day").max().alias("last"), pl.len().alias("bars"))
    place = {day: number for number, day in enumerate(days.to_list())}
    spans = spans.with_columns((pl.col("last").replace_strict(place, return_dtype=pl.Int64) - pl.col("first").replace_strict(place, return_dtype=pl.Int64) + 1).alias("session_days"))
    missing_days = spans["session_days"].sum() - spans["bars"].sum()
    print(f"by the day:    {spans['bars'].sum():,} daily bars of {spans.height:,} securities; {missing_days:,} session days between a security's first bar and its last have no bar ({missing_days / spans['session_days'].sum():.4%})")

    minutes_of_each_day = sessions.select("day", ((pl.col("session_end") - pl.col("session_start")).dt.total_minutes()).alias("minutes"))
    for month in MONTHS:
        bars = pl.scan_parquet(SET / "bars_1min" / f"month={month}.parquet").select("security", "start")
        in_session = (
            bars.with_columns(pl.col("start").dt.convert_time_zone("America/New_York").dt.date().alias("day"))
            .join(sessions.lazy().select("day", "session_start", "session_end"), on="day")
            .filter((pl.col("start") >= pl.col("session_start")) & (pl.col("start") < pl.col("session_end")))
            .group_by("security", "day").agg(pl.len().alias("bars"))
            .collect()
        )
        with_a_daily_bar = in_session.join(daily, on=["security", "day"]).join(minutes_of_each_day, on="day")
        could_be, there = with_a_daily_bar["minutes"].sum(), with_a_daily_bar["bars"].sum()
        whole_days = with_a_daily_bar.filter(pl.col("bars") == pl.col("minutes")).height
        print(
            f"by the minute, {month}: {there:,} bars of {could_be:,} minutes of the regular session, so {could_be - there:,} minutes have no bar ({(could_be - there) / could_be:.3%}); "
            f"{whole_days:,} of {with_a_daily_bar.height:,} security-days have a bar in every minute"
        )
        by_security = with_a_daily_bar.group_by("security").agg((1 - pl.col("bars").sum() / pl.col("minutes").sum()).alias("missing")).sort("missing", descending=True)
        print(f"   the most: {', '.join(f'{name} {share:.1%}' for name, share in by_security.head(3).rows())}; half of the securities miss {by_security['missing'].median():.3%} or less")


main()

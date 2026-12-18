# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_on_one_clock/by_when_each_daily_bar_is_known.py
#
# A table that orders fill on states its slots, and a deadline for each: the moment by which its bar, if it comes, is
# known at the latest. A part of a bar made known after its deadline is listed as late and never handed out. For the
# set's daily bars, three deadlines a declaration could state are set against the moments the set itself states for each
# day's first price (`open_known_at`) and its other prices (`close_known_at`); where the set states none, the price is
# served from the end of the day's hours. For each deadline: how many first prices and how many closes would come late.
from pathlib import Path

import polars as pl

SET = Path(__file__).resolve().parents[3] / "archive" / "data" / "refined" / "sp500"
MINUTE = 60_000_000_000


def late_after(known, deadline):
    return (pl.col(known) > pl.col(deadline)).sum()


def main():
    sessions = pl.read_parquet(SET / "sessions.parquet").select("day", "session_start", "session_end", "after_hours_end")
    bars = pl.read_parquet(sorted((SET / "bars_1day").glob("*.parquet")), columns=["security", "day", "open_known_at", "close_known_at"]).join(sessions, on="day")
    nanoseconds = [column for column in bars.columns if column not in ("security", "day")]
    bars = bars.with_columns(pl.col(nanoseconds).dt.epoch("ns"))
    print(f"{bars.height:,} daily bars of {bars['security'].n_unique():,} securities")
    print(f"the set states no moment for the first price of {bars['open_known_at'].null_count():,} of them, and none for the close of {bars['close_known_at'].null_count():,}")
    served = bars.with_columns(
        pl.coalesce("open_known_at", "after_hours_end").alias("first_price_known"), pl.coalesce("close_known_at", "after_hours_end").alias("other_prices_known"),
        (pl.col("session_end") + 30 * MINUTE).alias("thirty_minutes_after_the_session"),
    )
    minutes_after_the_start = ((pl.col("open_known_at") - pl.col("session_start")) / MINUTE).alias("minutes")
    minutes_after_the_end = ((pl.col("close_known_at") - pl.col("session_end")) / MINUTE).alias("minutes")
    for what, minutes in (("the first price, after the session starts", minutes_after_the_start), ("the close, after the session ends", minutes_after_the_end)):
        stated = served.select(minutes).drop_nulls()["minutes"]
        print(f"{what}: at the earliest {stated.min():.0f} minutes, at the middle {stated.median():.0f}, at the latest {stated.max():.0f}")
    print(f"first prices stated as known after their own day's close: {served.filter(pl.col('open_known_at') > pl.col('close_known_at')).height:,}")
    for deadline, said in (("session_end", "as the session ends"), ("thirty_minutes_after_the_session", "thirty minutes after the session ends"), ("after_hours_end", "the end of the day's hours")):
        late = served.select(late_after("first_price_known", deadline).alias("first"), late_after("other_prices_known", deadline).alias("other")).row(0)
        print(f"a deadline of {said}: {late[0]:,} first prices and {late[1]:,} closes come late")


if __name__ == "__main__":
    main()

# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_under_the_limit/how_long_until_a_day_s_prices_are_all_known.py
#
# The model replays the market only as far as every price it needs is known. Where orders wait in many securities at a
# day's open, the fills at that open are shown once the last of those first prices is known; and so for the close. This
# counts, on the refined set's daily bars, how long that is: for each session, the moment the last first price of the
# index's members becomes known, counted from the session's start, and the moment the last closing price does, counted
# from its end. And the same for a few sizes of a holding drawn by chance, since few strategies hold every member.
import random
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[3]
SET = ROOT / "archive" / "data" / "refined" / "sp500"
SIZES = (1, 10, 100)
DRAWS = 20


def spread_of(seconds, said):
    print(f"   {said}: middle {seconds.median():,.0f} s; 9 days in 10 within {seconds.quantile(0.9):,.0f} s; 99 in 100 within {seconds.quantile(0.99):,.0f} s; the worst {seconds.max():,.0f} s")


def latest_of_each_day(daily):
    return daily.group_by("day").agg(pl.col("until_its_first_price").max(), pl.col("until_its_last_price").max(), pl.len().alias("securities")).sort("day")


def main():
    daily = pl.read_parquet(sorted((SET / "bars_1day").glob("*.parquet")), columns=["security", "day", "start", "end", "open_known_at", "close_known_at"])
    sessions = pl.read_parquet(SET / "sessions.parquet").select("day", "after_hours_end")
    daily = daily.join(sessions, on="day").with_columns(
        (pl.coalesce("open_known_at", "after_hours_end") - pl.col("start")).dt.total_seconds().alias("until_its_first_price"),
        (pl.coalesce("close_known_at", "after_hours_end") - pl.col("end")).dt.total_seconds().alias("until_its_last_price"),
    )
    members = pl.read_parquet(SET / "sp500_membership.parquet")
    print(f"{daily.height:,} daily bars of {daily['security'].n_unique():,} securities over {daily['day'].n_unique():,} sessions; a value with no moment stated counts from the end of the day's hours")
    print(f"the membership table states: {members.columns}")
    of_every_security = latest_of_each_day(daily)
    print(f"every security with a bar that day ({of_every_security['securities'].median():,.0f} at the middle):")
    spread_of(of_every_security["until_its_first_price"], "until the last first price is known, after the session starts")
    spread_of(of_every_security["until_its_last_price"], "until the last closing price is known, after the session ends")
    securities = daily["security"].unique().sort().to_list()
    chance = random.Random(0)
    for size in SIZES:
        first, last = [], []
        for draw in range(DRAWS):
            held = chance.sample(securities, size)
            of_these = latest_of_each_day(daily.filter(pl.col("security").is_in(held)))
            first.append(of_these["until_its_first_price"])
            last.append(of_these["until_its_last_price"])
        print(f"{size} securities drawn by chance, {DRAWS} draws:")
        spread_of(pl.concat(first), "until the last first price is known, after the session starts")
        spread_of(pl.concat(last), "until the last closing price is known, after the session ends")


if __name__ == "__main__":
    main()

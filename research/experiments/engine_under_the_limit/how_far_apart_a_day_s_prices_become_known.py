# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_under_the_limit/how_far_apart_a_day_s_prices_become_known.py
#
# If each fill counts from the moment its own price is known, two fills at one day's open can count a minute or more
# apart: a sale in one security and a purchase in another. Then the sale's money is not there yet when the purchase is
# made. This counts how often that would be, on the refined set's daily bars: for each bar, how long after the earliest
# first price of its day its own first price becomes known; and the same for the day's last prices.
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[3]
SET = ROOT / "archive" / "data" / "refined" / "sp500"


def shares_of(daily, column, said):
    behind = daily.with_columns((pl.col(column) - pl.col(column).min().over("day")).dt.total_seconds().alias("behind"))["behind"]
    bars = behind.len()
    print(
        f"   {said}: with the day's earliest {(behind == 0).sum() / bars:.2%}; one minute behind {(behind == 60).sum() / bars:.2%}; "
        f"two to five minutes {((behind > 60) & (behind <= 300)).sum() / bars:.2%}; five minutes to an hour {((behind > 300) & (behind <= 3600)).sum() / bars:.2%}; more {(behind > 3600).sum() / bars:.3%}"
    )


def main():
    daily = pl.read_parquet(sorted((SET / "bars_1day").glob("*.parquet")), columns=["security", "day", "start", "end", "open_known_at", "close_known_at"])
    sessions = pl.read_parquet(SET / "sessions.parquet").select("day", "after_hours_end")
    daily = daily.join(sessions, on="day").with_columns(pl.coalesce("open_known_at", "after_hours_end").alias("first_known"), pl.coalesce("close_known_at", "after_hours_end").alias("last_known"))
    print(f"{daily.height:,} daily bars over {daily['day'].n_unique():,} sessions")
    shares_of(daily, "first_known", "a day's first price")
    shares_of(daily, "last_known", "a day's last price")
    by_year = daily.with_columns(pl.col("day").dt.year().alias("year"))
    for year in sorted(by_year["year"].unique().to_list()):
        of_the_year = by_year.filter(pl.col("year") == year)
        late = of_the_year.with_columns((pl.col("last_known") - pl.col("end")).dt.total_seconds().alias("after_the_end"))
        print(f"   {year}: a day's last price known more than a minute after the session ends on {(late['after_the_end'] > 60).sum() / late.height:.1%} of its bars; more than five minutes on {(late['after_the_end'] > 300).sum() / late.height:.1%}")


if __name__ == "__main__":
    main()

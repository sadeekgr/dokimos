# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_under_the_limit/when_a_day_s_prices_are_known.py
#
# The dataset states, for each value of a daily bar, when it became known: its first price in `open_known_at`, and its
# highest, its lowest and its last in `close_known_at`. Today's engine takes a bar's first price as known as the bar
# starts, and its last as known as the bar ends. This counts how far the dataset's own statement lies from each, over
# every daily bar of the refined set.
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[3]
SET = ROOT / "archive" / "data" / "refined" / "sp500"


def spread_of(seconds, said):
    stated = seconds.drop_nulls()
    print(
        f"{said}: {stated.len():,} bars state it, {seconds.null_count():,} do not; in seconds: least {stated.min():,.0f}, middle {stated.median():,.0f}, "
        f"99 in 100 within {stated.quantile(0.99):,.0f}, most {stated.max():,.0f}; exactly as the engine takes it: {(stated == 0).sum():,} bars; before it: {(stated < 0).sum():,} bars"
    )


def main():
    daily = pl.read_parquet(sorted((SET / "bars_1day").glob("*.parquet")), columns=["security", "day", "start", "end", "open_known_at", "close_known_at"])
    print(f"{daily.height:,} daily bars")
    spread_of((daily["open_known_at"] - daily["start"]).dt.total_seconds(), "a day's first price, after the bar starts")
    spread_of((daily["close_known_at"] - daily["end"]).dt.total_seconds(), "a day's last price, after the bar ends")


if __name__ == "__main__":
    main()

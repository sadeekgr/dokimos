# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_instant_by_instant/which_price_inside_a_bar.py
#
# The rule for which price an order gets: an order the broker has before a bar starts gets the bar's first price; an
# order that arrives while a bar is under way gets that bar's last price. The other choice for the second case would be
# the next bar's first price. How far apart are the two on the real data? And how far can a bar's last price be from
# the price at the moment the order arrived, which the bar does not tell?
#
# Measured on the refined S&P 500 set, in hundredths of a percent of the price (1 = 0.01%):
#   between a bar's last price and the next bar's first, for one-minute bars of the regular session that follow each
#   other with no minute missing, over May 2022, and for the daily bars of every year;
#   between a bar's first price and its last, which is the most the bar's last price can be away from the price at
#   any moment inside it.
from pathlib import Path

import polars as pl

SET = Path(__file__).resolve().parents[3] / "archive" / "data" / "refined" / "sp500"
HUNDREDTHS_OF_A_PERCENT = 10_000


def said(name, apart):
    apart = apart.drop_nulls()
    print(f"   {name:64} {apart.len():>11,} pairs; the very same price: {100 * (apart == 0).sum() / apart.len():>5.1f} %; at the middle {apart.median():>6.2f}; 9 in 10 within {apart.quantile(0.9):>7.2f}; 99 in 100 within {apart.quantile(0.99):>8.2f}")


def main():
    sessions = pl.read_parquet(SET / "sessions.parquet")
    minutes = pl.read_parquet(SET / "bars_1min" / "month=2022-05.parquet", columns=["security", "start", "open", "close"])
    minutes = minutes.with_columns(day=pl.col("start").dt.convert_time_zone("America/New_York").dt.date()).join(sessions, on="day")
    minutes = minutes.filter((pl.col("start") >= pl.col("session_start")) & (pl.col("start") < pl.col("session_end"))).sort("security", "start")
    minutes = minutes.with_columns(
        next_open=pl.col("open").shift(-1).over("security"), next_start=pl.col("start").shift(-1).over("security"),
    )
    follows = minutes.filter(pl.col("next_start") == pl.col("start").dt.offset_by("1m"))
    print("One-minute bars of the regular session, May 2022, every security of the set (in hundredths of a percent of the price):")
    said("a minute's last price against the next minute's first", ((follows["next_open"] - follows["close"]).abs() / follows["close"] * HUNDREDTHS_OF_A_PERCENT))
    said("a minute's first price against its own last", ((minutes["close"] - minutes["open"]).abs() / minutes["open"] * HUNDREDTHS_OF_A_PERCENT))
    daily = pl.concat([pl.read_parquet(file, columns=["security", "day", "open", "close"]) for file in sorted((SET / "bars_1day").glob("*.parquet"))]).sort("security", "day")
    daily = daily.with_columns(next_open=pl.col("open").shift(-1).over("security"))
    print("Daily bars, 2021 to 2026, every security of the set:")
    said("a day's last price against the next day's first", ((daily["next_open"] - daily["close"]).abs() / daily["close"] * HUNDREDTHS_OF_A_PERCENT))
    said("a day's first price against its own last", ((daily["close"] - daily["open"]).abs() / daily["open"] * HUNDREDTHS_OF_A_PERCENT))


if __name__ == "__main__":
    main()

# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/when_a_fill_takes_effect/when_the_first_trade_of_a_bar_comes.py
#
# Your question of 2026-12-02: a bar's highest, lowest and last price are known as it ends, but is its first price not
# known the moment it starts?
#
# A bar's first price is the price of the first trade made inside it. The bar is stamped with the moment it starts, and
# that stamp is not the moment of the trade. Two things are shown on the set's own one-minute bars, regular session:
#   1. how many trades a minute holds. A minute with one trade has one price, and that trade can have come at any of
#      its sixty seconds. With n trades spread evenly, the first comes after about 60 / (n + 1) seconds;
#   2. real hours whose first trade comes minutes after the hour starts, printed minute by minute.
import sys
from datetime import date
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[3]
SET = ROOT / "archive" / "data" / "refined" / "sp500"
STEPS = ((1, "one trade"), (2, "two trades"), (5, "three to five"), (11, "six to eleven"), (59, "twelve to 59"), (10**9, "sixty or more"))


def of_the_session(file, sessions, columns):
    bars = pl.read_parquet(file, columns=columns)
    bars = bars.with_columns(day=pl.col("start").dt.convert_time_zone("America/New_York").dt.date()).join(sessions, on="day")
    return bars.filter((pl.col("start") >= pl.col("session_start")) & (pl.col("start") < pl.col("session_end")))


def trades_in_a_minute(months):
    sessions = pl.read_parquet(SET / "sessions.parquet")
    files = sorted((SET / "bars_1min").glob("*.parquet"))
    files = files[:: max(1, len(files) // months)][:months] if months else files
    counted, not_stated = None, 0
    for file in files:
        bars = of_the_session(file, sessions, ["security", "start", "trades"])
        not_stated += bars["trades"].null_count()
        of_the_month = bars.drop_nulls("trades").group_by("trades").len()
        counted = of_the_month if counted is None else pl.concat([counted, of_the_month]).group_by("trades").agg(pl.col("len").sum())
    in_all = counted["len"].sum()
    print(f"1. One-minute bars of the regular session, {len(files)} months: {in_all:,} bars that state their number of trades ({not_stated:,} do not).")
    print(f"   {'Trades in the minute':24} {'Bars':>14} {'Part':>9}   The first trade comes, at the middle, about")
    before = 0
    for most, name in STEPS:
        rows = counted.filter((pl.col("trades") > before) & (pl.col("trades") <= most))
        bars = rows["len"].sum()
        middle = rows.sort("trades").with_columns(running=pl.col("len").cum_sum()).filter(pl.col("running") >= bars / 2)["trades"][0] if bars else 0
        after = f"{60 / (middle + 1):.0f} seconds into the minute" if bars else ""
        print(f"   {name:24} {bars:>14,} {100 * bars / in_all:>8.2f}%   {after}")
        before = most
    few = counted.filter(pl.col("trades") <= 11)["len"].sum()
    print(f"   So in {100 * few / in_all:.1f}% of the minutes that traded, the first trade comes five seconds or more after the minute starts, if trades are spread evenly.")


def clock(moment):
    return moment.astimezone().strftime("%H:%M") if False else moment.strftime("%H:%M")


def hours_that_open_late(month, how_many):
    sessions = pl.read_parquet(SET / "sessions.parquet")
    bars = of_the_session(SET / "bars_1min" / f"month={month}.parquet", sessions, ["security", "start", "open", "close", "trades"])
    bars = bars.with_columns(hour=pl.col("start").dt.truncate("1h"), local=pl.col("start").dt.convert_time_zone("America/New_York"))
    whole = bars.filter((pl.col("hour") >= pl.col("session_start")) & (pl.col("hour") + pl.duration(hours=1) <= pl.col("session_end")))
    firsts = whole.group_by("security", "hour").agg(first=pl.col("start").min()).with_columns(late=(pl.col("first") - pl.col("hour")).dt.total_minutes())
    chosen = firsts.filter((pl.col("late") >= 4) & (pl.col("late") <= 12)).sort("hour", "security").head(how_many)
    print(f"2. Real hours of {month} whose first trade comes minutes after the hour starts. Each line is a one-minute bar of the set; a minute with no line had no trade.")
    for security, hour, first, late in chosen.iter_rows():
        around = bars.filter((pl.col("security") == security) & (pl.col("start") >= hour - pl.duration(minutes=3)) & (pl.col("start") <= first + pl.duration(minutes=1))).sort("start")
        local_hour = around.filter(pl.col("start") == first)["local"][0].replace(minute=0)
        print(f"   {security.split('@')[0].split(':')[1]} on {local_hour.date()}, the hour from {local_hour.strftime('%H:%M')}: no trade for {late} minutes. Its first trade is in the minute from {(local_hour.replace(minute=late)).strftime('%H:%M')}.")
        for local, opens, closes, trades in around.select("local", "open", "close", "trades").iter_rows():
            print(f"      {local.strftime('%H:%M')}   first price {opens:>9.2f}   last price {closes:>9.2f}   trades {trades}")
        the_open = around.filter(pl.col("start") == first)["open"][0]
        print(f"      The hourly bar from {local_hour.strftime('%H:%M')} has {the_open:.2f} as its first price. At {local_hour.strftime('%H:%M')}:00 nobody had traded at it, and nobody could know that anybody would.")


def main():
    trades_in_a_minute(int(sys.argv[1]) if len(sys.argv) > 1 else 0)
    hours_that_open_late("2021-03", 2)


if __name__ == "__main__":
    main()

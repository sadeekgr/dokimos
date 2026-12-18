# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/when_a_fill_takes_effect/how_soon_a_first_price_is_known.py
#
# The question behind "does a fill at a bar's first price count from the bar's start, or from the moment that price is
# known": how far apart are the two, in the data we have?
#
# A bar's first price is the price of its first trade. That trade happens at or after the bar's start, and the bar
# does not say when. Finer bars narrow it down: the first one-minute bar that exists inside a longer bar holds that
# first trade, so the first price is known for sure as that minute ends. Three things are counted on the whole set,
# the regular session only:
#   1. the daily bars: how long after the day's bar starts the set says its first price is known;
#   2. hourly bars, as they would be built from the one-minute bars (10:00 to 11:00, and so on): how long after the
#      hour starts its first minute with a trade ends;
#   3. the one-minute bars: how many minutes of the session have no trade at all.
import sys
import time
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[3]
SET = ROOT / "archive" / "data" / "refined" / "sp500"
STEPS = ((60, "a minute"), (300, "one to five minutes"), (1800, "five to thirty minutes"), (10**9, "more than thirty minutes"))


def by_how_long(seconds, of):
    left, lines = seconds, []
    before = -1
    for most, name in STEPS:
        count = seconds.filter((seconds > before) & (seconds <= most)).len()
        lines.append(f"      {name:28} {count:>12,}   {100 * count / of:7.3f} %")
        before = most
    return "\n".join(lines)


def daily_bars():
    sessions = pl.read_parquet(SET / "sessions.parquet")
    bars = pl.concat([pl.read_parquet(file, columns=["security", "day", "start", "open_known_at"]) for file in sorted((SET / "bars_1day").glob("*.parquet"))])
    bars = bars.join(sessions.select("day", "after_hours_end"), on="day").with_columns(after=(pl.coalesce("open_known_at", "after_hours_end") - pl.col("start")).dt.total_seconds())
    print(f"1. The daily bars: {bars.height:,} bars of {bars['security'].n_unique()} securities. How long after the bar starts (the session's start) its first price is known, as the set states it:")
    print(by_how_long(bars["after"], bars.height))
    late = bars.filter(pl.col("after") > 300)
    print(f"   securities with at least one day whose first price is known more than five minutes late: {late['security'].n_unique()}; the latest: {late['after'].max() / 60:.0f} minutes")


def one_month(file, sessions):
    bars = pl.read_parquet(file, columns=["security", "start"])
    bars = bars.with_columns(day=pl.col("start").dt.convert_time_zone("America/New_York").dt.date()).join(sessions, on="day")
    bars = bars.filter((pl.col("start") >= pl.col("session_start")) & (pl.col("start") < pl.col("session_end")))
    # A security's sessions, and the minutes each has: those of the session, whether or not a bar is there.
    of_each_day = bars.group_by("security", "day").agg(bars=pl.len(), minutes=((pl.col("session_end") - pl.col("session_start")).dt.total_minutes()).first(), session_start=pl.col("session_start").first(), session_end=pl.col("session_end").first())
    # The whole clock hours inside the session: from the first hour that starts at or after the session's start.
    hours = bars.with_columns(hour=pl.col("start").dt.truncate("1h")).filter((pl.col("hour") >= pl.col("session_start")) & (pl.col("hour") + pl.duration(hours=1) <= pl.col("session_end")))
    firsts = hours.group_by("security", "hour").agg(first=pl.col("start").min())
    known_after = ((firsts["first"] - firsts["hour"]).dt.total_seconds() + 60)
    first_hour = pl.col("session_start").dt.truncate("1h") + pl.when(pl.col("session_start").dt.truncate("1h") < pl.col("session_start")).then(pl.duration(hours=1)).otherwise(pl.duration(hours=0))
    whole_hours = of_each_day.select(((pl.col("session_end") - first_hour).dt.total_minutes() // 60).alias("hours"))["hours"].sum()
    return known_after, int(whole_hours), int(of_each_day["bars"].sum()), int(of_each_day["minutes"].sum())


def hourly_and_minute_bars(months):
    sessions = pl.read_parquet(SET / "sessions.parquet")
    files = sorted((SET / "bars_1min").glob("*.parquet"))
    if months:
        files = files[:: max(1, len(files) // months)][:months]
    known_after, whole_hours, bars, minutes = [], 0, 0, 0
    for file in files:
        of_the_month = one_month(file, sessions)
        known_after.append(of_the_month[0])
        whole_hours, bars, minutes = whole_hours + of_the_month[1], bars + of_the_month[2], minutes + of_the_month[3]
    known_after = pl.concat(known_after)
    print(f"2. Hourly bars as they would be built from the one-minute bars, {len(files)} months: {whole_hours:,} whole hours of the regular session, over every security and session with a bar.")
    print("   How long after the hour starts its first price is known for sure (the end of its first minute with a trade):")
    print(by_how_long(known_after, whole_hours))
    print(f"      {'no trade in the whole hour':28} {whole_hours - known_after.len():>12,}   {100 * (whole_hours - known_after.len()) / whole_hours:7.3f} %")
    print(f"3. The one-minute bars: {minutes:,} minutes of the regular session over those securities and sessions; {minutes - bars:,} of them, {100 * (minutes - bars) / minutes:.2f} %, have no trade.")


def main():
    started = time.perf_counter()
    daily_bars()
    hourly_and_minute_bars(int(sys.argv[1]) if len(sys.argv) > 1 else 0)
    print(f"{time.perf_counter() - started:.0f} s")


if __name__ == "__main__":
    main()

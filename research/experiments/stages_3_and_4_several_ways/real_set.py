# An experiment, not the product. The refined S&P 500 set, read straight from its files for the builds of this folder.
#
# One thing here is not as the product should be: the files are read plainly, with polars, and the rule for when a
# value is known is written out again below. In the product this is the information layer's job, from the dataset's
# own description (step 5 of the plan of changes). The rule, as the set states it:
#   a daily bar's first price is known at `open_known_at`, its other prices at `close_known_at`; a value with no moment
#   stated counts from the end of the day's hours;  a one-minute bar is known as its minute ends;
#   a day starts as its session's pre-market starts: a dividend and a split take effect then.
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

import cases
from held_bars import Bar
from run import Dividend, Split
from table_clock import StretchesListed, StretchesOfOneLength

SET = cases.ROOT / "archive" / "data" / "refined" / "sp500"
NEW_YORK = ZoneInfo("America/New_York")
MINUTE = 60_000_000_000
FUND = "US:SPY@2021-01-04"


def sessions():
    return pl.read_parquet(SET / "sessions.parquet").sort("day")


def moment_on(day, hour, minute):
    return int(datetime(day.year, day.month, day.day, hour, minute, tzinfo=NEW_YORK).timestamp()) * 1_000_000_000


def as_nanoseconds(column):
    return pl.col(column).dt.epoch("ns")


def daily_rows(securities):
    rows = pl.concat([pl.read_parquet(file) for file in sorted((SET / "bars_1day").glob("*.parquet"))]).filter(pl.col("security").is_in(securities))
    return rows.join(sessions().select("day", "after_hours_end"), on="day").with_columns(
        first_known=pl.coalesce("open_known_at", "after_hours_end").dt.epoch("ns"), others_known=pl.coalesce("close_known_at", "after_hours_end").dt.epoch("ns"),
        starts=as_nanoseconds("start"), ends=as_nanoseconds("end"),
    ).sort("security", "day")


# The daily bars of some securities with the moments their prices became known, and the clock of their table: one
# stretch for each session, known at the latest by the end of that day's hours.
def daily_bars(securities):
    rows, days = daily_rows(securities), sessions()
    bars_of_each = []
    for security in securities:
        its = rows.filter(pl.col("security") == security)
        bars_of_each.append([Bar(*row) for row in its.select("starts", "ends", "open", "high", "low", "close", "first_known", "others_known").iter_rows()])
    table_clock = StretchesListed(days["session_start"].dt.epoch("ns").to_list(), days["session_end"].dt.epoch("ns").to_list(), days["after_hours_end"].dt.epoch("ns").to_list())
    return bars_of_each, table_clock


def minute_rows(securities, months):
    rows = pl.concat([pl.read_parquet(SET / "bars_1min" / f"month={month}.parquet", columns=["security", "start", "open", "high", "low", "close"]).filter(pl.col("security").is_in(securities)) for month in months])
    return rows.with_columns(starts=as_nanoseconds("start")).sort("security", "start")


# The one-minute bars of the regular session, each known as its minute ends, and the clock of their table.
def minute_bars_of_the_regular_session(securities, months):
    rows = minute_rows(securities, months).with_columns(day=pl.col("start").dt.convert_time_zone("America/New_York").dt.date()).join(sessions(), on="day")
    rows = rows.filter((pl.col("start") >= pl.col("session_start")) & (pl.col("start") < pl.col("session_end"))).sort("security", "start")
    bars_of_each = []
    for security in securities:
        its = rows.filter(pl.col("security") == security)
        bars_of_each.append([Bar(start, start + MINUTE, opens, high, low, closes, start + MINUTE, start + MINUTE) for start, opens, high, low, closes in its.select("starts", "open", "high", "low", "close").iter_rows()])
    first = min(bars[0].start for bars in bars_of_each if bars)
    return bars_of_each, StretchesOfOneLength(first, MINUTE, MINUTE)


def moment_each_day_starts():
    days = sessions()
    return dict(zip(days["day"].to_list(), days["pre_market_start"].dt.epoch("ns").to_list()))


def moment_a_day_starts(day, starts_of_each_session):
    return starts_of_each_session[day] if day in starts_of_each_session else moment_on(day, 4, 0)


def dividends(securities):
    starts = moment_each_day_starts()
    rows = pl.read_parquet(SET / "cash_dividends.parquet").filter(pl.col("security").is_in(securities))
    return [Dividend(moment_a_day_starts(day, starts), securities.index(security), cash) for security, day, cash in rows.select("security", "ex_date", "cash_per_share").iter_rows()]


def splits(securities):
    starts = moment_each_day_starts()
    rows = pl.read_parquet(SET / "splits.parquet").filter(pl.col("security").is_in(securities))
    return [Split(moment_a_day_starts(day, starts), securities.index(security), new) for security, day, new in rows.select("security", "ex_date", "new_shares_per_old_share").iter_rows()]


# What a strategy reads of the daily bars: each security's closes in the order they became known, each with the moment
# it became known.
def daily_closes(securities):
    rows = daily_rows(securities)
    closes = {}
    for security in securities:
        its = rows.filter(pl.col("security") == security)
        closes[security] = {"close": its["close"].to_numpy().copy(), "known_from": its["others_known"].to_numpy().copy()}
    return closes


# The same of the one-minute bars, the hours before and after the session included, as the Context serves them today.
def minute_closes(securities, months):
    rows = minute_rows(securities, months)
    closes = {}
    for security in securities:
        its = rows.filter(pl.col("security") == security)
        closes[security] = {"close": its["close"].to_numpy().copy(), "known_from": (its["starts"].to_numpy() + MINUTE)}
    return closes


def securities_with_every_day(how_many, with_no_split=True):
    daily = pl.concat([pl.read_parquet(file, columns=["security", "day"]) for file in sorted((SET / "bars_1day").glob("*.parquet"))])
    days = daily["day"].n_unique()
    split = set(pl.read_parquet(SET / "splits.parquet")["security"].to_list()) if with_no_split else set()
    whole = daily.group_by("security").len().filter(pl.col("len") == days)["security"].sort().to_list()
    return [security for security in whole if security not in split][:how_many]


def known_times_in_order(known_from):
    return bool(np.all(known_from[1:] >= known_from[:-1]))

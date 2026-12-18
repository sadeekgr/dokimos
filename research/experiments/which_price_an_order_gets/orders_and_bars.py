# An experiment, not the product. What the scripts of this folder share: the securities, their one-minute bars, the
# coarser bars built from them, and the moments orders are sent at.
#
# The data: one year of the refined S&P 500 set, regular session only. Sixty securities with a bar on every session of
# the year and no split in it: the 20 that trade the most, 20 from the middle, the 20 that trade the least.
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[3]
SET = ROOT / "archive" / "data" / "refined" / "sp500"
NEW_YORK = ZoneInfo("America/New_York")
SECOND = 1_000_000_000
MINUTE = 60 * SECOND
HOUR = 60 * MINUTE
YEAR = 2023
IN_EACH_GROUP = 20
SEED = 20261203

AS_IT_STARTS, TWO_SECONDS_IN, THIRTY_SECONDS_IN, AT_THE_MIDDLE, A_SECOND_BEFORE_THE_END, BY_CHANCE, AFTER_THE_SESSION = (
    "as the bar starts", "2 seconds in", "30 seconds in", "at its middle", "a second before it ends", "at a second drawn by chance", "a quarter of an hour after the session",
)


def months():
    return [f"{YEAR}-{month:02d}" for month in range(1, 13)]


def sessions_of_the_year():
    return pl.read_parquet(SET / "sessions.parquet").filter(pl.col("day").dt.year() == YEAR).sort("day")


def of_the_session(rows, sessions):
    rows = rows.with_columns(day=pl.col("start").dt.convert_time_zone("America/New_York").dt.date()).join(sessions.select("day", "session_start", "session_end"), on="day")
    return rows.filter((pl.col("start") >= pl.col("session_start")) & (pl.col("start") < pl.col("session_end")))


# The securities with a bar on every session of the year and no split in it, in three groups by how much they trade.
def three_groups(sessions, say=True):
    counted = []
    for month in months():
        rows = of_the_session(pl.read_parquet(SET / "bars_1min" / f"month={month}.parquet", columns=["security", "start", "trades"]), sessions)
        counted.append(rows.group_by("security").agg(bars=pl.len(), trades=pl.col("trades").sum(), days=pl.col("day").n_unique()))
    whole = pl.concat(counted).group_by("security").agg(pl.col("bars").sum(), pl.col("trades").sum(), pl.col("days").sum())
    split = pl.read_parquet(SET / "splits.parquet").filter(pl.col("ex_date").dt.year().is_in([YEAR, YEAR + 1]))["security"].to_list()
    whole = whole.filter((pl.col("days") == len(sessions)) & ~pl.col("security").is_in(split)).sort("trades", "security", descending=[True, False])
    names = whole["security"].to_list()
    middle = len(names) // 2 - IN_EACH_GROUP // 2
    groups = {"the 20 that trade the most": names[:IN_EACH_GROUP], "20 from the middle": names[middle:middle + IN_EACH_GROUP], "the 20 that trade the least": names[-IN_EACH_GROUP:]}
    if say:
        minutes_in_all = sum(int((ends - starts).total_seconds()) // 60 for starts, ends in zip(sessions["session_start"].to_list(), sessions["session_end"].to_list()))
        print(f"The year {YEAR}: {len(sessions)} sessions. Securities with a bar on every session and no split:")
        for name, securities in groups.items():
            its = whole.filter(pl.col("security").is_in(securities))
            print(f"   {name}: a one-minute bar in {100 * its['bars'].sum() / (minutes_in_all * len(securities)):.1f}% of the session's minutes; {its['trades'].sum() / its['bars'].sum():,.0f} trades in a minute that traded")
    return groups


def minute_rows(securities, sessions):
    parts = []
    for month in months():
        rows = pl.read_parquet(SET / "bars_1min" / f"month={month}.parquet", columns=["security", "start", "open", "high", "low", "close", "trades"]).filter(pl.col("security").is_in(securities))
        parts.append(of_the_session(rows, sessions))
    rows = pl.concat(parts)
    return rows.with_columns(at=pl.col("start").dt.epoch("ns"), session_from=pl.col("session_start").dt.epoch("ns"), session_to=pl.col("session_end").dt.epoch("ns")).sort("security", "at")


# Bars of one length built from the one-minute bars: the first of a session starts `first_after` after the session
# does, and only whole bars inside the session are built. Each bar keeps the minute of its first and of its last trade.
def bars_built(rows, length, first_after):
    placed = rows.with_columns(first=pl.col("session_from") + first_after).filter(pl.col("at") >= pl.col("first")).with_columns(place=(pl.col("at") - pl.col("first")) // length)
    placed = placed.filter(pl.col("first") + (pl.col("place") + 1) * length <= pl.col("session_to"))
    built = placed.group_by("security", "day", "place", maintain_order=True).agg(
        start=(pl.col("first") + pl.col("place") * length).first(), open=pl.col("open").first(), high=pl.col("high").max(), low=pl.col("low").min(), close=pl.col("close").last(),
        first_minute=pl.col("at").min(), last_minute=pl.col("at").max(),
    )
    return built.with_columns(end=pl.col("start") + length).sort("security", "start")


# The set's own daily bars. The first price is taken as made in the session's first minute that traded. The last price
# is the official close, which is made as the session ends or after: it is stamped with the session's end.
def daily_bars(securities, sessions, rows):
    daily = pl.read_parquet(SET / "bars_1day" / f"year={YEAR}.parquet", columns=["security", "day", "open", "high", "low", "close"]).filter(pl.col("security").is_in(securities))
    firsts = rows.group_by("security", "day").agg(first_minute=pl.col("at").min())
    daily = daily.join(sessions.select("day", start=pl.col("session_start").dt.epoch("ns"), end=pl.col("session_end").dt.epoch("ns")), on="day").join(firsts, on=["security", "day"], how="left")
    return daily.with_columns(first_minute=pl.coalesce("first_minute", "start"), last_minute=pl.col("end")).sort("security", "start")


def session_moments(sessions):
    return sessions["session_start"].dt.epoch("ns").to_numpy(), sessions["session_end"].dt.epoch("ns").to_numpy()


# The start of every stretch a table of bars of one length has in the year, whether or not a security has a bar there.
def stretches_of(sessions, length, first_after):
    starts, lengths = [], []
    for opens, closes in zip(*session_moments(sessions)):
        if length is None:
            starts.append(opens)
            lengths.append(closes - opens)
            continue
        start = opens + first_after
        while start + length <= closes:
            starts.append(start)
            lengths.append(length)
            start += length
    return np.array(starts, dtype=np.int64), np.array(lengths, dtype=np.int64)


def arrivals_of(pattern, starts, lengths, chance):
    if pattern == AS_IT_STARTS:
        return starts.copy()
    if pattern == TWO_SECONDS_IN:
        return starts + 2 * SECOND
    if pattern == THIRTY_SECONDS_IN:
        return starts + 30 * SECOND
    if pattern == AT_THE_MIDDLE:
        return starts + (lengths // (2 * SECOND)) * SECOND
    if pattern == A_SECOND_BEFORE_THE_END:
        return starts + lengths - SECOND
    if pattern == BY_CHANCE:
        return starts + chance.integers(1, lengths // SECOND, endpoint=False) * SECOND
    return starts + lengths + 15 * MINUTE


def arrays_of(table, security, columns):
    its = table.filter(pl.col("security") == security)
    return tuple(its[column].to_numpy() for column in columns)


def clock(moment, seconds=True):
    return datetime.fromtimestamp(int(moment) / SECOND, NEW_YORK).strftime("%Y-%m-%d %H:%M:%S" if seconds else "%H:%M")

# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_instant_by_instant/on_the_real_set.py
#
# How much do the design choices matter on real prices, with the moments those prices really became known? The test
# engine is run on the refined S&P 500 set, read straight from its files, with one plain strategy that keeps the cash
# short on purpose: equal weights in a fixed list of securities, the account fully invested, stated again at a set
# pace. Every time it is stated, the securities that rose are sold down and those that fell are bought up, and the
# sales must pay for the purchases.
#
# Part 1, by the day: 30 securities that have a bar on every day and no split, from 2021-01-04 to 2026-03-31, weights
#   stated every fifth session at 16:15 New York, orders filled on the daily bars. A day's first price is known when
#   the set says (60 seconds or more after the open), its other prices when the set says.
# Part 2, by the minute: 5 of them over May 2022, weights stated every half hour of the regular session, orders filled
#   on the one-minute bars, each known as its minute ends.
#
# In each part the first row is what today's engine takes for granted (a first price known as its bar starts, the
# others as it ends), with today's rule for what cannot be paid. The other rows change one thing at a time.
import sys
import time
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from the_test_engine import Bar, Decided, Design, Order, Run  # noqa: E402

SET = HERE.parents[2] / "archive" / "data" / "refined" / "sp500"
NEW_YORK = ZoneInfo("America/New_York")
MINUTE = 60_000_000_000
CASH = 1_000_000.0


def moment_on(day, hour, minute):
    return int(datetime(day.year, day.month, day.day, hour, minute, tzinfo=NEW_YORK).timestamp()) * 1_000_000_000


def securities_with_every_day_and_no_split(how_many):
    daily = pl.concat([pl.read_parquet(file, columns=["security", "day"]) for file in sorted((SET / "bars_1day").glob("*.parquet"))])
    days = daily["day"].n_unique()
    split = set(pl.read_parquet(SET / "splits.parquet")["security"].to_list())
    whole = daily.group_by("security").len().filter(pl.col("len") == days)["security"].sort().to_list()
    return [security for security in whole if security not in split][:how_many], days


def daily_bars_of(securities):
    sessions = pl.read_parquet(SET / "sessions.parquet")
    rows = pl.concat([pl.read_parquet(file) for file in sorted((SET / "bars_1day").glob("*.parquet"))]).filter(pl.col("security").is_in(securities))
    rows = rows.join(sessions.select("day", "after_hours_end"), on="day").with_columns(
        first_known=pl.coalesce("open_known_at", "after_hours_end").dt.epoch("ns"), others_known=pl.coalesce("close_known_at", "after_hours_end").dt.epoch("ns"),
        starts=pl.col("start").dt.epoch("ns"), ends=pl.col("end").dt.epoch("ns"),
    ).sort("security", "day")
    bars_of_each = []
    for security in securities:
        its = rows.filter(pl.col("security") == security)
        bars_of_each.append([Bar(*row) for row in its.select("starts", "ends", "open", "high", "low", "close", "first_known", "others_known").iter_rows()])
    return bars_of_each, sessions["day"].to_list()


def minute_bars_of(securities, month):
    sessions = pl.read_parquet(SET / "sessions.parquet")
    rows = pl.read_parquet(SET / "bars_1min" / f"month={month}.parquet").filter(pl.col("security").is_in(securities))
    rows = rows.with_columns(day=pl.col("start").dt.convert_time_zone("America/New_York").dt.date()).join(sessions, on="day")
    rows = rows.filter((pl.col("start") >= pl.col("session_start")) & (pl.col("start") < pl.col("session_end"))).with_columns(starts=pl.col("start").dt.epoch("ns")).sort("security", "start")
    bars_of_each = []
    for security in securities:
        its = rows.filter(pl.col("security") == security)
        bars_of_each.append([Bar(start, start + MINUTE, opens, high, low, closes, start + MINUTE, start + MINUTE) for start, opens, high, low, closes in its.select("starts", "open", "high", "low", "close").iter_rows()])
    days = sorted(set(rows["day"].to_list()))
    return bars_of_each, days


def as_today_s_engine_takes_it(bars_of_each):
    return [[replace(bar, first_price_known_at=bar.start, other_prices_known_at=bar.end) for bar in bars] for bars in bars_of_each]


# Equal weights, stated again at some of the moments it is asked at; at every moment it notes the part of the account
# that is cash, as it is shown.
class EqualWeights:
    def __init__(self, securities, stated_at):
        self.securities, self.stated_at, self.number, self.part_in_cash = securities, set(stated_at), 0, []

    def __call__(self, shown):
        worth = shown.cash + sum(units * price for units, price in zip(shown.units, shown.last_prices) if units)
        self.part_in_cash.append(shown.cash / worth)
        if shown.now not in self.stated_at:
            return Decided()
        orders = []
        for security in range(self.securities):
            self.number += 1
            orders.append(Order(self.number, security, share=1.0 / self.securities))
        return Decided(tuple(orders))


def measured(name, bars_of_each, design, asked_at, stated_at, stretches):
    started = time.perf_counter()
    strategy = EqualWeights(len(bars_of_each), stated_at)
    run = Run(bars_of_each, design, CASH, strategy, asked_at, stretches=stretches).replayed()
    took = time.perf_counter() - started
    worth = run.cash + sum(units * price for units, price in zip(run.units, run.last_prices) if units)
    # "short": the purchases the cash could not pay in full as their price became known. "missing": the money each of
    # them was short of then, on average. "in cash": the part of the account in cash at the moments it is asked, on
    # average and at the most, the first tenth of the moments left out.
    short = len(run.purchases_the_cash_could_not_pay)
    in_cash = strategy.part_in_cash[len(strategy.part_in_cash) // 10:]
    missing = run.missing_as_they_came / max(short, 1)
    print(f"   {name:58} {worth:>14,.2f} {100 * sum(in_cash) / len(in_cash):>8.3f} % {100 * max(in_cash):>7.2f} % {len(run.fills):>8,} {short:>9,} {missing:>10,.0f} {took:>6.1f} s")
    return worth


DESIGNS = (
    ("today's engine: prices as it takes them, the rest dropped", Design(when_cash_is_short="the rest is dropped"), True),
    ("prices when they are known, the rest dropped", Design(when_cash_is_short="the rest is dropped"), False),
    ("... the rest waits (as it is to be built)", Design(), False),
    ("... the whole order waits", Design(when_cash_is_short="the whole order waits"), False),
    ("... refused", Design(when_cash_is_short="refused"), False),
    ("... the rest waits, all of an instant together", Design(in_one_instant="all together, sales first"), False),
    ("... the rest waits, one pass only", Design(repeated_until_nothing_trades=False), False),
    ("... the rest waits, purchases first", Design(in_one_instant="purchases first"), False),
    ("... the rest waits, the earlier weight kept", Design(a_weight_stated_again="kept"), False),
    ("... the rest waits, a weight sized as it fills", Design(a_weight_stated_again="sized as it fills"), False),
)
HEAD = f"   {'':58} {'worth at the end':>14} {'in cash':>10} {'at most':>9} {'fills':>8} {'short':>9} {'missing':>10} {'time':>8}"


def main():
    securities, days_in_all = securities_with_every_day_and_no_split(30)
    print(f"Part 1. By the day: {len(securities)} securities with a bar on each of the {days_in_all:,} days and no split, equal weights stated every fifth session at 16:15, 1,000,000 to start, whole units")
    bars_of_each, days = daily_bars_of(securities)
    asked_at = [moment_on(day, 16, 15) for day in days[:-1]]
    stated_at = asked_at[::5]
    print(HEAD)
    for name, design, as_today in DESIGNS:
        measured(name, as_today_s_engine_takes_it(bars_of_each) if as_today else bars_of_each, design, asked_at, stated_at, None)

    few = securities[:5]
    bars_of_each, days = minute_bars_of(few, "2022-05")
    print(f"Part 2. By the minute: {len(few)} of them over the {len(days)} sessions of May 2022 ({sum(len(bars) for bars in bars_of_each):,} one-minute bars), equal weights stated every half hour of the regular session")
    asked_at = []
    for day in days:
        opens = moment_on(day, 9, 30)
        asked_at.extend(opens + half_hour * 30 * MINUTE for half_hour in range(13))
    first = min(bars[0].start for bars in bars_of_each)
    print(HEAD)
    for name, design, as_today in DESIGNS:
        stretches = (first, MINUTE, 0 if as_today else MINUTE)
        measured(name, as_today_s_engine_takes_it(bars_of_each) if as_today else bars_of_each, design, asked_at, asked_at, stretches)


if __name__ == "__main__":
    main()

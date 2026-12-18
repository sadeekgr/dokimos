# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/when_a_fill_takes_effect/on_hourly_bars_three_ways.py
#
# Your example, on real prices: hourly bars, an order sent at ten with no delay. It gets the hour's first price in
# every case. The question is the moment from which the account has that fill, and the strategy is told of it.
#
# Hourly bars are built from the set's one-minute bars (10:00 to 11:00, and so on to 16:00). The same bars are handed
# to the engine with three statements of when an hour's first price is known:
#   A  as the hour starts              what today's engine takes for granted
#   B  as its first minute that traded ends    what the set's daily bars state: the finest data there is, used to say
#                                      when the first price is surely known
#   C  as the hour ends                a table that states nothing finer than the bar
# The strategy reacts to its own fills, so the moment it is told of one matters: each session at ten it buys 10 units of
# each security at the market; as soon as it is shown that purchase, it sends a sale of those units with a limit 0.3%
# above the price it paid; at three it cancels what is still waiting and sells what it holds. It is asked every minute.
#
# A last run fills the same strategy on the one-minute bars themselves: the nearest to what happened that this data can
# give.
import sys
from datetime import date
from pathlib import Path

import polars as pl

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "stages_3_and_4_several_ways"))

import cases  # noqa: E402,F401  (it puts the folders of the engine written afresh on the path)
import real_set  # noqa: E402
from broker import BrokerSettings, Decided  # noqa: E402
from builds import AS_DECIDED  # noqa: E402
from held_bars import Bar  # noqa: E402
from table_clock import StretchesListed  # noqa: E402
from waiting_orders import Order  # noqa: E402

MINUTE = 60_000_000_000
HOUR = 60 * MINUTE
MONTHS = ("2021-03", "2021-04", "2021-05")
CASH = 1_000_000.0


def minutes_of_the_session(securities):
    rows = real_set.minute_rows(securities, MONTHS).with_columns(day=pl.col("start").dt.convert_time_zone("America/New_York").dt.date()).join(real_set.sessions(), on="day")
    return rows.filter((pl.col("start") >= pl.col("session_start")) & (pl.col("start") < pl.col("session_end"))).sort("security", "start")


# The hourly bars of each security, each with the end of its first minute that traded.
def hourly_bars(rows, securities):
    hours = rows.with_columns(hour=pl.col("start").dt.truncate("1h")).filter((pl.col("hour") >= pl.col("session_start")) & (pl.col("hour") + pl.duration(hours=1) <= pl.col("session_end")))
    built = hours.group_by("security", "hour", maintain_order=True).agg(
        open=pl.col("open").first(), high=pl.col("high").max(), low=pl.col("low").min(), close=pl.col("close").last(), first_minute=pl.col("starts").min(),
    ).with_columns(start=pl.col("hour").dt.epoch("ns"))
    return [built.filter(pl.col("security") == security).select("start", "open", "high", "low", "close", "first_minute").rows() for security in securities]


def stated(hours_of_each, first_price_known):
    bars_of_each = []
    for hours in hours_of_each:
        bars = []
        for start, opens, high, low, closes, first_minute in hours:
            known = {"as the hour starts": start, "as its first minute that traded ends": first_minute + MINUTE, "as the hour ends": start + HOUR}[first_price_known]
            bars.append(Bar(start, start + HOUR, opens, high, low, closes, known, start + HOUR))
        bars_of_each.append(bars)
    return bars_of_each


class BuysAtTenAndSendsItsOwnTakeProfit:
    def __init__(self, securities, at_ten, at_three):
        self.securities, self.at_ten, self.at_three = securities, set(at_ten), set(at_three)
        self.number, self.its_sales, self.reacted_at = 0, set(), []

    def __call__(self, shown):
        orders, cancelled = [], []
        for fill in shown.fills:
            if fill.units > 0.0:
                self.number += 1
                self.its_sales.add(self.number)
                orders.append(Order(self.number, fill.security, -fill.units, "limit", round(fill.price * 1.003, 2)))
                self.reacted_at.append((shown.now, fill.security))
        if shown.now in self.at_ten:
            for security in range(self.securities):
                self.number += 1
                orders.append(Order(self.number, security, 10.0))
        if shown.now in self.at_three:
            cancelled = [number for number, security, left in shown.waiting if number in self.its_sales]
            for security, units in enumerate(shown.units):
                if units > 0.0:
                    self.number += 1
                    orders.append(Order(self.number, security, -units))
        return Decided(tuple(orders), tuple(cancelled))


def one_run(name, bars_of_each, table_clock, moments, at_ten, at_three, known_for_sure):
    strategy = BuysAtTenAndSendsItsOwnTakeProfit(len(bars_of_each), at_ten, at_three)
    run = AS_DECIDED.replayed(bars_of_each, table_clock, CASH, strategy, moments, BrokerSettings())
    broker = run.broker
    at_its_limit = sum(1 for fill in broker.fills if fill.what == "limit")
    worth = broker.account.cash + sum(units * price for units, price in zip(broker.account.units, broker.last_closes) if units)
    # How long after ten the strategy reacted to its purchase, and how often before the minute data can vouch for it.
    after_ten, too_soon = [], 0
    for moment, security in strategy.reacted_at:
        ten = max(each for each in at_ten if each <= moment)
        after_ten.append((moment - ten) // MINUTE)
        too_soon += moment < known_for_sure.get((security, ten), moment)
    after_ten.sort()
    middle = after_ten[len(after_ten) // 2] if after_ten else 0
    print(f"   {name:58} {len(broker.fills):>6,} fills; {at_its_limit:>5,} sales at their limit; gain {worth - CASH:>10,.2f}; told of its purchase {middle:>3} minutes after ten at the middle; reacted before the trade is known to have happened: {too_soon:,} of {len(after_ten):,}")
    return sorted((fill.security, fill.units, fill.price) for fill in broker.fills)


def one_group(name, securities):
    rows = minutes_of_the_session(securities)
    hours_of_each = hourly_bars(rows, securities)
    days = real_set.sessions().filter((pl.col("day") >= date(2021, 3, 1)) & (pl.col("day") < date(2021, 6, 1)))
    at_ten = [real_set.moment_on(day, 10, 0) for day in days["day"].to_list()]
    at_three = [real_set.moment_on(day, 15, 0) for day in days["day"].to_list()]
    moments = []
    for ten in at_ten:
        moments.extend(ten + minute * MINUTE for minute in range(361))
    starts = sorted({hour[0] for hours in hours_of_each for hour in hours})
    table_clock = StretchesListed(starts, [start + HOUR for start in starts], [start + HOUR for start in starts])
    known_for_sure = {(security, hour[0]): hour[5] + MINUTE for security, hours in enumerate(hours_of_each) for hour in hours}
    late = sum(1 for hours in hours_of_each for hour in hours if hour[5] > hour[0])
    print(f"{name}: {len(securities)} securities, {len(days)} sessions, {sum(len(hours) for hours in hours_of_each):,} hourly bars; in {late:,} of them the first trade comes a minute or more after the hour starts.")
    fills = {}
    for first_price_known in ("as the hour starts", "as its first minute that traded ends", "as the hour ends"):
        fills[first_price_known] = one_run("hourly bars, a first price known " + first_price_known, stated(hours_of_each, first_price_known), table_clock, moments, at_ten, at_three, known_for_sure)
    print(f"      the very same trades (each security's units and prices, whatever the moment written on them), A and B: {fills['as the hour starts'] == fills['as its first minute that traded ends']}; B and C: {fills['as its first minute that traded ends'] == fills['as the hour ends']}")
    minute_bars, minute_clock = real_set.minute_bars_of_the_regular_session(securities, MONTHS)
    one_run("the one-minute bars themselves", minute_bars, minute_clock, moments, at_ten, at_three, {})


def thinly_traded(how_many):
    files = [real_set.SET / "bars_1min" / f"month={month}.parquet" for month in MONTHS]
    rows = pl.concat([pl.read_parquet(file, columns=["security", "start"]) for file in files])
    rows = rows.with_columns(day=pl.col("start").dt.convert_time_zone("America/New_York").dt.date()).join(real_set.sessions(), on="day")
    rows = rows.filter((pl.col("start") >= pl.col("session_start")) & (pl.col("start") < pl.col("session_end")))
    counted = rows.group_by("security").agg(bars=pl.len(), days=pl.col("day").n_unique()).filter(pl.col("days") == pl.col("days").max()).sort("bars")
    return counted["security"].to_list()[:how_many]


def main():
    one_group("Five securities that trade every minute", real_set.securities_with_every_day(5))
    one_group("The five securities that trade the most thinly", thinly_traded(5))


if __name__ == "__main__":
    main()

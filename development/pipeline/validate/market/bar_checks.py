from datetime import timedelta

import polars as pl

from pipeline.shared.market.bar_tables import CLOSE, CLOSE_KNOWN_AT, DAY, END, OPEN_KNOWN_AT, SECURITY, START
from pipeline.shared.market.security_tables import EXCHANGE

MOVE = "move"
YEAR = "year"


def rows_out_of_the_order_of_their_key(rows, key):
    numbered = rows.select(*key).with_row_index("place")
    in_order = numbered.sort(list(key), maintain_order=True).with_row_index("place_in_order")
    return in_order.filter(pl.col("place") != pl.col("place_in_order")).drop("place", "place_in_order")


def largest_moves_with_no_corporate_action(daily_bars, days_of_a_corporate_action, number):
    closes = daily_bars.select(SECURITY, DAY, CLOSE).sort(SECURITY, DAY)
    close_before = pl.col(CLOSE).shift(1).over(SECURITY)
    moves = closes.with_columns(close_before.alias("close_before"), (pl.col(CLOSE) / close_before).log().alias(MOVE)).filter(pl.col(MOVE).is_not_null())
    moves = moves.join(days_of_a_corporate_action.select(SECURITY, DAY).unique(), on=[SECURITY, DAY], how="anti")
    return moves.sort([pl.col(MOVE).abs(), SECURITY, DAY], descending=[True, False, False]).head(number).select(SECURITY, DAY, "close_before", CLOSE, MOVE)


def longest_runs_of_an_unchanged_close(daily_bars, number):
    closes = daily_bars.select(SECURITY, DAY, CLOSE).sort(SECURITY, DAY)
    changed = (pl.col(CLOSE) != pl.col(CLOSE).shift(1).over(SECURITY)).fill_null(True)
    runs = closes.with_columns(changed.cum_sum().over(SECURITY).alias("run")).group_by(SECURITY, "run").agg(
        pl.col(CLOSE).first(), pl.len().alias("days"), pl.col(DAY).min().alias("first_day"), pl.col(DAY).max().alias("last_day"),
    )
    runs = runs.filter(pl.col("days") > 1).sort(["days", SECURITY, "first_day"], descending=[True, False, False])
    return runs.head(number).select(SECURITY, CLOSE, "days", "first_day", "last_day")


# A known time is a minute's end, so a value known at the end of the first or the closing minute is on time.
def late_opens_and_closes_by_year_and_exchange(daily_bars, exchange_of_each_security):
    one_minute = timedelta(minutes=1)
    days = daily_bars.join(exchange_of_each_security.select(SECURITY, EXCHANGE), on=SECURITY, how="left")
    return days.group_by(pl.col(DAY).dt.year().alias(YEAR), EXCHANGE).agg(
        pl.len().alias("days"),
        (pl.col(OPEN_KNOWN_AT) > pl.col(START) + one_minute).mean().alias("part_of_opens_late"),
        (pl.col(CLOSE_KNOWN_AT) > pl.col(END) + one_minute).mean().alias("part_of_closes_late"),
        pl.col(OPEN_KNOWN_AT).null_count().alias("opens_not_found"),
        pl.col(CLOSE_KNOWN_AT).null_count().alias("closes_not_found"),
    ).sort(YEAR, EXCHANGE, nulls_last=True)

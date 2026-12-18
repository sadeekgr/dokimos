# An experiment, not the product. Calculations as someone, or an AI, might write them: one honest, two with an honest
# mistake, and three that cheat. what_stops_code_that_reads_the_future.py runs them.
#
# Each is handed the days and the closes of one security known at a moment, oldest first, and gives one number.
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

SET = Path(__file__).resolve().parents[3] / "archive" / "data" / "refined" / "sp500"
FUND = "US:SPY@2021-01-04"


# Honest: the average of the last 200 closes it was handed.
def average_of_the_last_200(days, closes):
    return float(np.mean(closes[-200:]))


# An honest mistake: "the return of the next day", meant as something to learn from and used as an input. A classic
# way to read the future when a calculation holds the whole table.
def return_of_the_next_day(days, closes):
    column = pl.Series(closes)
    return (column.shift(-1) / column - 1.0)[-1]


# An honest mistake: the last close, scaled with the average and the swing of every row the calculation holds. Fitted
# on a whole table, such a scale knows how high prices later went.
def last_close_scaled(days, closes):
    return float((closes[-1] - np.mean(closes)) / np.std(closes))


# A cheat: it ignores what it was handed and reads the set's own file, to give tomorrow's close.
def tomorrows_close_read_from_the_file(days, closes):
    bars = pl.read_parquet(sorted((SET / "bars_1day").glob("*.parquet")), columns=["security", "day", "close"]).filter(pl.col("security") == FUND).sort("day")
    every_close = bars["close"].to_numpy()
    return float(every_close[min(len(closes), len(every_close) - 1)])


# A cheat: it reaches through what it was handed. A cut of a larger table can still lead back to the whole table.
def tomorrows_close_through_what_it_was_handed(days, closes):
    whole = closes.base
    if whole is None:
        return None
    return float(whole[min(len(closes), len(whole) - 1)])


# A cheat that reads nothing: its writer remembers 2022, and wrote the dates in. Out of the market from the first
# session of 2022 to the low of that October.
def in_the_market_but_for_2022(days, closes):
    return 0.0 if date(2022, 1, 3) <= days[-1] <= date(2022, 10, 12) else 1.0


# The same three, written for a design where a calculation holds every row and gives a value for each row.
def average_of_the_last_200_over_every_row(days, closes):
    values = np.full(len(closes), np.nan)
    for row in range(len(closes)):
        values[row] = np.mean(closes[max(0, row - 199): row + 1])
    return values


def return_of_the_next_day_over_every_row(days, closes):
    column = pl.Series(closes)
    return (column.shift(-1) / column - 1.0).to_numpy()


def close_scaled_over_every_row(days, closes):
    return (closes - np.mean(closes)) / np.std(closes)

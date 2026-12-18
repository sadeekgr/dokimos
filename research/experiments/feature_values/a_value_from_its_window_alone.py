# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/feature_values/a_value_from_its_window_alone.py
#
# The question. A strategy declares what it reads, and a feature may use only that: for a 200-bar average, the last 200
# closes its Context serves. Is a value computed over a whole history at once that same value, to the last bit, or does
# it also depend on rows the strategy never asked for?
#
# Three ways of computing the same 200-bar average of the real set's daily closes are set side by side:
#   sliding    Polars' rolling mean over the whole history of a security. It keeps a running sum from the first row on.
#   windowed   each row's own window summed by itself (numpy over a view of the windows; nothing is carried along).
#   step       what a strategy would do at a moment: read the last 200 closes through a Context at that moment, and
#              average them with the same function as `windowed`.
import random
import sys
import time
from pathlib import Path

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "development"))

from dokimos.data.declarations import dataset_declared_in  # noqa: E402
from dokimos.information.context import AFTER_EVERY_BAR, Context, ServedDataset  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402

DATA = ROOT / "archive" / "data"
WINDOWS = (20, 200)
ROWS_LEFT_OUT_AT_THE_START = 37


def sliding(closes, window):
    return pl.Series(closes).rolling_mean(window).to_numpy()


# Each row's value from its own window alone: a table of windows, one row each, and the mean of each row.
def windowed(closes, window):
    values = np.full(len(closes), np.nan)
    if len(closes) >= window:
        values[window - 1:] = np.lib.stride_tricks.sliding_window_view(closes, window).mean(axis=1)
    return values


def the_very_same(first, second):
    return (first.view(np.int64) == second.view(np.int64)) | (np.isnan(first) & np.isnan(second))


def closes_of_each_security(table):
    of_each = {}
    for (security,), rows in table.group_by("security", maintain_order=True):
        of_each[security] = (rows["day"].to_list(), np.ascontiguousarray(rows["close"].to_numpy()))
    return of_each


def best_of_three(compute, of_each, window):
    best = None
    for attempt in range(3):
        started = time.perf_counter()
        for days, closes in of_each.values():
            compute(closes, window)
        took = time.perf_counter() - started
        best = took if best is None else min(best, took)
    return best


def main():
    with WorkingCopy(DATA) as working_copy:
        shares = ServedDataset(dataset_declared_in(ROOT / "development" / "configs" / "datasets" / "sp500.json"), DATA / "refined" / "sp500", working_copy)
        everything = Context([shares], AFTER_EVERY_BAR)
        table = everything.bars("1day", values=("close",), subjects=shares.name_of_each_code)
        of_each = closes_of_each_security(table)
        print(f"daily closes read through the Context: {table.height:,} rows of {len(of_each)} securities")

        for window in WINDOWS:
            print(f"\n== a {window}-bar average")
            for name, compute in (("sliding", sliding), ("windowed", windowed)):
                rows, differ_by_start, differ_from_window_alone, sampled, largest = 0, 0, 0, 0, 0.0
                chance = random.Random(11)
                for days, closes in of_each.values():
                    if len(closes) < window + ROWS_LEFT_OUT_AT_THE_START:
                        continue
                    whole = compute(closes, window)
                    later_start = compute(closes[ROWS_LEFT_OUT_AT_THE_START:], window)
                    both = slice(ROWS_LEFT_OUT_AT_THE_START + window - 1, len(closes))
                    same = the_very_same(whole[both], later_start[window - 1:])
                    rows += same.size
                    differ_by_start += int((~same).sum())
                    gaps = np.abs(whole[both] - later_start[window - 1:]) / np.abs(whole[both])
                    largest = max(largest, float(gaps.max()))
                    for row in chance.sample(range(window - 1, len(closes)), 5):
                        alone = compute(closes[row - window + 1: row + 1].copy(), window)[-1]
                        sampled += 1
                        differ_from_window_alone += int(not the_very_same(np.array([whole[row]]), np.array([alone]))[0])
                took = best_of_three(compute, of_each, window)
                print(
                    f"{name:>9}: with {ROWS_LEFT_OUT_AT_THE_START} rows left out at each security's start, {differ_by_start:,} of {rows:,} values change"
                    f" (largest change {largest:.1e} of the value); against its window alone, {differ_from_window_alone:,} of {sampled:,} sampled values differ;"
                    f" the whole set in {took:.3f} s"
                )
            flips, compared = 0, 0
            for days, closes in of_each.values():
                if len(closes) >= window:
                    one, other = sliding(closes, window)[window - 1:], windowed(closes, window)[window - 1:]
                    flips += int(((closes[window - 1:] > one) != (closes[window - 1:] > other)).sum())
                    compared += one.size
            print(f"  the rule 'close above its average' answers differently under the two on {flips:,} of {compared:,} rows")

        window = 200
        chance = random.Random(5)
        names = sorted(of_each)
        asked, same_as_windowed, same_as_sliding, took = 0, 0, 0, 0.0
        sessions = shares.pre_market_starts
        while asked < 300:
            security = chance.choice(names)
            days, closes = of_each[security]
            now = chance.choice(sessions[window:]) + chance.randrange(0, 20 * 3600) * 1_000_000_000
            started = time.perf_counter()
            read = Context([shares], now).bars("1day", values=("close",), subjects=[security], lookback=window)
            took += time.perf_counter() - started
            if read.height < window:
                continue
            row = days.index(read["day"][-1])
            step = windowed(np.ascontiguousarray(read["close"].to_numpy()), window)[-1]
            asked += 1
            same_as_windowed += int(the_very_same(np.array([step]), np.array([windowed(closes, window)[row]]))[0])
            same_as_sliding += int(the_very_same(np.array([step]), np.array([sliding(closes, window)[row]]))[0])
        print(
            f"\n== the step: {asked} reads of the last {window} closes through a Context, at moments and for securities drawn by chance ({1000 * took / asked:.2f} ms a read)"
            f"\n  the same bits as `windowed` over the whole history: {same_as_windowed} of {asked}; as `sliding`: {same_as_sliding} of {asked}"
        )

        days, closes = of_each["US:SPY@2021-01-04"]
        span = 50
        weight = 2.0 / (span + 1)
        from_the_first_row = np.empty(len(closes))
        from_the_first_row[0] = closes[0]
        for row in range(1, len(closes)):
            from_the_first_row[row] = weight * closes[row] + (1.0 - weight) * from_the_first_row[row - 1]
        print(f"\n== an average with a fading memory (exponential, span {span}) of SPY's closes: started at the dataset's first row, against started afresh a number of rows back")
        for rows_back in (50, 150, 250, 500, 1000):
            gaps = []
            for row in range(rows_back, len(closes)):
                value = closes[row - rows_back + 1]
                for earlier in range(row - rows_back + 2, row + 1):
                    value = weight * closes[earlier] + (1.0 - weight) * value
                gaps.append(abs(value - from_the_first_row[row]) / from_the_first_row[row])
            print(f"  started {rows_back:>5} rows back: largest gap {max(gaps):.2e} of the value, middle gap {float(np.median(gaps)):.2e}")


main()

# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/a_strategy_s_side_in_python_or_rust/one_that_learns.py
#
# One that learns: 30 securities, the first 30 by name of those with a daily bar on every session of the set (chosen
# knowing the whole set, so not point-in-time). At its first decision of each month it fits a linear model by least
# squares (numpy) of the return over the next 5 sessions on three features, the returns over the last 5, 20 and 60
# sessions, over the last two years (504 sessions) of total-return index it is handed then, the 30 pooled. A sample of
# day d is used only where its outcome, the index 5 sessions after d, is among the rows handed, so known. What it learned
# it keeps in its note (context.state). At 16:15 New York on every session of 2023 to 2025 it holds in equal parts the
# 5 with the highest prediction and sells the rest. 10,000,000 to start, whole units, filled on the daily bars. Run as
# Python asked by the core at each moment, and as its own answers given to the core beforehand (both_ways.py); and once
# more as Python whose daily features take each security's values from one table by day, in place of a filter of the
# rows read for each security.
import time
from datetime import date, datetime

import numpy as np
import polars as pl

import both_ways
from both_ways import DECIDING, FEATURES, LEARNING, NEW_YORK, ROWS, WHOLE_UNITS, StrategyToRun, WayInPython
from dokimos.information.context import AFTER_EVERY_BAR, TOTAL_RETURN_INDEX, Context

HOW_MANY, HOW_MANY_HELD = 30, 5
SESSIONS_LEARNED_FROM, AHEAD, PAST = 504, 5, (5, 20, 60)
LONGEST = max(PAST)


def first_with_a_bar_on_every_session(dataset, how_many):
    rows = Context([dataset], AFTER_EVERY_BAR).bars("1day", values=("close",), subjects=dataset.name_of_each_code)
    sessions = rows.group_by("security").agg(pl.col("day").n_unique().alias("days"))
    return tuple(sessions.filter(pl.col("days") == len(dataset.days))["security"].sort().to_list()[:how_many])


# The index of each security, one column each in the order given, one row for each day, oldest first; empty where a
# security has no value that day.
def by_day(index, securities):
    wide = index.sort("security", "day").pivot(on="security", index="day", values=TOTAL_RETURN_INDEX).sort("day")
    return wide.select([pl.col(security) if security in wide.columns else pl.lit(None, dtype=pl.Float64).alias(security) for security in securities]).to_numpy()


# The features of each day d of a table by day, from the day LONGEST on: the return over each of the PAST sessions.
def past_returns(values, last_day):
    return np.stack([values[LONGEST: last_day] / values[LONGEST - back: last_day - back] - 1.0 for back in PAST], axis=-1)


# The last values known of each security, oldest first, its empty values left out: each found by a filter of the
# rows read, or each a column of one table by day.
def last_values_filtered_one_by_one(index, securities):
    return [index.filter(pl.col("security") == security)[TOTAL_RETURN_INDEX].drop_nulls().to_numpy() for security in securities]


def last_values_from_one_table_by_day(index, securities):
    values = by_day(index, securities)
    return [values[:, place][~np.isnan(values[:, place])] for place in range(len(securities))]


class LearnsEachMonth:
    def __init__(self, stopwatch, securities, last_values_of_each):
        self.stopwatch, self.securities, self.last_values_of_each = stopwatch, securities, last_values_of_each

    def learned(self, context):
        started = time.perf_counter()
        index = context.total_return_index("1day", subjects=list(self.securities), lookback=SESSIONS_LEARNED_FROM + LONGEST)
        read = time.perf_counter()
        values = by_day(index, self.securities)
        days = values.shape[0]
        features = past_returns(values, days - AHEAD).reshape(-1, len(PAST))
        outcomes = (values[LONGEST + AHEAD:] / values[LONGEST: days - AHEAD] - 1.0).reshape(-1)
        usable = np.isfinite(features).all(axis=1) & np.isfinite(outcomes)
        with_a_constant = np.column_stack([np.ones(int(usable.sum())), features[usable]])
        computed = time.perf_counter()
        coefficients = np.linalg.lstsq(with_a_constant, outcomes[usable], rcond=None)[0]
        fitted = time.perf_counter()
        self.stopwatch.add(ROWS, read - started)
        self.stopwatch.add(FEATURES, computed - read)
        self.stopwatch.add(LEARNING, fitted - computed)
        return coefficients

    def __call__(self, context):
        note = context.state
        month = datetime.fromtimestamp(context.now // 1_000_000_000, NEW_YORK).strftime("%Y-%m")
        if note.get("learned_in") != month:
            note["coefficients"] = self.learned(context)
            note["learned_in"] = month
        started = time.perf_counter()
        index = context.total_return_index("1day", subjects=list(self.securities), lookback=LONGEST + 1).sort("security", "day")
        read = time.perf_counter()
        features = []
        for known in self.last_values_of_each(index, self.securities):
            features.append([known[-1] / known[-1 - back] - 1.0 for back in PAST] if len(known) > LONGEST else [np.nan] * len(PAST))
        predictions = np.column_stack([np.ones(len(self.securities)), np.array(features)]) @ note["coefficients"]
        computed = time.perf_counter()
        ranked = sorted((-prediction, security) for prediction, security in zip(predictions, self.securities) if np.isfinite(prediction))
        chosen = [security for prediction, security in ranked[:HOW_MANY_HELD]]
        kept = set(chosen)
        answer = {security: 0.0 for security in self.securities if security not in kept}
        for security in chosen:
            answer[security] = 1.0 / HOW_MANY_HELD
        decided = time.perf_counter()
        self.stopwatch.add(ROWS, read - started)
        self.stopwatch.add(FEATURES, computed - read)
        self.stopwatch.add(DECIDING, decided - computed)
        return answer


def main():
    core = both_ways.product_timed()
    with both_ways.working_copy_opened() as working_copy:
        shares = both_ways.set_opened(working_copy)
        securities = first_with_a_bar_on_every_session(shares, HOW_MANY)
        print("the 30 securities:", ", ".join(securities))
        to_run = StrategyToRun(
            name="one that learns: a least-squares model of the next 5-session return, fitted each month, the 5 highest of 30 held, 2023 to 2025", dataset=shares,
            way=WayInPython("A", LearnsEachMonth, (securities, last_values_filtered_one_by_one)), at=both_ways.at_16_15(shares, 2023, 2025), securities=securities,
            profile=WHOLE_UNITS, cash=10_000_000, filled_on="1day", valued_on="1day", until=date(2026, 1, 1),
            other_ways=(WayInPython("A, features from one table by day", LearnsEachMonth, (securities, last_values_from_one_table_by_day)),),
        )
        both_ways.run_and_say(core, to_run)


if __name__ == "__main__":
    main()

# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/a_strategy_s_side_in_python_or_rust/one_that_runs_backtests_of_its_own.py
#
# One that runs backtests of its own inside a decision. At its first decision of each month it reads SPY's daily bars
# known then (the last 704, those with every price known), and runs 9 backtests of its own with the product's core:
# a moving-average crossover, held in full while the average of the last `fast` closes is above that of the last `slow`,
# fast in 10, 20, 50 and slow in 100, 150, 200, each played over the last 504 sessions handed where every average can
# be told, decided 15 minutes after each session's end and filled at the next open, 10,000 in fractions, with no
# dividends. Each inner run is handed only the bars the Context handed the strategy, with the sessions of their days
# from the set's calendar. It keeps the crossover whose run ended worth the most (the first of equals) in its note, and
# at 16:15 New York on every session of 2023 to 2025 holds SPY in full by that crossover, or nothing. 10,000 to start,
# units in fractions. Run as Python asked by the core at each moment, with each inner rule asked by the inner core at
# each inner moment; again with each inner run's answers worked out before it and handed to it as a table; and as the
# outer answers given to the core beforehand (both_ways.py), where nothing runs inside.
import time
from datetime import date, datetime

import polars as pl

import both_ways
from both_ways import ANY_FRACTION, DECIDING, FEATURES, FUND, INNER_RULE, INNER_RUNS, NEW_YORK, ROWS, StrategyToRun, WayInPython
from dokimos import _core
from dokimos.core.sessions import AFTER_HOURS_END, PRE_MARKET_START, SESSION_END, SESSION_START

FASTS, SLOWS = (10, 20, 50), (100, 150, 200)
SESSIONS_PLAYED, INNER_CASH = 504, 10_000.0
FIFTEEN_MINUTES = 15 * 60 * 1_000_000_000
PRICES = ("open", "high", "low", "close")


# The share a crossover wants after the close of a day, from the closes up to and including that day.
def share_by_the_crossover(closes, day, fast, slow):
    if day + 1 < slow:
        return 0.0
    return 1.0 if closes[day + 1 - fast: day + 1].mean() > closes[day + 1 - slow: day + 1].mean() else 0.0


# The crossover as the inner core asks it, at each inner moment.
class InnerRuleAsked:
    def __init__(self, stopwatch, inputs, fast, slow):
        self.stopwatch, self.inputs, self.fast, self.slow = stopwatch, inputs, fast, slow

    def __call__(self, *, moment, cash, receivable, units, worth_of_each_holding, fills_since_the_decision_before, orders_not_yet_filled):
        started = time.perf_counter()
        share = share_by_the_crossover(self.inputs.closes, self.inputs.day_of_each_moment[moment], self.fast, self.slow)
        self.stopwatch.add(INNER_RULE, time.perf_counter() - started)
        return {"shares": {0: share}, "orders": [], "cancelled": []}


# What the inner runs of one outer moment are handed, made from the bars the Context handed the strategy and the
# sessions of their days: the bars and the official closes as the core takes them, the sessions, the closes, and the
# moments the inner rule is asked at with the day of each.
class InnerInputs:
    def __init__(self, rows, sessions):
        handed = rows.select("day", *PRICES).join(sessions, on="day", how="inner").sort("day")
        days = handed.height
        self.closes = handed["close"].to_numpy()
        self.bars = {
            "start": handed[SESSION_START], "end": handed[SESSION_END], "length": 0, "open": handed["open"], "high": handed["high"], "low": handed["low"], "close": handed["close"],
            "of_each_security": [days],
        }
        self.official_prices = {"end": handed[SESSION_END], "known_from": handed[SESSION_END], "known_step": 0, "price": handed["close"], "of_each_security": [days]}
        self.sessions = {moment: handed[moment].dt.epoch("ns").to_list() for moment in (PRE_MARKET_START, SESSION_START, SESSION_END, AFTER_HOURS_END)}
        decided_after_each_day = (handed[SESSION_END].dt.epoch("ns") + FIFTEEN_MINUTES).to_list()
        self.day_of_each_moment = {moment: day for day, moment in enumerate(decided_after_each_day)}
        first_played = max(max(SLOWS) - 1, days - SESSIONS_PLAYED)
        self.moments = decided_after_each_day[first_played:-1]
        self.last_day = handed["day"][-1] if days else None


class ChoosesItsCrossoverByBacktests:
    def __init__(self, stopwatch, dataset, profile, inner_rule_asked):
        self.stopwatch, self.dataset, self.profile, self.inner_rule_asked = stopwatch, dataset, profile, inner_rule_asked
        self.ways, self.ticks = list(profile.ways_as_the_core_takes_them()), list(dataset.declaration.ticks)
        self.chosen, self.worth_of_each_inner_run, self.latest_day_handed, self.inner_runs, self.inner_decisions = [], [], [], 0, 0

    # One inner run: its rule asked at each inner moment, or its answers worked out before it and handed as a table.
    # The worth its account ends with.
    def worth_of_an_inner_run(self, inputs, fast, slow):
        started = time.perf_counter()
        decide, decisions, moments = None, [], []
        if self.inner_rule_asked:
            decide, moments = InnerRuleAsked(self.stopwatch, inputs, fast, slow), inputs.moments
        else:
            worked_out = time.perf_counter()
            decisions = [{"moment": moment, "security": 0, "share": share_by_the_crossover(inputs.closes, inputs.day_of_each_moment[moment], fast, slow)} for moment in inputs.moments]
            self.stopwatch.add(INNER_RULE, time.perf_counter() - worked_out)
        gives = _core.account_replayed(
            bars=inputs.bars, official_prices=inputs.official_prices, events=[], decisions=decisions, moments_of_decision=moments, decide=decide, finer=None,
            sessions=inputs.sessions, starting_cash=INNER_CASH, fills_in=self.profile.fills_in, ticks=self.ticks, ways=self.ways, cash_rate=[],
        )
        self.stopwatch.add(INNER_RUNS, time.perf_counter() - started)
        self.inner_runs, self.inner_decisions = self.inner_runs + 1, self.inner_decisions + len(inputs.moments)
        worth = gives["at_each_close"]["worth"]
        return worth[-1] if len(worth) else INNER_CASH

    def crossover_chosen(self, context, month):
        started = time.perf_counter()
        rows = context.bars("1day", values=PRICES, subjects=[FUND], lookback=SESSIONS_PLAYED + max(SLOWS)).drop_nulls(list(PRICES)).sort("day")
        read = time.perf_counter()
        inputs = InnerInputs(rows, self.dataset.sessions)
        prepared = time.perf_counter()
        self.latest_day_handed.append((context.now, inputs.last_day))
        worths = [(self.worth_of_an_inner_run(inputs, fast, slow), fast, slow) for fast in FASTS for slow in SLOWS] if inputs.moments else []
        ran = time.perf_counter()
        best = (max(SLOWS) // 4, max(SLOWS))
        if worths:
            most = max(worth for worth, fast, slow in worths)
            best = [(fast, slow) for worth, fast, slow in worths if worth == most][0]
        self.chosen.append((month, best))
        self.worth_of_each_inner_run.append((month, worths))
        decided = time.perf_counter()
        self.stopwatch.add(ROWS, read - started)
        self.stopwatch.add(FEATURES, prepared - read)
        self.stopwatch.add(DECIDING, decided - ran)
        return best

    def __call__(self, context):
        note = context.state
        month = datetime.fromtimestamp(context.now // 1_000_000_000, NEW_YORK).strftime("%Y-%m")
        if note.get("chosen_in") != month:
            note["crossover"] = self.crossover_chosen(context, month)
            note["chosen_in"] = month
        fast, slow = note["crossover"]
        started = time.perf_counter()
        closes = context.bars("1day", values=("close",), subjects=[FUND], lookback=slow)["close"].to_numpy()
        read = time.perf_counter()
        known_in_full = len(closes) == slow
        fast_average, slow_average = (closes[-fast:].mean(), closes.mean()) if known_in_full else (None, None)
        computed = time.perf_counter()
        answer = {FUND: 1.0 if known_in_full and fast_average > slow_average else 0.0}
        decided = time.perf_counter()
        self.stopwatch.add(ROWS, read - started)
        self.stopwatch.add(FEATURES, computed - read)
        self.stopwatch.add(DECIDING, decided - computed)
        return answer


def main():
    core = both_ways.product_timed()
    with both_ways.working_copy_opened() as working_copy:
        shares = both_ways.set_opened(working_copy)
        to_run = StrategyToRun(
            name="one that runs backtests of its own: each month 9 crossovers played over the 2 years known, the best traded, 2023 to 2025", dataset=shares,
            way=WayInPython("A", ChoosesItsCrossoverByBacktests, (shares, ANY_FRACTION, True)), at=both_ways.at_16_15(shares, 2023, 2025), securities=(FUND,),
            profile=ANY_FRACTION, cash=10_000, filled_on="1day", valued_on="1day", until=date(2026, 1, 1),
            other_ways=(WayInPython("A, inner answers as tables", ChoosesItsCrossoverByBacktests, (shares, ANY_FRACTION, False)),),
        )
        first, runs = both_ways.run_and_say(core, to_run)
    strategy = first.strategy.strategy
    print(f"The first run of A: {strategy.inner_runs} inner runs at {len(strategy.chosen)} outer moments; each month's crossover (fast, slow):")
    print("   " + ", ".join(f"{month}: {fast}/{slow}" for month, (fast, slow) in strategy.chosen))
    later = [(now, day) for now, day in strategy.latest_day_handed if day > datetime.fromtimestamp(now // 1_000_000_000, NEW_YORK).date()]
    print(f"inner runs handed a bar of a later day than the outer moment's: {len(later)} of {len(strategy.latest_day_handed)} outer moments that ran them")
    same_worths = all(run.strategy.strategy.worth_of_each_inner_run == strategy.worth_of_each_inner_run for way in ("A", "A, inner answers as tables") for run in runs.runs[way])
    print(f"every inner run of every repeat, rule asked or answers handed as a table, ended at the very same worth as in the first run: {same_worths}")
    print(f"inner decisions in each run of A, each asked of Python by the inner core: {strategy.inner_decisions:,}")


if __name__ == "__main__":
    main()

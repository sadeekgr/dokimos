# An experiment, not the product. It needs scikit-learn and LightGBM, which the project does not keep: installed apart
# for this experiment, in a folder of their own, and deleted after it. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/how_a_strategy_learns/heavier_models.py <the folder they are installed in>
#
# What learning costs with models heavier than least squares, at the size of the S&P 500, and so what learning at every
# decision would cost: learning again from the whole window each time, or changing what was learned with the newest day
# alone. On the rows known at one moment of the real set, 2025-03-31 at 16:15 New York time:
#   features  31 returns of each member, over 1 to 20 days and then 40, 60 and so on to 240 days, each a z-score across
#             the members that day: the setup of Krauss, Do and Huck (2017) that step 8 plans;
#   taught    the next day's return, less the members' average;
#   windows   the last 250 days, and the last 750 (the paper's).
# For each model: the time to learn from the whole window, and to change what was learned with one new day; the time to
# foresee one day; how near the changed model's forecasts are to those of one learned again from the window moved on by
# a day; the size of what was learned, and the time to copy it to another process and back; whether learning twice
# with the same seed gives the very same forecasts.
import pickle
import sys
import time
import warnings
from datetime import datetime

import numpy as np

sys.path.append(sys.argv[1])
import lightgbm  # noqa: E402
from sklearn.ensemble import RandomForestRegressor  # noqa: E402
from sklearn.exceptions import ConvergenceWarning  # noqa: E402
from sklearn.linear_model import SGDRegressor  # noqa: E402
from sklearn.neural_network import MLPRegressor  # noqa: E402

import each_design_compared as shared  # noqa: E402
from dokimos.information.context import Context  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402

LONG_WINDOWS = tuple(range(1, 21)) + tuple(range(40, 241, 20))
MOMENT = datetime(2025, 3, 31, 16, 15, tzinfo=shared.NEW_YORK)
DAYS_LEARNED_FROM = (250, 750)
DECISIONS, LEARNS_EVERY, SEED, TREES, TREES_IN_THE_PAPER, ADDED = 1005, 63, 1, 50, 1000, 10
BOOSTING = {"learning_rate": 0.05, "num_leaves": 31, "random_state": SEED, "deterministic": True, "force_row_wise": True, "n_jobs": 8, "verbose": -1}


def features_at(logs, row):
    empty = np.full(logs.shape[1], np.nan)
    return np.column_stack([shared.zscored(logs[row] - logs[row - window]) if row - window >= 0 else empty for window in LONG_WINDOWS])


def samples_over(logs, rows):
    features, outcomes = [], []
    for row in rows:
        taken = features_at(logs, row)
        after = logs[row + 1] - logs[row]
        outcome = after - np.nanmean(after)
        usable = ~np.isnan(taken).any(axis=1) & ~np.isnan(outcome)
        features.append(taken[usable])
        outcomes.append(outcome[usable])
    return np.vstack(features), np.concatenate(outcomes)


class LeastSquares:
    name = "least squares"

    def learned(self, features, outcomes):
        return {"sums": (features.T @ features, features.T @ outcomes)}

    # The day that leaves the window is taken out and the new one put in: the very same sums as learning again.
    def changed(self, learned, new_features, new_outcomes, old_features, old_outcomes):
        squares, products = learned["sums"]
        return {"sums": (squares + new_features.T @ new_features - old_features.T @ old_features, products + new_features.T @ new_outcomes - old_features.T @ old_outcomes)}

    def foreseen(self, learned, features):
        squares, products = learned["sums"]
        return features @ np.linalg.solve(squares + shared.RIDGE * np.eye(squares.shape[0]), products)


class LinearBySteps:
    name = "linear, learned by steps"

    def learned(self, features, outcomes):
        return SGDRegressor(alpha=1e-4, max_iter=5, tol=None, random_state=SEED).fit(features, outcomes)

    def changed(self, learned, new_features, new_outcomes, old_features, old_outcomes):
        return learned.partial_fit(new_features, new_outcomes)

    def foreseen(self, learned, features):
        return learned.predict(features)


class Forest:
    name = f"forest of {TREES} trees, depth 20"

    def learned(self, features, outcomes):
        return RandomForestRegressor(n_estimators=TREES, max_depth=20, max_features="sqrt", n_jobs=-1, random_state=SEED).fit(features, outcomes)

    # Ten trees more, grown on the new day alone: the old trees still hold the day that left the window.
    def changed(self, learned, new_features, new_outcomes, old_features, old_outcomes):
        learned.set_params(warm_start=True, n_estimators=learned.n_estimators + ADDED)
        return learned.fit(new_features, new_outcomes)

    def foreseen(self, learned, features):
        return learned.predict(features)


class Boosting:
    name = "boosted trees, 500"

    def learned(self, features, outcomes):
        return lightgbm.LGBMRegressor(n_estimators=500, **BOOSTING).fit(features, outcomes)

    # Ten trees more, grown on the new day alone, on what the trees before it still get wrong.
    def changed(self, learned, new_features, new_outcomes, old_features, old_outcomes):
        return lightgbm.LGBMRegressor(n_estimators=ADDED, **BOOSTING).fit(new_features, new_outcomes, init_model=learned.booster_)

    def foreseen(self, learned, features):
        return learned.predict(features)


class Network:
    name = "neural network, 64 and 32"

    def learned(self, features, outcomes):
        return MLPRegressor(hidden_layer_sizes=(64, 32), batch_size=1024, max_iter=20, tol=0.0, n_iter_no_change=1000, random_state=SEED).fit(features, outcomes)

    # One pass over the new day.
    def changed(self, learned, new_features, new_outcomes, old_features, old_outcomes):
        return learned.partial_fit(new_features, new_outcomes)

    def foreseen(self, learned, features):
        return learned.predict(features)


def timed(work, *arguments):
    started = time.perf_counter()
    result = work(*arguments)
    return result, time.perf_counter() - started


def ranks(values):
    order = np.argsort(values, kind="stable")
    placed = np.empty(len(values))
    placed[order] = np.arange(len(values))
    return placed


def ten_highest(values):
    return set(np.argsort(-values, kind="stable")[:shared.HELD].tolist())


# One model at a time is kept, so that a forest fits in memory.
def measured(kind, before, window, new_day, old_day, now):
    again, seconds_to_learn = timed(kind.learned, *window)
    foreseen_again, seconds_to_foresee = timed(kind.foreseen, again, now)
    copied, seconds_to_copy = timed(pickle.dumps, again)
    megabytes = len(copied) / 1e6
    started = time.perf_counter()
    pickle.loads(copied)
    seconds_to_copy += time.perf_counter() - started
    del again, copied
    twin = kind.learned(*window)
    same_seed_same_forecasts = bool(np.array_equal(foreseen_again, kind.foreseen(twin, now)))
    del twin
    previous = kind.learned(*before)
    changed, seconds_to_change = timed(kind.changed, previous, *new_day, *old_day)
    foreseen_changed = kind.foreseen(changed, now)
    del previous, changed
    return {
        "learn": seconds_to_learn, "change": seconds_to_change, "foresee": seconds_to_foresee, "megabytes": megabytes, "copy": seconds_to_copy,
        "same seed, same forecasts": same_seed_same_forecasts,
        "largest gap": float(np.max(np.abs(foreseen_changed - foreseen_again))),
        "rank correlation": float(np.corrcoef(ranks(foreseen_changed), ranks(foreseen_again))[0, 1]),
        "ten in common": len(ten_highest(foreseen_changed) & ten_highest(foreseen_again)),
    }


def main():
    warnings.filterwarnings("ignore", category=ConvergenceWarning)
    with WorkingCopy(shared.DATA) as working_copy:
        world = shared.World(shared.DATA, working_copy)
        context = Context([world.dataset], MOMENT, universe=world.universe)
        rows = context.bars("1day", values=("close",), lookback=max(DAYS_LEARNED_FROM) + max(LONG_WINDOWS) + 2)
    wide = rows.pivot(on="security", index="day", values="close").sort("day")
    logs = np.log(wide.drop("day").to_numpy().astype(float))
    last = logs.shape[0] - 1
    now = features_at(logs, last)
    now = now[~np.isnan(now).any(axis=1)]
    print(f"{logs.shape[1]} members, {logs.shape[0]} days of closes known at {MOMENT:%Y-%m-%d %H:%M}; {len(now)} members with every feature now", flush=True)
    results = {}
    for days in DAYS_LEARNED_FROM:
        window, seconds_for_the_window = timed(samples_over, logs, range(last - days, last))
        before = samples_over(logs, range(last - days - 1, last - 1))
        new_day, seconds_for_a_day = timed(samples_over, logs, range(last - 1, last))
        old_day = samples_over(logs, range(last - days - 1, last - days))
        print(f"{days} days: {window[0].shape[0]:,} samples of {window[0].shape[1]} features, built in {seconds_for_the_window:.2f} s; one new day: {new_day[0].shape[0]} samples, built in {seconds_for_a_day * 1000:.1f} ms", flush=True)
        for kind in (LeastSquares(), LinearBySteps(), Boosting(), Network(), Forest()):
            results[kind.name, days] = measured(kind, before, window, new_day, old_day, now) | {"samples": seconds_for_the_window, "a day's samples": seconds_for_a_day}
            print(f"   {kind.name}: {results[kind.name, days]}", flush=True)
    print()
    print(f"{'model':<30}{'days':>5}{'learn s':>10}{'change s':>10}{'foresee ms':>11}{'MB':>9}{'copy s':>8}{'same seed':>10}{'changed vs learned again':>34}")
    for (name, days), each in results.items():
        near = f"rank {each['rank correlation']:.4f}, top 10 {each['ten in common']}/10, gap {each['largest gap']:.1e}"
        print(f"{name:<30}{days:>5}{each['learn']:>10.3f}{each['change']:>10.4f}{each['foresee'] * 1000:>11.2f}{each['megabytes']:>9.2f}{each['copy']:>8.3f}{each['same seed, same forecasts']!s:>10}   {near}")
    print()
    print(f"What a run of {DECISIONS:,} decisions would spend learning and foreseeing, samples included, beside the 58.7 s the run spent reading and trading:")
    print(f"{'model':<30}{'days':>5}{'every 63 decisions':>20}{'every decision, again':>23}{'every decision, changed':>25}")
    for (name, days), each in results.items():
        learns = DECISIONS // LEARNS_EVERY + 1
        foreseeing = DECISIONS * each["foresee"]
        every_63 = learns * (each["learn"] + each["samples"]) + foreseeing
        every_again = DECISIONS * (each["learn"] + each["samples"]) + foreseeing
        every_changed = each["learn"] + each["samples"] + (DECISIONS - 1) * (each["change"] + each["a day's samples"]) + foreseeing
        print(f"{name:<30}{days:>5}{every_63:>19.0f}s{every_again:>22.0f}s{every_changed:>24.0f}s")
    print(f"The forest has {TREES} trees; the paper's has {TREES_IN_THE_PAPER}. Its trees are learned apart from each other, so its times to learn, its size and the time to copy it grow {TREES_IN_THE_PAPER // TREES} times with them.")


if __name__ == "__main__":
    main()

# An experiment, not the product. It needs scikit-learn, installed apart for this experiment and deleted after it. From
# the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/how_a_strategy_learns/a_forest_twice.py <the folder it is installed in>
#
# A forest learned twice with the same seed, on the 250 days known at 2025-03-31 at 16:15, foresaw differently in
# heavier_models.py. Are its trees different, or only the sum of their forecasts, which threads add up in the order
# they finish? Each forest foresees with its trees added up on all threads, and then on one.
import sys

import numpy as np

sys.path.append(sys.argv[1])
from sklearn.ensemble import RandomForestRegressor  # noqa: E402

import each_design_compared as shared  # noqa: E402
import heavier_models  # noqa: E402
from dokimos.information.context import Context  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402


def learned(features, outcomes):
    return RandomForestRegressor(n_estimators=heavier_models.TREES, max_depth=20, max_features="sqrt", n_jobs=-1, random_state=heavier_models.SEED).fit(features, outcomes)


def same_trees(one, other):
    return all(np.array_equal(a.tree_.threshold, b.tree_.threshold) and np.array_equal(a.tree_.value, b.tree_.value) for a, b in zip(one.estimators_, other.estimators_))


def foreseen_on_one_thread(forest, features):
    forest.set_params(n_jobs=1)
    return forest.predict(features)


def main():
    with WorkingCopy(shared.DATA) as working_copy:
        world = shared.World(shared.DATA, working_copy)
        rows = Context([world.dataset], heavier_models.MOMENT, universe=world.universe).bars("1day", values=("close",), lookback=250 + max(heavier_models.LONG_WINDOWS) + 2)
    wide = rows.pivot(on="security", index="day", values="close").sort("day")
    logs = np.log(wide.drop("day").to_numpy().astype(float))
    last = logs.shape[0] - 1
    features, outcomes = heavier_models.samples_over(logs, range(last - 250, last))
    now = heavier_models.features_at(logs, last)
    now = now[~np.isnan(now).any(axis=1)]
    one, other = learned(features, outcomes), learned(features, outcomes)
    on_all_threads = np.abs(one.predict(now) - other.predict(now))
    on_one_thread = np.abs(foreseen_on_one_thread(one, now) - foreseen_on_one_thread(other, now))
    print(f"the same trees: {same_trees(one, other)}")
    print(f"forecasts added up on all threads: {int((on_all_threads > 0).sum())} of {len(now)} differ, by at most {on_all_threads.max():.1e}")
    print(f"forecasts added up on one thread: {int((on_one_thread > 0).sum())} of {len(now)} differ, by at most {on_one_thread.max():.1e}")


if __name__ == "__main__":
    main()

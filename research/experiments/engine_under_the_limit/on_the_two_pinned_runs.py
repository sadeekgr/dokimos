# An experiment, not the product. From the project's root, with the built model's path:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_under_the_limit/on_the_two_pinned_runs.py <the model>
#
# The two pinned runs of the product's tests (development/tests/dokimos/engine/test_benchmarks.py), each replayed on the
# real set three ways: by the product's core; by the model with the product's own engine/run.py, which tells it nothing
# of when a bar's prices are known, so that it takes what its switch says (the_model.py); and by the model with its own
# engine/run.py, which tells it what the dataset states. For each table of results it says whether the model's is the
# very same as the core's, and where it is not, whether the two hold the same rows in another order. It times all three,
# in turn, best of three.
#
# Two fingerprints are given for each: the product's own, which takes each table's rows in the order the engine wrote
# them, and one that takes the two lists with no order of their own (the bars that could not tell, the orders that
# traded nothing) in a stated order, by all their columns.
import hashlib
import sys
import time
from datetime import datetime, timezone

import the_model
from the_model import ROOT, TheModelInPlaceOfTheCore, model_loaded_from

import test_benchmarks as pinned  # noqa: E402
from dokimos.broker import profiles  # noqa: E402
from dokimos.data.declarations import dataset_declared_in  # noqa: E402
from dokimos.engine import run  # noqa: E402
from dokimos.information.context import ServedDataset  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402

DATA = ROOT / "archive" / "data"
TABLES = ("fills", "at_each_close", "units_held", "cases_that_cannot_be_told", "orders_that_traded_nothing", "changes_by_events", "interest_paid", "time_rule_broken", "account_does_not_balance")


def replayed_by(engine, core_in_place, dataset, decisions, cash, filled_on, until):
    started = time.perf_counter()
    if core_in_place is None:
        replayed = engine.account_replayed(dataset, decisions, pinned.PROFILE, cash, filled_on=filled_on, valued_on="1day", until=until)
    else:
        with core_in_place:
            replayed = engine.account_replayed(dataset, decisions, pinned.PROFILE, cash, filled_on=filled_on, valued_on="1day", until=until)
    return replayed, time.perf_counter() - started


def how_two_tables_compare(one, other):
    if one.equals(other):
        return "the very same"
    if one.height == other.height and one.sort(one.columns).equals(other.sort(other.columns)):
        return "the same rows, in another order"
    return f"DIFFERENT ({one.height:,} rows against {other.height:,})"


# The product's fingerprint of a replay, but that the two lists with no order of their own are taken in a stated one.
def fingerprint_in_a_stated_order(replayed):
    digest = hashlib.sha256()
    cases, traded_nothing = replayed.cases_that_cannot_be_told, replayed.orders_that_traded_nothing
    for table in (replayed.fills, cases.sort(cases.columns), replayed.at_each_close, traded_nothing.sort(traded_nothing.columns)):
        digest.update(table.write_csv().encode("utf-8"))
    return digest.hexdigest()[:16]


def compared(name, dataset, decisions, cash, filled_on, until, model, told):
    engines = (
        ("the product's core", run, None),
        ("the model, told nothing", run, TheModelInPlaceOfTheCore(model, run, profiles)),
        ("the model, told what the dataset states", told, TheModelInPlaceOfTheCore(model, told, profiles)),
    )
    times, replayed = {said: [] for said, engine, in_place in engines}, {}
    for turn in range(3):
        for said, engine, in_place in engines:
            replayed[said], took = replayed_by(engine, in_place, dataset, decisions, cash, filled_on, until)
            times[said].append(took)
    of_the_core = replayed["the product's core"]
    print(f"{name}: {len(decisions.at):,} decisions, {of_the_core.fills.height:,} fills")
    for said, engine, in_place in engines:
        print(f"   {said + ':':41} best of three {min(times[said]):.3f} s; the product's fingerprint {pinned.fingerprint_of(replayed[said])}; in a stated order {fingerprint_in_a_stated_order(replayed[said])}")
    for said, engine, in_place in engines[1:]:
        print(f"   {said}, against the core:")
        for table in TABLES:
            print(f"      {table:27} {how_two_tables_compare(getattr(of_the_core, table), getattr(replayed[said], table))}")


def main():
    model = model_loaded_from(sys.argv[1])
    told = the_model.the_model_s_run("the_model_s_run", beside=run)
    with WorkingCopy(DATA) as working_copy:
        real_set = ServedDataset(dataset_declared_in(ROOT / "development" / "configs" / "datasets" / "sp500.json"), DATA / "refined" / "sp500", working_copy)
        compared("daily brackets on a hundred shares", real_set, pinned.daily_brackets(real_set), 100_000_000, "1day", None, model, told)
        until = datetime(2022, 6, 1, 4, 0, tzinfo=timezone.utc)
        compared("orders on ten shares every half hour of May 2022, on the minute bars", real_set, pinned.minute_orders(real_set), 50_000_000, "1min", until, model, told)


if __name__ == "__main__":
    main()

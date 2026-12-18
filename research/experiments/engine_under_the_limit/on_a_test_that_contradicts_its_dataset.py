# An experiment, not the product. From the project's root, with the built model's path:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_under_the_limit/on_a_test_that_contradicts_its_dataset.py <the model>
#
# One line of the product's tests (development/tests/dokimos/engine/test_engine.py, the test of orders that fill on finer
# bars than the account is valued on), looked at closely. Its dataset states that both values of an hour, the first and
# the last, are known as the hour ends. A weight of 1.0 is wanted at 7:30, and fills at the first value of the hour
# from eight, 100. A weight of 0.5 is wanted at 8:30, inside that hour. The test expects the sale to be sized from 10
# units held: so the decision at 8:30 is shown a purchase at 100, a value its own dataset says is known only at 9:00.
#
# It prints what each engine gives, and what the decision at 8:30 is shown by each.
import dataclasses
import sys
import tempfile
from pathlib import Path

import polars as pl

import the_model
from the_model import TheModelInPlaceOfTheCore, model_loaded_from

import test_engine as its_test  # noqa: E402
from dokimos.broker import profiles  # noqa: E402
from dokimos.engine import run  # noqa: E402
from dokimos.information.context import ServedDataset  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402

MONDAY = its_test.MONDAY


class WeightsThatRemember:
    def __init__(self, wanted_at_each_moment):
        self.wanted_at_each_moment, self.shown = wanted_at_each_moment, {}

    def __call__(self, context):
        account = context.portfolio
        waiting = account.orders_not_yet_filled.select("security", "money").rows()
        self.shown[context.now] = f"cash {account.cash:,.2f}, units {dict(account.units)}, fills so far {account.fills.height}, waiting {waiting}"
        return self.wanted_at_each_moment.get(context.now, {})


def replayed_by(engine, funds, in_place):
    moments = [its_test.at(MONDAY, 7, 30), its_test.at(MONDAY, 8, 30)]
    in_nanoseconds = [pl.Series([moment], dtype=its_test.MOMENT).dt.epoch("ns").item() for moment in moments]
    strategy = WeightsThatRemember({in_nanoseconds[0]: {"F1": 1.0}, in_nanoseconds[1]: {"F1": 0.5}})
    decisions = run.DecidedInTheRun(decide=strategy, at=moments, securities=("F1",))
    if in_place is None:
        replayed = engine.account_replayed(funds, decisions, its_test.ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1hour", valued_on="1hour")
    else:
        with in_place:
            replayed = engine.account_replayed(funds, decisions, its_test.ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1hour", valued_on="1hour")
    return replayed.fills.select("moment", "units", "price").rows(), strategy.shown[in_nanoseconds[1]]


def main():
    model = model_loaded_from(sys.argv[1])
    told = the_model.the_model_s_run("the_model_s_run", beside=run)
    hours = its_test.HOURS
    print(f"the dataset states, of its hours: {[(known.values, known.column, str(known.step)) for known in hours.known_times]}")
    with tempfile.TemporaryDirectory() as folder, WorkingCopy(Path(folder)) as working_copy:
        funds = ServedDataset(its_test.FUNDS, its_test.funds_in(Path(folder)), working_copy)
        for name, engine, in_place in (
            ("the product's core", run, None),
            ("the model, told what the dataset states", told, TheModelInPlaceOfTheCore(model, told, profiles)),
        ):
            fills, shown = replayed_by(engine, funds, in_place)
            print(f"{name}:")
            print(f"   the decision at 8:30 is shown: {shown}")
            for moment, units, price in fills:
                print(f"   fill at {moment:%H:%M}: {units:+.6f} units at {price:.2f}")
    print(f"what the test expects of the sale: {-(0.5 * 10.0 * 99.0) / 103.0:+.6f} units at 103.00; what follows from the dataset's statement: {-500.0 / 103.0:+.6f}")


if __name__ == "__main__":
    main()

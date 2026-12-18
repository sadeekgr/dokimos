# An experiment, not the product. From the project's root, after each_design_compared.py has run:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/how_a_strategy_learns/forecasts_as_a_dataset.py <the scratch folder each_design_compared.py was given>
#
# The forecasts made ahead, kept as a dataset of their own that states when each forecast became known, and read by the
# strategy through the Context like any other data. Three runs on the real set:
#   stamped_when_made     each forecast is stamped with its decision's moment, the moment it was worked out from what
#                         was known then. It must give the very same decisions and worth as learning inside the run.
#   whole_set_stamped     forecasts of a fit made on the whole set, each stamped with the moment that fit was made, the
#                         set's last decision. The Context must keep every one of them from every decision before then.
#   whole_set_misstamped  the same forecasts stamped with their decision's moment, as a careless job would. Nothing can
#                         tell, and the run is the leaking one of each_design_compared.py again.
import json
import shutil
import sys
import time
from pathlib import Path

import polars as pl

import each_design_compared as shared
from dokimos.data.declarations import dataset_declared_in
from dokimos.information.context import Context, ServedDataset, nanoseconds_since_1970
from dokimos.information.working_copy import WorkingCopy

FORECASTS = "forecasts_made_ahead"
DECLARATION = {
    "name": FORECASTS,
    "subjects_table": "securities",
    "subjects_column": "security",
    "sessions_table": "sessions",
    "events": [{"name": "forecasts", "subject": "security", "takes_effect": "day", "known_at": "known_at", "values": ["forecast"]}],
}


# At each decision from the first fit on, one read, and from it two forecasts of each member: with the latest fit made
# by then, and with the fit made on the whole set.
def forecasts_both_ways(world, fits, fit_on_the_whole_set):
    with_the_latest_fit, with_the_whole_set_fit = {}, {}
    for row in range(shared.FIRST_FIT, len(world.moments)):
        moment = nanoseconds_since_1970(world.moments[row])
        securities, logs = shared.logs_of_the_closes_known(Context([world.dataset], world.moments[row], universe=world.universe))
        with_the_latest_fit[moment] = shared.forecasts_now(securities, logs, shared.latest_fit_by(fits, moment))
        with_the_whole_set_fit[moment] = shared.forecasts_now(securities, logs, fit_on_the_whole_set)
    return with_the_latest_fit, with_the_whole_set_fit


def forecasts_dataset_made_in(folder, forecasts_of_each_moment, known_at_of_each_moment, day_of_each_moment):
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    for name in ("securities", "sessions"):
        shutil.copy2(shared.DATA / "refined" / "sp500" / f"{name}.parquet", folder / f"{name}.parquet")
    rows = {"security": [], "day": [], "known_at": [], "forecast": []}
    for moment, forecasts in forecasts_of_each_moment.items():
        for security, forecast in forecasts.items():
            for column, value in zip(rows, (security, day_of_each_moment[moment], known_at_of_each_moment[moment], forecast)):
                rows[column].append(value)
    table = pl.DataFrame(rows, schema={"security": pl.String, "day": pl.Date, "known_at": pl.Int64, "forecast": pl.Float64})
    table.with_columns(pl.col("known_at").cast(pl.Datetime("ns", "UTC"))).sort("security", "known_at", "day").write_parquet(folder / "forecasts.parquet")
    (folder / "declaration.json").write_text(json.dumps(DECLARATION, indent=2), encoding="utf-8")
    return folder


class ReadsTheForecastsThroughTheContext(shared.Recorded):
    def __init__(self, day_of_each_moment):
        super().__init__()
        self.day_of_each_moment, self.served_at = day_of_each_moment, 0

    def __call__(self, context):
        latest = context.events("forecasts", values=("forecast",), subjects=context.universe(), lookback=1, dataset=FORECASTS)
        of_today = latest.filter(pl.col("day") == self.day_of_each_moment[context.now])
        if of_today.height > 0:
            self.served_at += 1
        return self.kept(context, shared.wanted_from(dict(zip(of_today["security"].to_list(), of_today["forecast"].to_list())), context))


def as_a_table(decisions):
    rows = [(moment, security, share) for moment, wanted in decisions for security, share in wanted]
    return pl.DataFrame(rows, schema={"moment": pl.Int64, "security": pl.String, "share": pl.Float64}, orient="row").sort("moment", "security")


def saved_decisions_of(saved, way):
    return saved.filter((pl.col("world") == "real") & (pl.col("way") == way)).select("moment", "security", "share").sort("moment", "security")


def main():
    scratch = Path(sys.argv[1]).resolve()
    saved = pl.read_parquet(scratch / "decisions.parquet")
    saved_closes = pl.read_parquet(scratch / "closes.parquet").filter((pl.col("world") == "real") & (pl.col("way") == "in_the_run")).select("moment", "cash", "worth")
    (scratch / "forecasts").mkdir(exist_ok=True)
    with WorkingCopy(shared.DATA) as working_copy, WorkingCopy(scratch / "forecasts") as working_copy_of_the_forecasts:
        world = shared.World(shared.DATA, working_copy)
        day_of_each_moment = {nanoseconds_since_1970(moment): day for moment, day in zip(world.moments, world.dataset.days)}
        last_moment = nanoseconds_since_1970(world.moments[-1])
        started = time.perf_counter()
        fits = shared.fits_made_ahead(world.dataset, world.universe, world.moments)
        fit_on_the_whole_set = shared.trained_once(world.dataset, world.universe, world.moments[-1])
        with_the_latest_fit, with_the_whole_set_fit = forecasts_both_ways(world, fits, fit_on_the_whole_set)
        print(f"fits and forecasts made ahead in {time.perf_counter() - started:.1f} s", flush=True)
        when_made = {moment: moment for moment in with_the_latest_fit}
        when_the_whole_set_fit_was_made = {moment: max(moment, last_moment) for moment in with_the_whole_set_fit}
        runs = {
            "stamped_when_made": (with_the_latest_fit, when_made),
            "whole_set_stamped": (with_the_whole_set_fit, when_the_whole_set_fit_was_made),
            "whole_set_misstamped": (with_the_whole_set_fit, when_made),
        }
        results = {}
        for name, (forecasts, known_at) in runs.items():
            folder = forecasts_dataset_made_in(scratch / "forecasts" / name, forecasts, known_at, day_of_each_moment)
            forecasts_dataset = ServedDataset(dataset_declared_in(folder / "declaration.json"), folder, working_copy_of_the_forecasts)
            way = ReadsTheForecastsThroughTheContext(day_of_each_moment)
            started = time.perf_counter()
            decided = shared.DecidedInTheRun(decide=way, at=world.moments, securities=world.securities, universe=world.universe, also_reads=(forecasts_dataset,))
            replayed = shared.account_replayed(world.dataset, decided, shared.PROFILE, 1_000_000, filled_on="1day", valued_on="1day")
            results[name] = (way, replayed, time.perf_counter() - started)
            print(f"   {name}: {results[name][2]:.1f} s in the run; forecasts served at {way.served_at:,} of {len(world.moments):,} decisions", flush=True)
    print()
    way, replayed, seconds = results["stamped_when_made"]
    same_decisions = as_a_table(way.decisions).equals(saved_decisions_of(saved, "in_the_run"))
    same_closes = replayed.at_each_close.select("moment", "cash", "worth").equals(saved_closes)
    print(f"stamped_when_made: the very same decisions as in_the_run: {same_decisions}; the very same cash and worth at each close: {same_closes}; fills {replayed.fills.height:,}")
    way, replayed, seconds = results["whole_set_stamped"]
    held_at = sum(1 for moment, wanted in way.decisions if any(share > 0 for security, share in wanted))
    print(f"whole_set_stamped: decisions that held anything: {held_at} of {len(way.decisions):,}; fills {replayed.fills.height:,}")
    way, replayed, seconds = results["whole_set_misstamped"]
    same_as_the_leak = as_a_table(way.decisions).equals(saved_decisions_of(saved, "trained_on_the_end"))
    print(f"whole_set_misstamped: the very same decisions as trained_on_the_end, the leaking way: {same_as_the_leak}; fills {replayed.fills.height:,}")
    for name, (way, replayed, seconds) in results.items():
        print(f"{name}: fills that break the time rule {replayed.time_rule_broken.height}; closes where the account does not balance {replayed.account_does_not_balance.height}")


if __name__ == "__main__":
    main()

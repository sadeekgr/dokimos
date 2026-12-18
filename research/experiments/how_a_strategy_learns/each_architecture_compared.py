# An experiment, not the product. From the project's root, after each_design_compared.py has made its second world:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/how_a_strategy_learns/each_architecture_compared.py <the scratch folder each_design_compared.py was given>
#
# Four ways to build a strategy that learns (architectures.py), each run on the real set, and on the second world up
# to where the two worlds part. What it shows:
#   - which ways give the very same decisions, where they are meant to;
#   - that a rule-based strategy runs through the runner as it runs today, at the same cost;
#   - what learning from its own results needs, with a bandit that knows nothing but its own account;
#   - what happens to mistakes an AI could make writing a learner: learning after the moment it was told to stop,
#     keeping something in itself, changing what it learned while foreseeing, a trader handed a model learned after
#     its start, a learner that reads the data file itself;
#   - that none uses what was not known yet, by the test on two worlds;
#   - what each costs.
import sys
import time
from pathlib import Path

import polars as pl

import architectures as built
import each_design_compared as shared
from dokimos.information.context import nanoseconds_since_1970
from dokimos.information.working_copy import WorkingCopy

STOPS_LEARNING = shared.TRAINED_APART_ON


class Ran:
    def __init__(self, decide, replayed, seconds):
        self.decide, self.replayed, self.seconds, self.decisions = decide, replayed, seconds, decide.decisions


def ran(world, decide, moments):
    started = time.perf_counter()
    decided = shared.DecidedInTheRun(decide=decide, at=moments, securities=world.securities, universe=world.universe)
    replayed = shared.account_replayed(world.dataset, decided, shared.PROFILE, 1_000_000, filled_on="1day", valued_on="1day")
    return Ran(decide, replayed, time.perf_counter() - started)


def least_squares_runner(schedule, learner=None, learned_from=None):
    return built.RunnerWithALearner(learner or built.LeastSquares(), built.ten_highest_forecasts, schedule, learned_from)


def bandit_runner(schedule, learned_from=None):
    return built.RunnerWithALearner(built.TwoRulesBandit(), built.momentum_or_reversal, schedule, learned_from)


def every_architecture_in(world, last_row, folder_of_its_files, real_folder):
    moments = world.moments[:last_row]
    stops = nanoseconds_since_1970(world.moment_of(STOPS_LEARNING))
    stop_row = world.dataset.days.index(STOPS_LEARNING)
    runs = {}
    runs["A1 least squares, every 63"] = ran(world, built.LearnsByItself(63), moments)
    runs["A2 least squares, every 63"] = ran(world, least_squares_runner(built.Every(63)), moments)
    runs["A2 least squares, every decision"] = ran(world, least_squares_runner(built.Every(1)), moments)
    runs["A1 least squares, until 2023-12-29"] = ran(world, built.LearnsByItself(63, until=stops), moments)
    runs["A2 least squares, until 2023-12-29"] = ran(world, least_squares_runner(built.Every(63, until=stops)), moments)
    trainer = least_squares_runner(built.Every(63))
    runs["A3 least squares, trainer"] = ran(world, trainer, world.moments[:stop_row + 1])
    runs["A3 least squares, trader"] = ran(world, least_squares_runner(built.Never(), learned_from=trainer.stamped()), world.moments[stop_row:last_row])
    runs["A4 least squares, phases"] = ran(world, built.WithPhases(least_squares_runner(built.Every(63)), stops, stops), moments)
    runs["A1 bandit"] = ran(world, built.BanditByItself(), moments)
    runs["A2 bandit"] = ran(world, bandit_runner(built.Every(1, first=0)), moments)
    bandit_trainer = bandit_runner(built.Every(1, first=0))
    runs["A3 bandit, trainer"] = ran(world, bandit_trainer, world.moments[:stop_row + 1])
    runs["A3 bandit, trader"] = ran(world, bandit_runner(built.Never(), learned_from=bandit_trainer.stamped()), world.moments[stop_row:last_row])
    runs["A4 bandit, phases"] = ran(world, built.WithPhases(bandit_runner(built.Every(1, first=0)), stops, stops), moments)
    runs["rule alone, as written today"] = ran(world, built.TenHighest20DayReturns(), moments)
    runs["rule alone, through the runner"] = ran(world, built.RunnerWithALearner(None, built.ten_highest_20_day_returns, built.Never()), moments)
    runs["A2 least squares, reads its own world's file itself"] = ran(world, least_squares_runner(built.Every(63), learner=built.LearnsFromTheWholeFile(folder_of_its_files)), moments)
    if folder_of_its_files != real_folder:
        runs["A2 least squares, reads the real file itself"] = ran(world, least_squares_runner(built.Every(63), learner=built.LearnsFromTheWholeFile(real_folder)), moments)
    else:
        runs["A1 least squares, until 2023-12-29, forgets it"] = ran(world, built.LearnsByItself(63, until=stops, forgets_its_until=True), moments)
    for name, each in runs.items():
        print(f"   {name}: {each.seconds:.1f} s", flush=True)
    return runs


# A mistake that the way it is built refuses: where it is refused, and what it says.
def what_becomes_of(world, decide, moments):
    try:
        ran(world, decide, moments)
    except Exception as refusal:
        return f"refused at decision {len(decide.decisions) + 1}: {type(refusal).__name__}: {refusal}"
    return "nothing refused it"


def from_on(decisions, moment):
    return [decision for decision in decisions if decision[0] >= moment]


def before(decisions, moment):
    return [decision for decision in decisions if decision[0] < moment]


def chosen_from(decisions, moment):
    return [(decided_at, tuple(security for security, share in wanted if share > 0)) for decided_at, wanted in from_on(decisions, moment)]


def differing(one, other):
    return sum(a != b for a, b in zip(one, other)) + abs(len(one) - len(other))


def growth_from(replayed, moment):
    closes = replayed.at_each_close.filter(pl.col("moment").dt.epoch("ns") >= moment)["worth"].drop_nulls()
    return closes[-1] / closes[0]


def arms_followed(runner, moment):
    record = runner.memory["record"] if hasattr(runner, "memory") else runner.runner.memory["record"]
    followed = [chose for decided_at, worth, chose in record if decided_at >= moment and chose is not None]
    return {arm: followed.count(arm) for arm in built.ARMS}


def decisions_as_a_table(runs, world_name):
    rows = [(world_name, name, moment, security, share) for name, each in runs.items() for moment, wanted in each.decisions for security, share in wanted]
    return pl.DataFrame(rows, schema={"world": pl.String, "run": pl.String, "moment": pl.Int64, "security": pl.String, "share": pl.Float64}, orient="row")


def main():
    scratch = Path(sys.argv[1]).resolve()
    real_folder = shared.DATA / "refined" / "sp500"
    second_folder = scratch / "second_world"
    if not (second_folder / "refined" / "sp500" / "bars_1day").exists():
        shared.second_world_made_in(second_folder)
    print("the real set:", flush=True)
    with WorkingCopy(shared.DATA) as working_copy:
        world = shared.World(shared.DATA, working_copy)
        first = every_architecture_in(world, len(world.moments), real_folder, real_folder)
        stops = nanoseconds_since_1970(world.moment_of(STOPS_LEARNING))
        stop_row = world.dataset.days.index(STOPS_LEARNING)
        fails_fast = world.moments[shared.FIRST_FIT:shared.FIRST_FIT + 5]
        learned_on_the_whole_set = built.Stamped({"weights": shared.trained_once(world.dataset, world.universe, world.moments[-1])}, nanoseconds_since_1970(world.moments[-1]))
        mistakes = {
            "keeps what it saw in itself (A2)": what_becomes_of(world, least_squares_runner(built.Every(63, first=0), learner=built.KeepsWhatItSaw()), fails_fast),
            "changes what it learned while foreseeing (A2)": what_becomes_of(world, least_squares_runner(built.Every(63, first=0), learner=built.TunesWhileForeseeing()), fails_fast),
            "a trader handed what was learned on the whole set (A3)": what_becomes_of(world, least_squares_runner(built.Never(), learned_from=learned_on_the_whole_set), world.moments[stop_row:stop_row + 5]),
        }
    print("the second world, up to where the worlds part:", flush=True)
    with WorkingCopy(second_folder) as working_copy:
        second_world = shared.World(second_folder, working_copy)
        cut_row = second_world.dataset.days.index(shared.SECOND_WORLD_FROM)
        cut = nanoseconds_since_1970(second_world.moments[cut_row])
        second = every_architecture_in(second_world, cut_row, second_folder / "refined" / "sp500", real_folder)
    pl.concat([decisions_as_a_table(first, "real"), decisions_as_a_table(second, "second")]).write_parquet(scratch / "architecture_decisions.parquet")

    print()
    print(f"{'run':<52}{'learned':>8}{'decisions':>10}{'fills':>8}{'grew, 2024 on':>15}{'seconds':>9}   same before 2025 in both worlds")
    for name, each in first.items():
        learned = len(each.decide.learned_at) if hasattr(each.decide, "learned_at") else (len(each.decide.runner.learned_at) if hasattr(each.decide, "runner") else "")
        grew = growth_from(each.replayed, stops) if each.decisions[-1][0] > stops else float("nan")
        if name in second:
            same = differing(before(each.decisions, cut), before(second[name].decisions, cut))
            in_both = "yes" if same == 0 else f"NO: {same} of {len(before(each.decisions, cut))} differ"
        else:
            in_both = ""
        print(f"{name:<52}{learned!s:>8}{len(each.decisions):>10,}{each.replayed.fills.height:>8,}{grew:>15.4f}{each.seconds:>9.1f}   {in_both}")
    if "A2 least squares, reads the real file itself" in second:
        missed = differing(before(first["A2 least squares, reads its own world's file itself"].decisions, cut), before(second["A2 least squares, reads the real file itself"].decisions, cut))
        print(f"{'A2 least squares, reads the real file itself':<52}   in the second world, against the real set before 2025: {'the same, so the test misses it' if missed == 0 else f'{missed} differ'}")
    print()
    print("Meant to be the same:")
    saved = scratch / "decisions.parquet"
    pairs = [
        ("A1 least squares, every 63", "A2 least squares, every 63"),
        ("A1 least squares, until 2023-12-29", "A2 least squares, until 2023-12-29"),
        ("A1 bandit", "A2 bandit"),
        ("rule alone, as written today", "rule alone, through the runner"),
    ]
    for one, other in pairs:
        same_decisions = differing(first[one].decisions, first[other].decisions)
        same_fills = first[one].replayed.fills.equals(first[other].replayed.fills)
        print(f"   {one} | {other}: decisions that differ {same_decisions}; the very same fills: {same_fills}; seconds {first[one].seconds:.1f} | {first[other].seconds:.1f}")
    if saved.exists():
        earlier = pl.read_parquet(saved).filter((pl.col("world") == "real") & (pl.col("way") == "in_the_run")).select("moment", "security", "share").sort("moment", "security")
        now = decisions_as_a_table({"x": first["A2 least squares, every 63"]}, "real").select("moment", "security", "share").sort("moment", "security")
        print(f"   A2 least squares, every 63 | in_the_run of each_design_compared.py: the very same decisions: {now.equals(earlier)}")
    until = chosen_from(first["A2 least squares, until 2023-12-29"].decisions, stops)
    for name in ("A3 least squares, trader", "A4 least squares, phases", "A1 least squares, until 2023-12-29"):
        print(f"   what A2 least squares, until 2023-12-29 held from then on | {name}: decisions that differ {differing(until, chosen_from(first[name].decisions, stops))} of {len(until)}")
    print()
    print("Learning from its own results, from 2023-12-29 on:")
    for name in ("A1 bandit", "A2 bandit", "A3 bandit, trader", "A4 bandit, phases"):
        decide = first[name].decide
        arms = arms_followed(decide, stops) if hasattr(decide, "memory") or hasattr(decide, "runner") else {}
        print(f"   {name}: rules followed {arms}; grew {growth_from(first[name].replayed, stops):.4f}")
    for name in ("A3 bandit, trader",):
        print(f"   what the bandit had learned by 2023-12-29: {first['A3 bandit, trainer'].decide.memory['learned']}")
    print()
    print("Mistakes:")
    forgot = differing(from_on(first["A1 least squares, until 2023-12-29"].decisions, stops), from_on(first["A1 least squares, until 2023-12-29, forgets it"].decisions, stops))
    print(f"   A1 learns after 2023-12-29 though told to stop: {forgot} of {len(from_on(first['A1 least squares, until 2023-12-29'].decisions, stops))} decisions from then on differ, and nothing says so")
    for name, outcome in mistakes.items():
        print(f"   {name}: {outcome}")
    print()
    for name, each in first.items():
        print(f"{name}: fills that break the time rule {each.replayed.time_rule_broken.height}; closes where the account does not balance {each.replayed.account_does_not_balance.height}")


if __name__ == "__main__":
    main()

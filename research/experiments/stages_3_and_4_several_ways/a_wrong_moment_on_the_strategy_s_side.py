# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/stages_3_and_4_several_ways/a_wrong_moment_on_the_strategy_s_side.py
#
# The same question as `which_test_sees_which_fault.py`, on the strategy's side of the chain. The strategy is "SPY above
# the average of its last 200 closes" on the real set. Three faults are planted in what serves it its rows:
#   - the part that serves the rows is told a moment a day too late, so the strategy is handed tomorrow's close;
#   - the rows are handed as cuts of the loaded table, and a calculation reaches through its cut for the next row;
#   - the same calculation, handed copies.
# Each is put to four kinds of test: the engine's own counts; the same fills as the sound chain (a reference); two
# worlds, the same in every close known by a moment and other after it; and whether the fault can be planted at all
# where the rows are served by the run's clock and no read names a time.
import numpy as np

import cases
import real_set
from real_set import FUND

from broker import BrokerSettings  # noqa: E402
from builds import AS_DECIDED  # noqa: E402
from declared_rows import RowsByTheRunSClock, RowsToldTheMoment  # noqa: E402
from held_bars import KnownBars  # noqa: E402
from parts import Parts  # noqa: E402
from run import RunTheEngineAsks  # noqa: E402
from runner import RunnerOfNamedCalculations, strategy_read_from  # noqa: E402

STRATEGY = cases.HERE / "strategy" / "strategies" / "spy_above_its_200_day_average.json"
DAY = 24 * 60 * 60 * 1_000_000_000


class ToldAMomentADayLate(RowsToldTheMoment):
    def at_the_question(self, shown):
        self.moment = shown.now + DAY


# A calculation written as an AI might by mistake: "the last close" taken one row past what it was handed, through the
# table its cut was made from.
class LastValueReachingOneRowFurther:
    TAKES = {"of": "a read", "value": "a text"}

    @staticmethod
    def needs(settings):
        return 1

    @staticmethod
    def computed(rows, settings):
        values = rows[settings["value"]]
        whole = values.base if values.base is not None else values
        if len(values) == 0:
            return float("nan")
        past = np.shares_memory(whole, values) and whole is not values
        if past:
            first = (values.__array_interface__["data"][0] - whole.__array_interface__["data"][0]) // values.itemsize
            if first + len(values) < len(whole):
                return float(whole[first + len(values)])
        return float(values[-1])


class PartsWithTheMistake(Parts):
    def __init__(self):
        super().__init__()
        self.calculations = dict(self.calculations)
        self.calculations["last_value"] = LastValueReachingOneRowFurther


def decisions_and_fills(rows, parts, bars_of_each, table_clock, dividends, closes, calendar, until=None):
    held, broker, scheduled = AS_DECIDED.put_together(bars_of_each, table_clock, 10_000, BrokerSettings(units="fractional"), dividends=dividends)
    if isinstance(rows, type):
        rows = rows(KnownBars(held))
    rows.declare("closes", closes, 200)
    runner = RunnerOfNamedCalculations(strategy_read_from(STRATEGY), rows, parts)
    answers = Recorded(runner)
    RunTheEngineAsks(held, broker, scheduled, runner.moments(calendar), answers).replayed()
    stated = [(moment, share) for moment, share in answers.stated if until is None or moment <= until]
    return stated, [(fill.moment, fill.units, fill.price) for fill in broker.fills], broker.fills_at_a_price_already_shown


class Recorded:
    def __init__(self, runner):
        self.runner, self.stated = runner, []

    def __call__(self, shown):
        decided = self.runner(shown)
        self.stated.append((shown.now, self.runner.wanted[0]))
        return decided


# A second world: every close known by the parting as it is, every later one a fifth higher or lower, by turns.
def another_world(closes, parting):
    values, known_from = closes[FUND]["close"].copy(), closes[FUND]["known_from"]
    for place in range(len(values)):
        if known_from[place] > parting:
            values[place] *= 1.2 if place % 2 else 0.8
    return {FUND: {"close": values, "known_from": known_from}}


def main():
    days = real_set.sessions()
    bars_of_each, table_clock = real_set.daily_bars([FUND])
    dividends, closes = real_set.dividends([FUND]), real_set.daily_closes([FUND])
    calendar = {"zone": "America/New_York", "days": days["day"].to_list()}
    given = (bars_of_each, table_clock, dividends)
    sound_stated, sound_fills, _ = decisions_and_fills(RowsByTheRunSClock, Parts(), *given, closes, calendar)
    partings = [real_set.moment_on(day, 16, 15) for day in days["day"].to_list()[250::100]]
    print(f"The sound chain: {len(sound_fills)} fills. Each fault below: the answers it changes, of {len(sound_stated):,}; whether the engine's own count sees it; in how many of {len(partings)} pairs of worlds its answers up to the parting differ.")
    builds = (
        ("no fault; rows by the run's clock, copies handed", RowsByTheRunSClock, None, "copies", Parts),
        ("no fault; rows told the moment, copies handed", RowsToldTheMoment, None, "copies", Parts),
        ("the rows are told a moment a day too late", ToldAMomentADayLate, None, "copies", Parts),
        ("a calculation reaches one row further; cuts handed", RowsToldTheMoment, None, "cuts", PartsWithTheMistake),
        ("a calculation reaches one row further; copies handed", RowsToldTheMoment, None, "copies", PartsWithTheMistake),
        ("a calculation reaches one row further; rows by the run's clock, cuts handed", RowsByTheRunSClock, None, "cuts", PartsWithTheMistake),
    )
    for name, rows_of, _, hands, parts_of in builds:
        stated, fills, counted = decisions_and_fills(made(rows_of, hands), parts_of(), *given, closes, calendar)
        answers_changed = sum(1 for mine, its in zip(sound_stated, stated) if mine != its)
        worlds_apart = 0
        for parting in partings:
            one, _, _ = decisions_and_fills(made(rows_of, hands), parts_of(), *given, closes, calendar, parting)
            other, _, _ = decisions_and_fills(made(rows_of, hands), parts_of(), *given, another_world(closes, parting), calendar, parting)
            worlds_apart += one != other
        print(f"   {name:78} answers changed: {answers_changed:>5,}; fills: {len(fills):>4} ({'the sound chain''s' if fills == sound_fills else 'not the sound chain''s'}); counted by the engine: {counted}; pairs of worlds apart: {worlds_apart} of {len(partings)}")
    print("   Where the rows are served by the run's clock, the first fault cannot be planted: no read names a moment, so there is none to get wrong.")


class RowsByTheClockHandingCuts(RowsByTheRunSClock):
    def __init__(self, clock):
        super().__init__(clock, hands="cuts")


def made(rows_of, hands):
    if rows_of is RowsByTheRunSClock:
        return RowsByTheRunSClock if hands == "copies" else RowsByTheClockHandingCuts
    return rows_of(hands=hands)


if __name__ == "__main__":
    main()

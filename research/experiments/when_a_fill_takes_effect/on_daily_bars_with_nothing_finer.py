# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/when_a_fill_takes_effect/on_daily_bars_with_nothing_finer.py
#
# A dataset that has daily bars and nothing finer cannot say when a day's first trade was made. Its first price is then
# known for sure only as the day's bar ends. Is a strategy on such data penalised?
#
# An order that is at the broker before the day's bar starts gets the day's first price either way. What moves is the
# moment the account has the fill: the end of the first minute that traded, where the set can say so, or the bar's end,
# where it cannot. Two strategies that decide once a day, at 16:15, are run on the real daily bars stated both ways:
#   SPY held while its close is above the average of its last 200 closes;
#   equal parts of 30 securities, stated every fifth session.
# A third is run to show where the difference does lie: a strategy that is asked at noon, and sells then whatever it
# is shown it bought that morning.
import sys
from dataclasses import replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "stages_3_and_4_several_ways"))

import cases  # noqa: E402,F401  (it puts the folders of the engine written afresh on the path)
import real_set  # noqa: E402
from broker import BrokerSettings, Decided  # noqa: E402
from builds import AS_DECIDED  # noqa: E402
from declared_rows import RowsByTheRunSClock  # noqa: E402
from held_bars import KnownBars  # noqa: E402
from parts import Parts  # noqa: E402
from run import RunTheEngineAsks  # noqa: E402
from runner import RunnerOfNamedCalculations, strategy_read_from  # noqa: E402
from waiting_orders import Order  # noqa: E402

FUND = real_set.FUND


# The same bars, as a dataset with nothing finer would have to state them: a first price known as its bar ends.
def with_nothing_finer(bars_of_each):
    return [[replace(bar, first_price_known_at=bar.end) for bar in bars] for bars in bars_of_each]


def by_the_file(strategy, bars_of_each, table_clock, dividends, closes, calendar, cash, settings):
    held, broker, scheduled = AS_DECIDED.put_together(bars_of_each, table_clock, cash, settings, dividends=dividends)
    rows = RowsByTheRunSClock(KnownBars(held))
    if closes is not None:
        rows.declare("closes", closes, 200)
    runner = RunnerOfNamedCalculations(strategy, rows, Parts())
    RunTheEngineAsks(held, broker, scheduled, runner.moments(calendar), runner).replayed()
    worth = broker.account.cash + sum(units * price for units, price in zip(broker.account.units, broker.last_closes) if units)
    return sorted((fill.security, fill.units, fill.price) for fill in broker.fills), worth, broker


def said(name, stated, finer):
    trades, worth, broker = stated
    its, its_worth, _ = finer
    print(f"   {name}: {len(trades):,} fills and {worth:,.2f} where the set says when a first price is known; {len(its):,} fills and {its_worth:,.2f} with nothing finer than the day; the very same trades: {trades == its}")


# Each morning it holds an order from the evening before. At noon it is asked, and sells at once whatever it is shown
# it holds. Every evening at 16:15 it buys 10 units again.
class SellsAtNoonWhatItBoughtThatMorning:
    def __init__(self, evenings):
        self.evenings, self.number = set(evenings), 0

    def __call__(self, shown):
        self.number += 1
        if shown.now in self.evenings:
            return Decided((Order(self.number, 0, 10.0),))
        return Decided((Order(self.number, 0, -shown.units[0]),)) if shown.units[0] > 0.0 else Decided()


def at_noon(bars_of_each, table_clock, days):
    evenings = [real_set.moment_on(day, 16, 15) for day in days[:-1]]
    noons = [real_set.moment_on(day, 12, 0) for day in days[1:]]
    run = AS_DECIDED.replayed(bars_of_each, table_clock, 100_000.0, SellsAtNoonWhatItBoughtThatMorning(evenings), evenings + noons, BrokerSettings())
    held_overnight = sum(1 for shown in run.broker.shown if shown.now in set(evenings) and shown.units[0] > 0.0)
    return len(run.broker.fills), run.broker.account.cash + run.broker.account.units[0] * run.broker.last_closes[0], held_overnight


def main():
    days = real_set.sessions()
    calendar = {"zone": "America/New_York", "days": days["day"].to_list()}
    print("Strategies that decide once a day, at 16:15, on the real daily bars. What cannot be paid waits.")
    bars_of_each, table_clock = real_set.daily_bars([FUND])
    strategy = strategy_read_from(cases.HERE / "strategy" / "strategies" / "spy_above_its_200_day_average.json")
    given = (table_clock, real_set.dividends([FUND]), real_set.daily_closes([FUND]), calendar, 10_000, BrokerSettings(units="fractional"))
    said("SPY above its 200-day average", by_the_file(strategy, bars_of_each, *given), by_the_file(strategy, with_nothing_finer(bars_of_each), *given))
    thirty = real_set.securities_with_every_day(30)
    bars_of_thirty, table_clock = real_set.daily_bars(thirty)
    strategy = {"name": "equal parts of thirty", "securities": thirty, "reads": {}, "decides": {"each_session_at": {"hour": 16, "minute": 15, "every": 5}}, "holds": {"equal_parts": {}}, "orders": {"the_sum_at_the_market": {}}}
    given = (table_clock, real_set.dividends(thirty), None, calendar, 1_000_000, BrokerSettings())
    said("equal parts of 30 securities", by_the_file(strategy, bars_of_thirty, *given), by_the_file(strategy, with_nothing_finer(bars_of_thirty), *given))
    print("A strategy that is asked at noon and sells what it is shown it bought that morning, on SPY:")
    table_clock = real_set.daily_bars([FUND])[1]
    for name, bars in (("the set says when a first price is known", bars_of_each), ("nothing finer than the day", with_nothing_finer(bars_of_each))):
        fills, worth, overnight = at_noon(bars, table_clock, days["day"].to_list())
        print(f"   {name}: {fills:,} fills; 100,000 becomes {worth:,.2f}; evenings on which it still holds the morning's purchase: {overnight:,}")


if __name__ == "__main__":
    main()

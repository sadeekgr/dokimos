# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_instant_by_instant/the_clock.py [cases]
#
# Four questions about the clock, each answered by running the test engine.
#
# 1. Is it right to jump from one instant to the next and skip the time between? The same cases are run with a clock
#    that jumps, and with one that ticks through every ten seconds, empty or not. Every moment of these cases lies on
#    that grid of ten seconds, so the ticking clock misses none.
# 2. What if the broker only looked every so often? The clock ticks every minute, and every seven seconds, grids that
#    do not hold every moment. A thing then takes effect at the first tick after it.
# 3. Where does the clock live? Three places are tried with a strategy that runs an engine of its own inside one of
#    its decisions: a clock of the run, moved in one place; a moment handed over with every question, with one wrong
#    moment planted; and one clock for the whole program.
# 4. Each security's bars in the order they happened: what goes wrong without it.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import the_test_engine  # noqa: E402
from scenarios_drawn_by_chance import EIGHT_O_CLOCK, MINUTE, SECOND, scenario_drawn, stretches_of  # noqa: E402
from the_test_engine import FIRST_PRICE, WHOLE_BAR, Bar, Decided, Design, Gate, Order, Run  # noqa: E402

CASH = 3_000.0


class Recorded:
    def __init__(self, at_each_moment):
        self.at_each_moment = at_each_moment

    def __call__(self, shown):
        return self.at_each_moment.get(shown.now, Decided())


def what_a_run_gives(run):
    fills = [(fill.moment, fill.security, fill.units, round(fill.price, 6), fill.number) for fill in run.fills]
    shown = [(each.now, round(each.cash, 6), each.units, each.waiting) for each in run.shown]
    return fills, shown


def run_of(bars_of_each, at_each_moment, design, gate=None, decide=None, stretches=None):
    return Run(bars_of_each, design, CASH, Recorded(at_each_moment) if decide is None else decide, list(at_each_moment), gate=gate, stretches=stretches).replayed()


def jumping_against_ticking(cases):
    print("1 and 2. A clock that jumps, against clocks that tick")
    for how_known in ("as each bar ends", "drawn"):
        the_same = {10 * SECOND: 0, MINUTE: 0, 7 * SECOND: 0}
        instants, ticks, fills = 0, 0, 0
        for seed in range(cases):
            bars_of_each, at_each_moment = scenario_drawn(seed, how_known=how_known)
            jumping = run_of(bars_of_each, at_each_moment, Design(), stretches=stretches_of(how_known))
            instants += jumping.instants
            fills += len(jumping.fills)
            for tick in the_same:
                ticking = run_of(bars_of_each, at_each_moment, Design(clock="ticks", tick=tick), stretches=stretches_of(how_known))
                if tick == 10 * SECOND:
                    ticks += ticking.instants
                if [fill[1:] for fill in what_a_run_gives(ticking)[0]] == [fill[1:] for fill in what_a_run_gives(jumping)[0]] and what_a_run_gives(ticking) == what_a_run_gives(jumping):
                    the_same[tick] += 1
        print(f"   prices known {how_known}, {cases} cases, {fills:,} fills:")
        print(f"      ticking every 10 seconds, a grid that holds every moment: the very same fills and decisions in {the_same[10 * SECOND]} of {cases}. Instants gone through: {instants:,} by jumping, {ticks:,} by ticking")
        print(f"      ticking every minute: the very same in {the_same[MINUTE]} of {cases}")
        print(f"      ticking every 7 seconds: the very same in {the_same[7 * SECOND]} of {cases}")


# ---- 3. where the clock lives -----------------------------------------------------------------------------------

# A gate that is asked with a moment: whoever asks says as of when. It hands out whatever is known by that moment.
class GateAskedWithAMoment(Gate):
    def bar(self, security, bar_number, as_of=None):
        if as_of is None:
            return Gate.bar(self, security, bar_number)
        bar = self._bars[security][bar_number]
        return Bar(bar.start, bar.end, bar.open if bar.first_price_known_at <= as_of else float("nan"), bar.high if bar.other_prices_known_at <= as_of else float("nan"),
                   bar.low if bar.other_prices_known_at <= as_of else float("nan"), bar.close if bar.other_prices_known_at <= as_of else float("nan"), 0, 0)


# An engine with one wrong moment planted, of the kind found in the product: where it notes the last price of a
# security to show the strategy, it asks for the bar as of the bar's end, not as of now.
class RunWithOneWrongMoment(Run):
    def check(self, things):
        for thing in sorted(things):
            if thing.kind == FIRST_PRICE:
                ended = self.gate.bar(thing.security, thing.bar_number).end
                peeked = self.gate.bar(thing.security, thing.bar_number, as_of=ended + 10 * MINUTE)
                if peeked.close == peeked.close:
                    self.peeked[thing.security] = peeked.close
        Run.check(self, things)

    def ask(self, set_for, instant):
        self.last_prices = [self.peeked.get(security, price) for security, price in enumerate(self.last_prices)]
        Run.ask(self, set_for, instant)


THE_ONE_CLOCK_OF_THE_PROGRAM = [-the_test_engine.NEVER]


# A gate on one clock for the whole program: every run moves the same clock and reads by it.
class GateOnTheProgramSClock(Gate):
    def advance_to(self, moment):
        THE_ONE_CLOCK_OF_THE_PROGRAM[0] = moment
        self._newly_known = []
        while self._handed_out < len(self._things) and self._things[self._handed_out][0] <= THE_ONE_CLOCK_OF_THE_PROGRAM[0]:
            thing = self._things[self._handed_out][1]
            self._newly_known.append(thing)
            self._known.add((thing.security, thing.bar_number, thing.kind))
            self._handed_out += 1

    def now(self):
        return THE_ONE_CLOCK_OF_THE_PROGRAM[0]

    def bar(self, security, bar_number):
        bar = self._bars[security][bar_number]
        now = THE_ONE_CLOCK_OF_THE_PROGRAM[0]
        return Bar(bar.start, bar.end, bar.open if bar.first_price_known_at <= now else float("nan"), bar.high if bar.other_prices_known_at <= now else float("nan"),
                   bar.low if bar.other_prices_known_at <= now else float("nan"), bar.close if bar.other_prices_known_at <= now else float("nan"), 0, 0)


    def last_close(self, security):
        latest = float("nan")
        for bar in self._bars[security]:
            if bar.other_prices_known_at <= THE_ONE_CLOCK_OF_THE_PROGRAM[0]:
                latest = bar.close
        return latest


# A strategy that answers as set beforehand and adds one order of its own at each decision: a buy limit five cents
# under the last price it reads of the first security, read from the data as of the clock. At every third decision it
# first runs an engine of its own: a replay of the bars it has been shown so far, on the same day or shifted into the
# day after, with one order in it. What the inner run gives is thrown away: the question is only whether running it
# disturbs the run outside.
class ReadsAfterAnInnerRun:
    def __init__(self, at_each_moment, bars_of_each, gate_of_the_inner_run, runs_an_engine_of_its_own, inner_run_is_set_in):
        self.at_each_moment, self.bars_of_each, self.gate_of_the_inner_run = at_each_moment, bars_of_each, gate_of_the_inner_run
        self.runs_an_engine_of_its_own, self.shift = runs_an_engine_of_its_own, 24 * 60 * MINUTE if inner_run_is_set_in == "the day after" else 0
        self.asked, self.inner_runs, self.read, self.gate_of_the_run_outside = 0, 0, [], None

    def __call__(self, shown):
        self.asked += 1
        if self.runs_an_engine_of_its_own and self.asked % 3 == 0:
            shown_so_far = []
            for bars in self.bars_of_each:
                shown_so_far.append([
                    Bar(bar.start + self.shift, bar.end + self.shift, bar.open, bar.high, bar.low, bar.close, bar.end + self.shift, bar.end + self.shift)
                    for bar in bars if bar.other_prices_known_at <= shown.now
                ])
            if any(shown_so_far):
                first = min(bars[0].start for bars in shown_so_far if bars)
                inner_decisions = {first: Decided((Order(1, 0, 1.0),))}
                gate = self.gate_of_the_inner_run(shown_so_far, True)
                Run(shown_so_far, Design(), 1_000.0, Recorded(inner_decisions), list(inner_decisions), gate=gate).replayed()
                self.inner_runs += 1
        read = self.gate_of_the_run_outside.last_close(0)
        self.read.append(None if read != read else read)
        answer = self.at_each_moment.get(shown.now, Decided())
        if read == read:
            answer = Decided(answer.orders + (Order(10_000 + self.asked, 0, 1.0, "limit", round(read - 0.05, 2)),), answer.cancelled)
        return answer


def run_with_reads(bars_of_each, at_each_moment, gate_class, runs_an_engine_of_its_own, inner_run_is_set_in):
    THE_ONE_CLOCK_OF_THE_PROGRAM[0] = -the_test_engine.NEVER
    strategy = ReadsAfterAnInnerRun(at_each_moment, bars_of_each, gate_class, runs_an_engine_of_its_own, inner_run_is_set_in)
    gate = gate_class(bars_of_each, True)
    strategy.gate_of_the_run_outside = gate
    run = Run(bars_of_each, Design(), CASH, strategy, list(at_each_moment), gate=gate).replayed()
    return what_a_run_gives(run)[0], strategy.read, strategy.inner_runs


def where_the_clock_lives(cases):
    print("3. Where the clock lives")
    print("   a strategy runs an engine of its own inside every third decision, then reads the last price from the data. Set against the same strategy with no inner run:")
    for name, gate_class in (("a clock of the run, moved in one place", Gate), ("one clock for the whole program", GateOnTheProgramSClock)):
        for inner_run_is_set_in in ("the same day", "the day after"):
            same_reads, same_fills, inner_runs, stopped, read_too_early = 0, 0, 0, 0, 0
            for seed in range(cases):
                bars_of_each, at_each_moment = scenario_drawn(seed, how_known="drawn")
                fills_without, read_without, _ = run_with_reads(bars_of_each, at_each_moment, gate_class, False, inner_run_is_set_in)
                try:
                    fills_with, read_with, ran = run_with_reads(bars_of_each, at_each_moment, gate_class, True, inner_run_is_set_in)
                except (ValueError, KeyError, IndexError, TypeError):
                    stopped += 1
                    continue
                inner_runs += ran
                same_reads += read_with == read_without
                same_fills += fills_with == fills_without
                read_too_early += read_with != read_without
            print(f"      {name}; the inner run set in {inner_run_is_set_in} ({inner_runs:,} inner runs): what the strategy reads is the same in {same_reads} of {cases} cases, the fills in {same_fills}; stopped with an error: {stopped}")

    shown_the_same, fills_the_same = 0, 0
    for seed in range(cases):
        bars_of_each, at_each_moment = scenario_drawn(seed, how_known="drawn")
        right = run_of(bars_of_each, at_each_moment, Design())
        wrong = RunWithOneWrongMoment(bars_of_each, Design(), CASH, Recorded(at_each_moment), list(at_each_moment), gate=GateAskedWithAMoment(bars_of_each, True))
        wrong.peeked = {}
        wrong.replayed()
        fills_the_same += what_a_run_gives(wrong)[0] == what_a_run_gives(right)[0]
        shown_the_same += [each.last_prices for each in wrong.shown] == [each.last_prices for each in right.shown]
    print("   a moment handed over with every question, and one wrong moment planted (the last price shown to the strategy is read as of the bar's end):")
    print(f"      the fills are the very same in {fills_the_same} of {cases} cases, so no check of the account sees it;")
    print(f"      the prices a decision is shown are the same in {shown_the_same} of {cases}: in the others the strategy is shown a price before it is known")
    try:
        Gate([[]], True).bar(0, 0, 10 * MINUTE)
        print("      the same question put to the gate that holds the clock: answered (this should not be)")
    except TypeError as refused:
        print(f"      the same question put to the gate that holds the clock cannot be asked: {refused}")


# ---- 4. each security's bars in the order they happened ---------------------------------------------------------

def bars_in_their_order(cases):
    print("4. Each security's bars in the order they happened")
    apart, shown_case = 0, None
    for seed in range(cases):
        bars_of_each, at_each_moment = scenario_drawn(seed, how_known="drawn")
        in_order = run_of(bars_of_each, at_each_moment, Design(), stretches=stretches_of("drawn"))
        as_published = run_of(bars_of_each, at_each_moment, Design(each_security_s_bars_in_order=False))
        if sorted(fill[1:] for fill in what_a_run_gives(in_order)[0]) != sorted(fill[1:] for fill in what_a_run_gives(as_published)[0]):
            apart += 1
    print(f"   prices known at moments drawn, so that a later bar's price can be published before an earlier bar's: other trades (units or prices) in {apart} of {cases} cases when each price takes effect just as it is published")
    bars = [[
        Bar(EIGHT_O_CLOCK, EIGHT_O_CLOCK + MINUTE, 100.0, 102.0, 100.0, 101.5, EIGHT_O_CLOCK + MINUTE, EIGHT_O_CLOCK + 6 * MINUTE),
        Bar(EIGHT_O_CLOCK + MINUTE, EIGHT_O_CLOCK + 2 * MINUTE, 103.0, 103.0, 103.0, 103.0, EIGHT_O_CLOCK + 2 * MINUTE, EIGHT_O_CLOCK + 2 * MINUTE),
    ]]
    decisions = {EIGHT_O_CLOCK - MINUTE: Decided((Order(1, 0, 10.0, "stop", 101.0),))}
    print("   one case: an order to buy 10 units once the price rises to 101 (a stop). The minute from 8:00 rises to 102, but its highest price is published only at 8:06. The minute from 8:01 opens at 103 and is published at 8:02.")
    for name, design in (("in the order they happened", Design()), ("each as it is published", Design(each_security_s_bars_in_order=False))):
        run = run_of(bars, decisions, design)
        for fill in run.fills:
            print(f"      bars taken {name}: bought {fill.units:g} at {fill.price:.2f}, at {(fill.moment - EIGHT_O_CLOCK) // MINUTE} minutes past eight")
        if not run.fills:
            print(f"      bars taken {name}: nothing bought")


def main():
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    jumping_against_ticking(cases)
    where_the_clock_lives(cases)
    bars_in_their_order(cases)


if __name__ == "__main__":
    main()

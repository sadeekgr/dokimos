# An experiment, not the product. Stage 3 written afresh, part 6: the loop, and what is set for a moment.
#
# The loop is the only part that moves the clock. It asks every source for its next moment (the part that holds the
# bars, the strategy's own moments, what is set for a moment, the orders on their way), jumps to the earliest, and does
# the instant in the order written in "How a run goes, instant by instant":
#   1. the clock is moved;  2. orders that arrive join the broker's list;  3-4. the broker checks its list against what
#   became known, until nothing more trades;  5. what is set for the instant is done: a split, a dividend;
#   6. the strategy is asked, where this is one of its moments, once, and what it answers is taken.
# Only then are the first prices checked of bars that start at this very instant and are known at once.
#
# Who runs the loop is built in two ways, over the very same instants:
#   RunTheEngineAsks        the engine goes through time by itself and calls the strategy at each of its moments
#   RunSteppedFromOutside   whoever holds the run asks it for the next question and hands it the answer. The engine
#                           then calls nothing: a strategy's runner, or a strategy that runs an engine of its own,
#                           steps it like any other object
from dataclasses import dataclass

from account import AccountWithThreeLimits
from broker import Broker, BrokerSettings
from held_bars import BarsPutInOrderBeforeTheRun, KnownBars
from waiting_orders import OrdersInOneList


@dataclass(frozen=True)
class Split:
    moment: int
    security: int
    units_for_each_held: float


@dataclass(frozen=True)
class Dividend:
    moment: int
    security: int
    cash_for_each_unit: float


def moment_of(what):
    return what.moment


# What is set for a moment: a split and a dividend take effect as their day starts. Both are stated ahead (rule 15).
class Scheduled:
    def __init__(self, splits=(), dividends=()):
        self.splits, self.dividends = sorted(splits, key=moment_of), sorted(dividends, key=moment_of)
        self.splits_done, self.dividends_paid = 0, 0

    def next_moment(self):
        moments = []
        if self.splits_done < len(self.splits):
            moments.append(self.splits[self.splits_done].moment)
        if self.dividends_paid < len(self.dividends):
            moments.append(self.dividends[self.dividends_paid].moment)
        return min(moments) if moments else None

    def due(self, instant, broker):
        while self.splits_done < len(self.splits) and self.splits[self.splits_done].moment <= instant:
            split = self.splits[self.splits_done]
            self.splits_done += 1
            broker.units_change(split.moment, split.security, split.units_for_each_held)
        while self.dividends_paid < len(self.dividends) and self.dividends[self.dividends_paid].moment <= instant:
            dividend = self.dividends[self.dividends_paid]
            self.dividends_paid += 1
            broker.cash_is_paid(dividend.security, dividend.cash_for_each_unit)


class Run:
    def __init__(self, held, broker, scheduled, moments_of_decision):
        self.held, self.broker, self.scheduled = held, broker, scheduled
        self.moments_of_decision, self.asked, self.instants = sorted(moments_of_decision), 0, 0

    # The next instant: the earliest moment after now at which something can change.
    def next_instant(self):
        earliest = None
        decision = self.moments_of_decision[self.asked] if self.asked < len(self.moments_of_decision) else None
        for moment in (self.held.next_instant(), decision, self.scheduled.next_moment(), self.broker.next_arrival()):
            if moment is not None and (earliest is None or moment < earliest):
                earliest = moment
        return earliest

    def up_to_the_question(self, instant):
        self.held.advance_to(instant)
        self.instants += 1
        self.broker.orders_arrive(instant)
        self.broker.check(self.held.newly_known(), self.held.newly_valued())
        self.scheduled.due(instant, self.broker)

    def a_decision_is_due(self, instant):
        return self.asked < len(self.moments_of_decision) and self.moments_of_decision[self.asked] <= instant

    def after_the_answer(self):
        self.broker.check(self.held.known_once_the_question_is_answered())
        self.broker.instant_is_over()


class RunTheEngineAsks(Run):
    def __init__(self, held, broker, scheduled, moments_of_decision, decide):
        super().__init__(held, broker, scheduled, moments_of_decision)
        self.decide = decide

    def replayed(self):
        instant = self.next_instant()
        while instant is not None:
            self.up_to_the_question(instant)
            while self.a_decision_is_due(instant):
                shown = self.broker.what_is_shown(self.moments_of_decision[self.asked])
                self.broker.take(self.decide(shown), instant)
                self.asked += 1
            self.after_the_answer()
            instant = self.next_instant()
        self.broker.end()
        return self


class QuestionNotAnswered(Exception):
    pass


class RunSteppedFromOutside(Run):
    def __init__(self, held, broker, scheduled, moments_of_decision):
        super().__init__(held, broker, scheduled, moments_of_decision)
        self.instant, self.waits_for_an_answer, self.ended = None, False, False

    # Time goes on until the strategy has a question to answer: what it is shown is returned. None once the run is
    # over.
    def next_question(self):
        if self.waits_for_an_answer:
            raise QuestionNotAnswered("the question before this one has no answer yet")
        while not self.ended:
            if self.instant is None:
                instant = self.next_instant()
                if instant is None:
                    self.broker.end()
                    self.ended = True
                    break
                self.up_to_the_question(instant)
                self.instant = instant
            if self.a_decision_is_due(self.instant):
                self.waits_for_an_answer = True
                return self.broker.what_is_shown(self.moments_of_decision[self.asked])
            self.after_the_answer()
            self.instant = None
        return None

    def answer(self, decided):
        if not self.waits_for_an_answer:
            raise QuestionNotAnswered("no question is waiting for an answer")
        self.broker.take(decided, self.instant)
        self.asked += 1
        self.waits_for_an_answer = False


# The parts put together. Each part that is built in more than one way is named here, so that a build is a choice of
# ways and nothing else.
def parts_put_together(bars_of_each_security, table_clock, cash, settings=BrokerSettings(), bars_held=BarsPutInOrderBeforeTheRun, orders_kept=OrdersInOneList, account=None, splits=(), dividends=(), valued_on=None):
    held = bars_held(bars_of_each_security, table_clock, valued_on)
    if account is None:
        account = AccountWithThreeLimits(cash, held.securities())
    broker = Broker(KnownBars(held), orders_kept(held.securities()), account, settings)
    return held, broker, Scheduled(splits, dividends)


def replayed_as_the_engine_asks(bars_of_each_security, table_clock, cash, decide, moments_of_decision, **named):
    held, broker, scheduled = parts_put_together(bars_of_each_security, table_clock, cash, **named)
    return RunTheEngineAsks(held, broker, scheduled, moments_of_decision, decide).replayed()


def replayed_stepped_from_outside(bars_of_each_security, table_clock, cash, decide, moments_of_decision, **named):
    held, broker, scheduled = parts_put_together(bars_of_each_security, table_clock, cash, **named)
    run = RunSteppedFromOutside(held, broker, scheduled, moments_of_decision)
    shown = run.next_question()
    while shown is not None:
        run.answer(decide(shown))
        shown = run.next_question()
    return run

# An experiment, not the product. The pieces each_architecture_compared.py builds its strategies from: four ways to
# build a strategy that learns, the parts they share, and mistakes an AI could make writing one.
#
# A strategy is cut into parts that each do one thing, as a strategy file cuts any strategy (§12):
#   the runner   reads the rows the strategy declared, as known at the moment, and hands each part numbers only;
#   a learner    has two jobs. learn: from what it is taught (features beside the outcomes that followed them, or the
#                strategy's own record of its decisions and its worth) it gives what it learned. foresee: from what it
#                learned and the features of now it gives forecasts. It keeps nothing itself: what it learned is handed
#                back to it each time, and handed to foresee read-only;
#   a rule       turns the forecasts, or the features alone where nothing is learned, into what to hold.
#
# The four ways:
#   A1  LearnsByItself, BanditByItself: one piece of code does everything, and its own code decides when it learns.
#   A2  RunnerWithALearner: the runner calls the learner on the schedule the strategy states (never, every n decisions,
#       every decision, until a moment). The learner has no other moment to learn at.
#   A3  a trainer, then a trader: two runs. The trainer runs to a moment, learning; the runner stamps what it learned
#       with the moment it learned it; the trader runs from then on with it, never learning, and refuses it where the
#       stamp is later than its own first decision.
#   A4  WithPhases: the run, not the strategy, states when learning is allowed and when orders are; the runner obeys.
#
# The two strategies:
#   least squares  each day at 16:15, a forecast of each member's next-day return from its returns over 1, 5, 20 and 60
#                  days, fitted on the last 250 days; it holds the 10 highest (as in each_design_compared.py).
#   a bandit       it learns from its own results alone. Each day it follows one of two rules, momentum (the 10 members
#                  with the highest 20-day return) or reversal (the 10 with the lowest 5-day return): the one whose days
#                  made its own account grow more, over the last 60 days it followed each, and the other one day in ten,
#                  drawn from a seed and the moment. Nothing outside its own account tells it which rule did better.
import pickle
from types import MappingProxyType

import numpy as np
import polars as pl

import each_design_compared as shared

HELD = shared.HELD
ARMS = ("momentum", "reversal")
EXPLORES, SEED, REWARDS_KEPT = 0.1, 20261204, 60


class PartKeptSomething(Exception):
    pass


class ModelMadeAfterItsUse(Exception):
    pass


# What a learner is handed when it learns: features beside the outcomes that followed them, where it learns from
# outcomes, and the strategy's own record: (moment, its worth then, the rule it chose) for each decision so far, now last.
class Taught:
    def __init__(self, features, outcomes, record):
        self.features, self.outcomes, self.record = features, outcomes, record


# What a rule is handed at a decision: numbers only.
class Now:
    def __init__(self, securities, features, returns_5, returns_20, held, draw):
        self.securities, self.features, self.returns_5, self.returns_20, self.held, self.draw = securities, features, returns_5, returns_20, held, draw


class LeastSquares:
    TAUGHT_BY = "outcomes"

    def learn(self, taught, learned):
        return {"weights": shared.fitted(taught.features, taught.outcomes)}

    def foresee(self, learned, features):
        forecasts = np.full(features.shape[0], np.nan)
        usable = ~np.isnan(features).any(axis=1)
        forecasts[usable] = features[usable] @ learned["weights"]
        return forecasts


class TwoRulesBandit:
    TAUGHT_BY = "its own record"

    def learn(self, taught, learned):
        return scores_from(taught.record)

    def foresee(self, learned, features):
        return dict(learned)


# The account's growth from each decision to the next, credited to the rule chosen at the first of the two: the average
# over the last 60 days each rule was followed.
def scores_from(record):
    rewards = {arm: [] for arm in ARMS}
    for (moment, worth, chose), (later, worth_later, chose_later) in zip(record[:-1], record[1:]):
        if chose in rewards:
            rewards[chose].append(worth_later / worth - 1.0)
    return {arm: float(np.mean(values[-REWARDS_KEPT:])) if values else 0.0 for arm, values in rewards.items()}


def chosen_arm(scores, draw):
    best = max(ARMS, key=scores.get)
    return best if draw >= EXPLORES else [arm for arm in ARMS if arm != best][0]


def drawn_at(moment):
    return float(np.random.default_rng([SEED, moment]).random())


def ten_highest(scores, held):
    chosen = [security for security, score in sorted(scores.items(), key=shared.highest_first)[:HELD]]
    wanted = {security: 0.0 for security in held if security not in chosen}
    wanted.update({security: 1.0 / HELD for security in chosen})
    return wanted


def scores_of(securities, values):
    usable = ~np.isnan(values)
    return dict(zip([security for security, kept in zip(securities, usable) if kept], values[usable].tolist()))


def returns_over(logs, window):
    last = logs.shape[0] - 1
    return logs[last] - logs[last - window] if last - window >= 0 else np.full(logs.shape[1], np.nan)


def held_by_a_rule(arm, securities, returns_5, returns_20, held):
    values = returns_20 if arm == "momentum" else -returns_5
    return ten_highest(scores_of(securities, values), held)


# The rules. Each returns what to hold and what it chose, which the runner keeps in the strategy's record.
def ten_highest_forecasts(now, foreseen):
    return ten_highest(scores_of(now.securities, foreseen), now.held), None


def ten_highest_20_day_returns(now, foreseen):
    return ten_highest(scores_of(now.securities, now.returns_20), now.held), None


def momentum_or_reversal(now, foreseen):
    arm = chosen_arm(foreseen, now.draw)
    return held_by_a_rule(arm, now.securities, now.returns_5, now.returns_20, now.held), arm


def as_decided(moment, wanted):
    return moment, tuple(sorted((security, round(share, 12)) for security, share in wanted.items()))


def kept_in(part):
    return pickle.dumps(vars(part))


# A part is asked one job; if it kept anything in itself meanwhile, it is refused.
def asked_of(part, job, *arguments):
    before = kept_in(part)
    answer = getattr(part, job)(*arguments)
    if kept_in(part) != before:
        raise PartKeptSomething(f"{type(part).__name__}.{job} kept something in itself; a part keeps nothing between two moments, and what it learned is handed back to it")
    return answer


def read_only(learned):
    frozen = {}
    for name, value in learned.items():
        if isinstance(value, np.ndarray):
            value = value.view()
            value.flags.writeable = False
        frozen[name] = value
    return MappingProxyType(frozen)


class Never:
    def learns_at(self, index, moment):
        return False


class Every:
    def __init__(self, decisions, first=shared.FIRST_FIT, until=None):
        self.decisions, self.first, self.until = decisions, first, until

    def learns_at(self, index, moment):
        return index >= self.first and (index - self.first) % self.decisions == 0 and (self.until is None or moment <= self.until)


# What a trainer learned, stamped by the runner with the moment it learned it.
class Stamped:
    def __init__(self, learned, made_at):
        self.learned, self.made_at = learned, made_at


class RunnerWithALearner:
    def __init__(self, learner, rule, schedule, learned_from=None):
        self.learner, self.rule, self.schedule, self.learned_from = learner, rule, schedule, learned_from
        self.learning_allowed = True
        self.decisions, self.learned_at, self.memory = [], [], None

    def __call__(self, context):
        memory = self.memory = context.state
        index = memory.get("asked", 0)
        memory["asked"] = index + 1
        if index == 0 and self.learned_from is not None:
            if self.learned_from.made_at > context.now:
                raise ModelMadeAfterItsUse(f"what the trader is handed was learned at {self.learned_from.made_at}, after its first decision at {context.now}")
            memory["learned"], memory["learned_at"] = self.learned_from.learned, self.learned_from.made_at
        held, worth = list(context.portfolio.units), context.portfolio.worth
        record = memory.setdefault("record", [])
        learns_now = self.learner is not None and self.learning_allowed and self.schedule.learns_at(index, context.now)
        if self.learner is not None and "learned" not in memory and not learns_now:
            record.append((context.now, worth, None))
            return self.decided(context.now, ten_highest({}, held))
        securities, logs = shared.logs_of_the_closes_known(context)
        if learns_now:
            features, outcomes = shared.samples_known(logs) if self.learner.TAUGHT_BY == "outcomes" else (None, None)
            memory["learned"] = asked_of(self.learner, "learn", Taught(features, outcomes, (*record, (context.now, worth, None))), memory.get("learned"))
            memory["learned_at"] = context.now
            self.learned_at.append(context.now)
        now = Now(securities, shared.features_on(logs, logs.shape[0] - 1), returns_over(logs, 5), returns_over(logs, 20), held, drawn_at(context.now))
        foreseen = None if self.learner is None else asked_of(self.learner, "foresee", read_only(memory["learned"]), now.features)
        wanted, chose = self.rule(now, foreseen)
        record.append((context.now, worth, chose))
        return self.decided(context.now, wanted)

    def decided(self, moment, wanted):
        self.decisions.append(as_decided(moment, wanted))
        return wanted

    def stamped(self):
        return Stamped(self.memory["learned"], self.memory["learned_at"])


class WithPhases:
    def __init__(self, runner, learning_until, orders_from):
        self.runner, self.learning_until, self.orders_from = runner, learning_until, orders_from
        self.decisions = runner.decisions

    def __call__(self, context):
        self.runner.learning_allowed = context.now <= self.learning_until
        wanted = self.runner(context)
        return wanted if context.now >= self.orders_from else {}


# A1, least squares: its own code decides when it learns. `until` is a setting it is meant to obey; the mistake of
# forgetting it is a setting too.
class LearnsByItself(shared.Recorded):
    def __init__(self, every, until=None, forgets_its_until=False):
        super().__init__()
        self.every, self.until, self.forgets_its_until = every, until, forgets_its_until
        self.learned_at = []

    def __call__(self, context):
        memory = context.state
        asked = memory.get("asked", 0)
        memory["asked"] = asked + 1
        if asked < shared.FIRST_FIT:
            return self.kept(context, shared.wanted_from({}, context))
        securities, logs = shared.logs_of_the_closes_known(context)
        may_learn = self.until is None or context.now <= self.until or self.forgets_its_until
        if (asked - shared.FIRST_FIT) % self.every == 0 and may_learn:
            memory["fit"] = shared.fitted(*shared.samples_known(logs))
            self.learned_at.append(context.now)
        return self.kept(context, shared.wanted_from(shared.forecasts_now(securities, logs, memory["fit"]), context))


# A1, the bandit: one piece of code that keeps its own record and learns from it at each decision.
class BanditByItself(shared.Recorded):
    def __init__(self):
        super().__init__()
        self.learned_at, self.memory = [], None

    def __call__(self, context):
        self.memory = context.state
        self.learned_at.append(context.now)
        record = context.state.setdefault("record", [])
        worth = context.portfolio.worth
        arm = chosen_arm(scores_from([*record, (context.now, worth, None)]), drawn_at(context.now))
        securities, logs = shared.logs_of_the_closes_known(context)
        wanted = held_by_a_rule(arm, securities, returns_over(logs, 5), returns_over(logs, 20), list(context.portfolio.units))
        record.append((context.now, worth, arm))
        return self.kept(context, wanted)


# A rule alone, written the way a strategy is written today: no learner, no runner.
class TenHighest20DayReturns(shared.Recorded):
    def __call__(self, context):
        securities, logs = shared.logs_of_the_closes_known(context)
        return self.kept(context, ten_highest(scores_of(securities, returns_over(logs, 20)), list(context.portfolio.units)))


# Mistakes an AI could make writing a learner.
class KeepsWhatItSaw(LeastSquares):
    def __init__(self):
        self.seen = []

    def foresee(self, learned, features):
        self.seen.append(features.shape)
        return super().foresee(learned, features)


class TunesWhileForeseeing(LeastSquares):
    def foresee(self, learned, features):
        learned["weights"] *= 1.01
        return super().foresee(learned, features)


# Reads the bars file itself and learns from every day in it, the days after its moment among them: the planted
# look-ahead no handing of rows can stop, since the rows never pass through the Context.
class LearnsFromTheWholeFile(LeastSquares):
    def __init__(self, folder):
        self.folder = str(folder)

    def learn(self, taught, learned):
        closes = pl.scan_parquet(f"{self.folder}/bars_1day/*.parquet").select("security", "day", "close").collect()
        wide = closes.pivot(on="security", index="day", values="close").sort("day")
        logs = np.log(wide.drop("day").to_numpy().astype(float))
        features, outcomes = [], []
        for row in range(max(shared.WINDOWS), logs.shape[0] - 1):
            taken = shared.features_on(logs, row)
            after = logs[row + 1] - logs[row]
            outcome = after - np.nanmean(after)
            usable = ~np.isnan(taken).any(axis=1) & ~np.isnan(outcome)
            features.append(taken[usable])
            outcomes.append(outcome[usable])
        return {"weights": shared.fitted(np.vstack(features), np.concatenate(outcomes))}

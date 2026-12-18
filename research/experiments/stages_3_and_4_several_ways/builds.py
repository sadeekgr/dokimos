# An experiment, not the product. A build: one way chosen for each part of the engine written afresh.
#
# Every script of this folder that runs the engine runs it through a `Build`, so that a build with a fault planted in
# one part is run exactly as a sound one is.
from dataclasses import dataclass

import cases  # noqa: F401  (it puts the folders of the parts on the path)

from account import AccountWithThreeLimits
from broker import Broker, BrokerSettings
from held_bars import BarsPutInOrderBeforeTheRun, KnownBars
from run import RunSteppedFromOutside, RunTheEngineAsks, Scheduled
from waiting_orders import OrdersInOneList
from weights_in_the_engine import BrokerThatTakesWeights


@dataclass(frozen=True)
class Build:
    name: str
    loop: type = RunTheEngineAsks
    bars_held: type = BarsPutInOrderBeforeTheRun
    orders_kept: type = OrdersInOneList
    account: type = AccountWithThreeLimits
    broker: type = Broker

    def put_together(self, bars_of_each_security, table_clock, cash, settings=BrokerSettings(), splits=(), dividends=(), valued_on=None):
        held = self.bars_held(bars_of_each_security, table_clock, valued_on)
        broker = self.broker(KnownBars(held), self.orders_kept(held.securities()), self.account(cash, held.securities()), settings)
        return held, broker, Scheduled(splits, dividends)

    def replayed(self, bars_of_each_security, table_clock, cash, decide, moments_of_decision, settings=BrokerSettings(), splits=(), dividends=(), valued_on=None):
        held, broker, scheduled = self.put_together(bars_of_each_security, table_clock, cash, settings, splits, dividends, valued_on)
        if issubclass(self.loop, RunSteppedFromOutside):
            run = self.loop(held, broker, scheduled, moments_of_decision)
            shown = run.next_question()
            while shown is not None:
                run.answer(decide(shown))
                shown = run.next_question()
            return run
        return self.loop(held, broker, scheduled, moments_of_decision, decide).replayed()


# The engine as decided: it is handed orders and nothing else.
AS_DECIDED = Build("as decided")
# The same engine with the product's rule for a weight put back into the broker: for the cases of the reference, which
# state weights, and for setting it beside today's product.
WITH_WEIGHTS_IN_THE_ENGINE = Build("as decided, with weights taken by the broker", broker=BrokerThatTakesWeights)

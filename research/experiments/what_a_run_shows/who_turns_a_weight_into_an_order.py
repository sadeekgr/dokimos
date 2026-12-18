# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/what_a_run_shows/who_turns_a_weight_into_an_order.py
#
# Today a strategy that answers only "I want this weight of my account in SPY" has its order made by the engine, and that
# order is always at the market. The question: can the strategy make that order itself, from the account it is shown,
# and get the very same trades? If so, turning a weight into an order need not be the engine's, and the strategy can
# choose the order's type.
#
# One strategy, run on the real set: hold SPY while its close is above the average of its last 200 closes, decided at
# 16:15 New York time on every session, with 10,000 dollars.
#   the engine makes the order     the strategy answers a weight, 1 or 0.
#   the strategy makes the order   the strategy works out the money from its account as shown, and states an order in
#                                  full, at the market: the same sum, by the same arithmetic.
#   the strategy states a limit    the same, but a purchase is a limit order one tenth of a percent under the last close,
#                                  good for the next day. Only a strategy that makes its own orders can say this.
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "development"))

from dokimos.broker.profiles import BrokerProfile  # noqa: E402
from dokimos.data.declarations import dataset_declared_in  # noqa: E402
from dokimos.engine.run import AT_THE_END_OF_THE_DAY, Decided, DecidedInTheRun, Order, account_replayed  # noqa: E402
from dokimos.information.context import ServedDataset  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402

DATA = ROOT / "archive" / "data"
FUND = "US:SPY@2021-01-04"
WINDOW = 200
NEW_YORK = ZoneInfo("America/New_York")


def weight_wanted(context):
    closes = context.bars("1day", values=("close",), subjects=[FUND], lookback=WINDOW)["close"]
    return (1.0 if closes.len() > 0 and closes[-1] > closes.mean() else 0.0), (closes[-1] if closes.len() > 0 else None)


class TheEngineMakesTheOrder:
    def __call__(self, context):
        return {FUND: weight_wanted(context)[0]}


# The money the engine would move for a weight, by its own arithmetic (engine/run.rs, money_to_move), from what the
# strategy is shown: its cash, what it is owed, and the worth of each holding.
def money_to_move(account, weight):
    held_in_it = account.worth_of_each_holding.get(FUND) or 0.0
    held_in_the_others = sum(worth for security, worth in account.worth_of_each_holding.items() if security != FUND and worth is not None)
    return weight * (account.cash + account.receivable + held_in_the_others) - (1.0 - weight) * held_in_it


class TheStrategyMakesTheOrder:
    def __init__(self, buys_at_a_limit):
        self.buys_at_a_limit = buys_at_a_limit

    def __call__(self, context):
        weight, last_close = weight_wanted(context)
        account = context.portfolio
        held = account.units.get(FUND, 0.0)
        if weight == 0.0:
            return Decided(orders=(Order(security=FUND, units=-held),)) if held > 0.0 else Decided()
        money = money_to_move(account, weight)
        if money == 0.0:
            return Decided()
        if self.buys_at_a_limit and money > 0.0:
            return Decided(orders=(Order(security=FUND, money=money, order_type={"limit": {"price": round(last_close * 0.999, 2)}}, expires=AT_THE_END_OF_THE_DAY),))
        return Decided(orders=(Order(security=FUND, money=money),))


def main():
    profile = BrokerProfile(name="any_fraction", fills_in={"regular": ["market", "limit"]}, ways={"units": "fractional", "event_cash": "as_the_day_starts"})
    with WorkingCopy(DATA) as working_copy:
        shares = ServedDataset(dataset_declared_in(ROOT / "development" / "configs" / "datasets" / "sp500.json"), DATA / "refined" / "sp500", working_copy)
        at_16_15 = [datetime(day.year, day.month, day.day, 16, 15, tzinfo=NEW_YORK) for day in shares.days]
        runs = {}
        for name, decide in (("the engine makes the order", TheEngineMakesTheOrder()), ("the strategy makes the order", TheStrategyMakesTheOrder(False)), ("the strategy states a limit", TheStrategyMakesTheOrder(True))):
            started = time.perf_counter()
            runs[name] = account_replayed(shares, DecidedInTheRun(decide=decide, at=at_16_15, securities=(FUND,)), profile, 10_000, filled_on="1day", valued_on="1day")
            took = time.perf_counter() - started
            kinds = dict(runs[name].fills.group_by("kind").len().rows())
            print(f"{name:29}: {runs[name].fills.height} fills {kinds}, 10,000 becomes {runs[name].at_each_close['worth'][-1]:,.2f}, {runs[name].orders_that_traded_nothing.height} orders traded nothing; {took:.2f} s")
        columns = ["moment", "security", "units", "price", "decided_at", "received_at", "kind", "fee"]
        engine, strategy = runs["the engine makes the order"], runs["the strategy makes the order"]
        print("the engine's order and the strategy's own give the very same fills, to the last digit:", engine.fills.select(columns).equals(strategy.fills.select(columns)))
        print("and the very same worth at every close:                                               ", engine.at_each_close.equals(strategy.at_each_close))


main()

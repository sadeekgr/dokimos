# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/stages_3_and_4_several_ways/the_account_held_to_one_test.py
#
# The account of step 3 of the plan of changes: one test in place of three limits. After a trade, the account's own
# money must be at least what is required. Three things are shown here.
#   1. The test, worked out by hand: the cases the plan of changes states, to the cent.
#   2. With 100% required and no short selling it is today's account: that is shown in `the_same_as_the_reference.py`,
#      where a build with this account gives what the reference gives, to the last digit.
#   3. Borrowing and short selling through the whole chain: SPY held at one, at two and at minus one times the account,
#      stated again every session, on the real set. Each is set against a plain replay written apart, a loop of twenty
#      lines that shares no code with the engine.
#
# What is not here: interest on a loan, the fee for borrowing shares, and a sale forced by the broker where the account
# falls short. They are models of step 3 not built yet. So the numbers of part 3 are no published figures; they only
# show that the engine and a plain loop agree.
import polars as pl

import cases
import real_set
from real_set import FUND

from account import US_RULES, AccountHeldToOneTest, MarginByPercentage  # noqa: E402
from broker import BrokerSettings  # noqa: E402
from builds import Build  # noqa: E402
from declared_rows import RowsByTheRunSClock  # noqa: E402
from held_bars import KnownBars  # noqa: E402
from parts import Parts  # noqa: E402
from run import RunTheEngineAsks  # noqa: E402
from runner import RunnerOfNamedCalculations  # noqa: E402

CASH = 10_000.0
ROOMY = MarginByPercentage(for_a_purchase=30.0, while_held=25.0, for_a_short_sale=30.0, while_short=30.0)


class ValuedAt:
    def __init__(self, prices):
        self.prices = prices

    def price_to_value(self, security):
        return self.prices[security]


def by_hand():
    print("1. The test, by hand.")
    account = AccountHeldToOneTest(-2_000.0, 1, MarginByPercentage(25.0, 25.0, 50.0, 30.0))
    account.units[0] = 30.0
    print(f"   25% required. Cash -2,000 (a loan), 30 units at 100: its own money is {account.own_money(ValuedAt([100.0])):,.2f}; it may spend {account.most_a_purchase_can_spend(0, 100.0, ValuedAt([100.0])):,.2f} more (the plan of changes: 1,000 of its own holding 3,000 may hold 4,000)")
    account = AccountHeldToOneTest(10_000.0, 1, US_RULES)
    print(f"   The US rules (50% for a purchase). 10,000 of cash, nothing held: it may spend {account.most_a_purchase_can_spend(0, 100.0, ValuedAt([100.0])):,.2f}")
    account = AccountHeldToOneTest(10_000.0, 1, US_RULES, "always")
    print(f"   The US rules (50% for a short sale). 10,000 of cash, nothing held: it may sell short {account.most_units_a_sale_can_sell(0, 100.0, ValuedAt([100.0])):,.2f} units at 100")
    account = AccountHeldToOneTest(1_500.0, 1, US_RULES, "always")
    print(f"   The US rules, with 1,500 of its own money, under the least of 2,000: it may spend {account.most_a_purchase_can_spend(0, 100.0, ValuedAt([100.0])):,.2f} and sell short {account.most_units_a_sale_can_sell(0, 100.0, ValuedAt([100.0])):,.2f} units")
    account = AccountHeldToOneTest(10_000.0, 2)
    account.units[1] = 7.0
    print(f"   As today (100%, no short selling). 10,000 of cash and 7 units of another security: it may spend {account.most_a_purchase_can_spend(0, 100.0, ValuedAt([100.0, 55.5]))!r}, the cash to the last digit, and sell {account.most_units_a_sale_can_sell(1, 55.5, ValuedAt([100.0, 55.5]))!r} units")
    account = AccountHeldToOneTest(20_000.0, 1, US_RULES, "always")
    account.units[0] = -100.0
    print(f"   The US rules. Short 100 units at 100, 20,000 of cash: its own money is {account.own_money(ValuedAt([100.0])):,.2f}, required while short {account.required(ValuedAt([100.0])):,.2f}; to buy back it may spend {account.most_a_purchase_can_spend(0, 100.0, ValuedAt([100.0])):,.2f}, of which 10,000 closes the short")


def account_that_borrows_and_sells_short(cash, securities):
    return AccountHeldToOneTest(cash, securities, ROOMY, "always")


# A plain replay written apart. Each session at 16:15 the weight is stated: the sum to move is the weight times the
# account's own money, less what is held, both at the last close known then. The sum trades at the next day's first
# price. A dividend is paid, or owed, for each unit held as its day starts.
def plain_replay(weight, days, closes_known, opens, dividends_of_each_day):
    cash, units, fills, move = CASH, 0.0, [], 0.0
    for number, day in enumerate(days):
        # As the day starts: its dividend, on the units held before this morning's trade.
        cash += units * dividends_of_each_day.get(day, 0.0)
        # At the day's first price: the sum stated the evening before.
        price = opens[number]
        if move > 1e-6:
            units += move / price
            cash -= move
            fills.append((move / price, price))
        elif move < 0.0:
            sold = -move / price
            units -= sold
            cash += sold * price
            fills.append((-sold, price))
        # At 16:15: the weight is stated again.
        valued_at = closes_known[number]
        held = units * valued_at if units != 0.0 and valued_at is not None else 0.0
        move = weight * (cash + 0.0) - (1.0 - weight) * held
    return fills, cash, units


def through_the_chain(weight, bars_of_each, table_clock, dividends, calendar):
    strategy = {"name": f"SPY at {weight} times the account", "securities": [FUND], "reads": {}, "decides": {"each_session_at": {"hour": 16, "minute": 15, "every": 1}}, "holds": {"held_at": {"weight": weight}}, "orders": {"the_sum_at_the_market": {}}}
    build = Build("borrows and sells short", account=account_that_borrows_and_sells_short)
    held, broker, scheduled = build.put_together(bars_of_each, table_clock, CASH, BrokerSettings(units="fractional"), dividends=dividends)
    runner = RunnerOfNamedCalculations(strategy, RowsByTheRunSClock(KnownBars(held)), Parts())
    RunTheEngineAsks(held, broker, scheduled, runner.moments(calendar), runner).replayed()
    return [(fill.units, fill.price) for fill in broker.fills], broker.account.cash, broker.account.units[0], broker


def on_the_real_set():
    print("3. SPY held at a stated weight, stated again each session at 16:15, 10,000 to start, units in fractions, 1,316 sessions; no interest and no fee for borrowing.")
    days = real_set.sessions()
    bars_of_each, table_clock = real_set.daily_bars([FUND])
    dividends = real_set.dividends([FUND])
    calendar = {"zone": "America/New_York", "days": days["day"].to_list()}
    rows = real_set.daily_rows([FUND])
    at_1615 = [real_set.moment_on(day, 16, 15) for day in days["day"].to_list()]
    known_from, closes = rows["others_known"].to_list(), rows["close"].to_list()
    # The last close known at 16:15 of each day: that day's, or the day before's where that day's is not known yet.
    closes_known = []
    for number, moment in enumerate(at_1615):
        closes_known.append(closes[number] if known_from[number] <= moment else (closes[number - 1] if number else None))
    cash_of_each_day = dict(pl.read_parquet(real_set.SET / "cash_dividends.parquet").filter(pl.col("security") == FUND).select("ex_date", "cash_per_share").iter_rows())
    last_close = closes[-1]
    for weight in (1.0, 2.0, -1.0):
        of_the_plain, its_cash, its_units = plain_replay(weight, days["day"].to_list(), closes_known, rows["open"].to_list(), cash_of_each_day)
        of_the_chain, cash, units, broker = through_the_chain(weight, bars_of_each, table_clock, dividends, calendar)
        as_many = len(of_the_plain) == len(of_the_chain)
        apart = max((abs(mine[0] - its[0]) / max(abs(mine[0]), 1e-12) for mine, its in zip(of_the_plain, of_the_chain)), default=0.0) if as_many else float("nan")
        prices_apart = max((abs(mine[1] - its[1]) for mine, its in zip(of_the_plain, of_the_chain)), default=0.0) if as_many else float("nan")
        least_cash = min(shown.cash for shown in broker.shown)
        least_units = min(shown.units[0] for shown in broker.shown)
        print(
            f"   weight {weight:+.0f}: the chain {len(of_the_chain):,} fills, the plain replay {len(of_the_plain):,}; units apart by at most {apart:.1e} of their size, prices by {prices_apart:.1e}; "
            f"10,000 becomes {cash + units * last_close:,.2f} by the chain and {its_cash + its_units * last_close:,.2f} by the plain replay; least cash {least_cash:,.0f}, least units {least_units:,.1f}; "
            f"purchases the account could not carry in full: {len(broker.purchases_the_cash_could_not_pay)}"
        )


def main():
    by_hand()
    print("2. With 100% required and no short selling, the account held to one test is today's account: see `the_same_as_the_reference.py`, the fifth and the sixth build.")
    on_the_real_set()


if __name__ == "__main__":
    main()

# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/stages_3_and_4_several_ways/how_large_and_how_fast.py
#
# The measures of the engine written afresh that are not about being right:
#   1. how large each part is, in lines of code, beside the reference and beside today's product;
#   2. in how many places the run's clock is moved;
#   3. what each way of a part costs on real one-minute bars: 30 securities over the first five sessions of March 2021,
#      equal parts stated every half hour, and three limit orders far from the market left waiting in each security.
# Everything here is plain Python: the times say which way is cheaper than which, not what the product will take.
import time
import tracemalloc
from datetime import date

import polars as pl

import cases
import real_set

from account import AccountHeldToOneTest  # noqa: E402
from broker import BrokerSettings, Decided  # noqa: E402
from builds import Build  # noqa: E402
from held_bars import BarsMergedAsTheRunGoes  # noqa: E402
from run import RunSteppedFromOutside  # noqa: E402
from waiting_orders import Order, OrdersBySecurity  # noqa: E402
from weights_in_the_engine import BrokerThatTakesWeights  # noqa: E402

MINUTE = 60_000_000_000


def lines_of_code(file):
    count = 0
    for line in file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and not stripped.startswith("//"):
            count += 1
    return count


def how_large():
    engine = cases.HERE / "engine"
    print("1. Lines of code, comments and empty lines left out.")
    parts = (
        ("the clock of a table", "table_clock.py"), ("the bars and the run's clock, both ways", "held_bars.py"), ("the waiting orders, both ways", "waiting_orders.py"),
        ("the price an order gets", "price_an_order_gets.py"), ("the account, both ways", "account.py"), ("the broker", "broker.py"), ("the loop, both ways, and what is set for a moment", "run.py"),
    )
    in_all = 0
    for name, file in parts:
        lines = lines_of_code(engine / file)
        in_all += lines
        print(f"   {lines:>5}  {name} ({file})")
    print(f"   {in_all:>5}  the engine written afresh, in all")
    print(f"   {lines_of_code(cases.HERE.parent / 'engine_instant_by_instant' / 'the_test_engine.py'):>5}  the reference, with every design that was tried as a setting (the_test_engine.py)")
    product = cases.ROOT / "development" / "dokimos"
    of_the_product = [product / "engine" / "run.rs", product / "broker" / "fills.rs", product / "broker" / "orders.rs", product / "broker" / "account.rs"]
    print(f"   {sum(lines_of_code(file) for file in of_the_product):>5}  today's product, the same job in Rust: engine/run.rs, broker/fills.rs, orders.rs, account.rs; it also does costs, session types, expiries and finer bars, which the engine written afresh leaves out")
    strategy = cases.HERE / "strategy"
    side = [strategy / "declared_rows.py", strategy / "parts.py", strategy / "runner.py"]
    written = sorted((strategy / "calculations").glob("*.py")) + sorted((strategy / "rules").glob("*.py")) + sorted((strategy / "moments").glob("*.py"))
    print(f"   {sum(lines_of_code(file) for file in side):>5}  the strategy's side: the declared rows, the finder of parts, the runner in both forms")
    print(f"   {sum(lines_of_code(file) for file in written):>5}  its {len(written)} written parts together: calculations, rules, moments, each one file")
    moved = 0
    for file in sorted(engine.glob("*.py")) + side:
        moved += sum(1 for line in file.read_text(encoding="utf-8").splitlines() if ".advance_to(" in line and not line.strip().startswith("#"))
    print(f"2. Places that move the run's clock, in the engine and on the strategy's side: {moved}")


# Equal parts stated every half hour; at the first question, three purchases with a limit far under the market in each
# security, which stay waiting to the end.
class EqualPartsAndOrdersLeftWaiting:
    def __init__(self, securities, waiting_in_each):
        self.securities, self.waiting_in_each, self.number, self.asked = securities, waiting_in_each, 0, 0

    def __call__(self, shown):
        self.asked += 1
        orders = []
        if self.asked == 1:
            for security in range(self.securities):
                for _ in range(self.waiting_in_each):
                    self.number += 1
                    orders.append(Order(self.number, security, 1.0, "limit", 0.01))
        for security in range(self.securities):
            self.number += 1
            orders.append(Order(self.number, security, share=1.0 / self.securities))
        return Decided(tuple(orders))


def how_fast():
    securities = real_set.securities_with_every_day(30)
    days = real_set.sessions().filter((pl.col("day") >= date(2021, 3, 1)) & (pl.col("day") <= date(2021, 3, 5)))
    bars_of_each, table_clock = real_set.minute_bars_of_the_regular_session(securities, ["2021-03"])
    last = days["session_end"].dt.epoch("ns").to_list()[-1]
    bars_of_each = [[bar for bar in bars if bar.end <= last] for bars in bars_of_each]
    moments = []
    for start in days["session_start"].dt.epoch("ns").to_list():
        moments.extend(start + half_hour * 30 * MINUTE for half_hour in range(1, 13))
    print(f"3. {len(securities)} securities, {sum(len(bars) for bars in bars_of_each):,} one-minute bars, {len(moments)} questions, 1,000,000 to start.")
    builds = (
        Build("the engine asks; bars sorted before the run; orders in one list; three limits", broker=BrokerThatTakesWeights),
        Build("stepped from outside", loop=RunSteppedFromOutside, broker=BrokerThatTakesWeights),
        Build("bars merged as the run goes", bars_held=BarsMergedAsTheRunGoes, broker=BrokerThatTakesWeights),
        Build("orders kept by security", orders_kept=OrdersBySecurity, broker=BrokerThatTakesWeights),
        Build("the account held to one test", account=AccountHeldToOneTest, broker=BrokerThatTakesWeights),
    )
    first = None
    for waiting_in_each in (3, 30):
        print(f"   with {waiting_in_each} orders left waiting in each security:")
        for build in builds:
            tracemalloc.start()
            started = time.perf_counter()
            run = build.replayed(bars_of_each, table_clock, 1_000_000.0, EqualPartsAndOrdersLeftWaiting(len(securities), waiting_in_each), moments, BrokerSettings())
            took = time.perf_counter() - started
            most = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            fills = [(fill.moment, fill.security, fill.units, fill.price) for fill in run.broker.fills]
            if first is None or waiting_in_each != first[0]:
                first = (waiting_in_each, fills)
            print(f"      {build.name:82} {took:>6.2f} s; {most / 1e6:>6.1f} MB at the most; {run.instants:,} instants; {run.broker.checks:,} checks of an order; {len(fills):,} fills, the first build's: {fills == first[1]}")


def main():
    how_large()
    how_fast()


if __name__ == "__main__":
    main()

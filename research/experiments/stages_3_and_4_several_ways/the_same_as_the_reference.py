# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/stages_3_and_4_several_ways/the_same_as_the_reference.py [cases] [show]
#
# The engine written afresh, in each of its builds, set against the reference: the test engine of
# `engine_instant_by_instant/`, set to the design that was decided. For each case both are run and compared on
# everything a run gives: every fill (its moment, security, units, price, order and kind), what every decision is
# shown (cash, units, the fills since the one before, the orders still waiting, the last prices), how every order
# ended, the account at the end, how many instants the clock stopped at, and the count of fills at a price already
# shown. The numbers are compared as they are, to the last digit.
#
# A build is a choice of one way for each part that was built in more than one way:
#   who runs the loop           the engine asks the strategy  /  the run is stepped from outside
#   how the bars are ordered    all put in order before the run  /  merged as the run goes
#   how the orders are kept     in one list  /  by security
#   what holds the account      three limits  /  one test, set to 100% and no short selling
import sys
import time

from cases import HOW_KNOWN, SECOND, case_drawn

from account import AccountHeldToOneTest  # noqa: E402
from broker import BrokerSettings  # noqa: E402
from builds import Build  # noqa: E402
from held_bars import BarsMergedAsTheRunGoes  # noqa: E402
from run import RunSteppedFromOutside  # noqa: E402
from waiting_orders import OrdersBySecurity  # noqa: E402
from weights_in_the_engine import BrokerThatTakesWeights  # noqa: E402
from what_a_run_gives import first_thing_apart, given_by, given_by_the_reference  # noqa: E402

# The cases of the reference state weights, which the reference takes in its engine as today's product does. So every
# build here has the broker that takes them too.
BUILDS = (
    Build("asks, sorted, one list, three limits", broker=BrokerThatTakesWeights),
    Build("stepped from outside", loop=RunSteppedFromOutside, broker=BrokerThatTakesWeights),
    Build("bars merged as the run goes", bars_held=BarsMergedAsTheRunGoes, broker=BrokerThatTakesWeights),
    Build("orders by security", orders_kept=OrdersBySecurity, broker=BrokerThatTakesWeights),
    Build("account held to one test", account=AccountHeldToOneTest, broker=BrokerThatTakesWeights),
    Build("all four the other way", loop=RunSteppedFromOutside, bars_held=BarsMergedAsTheRunGoes, orders_kept=OrdersBySecurity, account=AccountHeldToOneTest, broker=BrokerThatTakesWeights),
)

SETTINGS = (
    ("as decided", BrokerSettings()),
    ("an order 7 seconds on its way", BrokerSettings(latency=7 * SECOND)),
    ("an order 70 seconds on its way", BrokerSettings(latency=70 * SECOND)),
    ("units in fractions", BrokerSettings(units="fractional")),
    ("what cannot be paid is dropped", BrokerSettings(when_cash_is_short="the rest is dropped")),
    ("exits from one holding for each security", BrokerSettings(exits="one holding")),
)
MIXES = ("units", "sums", "exits", "weights", "everything")


def main():
    how_many = int(sys.argv[1]) if len(sys.argv) > 1 else 50
    show = len(sys.argv) > 2
    print(f"{how_many} cases for each line. The reference against each build: the very same in everything a run gives, of {how_many}.")
    print(f"{'':58} {'prices known':28} " + " ".join(f"{build.name[:22]:>22}" for build in BUILDS))
    runs, fills, started, apart_in_all, ended_as = 0, 0, time.perf_counter(), 0, {}
    for mix in MIXES:
        for said, settings in SETTINGS:
            for how_known in HOW_KNOWN:
                the_same, first_apart = [0] * len(BUILDS), None
                for seed in range(how_many):
                    case = case_drawn(seed, how_known, mix)
                    of_the_reference = given_by_the_reference(case, settings)
                    fills += len(of_the_reference["fills"])
                    for ended in of_the_reference["how each order ended"].values():
                        ended_as[ended[0]] = ended_as.get(ended[0], 0) + 1
                    for place, build in enumerate(BUILDS):
                        of_the_build = given_by(build, case, settings)
                        runs += 1
                        if of_the_build == of_the_reference:
                            the_same[place] += 1
                        elif first_apart is None:
                            first_apart = (seed, build.name, first_thing_apart(of_the_reference, of_the_build))
                apart_in_all += sum(how_many - same for same in the_same)
                print(f"{mix + ': ' + said:58} {how_known:28} " + " ".join(f"{same:>22}" for same in the_same))
                if first_apart is not None and show:
                    print("      first apart: case", first_apart[0], "|", first_apart[1], "|", str(first_apart[2])[:900])
    print(f"{runs:,} runs of the builds, {fills:,} fills of the reference, {time.perf_counter() - started:.0f} s; runs apart from the reference: {apart_in_all}")
    print("How the orders of the reference ended, over every case, so that it is seen what the cases reach:")
    for ended in sorted(ended_as, key=ended_as.get, reverse=True):
        print(f"   {ended_as[ended]:>9,}  {ended}")


if __name__ == "__main__":
    main()

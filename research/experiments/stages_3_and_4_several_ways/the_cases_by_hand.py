# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/stages_3_and_4_several_ways/the_cases_by_hand.py
#
# Each case worked out by hand, run by each build of the engine written afresh, and by the reference where it can
# take the case. A line says whether the fills are those written down beforehand.
from builds import Build
from cases_by_hand import BY_HAND, where_a_build_parts_from

from account import AccountHeldToOneTest  # noqa: E402
from held_bars import BarsMergedAsTheRunGoes  # noqa: E402
from run import RunSteppedFromOutside  # noqa: E402
from waiting_orders import OrdersBySecurity  # noqa: E402
from weights_in_the_engine import BrokerThatTakesWeights  # noqa: E402

BUILDS = (
    Build("the engine asks, bars sorted, one list, three limits", broker=BrokerThatTakesWeights),
    Build("stepped, bars merged, orders by security, one test", loop=RunSteppedFromOutside, bars_held=BarsMergedAsTheRunGoes, orders_kept=OrdersBySecurity, account=AccountHeldToOneTest, broker=BrokerThatTakesWeights),
)


def main():
    as_written = 0
    for by_hand in BY_HAND:
        case = by_hand()
        parts = [where_a_build_parts_from(by_hand, build) for build in BUILDS]
        as_written += all(part is None for part in parts)
        print(f"{'as written down' if all(part is None for part in parts) else 'NOT as written down':20} {case.name}")
        for build, part in zip(BUILDS, parts):
            if part is not None:
                print(f"      {build.name}: {part}")
    print(f"{as_written} of {len(BY_HAND)} cases by hand give the fills written down beforehand, in both builds")


if __name__ == "__main__":
    main()

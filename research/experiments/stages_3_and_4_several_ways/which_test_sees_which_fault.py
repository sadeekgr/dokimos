# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/stages_3_and_4_several_ways/which_test_sees_which_fault.py [cases]
#
# Every kind of test (kinds_of_tests.py) put to the sound build, and to twelve builds with one fault planted in each
# (faults_planted.py). A cell says in how many of a kind's cases the build failed it. The first line must be all
# nought: a kind of test that fails a sound build is itself wrong.
import sys
import time

from builds import WITH_WEIGHTS_IN_THE_ENGINE
from faults_planted import PLANTED
from kinds_of_tests import KINDS


def main():
    how_many = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    print(f"{how_many} seeds for each kind of test. A cell: the cases a build failed, of the cases of that kind.")
    print(f"{'':66}" + "".join(f"{name:>27}" for name, kind in KINDS))
    started = time.perf_counter()
    rows = [("", "no fault: the build as decided", WITH_WEIGHTS_IN_THE_ENGINE), *PLANTED]
    seen_by = {name: 0 for name, kind in KINDS}
    for what, name, build in rows:
        cells = []
        for kind_name, kind in KINDS:
            failed, of = kind(build, how_many)
            cells.append(f"{failed:>19} of {of:<4}")
            if what and failed:
                seen_by[kind_name] += 1
        print(f"{name:66}" + "".join(cells) + f"   {what}")
    print(f"Of the {len(PLANTED)} faults planted, each kind of test saw: " + "; ".join(f"{name}: {seen}" for name, seen in seen_by.items()))
    print(f"{time.perf_counter() - started:.0f} s")


if __name__ == "__main__":
    main()

# An experiment, not the product. From the project's root, with the built model on one clock:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_instant_by_instant/the_second_model_on_two_worlds.py <the model on one clock> [cases]
#
# The pairs of worlds of nothing_before_it_is_known.py, put to the second model itself (the Rust model on one clock):
# is every decision up to the parting shown the very same cash and units in both worlds, and are the same fills written
# by then? The test engine fails this test where it takes an empty minute as known to be empty, since a later bar then
# takes effect before anyone can know that no earlier bar will still be published. The second model has the same rule.
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from against_the_second_model import by_the_second_model  # noqa: E402
from nothing_before_it_is_known import pair_of_worlds  # noqa: E402
from the_model import model_loaded_from  # noqa: E402


def up_to(parting, fills, shown):
    return [fill for fill in fills if fill[0] <= parting], [each for each in shown if each[0] <= parting]


def main():
    model = model_loaded_from(sys.argv[1])
    cases = int(sys.argv[2]) if len(sys.argv) > 2 else 300
    the_same, stopped, first_apart = 0, 0, None
    for seed in range(cases):
        bars_of_each, its_bars, at_each_moment, parting = pair_of_worlds(seed)
        try:
            one = up_to(parting, *by_the_second_model(model, bars_of_each, at_each_moment))
            other = up_to(parting, *by_the_second_model(model, its_bars, at_each_moment))
        except (ValueError, AssertionError):
            stopped += 1
            continue
        if one == other:
            the_same += 1
        elif first_apart is None:
            first_apart = seed
    print(f"the second model, {cases} pairs of worlds, prices known at moments drawn: every decision up to the parting shown the very same, and the same fills written by then, in {the_same} of {cases}; stopped: {stopped}; the first pair apart: {first_apart}")


if __name__ == "__main__":
    main()

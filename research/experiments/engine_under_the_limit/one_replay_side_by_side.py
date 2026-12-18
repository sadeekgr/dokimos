# An experiment, not the product. From the project's root, with the built model's path, a group and seeds:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_under_the_limit/one_replay_side_by_side.py <the model> <on_the_hour|inside|gaps> <seed> ...
#
# One replay of on_replays_drawn_by_chance.py, by the product's core and by the model, with everything that differs
# between the two written out: the rows only one of them gives, and what each decision was shown.
import sys

import the_model
from the_model import TheModelInPlaceOfTheCore, model_loaded_from

import replays  # noqa: E402
import on_replays_drawn_by_chance as by_chance  # noqa: E402

GROUPS = {"on_the_hour": (True, False), "inside": (False, False), "gaps": (False, True)}


def clock(moment):
    return by_chance.drawn_clock(moment)


def a_fill(row):
    moment, security, units, price, decided_at, received_at, kind, fee, price_shown, number, in_its_bar = row
    return f"{clock(moment)} {units:+.4g} at {price:.2f} ({kind}, order {number}, decided {clock(decided_at)}, at its bar's {in_its_bar})"


def main():
    model = model_loaded_from(sys.argv[1])
    on_the_hour, with_gaps = GROUPS[sys.argv[2]]
    in_place = TheModelInPlaceOfTheCore(model, replays)
    for seed in [int(seed) for seed in sys.argv[3:]]:
        given = by_chance.one_replay(seed, on_the_hour, with_gaps)
        bars, decide, moments, ways, cash, events = given
        of_the_core, shown_by_the_core = by_chance.replayed_and_shown(*given)
        with in_place:
            of_the_model, shown_by_the_model = by_chance.replayed_and_shown(*given)
        print(f"===== seed {seed} ({sys.argv[2]}): cash {cash:,.0f}; ways {[(concept, way, parameters) for concept, way, parameters in ways if concept in ('latency', 'units')]}")
        print(f"   bars at {[clock(bar[0]) for bar in bars]}")
        print(f"   events: {[(clock(event['moment']), event['units_for_each_held'], round(event['cash_for_each_held'], 2)) for event in events]}")
        for moment in moments:
            print(f"   decision {clock(moment)}: orders {by_chance.decide_said(decide, moment)[0]}; weights {by_chance.decide_said(decide, moment)[1]}; cancels {by_chance.decide_said(decide, moment)[2]}")
        if of_the_core[0] == "stopped" or of_the_model[0] == "stopped":
            print(f"   the core: {of_the_core[:2]}\n   the model: {of_the_model[:2]}")
            continue
        for name, one, other in zip(by_chance.RESULTS, of_the_core, of_the_model):
            if one == other or sorted(one, key=repr) == sorted(other, key=repr) and name in by_chance.LISTS_WRITTEN_AS_THINGS_ARE_FOUND:
                continue
            only_the_core = [row for row in one if row not in other] if isinstance(one, tuple) else one
            only_the_model = [row for row in other if row not in one] if isinstance(other, tuple) else other
            if name == "fills":
                only_the_core, only_the_model = [a_fill(row) for row in only_the_core], [a_fill(row) for row in only_the_model]
            elif name == "orders that traded nothing":
                only_the_core = [clock(row[0]) for row in one]
                only_the_model = [clock(row[0]) for row in other]
            print(f"   {name}:\n      only the core:  {only_the_core}\n      only the model: {only_the_model}")
        for one, other in zip(shown_by_the_core, shown_by_the_model):
            if one != other:
                print(f"   shown at {clock(one[0])}:")
                for part, of_core, of_model in zip(("moment", "cash", "receivable", "units", "worth of each holding", "fills since", "orders waiting"), one, other):
                    if of_core != of_model:
                        print(f"      {part}: the core {of_core}\n      {' ' * len(part)}  the model {of_model}")


if __name__ == "__main__":
    main()

# An experiment, not the product. From the project's root, with the path of the built model on one clock:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_on_one_clock/the_same_trades_at_other_moments.py <the model> [seeds to show]
#
# The model on one clock records each fill at the moment its price is known, where the product's core records it at an
# edge of its bar. So the two never give the very same tables once a price is known later than its bar's edge. This sets
# them side by side on what does not depend on that: which orders traded, how many units, at what price and fee; and
# the cash and the units held as the run ends.
#
# The replays are those of engine_under_the_limit/on_two_worlds_alike_in_what_is_known.py, the first world of each: every
# bar's first price is known up to an hour after the bar starts, and its other prices up to ninety minutes after it ends.
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine_under_the_limit"))

import the_model  # noqa: E402,F401
from the_model import model_loaded_from  # noqa: E402

import on_two_worlds_alike_in_what_is_known as worlds  # noqa: E402


# What a fill was, without the moment it was recorded at: its order, its kind, the units, the price, the fee.
def trades_of(results):
    return sorted((number, kind, units, price, fee, decided_at) for moment, security, units, price, decided_at, received_at, kind, fee, shown, number, in_its_bar in results[0])


def as_the_run_ends(results):
    fills, valued_at, cash, worth, units_held = results[:5]
    last_units = {}
    for moment, security, units in units_held:
        last_units[security] = units
    return (round(cash[-1], 6) if cash else None, tuple(sorted((security, round(units, 9)) for security, units in last_units.items() if units != 0.0)))


def main():
    model = model_loaded_from(sys.argv[1])
    to_show = {int(seed) for seed in sys.argv[2:]}
    why_stopped, same_trades, same_end, compared, with_no_weight, same_with_no_weight, differing = {}, 0, 0, 0, 0, 0, []
    for seed in range(worlds.REPLAYS):
        bars, first, others, decide, moments, ways, cash, events, parting, absent_by_the_end, another_chance = worlds.one_replay(seed)
        of_the_model, shown_by_the_model = worlds.replayed(model, True, bars, first, others, decide, moments, ways, cash, events, absent_by_the_end)
        of_the_core, shown_by_the_core = worlds.replayed(worlds.the_product_s_core, False, bars, first, others, decide, moments, ways, cash, events, absent_by_the_end)
        if of_the_model[0] == "stopped" or of_the_core[0] == "stopped":
            said = (of_the_model[1] if of_the_model[0] == "stopped" else "the core: " + of_the_core[1])[:110]
            why_stopped[said] = why_stopped.get(said, 0) + 1
            continue
        compared += 1
        the_same = trades_of(of_the_model) == trades_of(of_the_core)
        same_trades += the_same
        same_end += as_the_run_ends(of_the_model) == as_the_run_ends(of_the_core)
        states_a_weight = bool(decide.shares_at_each_moment)
        with_no_weight += not states_a_weight
        same_with_no_weight += the_same and not states_a_weight
        if not the_same:
            differing.append((seed, states_a_weight))
            if seed in to_show:
                only_the_core = [trade for trade in trades_of(of_the_core) if trade not in trades_of(of_the_model)]
                only_the_model = [trade for trade in trades_of(of_the_model) if trade not in trades_of(of_the_core)]
                print(f"seed {seed}: bars known {[(worlds.clock(bar[0]), worlds.clock(a), worlds.clock(b)) for bar, a, b in zip(bars, first, others)]}")
                for moment in moments:
                    print(f"   decision {worlds.clock(moment)}: orders {[(o['number'], o['order_type'], o['units'], None if o['money'] is None else round(o['money']), o['sells_every_unit'], o['expires'], o['stop_loss'], o['take_profit']) for o in decide.orders_at_each_moment.get(moment, [])]}; weights {decide.shares_at_each_moment.get(moment)}; cancels {decide.cancelled_at_each_moment.get(moment)}")
                print(f"   only the core:  {only_the_core}\n   only the model: {only_the_model}")
    print(f"{worlds.REPLAYS} replays; {compared} ran in both")
    for said, how_many in sorted(why_stopped.items()):
        print(f"   stopped, {how_many}: {said}")
    print(f"the same orders traded the same units at the same prices and fees in {same_trades} of {compared}; the run ends with the same cash and holdings in {same_end}")
    print(f"   of the {with_no_weight} that state no weight: the same trades in {same_with_no_weight}")
    print(f"   differing: seeds {[seed for seed, states_a_weight in differing][:30]}; of them {sum(states_a_weight for seed, states_a_weight in differing)} state a weight")


if __name__ == "__main__":
    main()

# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_instant_by_instant/where_the_exits_part.py [cases] [examples of each kind]
#
# `exits_against_today_s_core.py` counts how often the test engine's stop-loss and take-profit give other fills than
# today's core. A count says nothing about which of the two is right. Here every order whose fills differ is looked at:
# the bar its position was taken in, how it was taken, where its two exits lie in that bar, what each engine did. The
# orders are sorted into kinds by what happened, and some of each kind are printed in full, so that each kind can be
# judged from the prices.
import random
import sys
from pathlib import Path

import polars as pl

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from each_order_ends_once import CASH, Recorded, by_today_s_core, decisions_with_exits  # noqa: E402
from exits_against_today_s_core import AS_TODAY  # noqa: E402
from scenarios_drawn_by_chance import EIGHT_O_CLOCK, bars_drawn  # noqa: E402
from the_test_engine import Design, Run  # noqa: E402


def clock(moment):
    seconds = (moment - EIGHT_O_CLOCK) // 1_000_000_000
    return f"{8 + seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def bar_at(bars, moment):
    for bar in bars:
        if bar.start <= moment <= bar.end:
            if bar.start == moment or bar.end == moment:
                return bar
    return None


def how_many_of_its_kind(pair):
    return len(pair[1])


def said(bar):
    return f"the minute from {clock(bar.start)} (opens {bar.open}, highest {bar.high}, lowest {bar.low}, ends {bar.close})"


def main():
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    shown_of_each = int(sys.argv[2]) if len(sys.argv) > 2 else 2
    kinds, orders_apart, orders_with_exits = {}, 0, 0
    for seed in range(cases):
        chance = random.Random(seed)
        bars_of_each = bars_drawn(chance, 3, 60, 0.85, "as today's engine takes it")
        at_each_moment = decisions_with_exits(chance, bars_of_each, 60, 16)
        orders = {order.number: (moment, order) for moment, decided in at_each_moment.items() for order in decided.orders}
        core = pl.DataFrame(by_today_s_core(bars_of_each, at_each_moment)["fills"])
        of_the_core = {}
        for moment, security, units, price, number, kind in zip(core["moment"], core["security"], core["units"], core["price"], core["number"], core["kind"]) if core.height else ():
            of_the_core.setdefault(number, []).append((moment, units, round(price, 6), kind))
        run = Run(bars_of_each, Design(exits="one holding", **AS_TODAY), CASH, Recorded(at_each_moment), list(at_each_moment)).replayed()
        of_the_engine = {}
        for fill in run.fills:
            of_the_engine.setdefault(fill.number, []).append((fill.moment, float(fill.units), round(fill.price, 6), fill.what))
        for number, (decided_at, order) in sorted(orders.items()):
            if order.stop_loss is None:
                continue
            orders_with_exits += 1
            mine, its = sorted(of_the_core.get(number, [])), sorted(of_the_engine.get(number, []))
            if [fill[:3] for fill in mine] == [fill[:3] for fill in its]:
                continue
            orders_apart += 1
            bars = bars_of_each[order.security]
            entry = [fill for fill in mine if fill[1] > 0]
            exit_of_the_core = [fill for fill in mine if fill[1] < 0]
            exit_of_the_engine = [fill for fill in its if fill[1] < 0]
            if not entry:
                kind = "today's core never took the position"
            else:
                taken_in = bar_at(bars, entry[0][0])
                where = "at its open" if entry[0][0] == taken_in.start and entry[0][2] == taken_in.open else ("at its last price" if entry[0][2] == taken_in.close and order.kind == "market" else "at the limit, inside it")
                if exit_of_the_core and bar_at(bars, exit_of_the_core[0][0]) is taken_in:
                    kind = f"the position was taken {where}; today's core closes it in that same minute, by its {exit_of_the_core[0][3]}; the test engine " + ("closes it later" if exit_of_the_engine else "never does")
                elif exit_of_the_core and exit_of_the_engine:
                    kind = f"the position was taken {where}; both close it in a later minute, at other prices or moments"
                elif exit_of_the_core:
                    kind = f"the position was taken {where}; today's core closes it in a later minute, the test engine never"
                else:
                    kind = f"the position was taken {where}; the test engine closes it, today's core never"
            # A cancel that names the order, decided before its position was taken: it came too late to stop the purchase.
            cancels = sorted(moment for moment, decided in at_each_moment.items() if number in decided.cancelled)
            if entry and any(moment < entry[0][0] for moment in cancels) and not (exit_of_the_core and bar_at(bars, exit_of_the_core[0][0]) is bar_at(bars, entry[0][0])):
                kind = "a cancel named the order while it was still waiting, and came too late to stop the purchase; " + ("today's core never closes the position, the test engine does by an exit" if not exit_of_the_core else kind)
            # How the test engine ended each exit of the order, and how the security's units stood as its purchase and
            # its last fill were made: another order's sale can have taken the units in between.
            ended = [run.outcomes[place][0] for place, (its_number, an_exit) in run.number_of_each_place.items() if its_number == number and an_exit]
            if entry and not exit_of_the_core and exit_of_the_engine and "traded nothing: nothing to sell" in ended:
                kind = "one exit was reached while another order's sale had left nothing to sell; today's core ends both exits there, the test engine only that one, and the other later sells units another order bought"
            cancels = cancels + ["its exits in the test engine: " + ", ".join(ended)]
            kinds.setdefault(kind, []).append((seed, number, order, decided_at, mine, its, bars, cancels))
    print(f"{cases} cases, {orders_with_exits:,} purchases with a stop-loss and a take-profit; the two engines give other fills for {orders_apart} of them.")
    for kind, those in sorted(kinds.items(), key=how_many_of_its_kind, reverse=True):
        print(f"\n{len(those)} orders: {kind}")
        for seed, number, order, decided_at, mine, its, bars, cancels in those[:shown_of_each]:
            print(f"   case {seed}, order {number}: buy {order.units} {'at the market' if order.kind == 'market' else 'with a limit at ' + str(order.price)}, stop-loss {order.stop_loss}, take-profit {order.take_profit}; decided at {clock(decided_at)}; cancels that name it, decided at: {[clock(moment) for moment in cancels[:-1]] or 'none'}; {cancels[-1]}")
            for name, fills in (("today's core", mine), ("the test engine", its)):
                print(f"      {name}: " + ("; ".join(f"{units:+g} at {price} at {clock(moment)} ({what})" for moment, units, price, what in fills) or "no fill"))
            moments = sorted({fill[0] for fill in mine + its})
            printed = set()
            for moment in moments:
                bar = bar_at(bars, moment)
                if bar is not None and bar.start not in printed:
                    printed.add(bar.start)
                    print(f"      {said(bar)}")


if __name__ == "__main__":
    main()

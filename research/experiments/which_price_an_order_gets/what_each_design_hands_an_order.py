# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/which_price_an_order_gets/what_each_design_hands_an_order.py
#
# The same orders at the market are put to every design of `designs.py`, on real bars coarser than a minute, and each
# price a design hands out is traced back to the one-minute bar its trade was made in. Two questions are asked of it.
#
# 1. When was that trade made, set against the moment the order came?
#       after it, for sure               the trade's minute had not started as the order came
#       the bars cannot tell             the order came inside the trade's minute
#       before it, none since            the trade's minute had ended, and no later minute traded before the order came:
#                                        the order is handed the last price there was
#       before it, others since          the trade's minute had ended, and the security traded again before the order
#                                        came: the order is handed a price the market had already left. Whatever its
#                                        strategy learned in between, it trades at the price from before
#       on a later session               the order is carried over the night
#
# 2. How far is the price from what was traded as the order came? The measure is the last price of the one-minute bar
#    the order came in (its first price where the order came as that minute started); where that minute had no trade,
#    the first price of the next minute that traded. And how many minutes later than the order the trade was made.
#
# The orders: for every stretch of every security, one as the stretch starts, one 2 seconds in, one 30 seconds in, one
# at its middle, one a second before it ends, one at a second drawn by chance; for the day, one more after the session.
import sys

import numpy as np

import designs
import orders_and_bars as shared
from orders_and_bars import AFTER_THE_SESSION, AS_IT_STARTS, A_SECOND_BEFORE_THE_END, AT_THE_MIDDLE, BY_CHANCE, MINUTE, THIRTY_SECONDS_IN, TWO_SECONDS_IN

SHORT = {
    designs.THIS_BAR_S_LAST: "this bar's last price (product, plan of changes)", designs.NEXT_BAR_S_FIRST: "the next bar's first price",
    designs.NEXT_FIRST_OR_THE_CLOSE: "the next bar's first price, or the official close", designs.NEVER_A_FIRST: "never a first price",
    designs.GRACE_20_SECONDS: "first price up to 20 seconds in", designs.GRACE_1_MINUTE: "first price up to 1 minute in", designs.GRACE_10_MINUTES: "first price up to 10 minutes in",
    designs.GRACE_HALF: "first price in the first half of the bar", designs.UNTIL_KNOWN_NOTHING_FINER: "first price all through the bar",
    designs.UNTIL_KNOWN_BY_THE_MINUTES: "first price until its minute has ended",
}


# For the orders of one security: what each design hands them, set against the one-minute bars.
def of_one_security(arrivals, bars, minutes, daily, session_starts):
    inside, as_it_starts, here, there, a_bar_follows = designs.placed_in_the_bars(arrivals, bars[0], bars[1])
    at, opens, closes = minutes
    minute = np.searchsorted(at, arrivals, side="right") - 1
    this = np.maximum(minute, 0)
    in_a_minute = (minute >= 0) & (arrivals < at[this] + MINUTE)
    after = np.minimum(minute + 1, len(at) - 1)
    as_a_minute_starts = in_a_minute & (arrivals == at[this])
    traded_then = np.where(as_a_minute_starts, opens[this], np.where(in_a_minute, closes[this], opens[after]))
    # The last one-minute bar that had ended as the order came.
    ended = np.searchsorted(at + MINUTE, arrivals, side="right") - 1
    last_minute_ended = at[np.maximum(ended, 0)]
    day_starts, day_ends, day_closes = daily
    day = np.searchsorted(day_starts, arrivals, side="right") - 1
    in_a_day = (day >= 0) & (arrivals < day_ends[np.maximum(day, 0)])
    closes_of_the_day = (day_closes[np.maximum(day, 0)], day_ends[np.maximum(day, 0)], in_a_day)
    session_of_the_order = np.searchsorted(session_starts, arrivals, side="right") - 1
    counted = a_bar_follows & (minute + 1 < len(at)) & (ended >= 0)
    of_each = {}
    for design in designs.DESIGNS:
        price, made_in = designs.handed(design, arrivals, inside, as_it_starts, here, there, bars, closes_of_the_day)
        after_for_sure = made_in >= arrivals
        cannot_tell = (made_in < arrivals) & (arrivals < made_in + MINUTE)
        before = made_in + MINUTE <= arrivals
        others_since = before & (last_minute_ended > made_in)
        carried = in_a_day & (np.searchsorted(session_starts, made_in, side="right") - 1 > session_of_the_order)
        of_each[design] = tuple(each[counted] for each in ((price / traded_then - 1.0), (made_in - arrivals) / MINUTE, after_for_sure, cannot_tell, before & ~others_since, others_since, carried))
    return of_each


def together(parts, place):
    return np.concatenate([part[place] for part in parts])


def one_table(name, length, first_after, patterns, groups, rows, daily, sessions, chance):
    starts, lengths = shared.stretches_of(sessions, length, first_after)
    session_starts = shared.session_moments(sessions)[0]
    bars = shared.bars_built(rows, length, first_after) if length is not None else daily
    print(f"\n{'=' * 150}\n{name}: {len(starts):,} stretches for each security.")
    for group, securities in groups.items():
        apart_at_the_middle = {}
        for pattern in patterns:
            parts = {design: [] for design in designs.DESIGNS}
            for security in securities:
                of_each = of_one_security(
                    shared.arrivals_of(pattern, starts, lengths, chance), shared.arrays_of(bars, security, ("start", "end", "open", "close", "first_minute", "last_minute")),
                    shared.arrays_of(rows, security, ("at", "open", "close")), shared.arrays_of(daily, security, ("start", "end", "close")), session_starts,
                )
                for design in designs.DESIGNS:
                    parts[design].append(of_each[design])
            if pattern == BY_CHANCE:
                print(f"\n   {group}. Orders sent at a second drawn by chance: {len(together(parts[designs.THIS_BAR_S_LAST], 0)):,}.")
                print(f"      {'An order that comes inside a bar gets':52} {'-- the trade it is handed was made --':>62} {'-- its price, against what was traded as it came --':>52}")
                print(f"      {'':52} {'after it,':>10} {'cannot':>8} {'before,':>10} {'before,':>12} {'on a later':>11} {'apart at':>12} {'9 in 10':>9} {'minutes later':>15}")
                print(f"      {'':52} {'for sure':>10} {'tell':>8} {'none since':>10} {'others since':>12} {'session':>11} {'the middle':>12} {'within':>9} {'(the middle)':>15}")
                for design in designs.DESIGNS:
                    apart = np.abs(together(parts[design], 0)) * 100
                    shares = [100 * together(parts[design], place).mean() for place in (2, 3, 4, 5, 6)]
                    print(
                        f"      {SHORT[design]:52} {shares[0]:>9.2f}% {shares[1]:>7.2f}% {shares[2]:>9.2f}% {shares[3]:>11.2f}% {shares[4]:>10.2f}% {np.median(apart):>11.3f}% {np.quantile(apart, 0.9):>8.3f}% "
                        f"{np.median(together(parts[design], 1)):>15.1f}"
                    )
            for design in designs.DESIGNS:
                apart_at_the_middle[(design, pattern)] = (np.median(np.abs(together(parts[design], 0))) * 100, 100 * together(parts[design], 5).mean(), 100 * together(parts[design], 6).mean())
        print(f"\n   {group}. By when the order was sent: how far its price lies from what was traded as it came, at the middle; in brackets, the part of the orders handed a price the market had already left, and the part carried over the night.")
        print(f"      {'':52} " + " ".join(f"{pattern[:26]:>26}" for pattern in patterns if pattern != BY_CHANCE))
        for design in designs.DESIGNS:
            print(f"      {SHORT[design]:52} " + " ".join(f"{apart_at_the_middle[(design, pattern)][0]:>8.3f}% ({apart_at_the_middle[(design, pattern)][1]:>5.1f}%, {apart_at_the_middle[(design, pattern)][2]:>5.1f}%)" for pattern in patterns if pattern != BY_CHANCE))


def main():
    sessions = shared.sessions_of_the_year()
    groups = shared.three_groups(sessions)
    rows = shared.minute_rows([security for securities in groups.values() for security in securities], sessions)
    print(f"   {len(rows):,} one-minute bars of the regular session.")
    daily = shared.daily_bars(rows["security"].unique().to_list(), sessions, rows)
    chance = np.random.default_rng(shared.SEED)
    inside = (AS_IT_STARTS, TWO_SECONDS_IN, THIRTY_SECONDS_IN, AT_THE_MIDDLE, A_SECOND_BEFORE_THE_END, BY_CHANCE)
    tables = (("Five-minute bars", 5 * MINUTE, 0, inside), ("Half-hour bars", 30 * MINUTE, 0, inside), ("Hourly bars, from ten o'clock", 60 * MINUTE, 30 * MINUTE, inside), ("Daily bars, the set's own", None, 0, inside + (AFTER_THE_SESSION,)))
    only = sys.argv[1] if len(sys.argv) > 1 else None
    for name, length, first_after, patterns in tables:
        if only is None or only.lower() in name.lower():
            one_table(name, length, first_after, patterns, groups, rows, daily, sessions, chance)


if __name__ == "__main__":
    main()

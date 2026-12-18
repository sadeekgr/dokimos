# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/which_price_an_order_gets/checks_of_the_stale_price_measure.py
#
# Two checks of `a_price_the_market_had_left.py`, which found that the bar's last price (design A) gives a strategy
# that follows SPY about one hundredth of a percent an order more than the one-minute bars, on five-minute bars of the
# 20 securities that trade the least.
#   1. A control: the very same orders, each given a direction drawn by chance in place of SPY's. With nothing known,
#      no design can gain: A, B and the one-minute bars must come out the same, within their noise.
#   2. Real orders where A's price was made before the order, printed minute by minute, to see with one's own eyes
#      what each design hands the order.
import numpy as np
import polars as pl

import a_price_the_market_had_left as measure
import orders_and_bars as shared
from orders_and_bars import MINUTE, SECOND, clock

SPY = measure.SPY
LENGTH, THRESHOLD = 5 * MINUTE, 0.0005


def a_case(security, bars, minutes, spy, days, place):
    starts, ends, closes, opens = bars
    at, minute_opens, minute_closes = minutes
    order_at = starts[place] + (3 * LENGTH) // 4 + 20 * SECOND
    last = int(np.searchsorted(at, order_at, side="right")) - 1
    spy_start, _ = measure.spy_at_the_minute(spy, np.array([starts[place]]), 1)
    spy_last, _ = measure.spy_at_the_minute(spy, np.array([at[last]]), 2)
    spy_now = measure.spy_close_known_at(spy, np.array([order_at]))[0]
    day = int(np.searchsorted(days[0], starts[place], side="right")) - 1
    print(f"\n   {security.split('@')[0].split(':')[1]}: the five-minute bar from {clock(starts[place])}; the order reaches the broker at {clock(order_at)[11:]}.")
    print(f"      SPY: {spy_start[0]:.2f} as the bar starts, {spy_now:.2f} as the order comes: {100 * (spy_now / spy_start[0] - 1):+.3f}%. The strategy {'buys' if spy_now > spy_start[0] else 'sells'}.")
    print(f"      The security's last trade before the order: {minute_closes[last]:.2f}, in the minute from {clock(at[last])[11:16]}; SPY was then {spy_last[0]:.2f}. No trade after it in the bar.")
    print(f"      Its next trade: {minute_opens[last + 1]:.2f}, in the minute from {clock(at[last + 1])[11:16]}. The next bar's first price: {opens[place + 1]:.2f}. The day's close: {days[2][day]:.2f}.")
    print(f"      A hands it {closes[place]:.2f}; B hands it {opens[place + 1]:.2f}; the one-minute bars hand it {minute_opens[last + 1]:.2f}.")


def main():
    sessions = shared.sessions_of_the_year()
    groups = shared.three_groups(sessions, say=False)
    securities = groups["the 20 that trade the least"]
    rows = shared.minute_rows(securities + [SPY], sessions)
    spy = shared.arrays_of(rows, SPY, ("at", "open", "close"))
    daily = shared.daily_bars(securities, sessions, rows)
    bars = shared.bars_built(rows.filter(pl.col("security") != SPY), LENGTH, 0)
    chance = np.random.default_rng(shared.SEED)
    orders, shown = [], 0
    print("1. The control: the same orders as the strategy's, each with a direction drawn by chance.")
    for security in securities:
        its_bars = shared.arrays_of(bars, security, ("start", "end", "close", "open"))
        its_minutes = shared.arrays_of(rows, security, ("at", "open", "close"))
        its_days = shared.arrays_of(daily, security, ("start", "end", "close"))
        found = measure.within_d19(its_bars, its_minutes, spy, its_days, LENGTH, THRESHOLD)
        found[:, 0] = chance.choice(np.array([-1.0, 1.0]), size=len(found))
        orders.append(found)
    measure.third_question("the 20 that trade the least", orders, "five-minute bars, directions drawn by chance")
    print("\n2. Real orders of the strategy where A's price was made before the order: the first three of the year with SPY's move at 0.10% or more.")
    for security in securities:
        its_bars = shared.arrays_of(bars, security, ("start", "end", "close", "open"))
        starts, ends = its_bars[0], its_bars[1]
        at = shared.arrays_of(rows, security, ("at",))[0]
        order_at = starts + (3 * LENGTH) // 4 + 20 * SECOND
        spy_start, found = measure.spy_at_the_minute(spy, starts, 1)
        moved = measure.spy_close_known_at(spy, order_at) / spy_start - 1.0
        last = np.searchsorted(at, order_at, side="right") - 1
        in_its_minute = (last >= 0) & (order_at < at[np.maximum(last, 0)] + MINUTE)
        nothing_after = np.searchsorted(at, order_at, side="right") >= np.searchsorted(at, ends, side="left")
        same_day_next = np.append(starts[1:] - starts[:-1] <= 6 * 60 * MINUTE, False)
        candidates = np.flatnonzero(found & (np.abs(moved) >= 0.001) & ~in_its_minute & nothing_after & same_day_next & (last >= 0))
        if len(candidates):
            a_case(security, its_bars, shared.arrays_of(rows, security, ("at", "open", "close")), spy, shared.arrays_of(daily, security, ("start", "end", "close")), int(candidates[0]))
            shown += 1
        if shown == 3:
            break


if __name__ == "__main__":
    main()

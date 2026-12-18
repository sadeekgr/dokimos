# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/which_price_an_order_gets/a_free_look_before_the_price.py
#
# Can a strategy cheat design B? B hands an order that comes inside a bar the first price made after it: the next
# bar's first price. Between the order and that price the strategy can still act: cancel the order, or send the
# opposite order, with what it has seen in between. In real life a market order is filled the moment it reaches the
# market, and nothing sent after it can undo it. So the strategy gets a look in the simulation that it would not get.
#
# Each hour from ten to two, at 5 minutes 20 seconds into the hour, a strategy buys one unit of a security at the
# market. At 50 minutes 20 seconds it looks at SPY: where SPY has moved by 0.1% or more since the purchase, in the
# direction tested, it undoes the purchase. What it keeps it sells at the day's official close. Two ways to undo:
#   cancel   the purchase is cancelled. Under B it has not been filled yet, so it never trades. In real life it was
#            filled at 5 minutes 20, and the cancel finds nothing to cancel.
#   sell     a sale of the unit is sent. Under B and under A both orders get the same price, so they cancel out. In
#            real life the sale is filled at 50 minutes 20, at the price then.
# Real life is stood in for by the one-minute bars: an order gets the last price of the minute it comes in, or, where
# that minute had no trade, the first price of the next minute that traded.
# What is compared: for each design, how far its result for the strategy that undoes lies from real life, against how
# far its result for the same strategy that never undoes lies from real life. A difference between the two is what the
# look is worth to the strategy in the simulation and not in real life.
import numpy as np
import polars as pl

import orders_and_bars as shared
from orders_and_bars import HOUR, MINUTE, SECOND

SPY = "US:SPY@2021-01-04"
THRESHOLD = 0.001


def minute_fill(at, opens, closes, moments):
    last = np.searchsorted(at, moments, side="right") - 1
    in_its_minute = (last >= 0) & (moments < at[np.maximum(last, 0)] + MINUTE)
    after = np.minimum(last + 1, len(at) - 1)
    return np.where(in_its_minute, closes[np.maximum(last, 0)], opens[after])


def spy_known_at(spy, moments):
    at, closes = spy[0], spy[2]
    return closes[np.maximum(np.searchsorted(at + MINUTE, moments, side="right") - 1, 0)]


def orders_of_one_security(hours, minutes, spy, days):
    starts, opens, closes = hours
    at, minute_opens, minute_closes = minutes
    day_starts, day_ends, day_closes = days
    following = np.minimum(np.arange(1, len(starts) + 1), len(starts) - 1)
    day = np.maximum(np.searchsorted(day_starts, starts, side="right") - 1, 0)
    usable = (np.arange(len(starts)) + 1 < len(starts)) & (starts[following] == starts + HOUR) & (starts[following] + HOUR <= day_ends[day])
    bought_at, looked_at = starts + 5 * MINUTE + 20 * SECOND, starts + 50 * MINUTE + 20 * SECOND
    moved = spy_known_at(spy, looked_at) / spy_known_at(spy, bought_at) - 1.0
    real_buy, real_sell = minute_fill(at, minute_opens, minute_closes, bought_at), minute_fill(at, minute_opens, minute_closes, looked_at)
    columns = (moved, closes, opens[following], real_buy, real_sell, day_closes[day])
    return np.column_stack(columns)[usable]


def one_table(name, rows):
    moved, a_price, b_price, real_buy, real_sell, close = rows.T
    print(f"\n   {name}: {len(rows):,} purchases. In hundredths of a percent a purchase; the look's worth is the second difference less the first.")
    for direction_name, undone in (("undo where SPY rose 0.1% or more", moved >= THRESHOLD), ("undo where SPY fell 0.1% or more", moved <= -THRESHOLD)):
        print(f"      {direction_name}: {100 * undone.mean():.1f}% of the purchases undone")
        real_kept = 10_000 * (close / real_buy - 1.0)
        real_sold = np.where(undone, 10_000 * (real_sell / real_buy - 1.0), real_kept)
        for design, price in (("A, the bar's last price", a_price), ("B, the next bar's first price", b_price)):
            never = 10_000 * (close / price - 1.0)
            looked = np.where(undone, 0.0, never)
            for way, real in (("cancel", real_kept), ("sell", real_sold)):
                if design.startswith("A") and way == "cancel":
                    continue
                apart_never = never - real_kept
                apart_looked = looked - real
                worth = apart_looked - apart_never
                print(
                    f"         {design:30} undone by {way:6}: never undoing, {apart_never.mean():+7.2f} from real life;  undoing, {apart_looked.mean():+7.2f};  "
                    f"the look is worth {worth.mean():+7.2f} (±{worth.std(ddof=1) / np.sqrt(len(worth)):.2f})"
                )
        print("         (A's cancel is void: the bar the order came in had started, and it keeps what it does.)")


def main():
    sessions = shared.sessions_of_the_year()
    groups = shared.three_groups(sessions, say=False)
    for group in ("the 20 that trade the most", "the 20 that trade the least"):
        securities = groups[group]
        rows = shared.minute_rows(securities + [SPY], sessions)
        spy = shared.arrays_of(rows, SPY, ("at", "open", "close"))
        hourly = shared.bars_built(rows.filter(pl.col("security") != SPY), HOUR, 30 * MINUTE)
        daily = shared.daily_bars(securities, sessions, rows)
        orders = []
        for security in securities:
            orders.append(orders_of_one_security(
                shared.arrays_of(hourly, security, ("start", "open", "close")), shared.arrays_of(rows, security, ("at", "open", "close")), spy,
                shared.arrays_of(daily, security, ("start", "end", "close")),
            ))
        one_table(f"{group}, 2023, hourly bars", np.concatenate(orders))


if __name__ == "__main__":
    main()

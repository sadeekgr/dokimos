# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/which_price_an_order_gets/a_price_the_market_had_left.py
#
# Design A hands an order that comes inside a bar the bar's last price. Where the security did not trade again between
# the order and the bar's end, that price is a trade made before the order: the last price there was. Two questions.
#
# 1. While a security does not trade, does its price stay where its last trade was?
#    A trade is made when a buyer and a seller meet. Between two trades nobody has met, but those who wait to buy and
#    to sell move their prices as the market moves. If they do, the next trade after a silence is moved by the market's
#    move during the silence, the part before the order included: the last trade was then no longer on offer when the
#    order came. For every silence of a security inside a session (one minute or more with no trade), an order is put at
#    a second drawn by chance inside it, and the market's move (SPY) is measured in two parts: from the last trade to the
#    order, and from the order to the next trade. Then:
#        the security's next trade against its last  =  a  +  b * (SPY before the order)  +  c * (SPY after the order)
#    b near nought: the price stayed where the last trade was until the order came; A's price was still there.
#    b near c: the price followed the market all through the silence; A's price was gone by the time the order came.
#
# 2. What can a strategy do with it? Orders at 45 minutes and 20 seconds into each hour from ten to three, filled on
#    hourly bars, each closed at the day's official close: the exit is the same under every design, so only the entry
#    differs. Two strategies:
#      reads the minutes   it reads the one-minute bars of the security and of SPY. Where the security has not traded
#                          for three minutes or more, and SPY has moved 0.1% or more since that last trade, it buys if
#                          SPY rose and sells if SPY fell. It reads finer bars than its orders fill on.
#      reads the hours     it reads SPY's one-minute bars and the security's hourly bars only. Where SPY has moved
#                          0.15% or more since the hour started, it buys if SPY rose and sells if SPY fell.
#    The entry under each design: A, the hourly bar's last price; B, the next hourly bar's first price; and on the
#    one-minute bars themselves, the last price of the minute the order came in, or where that minute had no trade, the
#    first price of the next minute that traded.
import numpy as np
import polars as pl

import orders_and_bars as shared
from orders_and_bars import HOUR, MINUTE, SECOND

SPY = "US:SPY@2021-01-04"


def least_squares(y, columns):
    x = np.column_stack([np.ones(len(y))] + columns)
    coefficients, _, _, _ = np.linalg.lstsq(x, y, rcond=None)
    rest = y - x @ coefficients
    spread = rest @ rest / (len(y) - x.shape[1])
    errors = np.sqrt(np.diag(spread * np.linalg.inv(x.T @ x)))
    return coefficients, errors


def spy_close_known_at(spy, moments):
    at, closes = spy[0], spy[2]
    place = np.searchsorted(at + MINUTE, moments, side="right") - 1
    return closes[np.maximum(place, 0)]


def spy_at_the_minute(spy, minutes, column):
    at = spy[0]
    place = np.minimum(np.searchsorted(at, minutes), len(at) - 1)
    return spy[column][place], at[place] == minutes


# Every silence of one security inside a session, with an order at a second drawn by chance inside it.
def silences(minutes, spy, chance):
    at, opens, closes, session_to = minutes
    gap = np.flatnonzero((at[1:] - at[:-1] >= 2 * MINUTE) & (at[1:] < session_to[:-1]))
    first_empty, next_trade = at[gap] + MINUTE, at[gap + 1]
    order_at = first_empty + (chance.random(len(gap)) * ((next_trade - first_empty) // SECOND)).astype(np.int64) * SECOND
    spy_at_last, found_last = spy_at_the_minute(spy, at[gap], 2)
    spy_at_order = spy_close_known_at(spy, order_at)
    spy_at_next, found_next = spy_at_the_minute(spy, next_trade, 1)
    usable = found_last & found_next & (order_at > first_empty)
    moved = opens[gap + 1] / closes[gap] - 1.0
    return moved[usable], (spy_at_order / spy_at_last - 1.0)[usable], (spy_at_next / spy_at_order - 1.0)[usable], ((order_at - first_empty) / MINUTE)[usable]


def first_question(group, parts):
    moved, before, after, silent_for = (np.concatenate([part[place] for part in parts]) for place in range(4))
    coefficients, errors = least_squares(moved, [before, after])
    print(f"\n   {group}: {len(moved):,} silences inside a session.")
    print(f"      next trade against last = {coefficients[0] * 10_000:+.2f} hundredths of a percent  +  {coefficients[1]:.3f} (±{errors[1]:.3f}) x SPY before the order  +  {coefficients[2]:.3f} (±{errors[2]:.3f}) x SPY after the order")
    print("      By SPY's move from the security's last trade to the order: how far the next trade lies from the last, on average, in hundredths of a percent")
    for low, high in ((-1.0, -0.002), (-0.002, -0.0005), (-0.0005, 0.0005), (0.0005, 0.002), (0.002, 1.0)):
        chosen = (before >= low) & (before < high)
        if chosen.sum() > 30:
            print(f"         SPY {100 * max(low, -0.01):+.2f}% to {100 * min(high, 0.01):+.2f}%: {chosen.sum():>8,} silences; SPY moved {10_000 * before[chosen].mean():+7.2f} before the order; the security's next trade {10_000 * moved[chosen].mean():+7.2f} (±{10_000 * moved[chosen].std(ddof=1) / np.sqrt(chosen.sum()):.2f}) from its last")


# The orders of one security on one day: under each strategy, the direction and the entry under each design.
def orders_of_one_security(minutes, hours, spy, days, chance):
    at, opens, closes, session_to = minutes
    starts, ends, hour_opens, hour_closes = hours
    day_starts, day_ends, day_closes = days
    by_strategy = {"reads the minutes": [], "reads the hours": []}
    for day in range(len(day_starts)):
        for hour in range(5):
            start = day_starts[day] + 30 * MINUTE + hour * HOUR
            here = int(np.searchsorted(starts, start))
            if here + 1 >= len(starts) or starts[here] != start or starts[here + 1] != start + HOUR:
                continue
            order_at = start + 45 * MINUTE + 20 * SECOND
            last = int(np.searchsorted(at, order_at, side="right")) - 1
            if last < 0 or last + 1 >= len(at) or at[last + 1] >= day_ends[day]:
                continue
            in_its_minute = order_at < at[last] + MINUTE
            on_the_minutes = closes[last] if in_its_minute else opens[last + 1]
            entries = (hour_closes[here], hour_opens[here + 1], on_the_minutes)
            exit_price = day_closes[day]
            silent_for = (order_at - (at[last] + MINUTE)) / MINUTE
            spy_now = spy_close_known_at(spy, np.array([order_at]))[0]
            spy_then, _ = spy_at_the_minute(spy, np.array([at[last]]), 2)
            since_its_trade = spy_now / spy_then[0] - 1.0
            if not in_its_minute and silent_for >= 3 and abs(since_its_trade) >= 0.001:
                by_strategy["reads the minutes"].append((np.sign(since_its_trade), *entries, exit_price, hour_closes[here] == closes[last]))
            spy_at_start, _ = spy_at_the_minute(spy, np.array([start]), 1)
            since_the_hour = spy_now / spy_at_start[0] - 1.0
            if abs(since_the_hour) >= 0.0015:
                by_strategy["reads the hours"].append((np.sign(since_the_hour), *entries, exit_price, hour_closes[here] == closes[last] and not in_its_minute))
    return by_strategy


def second_question(group, by_strategy):
    for strategy, rows in by_strategy.items():
        rows = np.array(rows, dtype=np.float64)
        if len(rows) < 30:
            print(f"      {strategy}: {len(rows)} orders, too few")
            continue
        direction, exit_price, stale = rows[:, 0], rows[:, 4], rows[:, 5] == 1.0
        print(f"      {strategy}: {len(rows):,} orders; for {100 * stale.mean():.1f}% of them design A's price is the last trade before the order, made before it. What an order earns to the day's close, in hundredths of a percent:")
        for name, place in (("A, the hourly bar's last price", 1), ("B, the next hourly bar's first price", 2), ("on the one-minute bars", 3)):
            earned = 10_000 * direction * (exit_price / rows[:, place] - 1.0)
            print(f"         {name:42} {earned.mean():>+8.2f} (±{earned.std(ddof=1) / np.sqrt(len(earned)):.2f}) on all;  {earned[stale].mean():>+8.2f} where A's price was made before the order;  {earned[~stale].mean():>+8.2f} elsewhere")


# 3. Within PLAN D19 (a strategy reads no security finer than its orders on it are filled on), on bars of every length:
# the strategy reads SPY's one-minute bars and the security's own bars only. Three quarters into each bar but the
# session's last, where SPY has moved by the threshold or more since the bar started, it buys if SPY rose and sells if
# SPY fell, and closes at the day's official close. Vectorised over all bars of a security.
def within_d19(bars, minutes, spy, days, length, threshold):
    starts, ends, closes, opens = bars
    at, minute_opens, minute_closes = minutes
    day_starts, day_ends, day_closes = days
    order_at = starts + (3 * length) // 4 + 20 * SECOND
    following = np.arange(1, len(starts) + 1)
    has_next = following < len(starts)
    following = np.minimum(following, len(starts) - 1)
    day = np.maximum(np.searchsorted(day_starts, starts, side="right") - 1, 0)
    same_day = has_next & (starts[following] < day_ends[day])
    spy_at_start, found = spy_at_the_minute(spy, starts, 1)
    spy_now = spy_close_known_at(spy, order_at)
    moved = spy_now / spy_at_start - 1.0
    chosen = same_day & found & (np.abs(moved) >= threshold)
    last = np.searchsorted(at, order_at, side="right") - 1
    in_its_minute = (last >= 0) & (order_at < at[np.maximum(last, 0)] + MINUTE)
    after = np.minimum(last + 1, len(at) - 1)
    on_the_minutes = np.where(in_its_minute, minute_closes[np.maximum(last, 0)], minute_opens[after])
    traded_after_the_order = np.searchsorted(at, order_at, side="right") < np.searchsorted(at, ends, side="left")
    stale = ~traded_after_the_order & ~in_its_minute
    direction = np.sign(moved)
    exit_price = day_closes[day]
    rows = np.column_stack([direction, closes, opens[following], on_the_minutes, exit_price, stale.astype(np.float64)])
    return rows[chosen]


def third_question(group, rows, length_name):
    rows = np.concatenate(rows)
    direction, exit_price, stale = rows[:, 0], rows[:, 4], rows[:, 5] == 1.0
    print(f"      {length_name}: {len(rows):,} orders; for {100 * stale.mean():.1f}% of them design A's price was made before the order. What an order earns to the day's close, in hundredths of a percent:")
    for name, place in (("A, the bar's last price", 1), ("B, the next bar's first price", 2), ("on the one-minute bars", 3)):
        earned = 10_000 * direction * (exit_price / rows[:, place] - 1.0)
        error = earned.std(ddof=1) / np.sqrt(len(earned))
        stale_error = earned[stale].std(ddof=1) / np.sqrt(max(stale.sum(), 2))
        print(f"         {name:34} {earned.mean():>+8.2f} (±{error:.2f}) on all;  {earned[stale].mean():>+8.2f} (±{stale_error:.2f}) where A's price was made before the order")


def main():
    sessions = shared.sessions_of_the_year()
    groups = shared.three_groups(sessions, say=False)
    chance = np.random.default_rng(shared.SEED)
    within = (("five-minute bars", 5 * MINUTE, 0, 0.0005), ("half-hour bars", 30 * MINUTE, 0, 0.001), ("hourly bars", HOUR, 30 * MINUTE, 0.0015))
    for group in ("the 20 that trade the least",):
        securities = groups[group]
        rows = shared.minute_rows(securities + [SPY], sessions)
        spy = shared.arrays_of(rows, SPY, ("at", "open", "close"))
        daily = shared.daily_bars(securities, sessions, rows)
        print(f"\n{'=' * 140}\n{group}, 2023: a strategy within D19, which reads SPY's minutes and the security's own bars")
        for length_name, length, first_after, threshold in within:
            bars = shared.bars_built(rows.filter(pl.col("security") != SPY), length, first_after)
            orders = []
            for security in securities:
                orders.append(within_d19(
                    shared.arrays_of(bars, security, ("start", "end", "close", "open")), shared.arrays_of(rows, security, ("at", "open", "close")), spy,
                    shared.arrays_of(daily, security, ("start", "end", "close")), length, threshold,
                ))
            third_question(group, orders, length_name)
    for group in ("the 20 that trade the least", "20 from the middle"):
        securities = groups[group]
        rows = shared.minute_rows(securities + [SPY], sessions)
        spy = shared.arrays_of(rows, SPY, ("at", "open", "close"))
        hourly = shared.bars_built(rows.filter(pl.col("security") != SPY), HOUR, 30 * MINUTE)
        daily = shared.daily_bars(securities, sessions, rows)
        silent, by_strategy = [], {"reads the minutes": [], "reads the hours": []}
        for security in securities:
            minutes = shared.arrays_of(rows, security, ("at", "open", "close", "session_to"))
            silent.append(silences(minutes, spy, chance))
            days = shared.arrays_of(daily, security, ("start", "end", "close"))
            of_it = orders_of_one_security(minutes, shared.arrays_of(hourly, security, ("start", "end", "open", "close")), spy, days, chance)
            for strategy in by_strategy:
                by_strategy[strategy].extend(of_it[strategy])
        print(f"\n{'=' * 140}\n{group}, 2023")
        first_question(group, silent)
        print("\n   What a strategy gets from it, its orders filled on hourly bars:")
        second_question(group, by_strategy)


if __name__ == "__main__":
    main()

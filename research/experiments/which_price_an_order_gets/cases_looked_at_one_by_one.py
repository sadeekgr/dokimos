# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/which_price_an_order_gets/cases_looked_at_one_by_one.py
#
# Counting how often two designs differ says nothing about which is right. So here real orders are looked at one by
# one, on hourly bars, with the one-minute bars around them printed: what was traded as the order came, what each
# design hands the order, and in which minute that price was made. One case for each kind of situation in which the
# designs part. The first case of its kind in the year is taken, for the security that trades the most and for the one
# that trades the least: none is picked by its result.
import numpy as np
import polars as pl

import designs
import limit_and_stop_orders_under_each_rule as limits
import orders_and_bars as shared
from orders_and_bars import HOUR, MINUTE, SECOND, clock

SHOWN = (
    designs.THIS_BAR_S_LAST, designs.NEXT_BAR_S_FIRST, designs.NEXT_FIRST_OR_THE_CLOSE, designs.NEVER_A_FIRST, designs.GRACE_1_MINUTE, designs.GRACE_10_MINUTES, designs.GRACE_HALF,
    designs.UNTIL_KNOWN_NOTHING_FINER, designs.UNTIL_KNOWN_BY_THE_MINUTES,
)


def minutes_shown(minutes, first, last):
    at, opens, highs, lows, closes, trades = minutes
    expected = first
    for place in np.flatnonzero((at >= first) & (at <= last)):
        if at[place] > expected:
            print(f"         {clock(expected, False)} to {clock(at[place], False)}   no trade")
        print(f"         {clock(at[place], False)}   first {opens[place]:>9.2f}   highest {highs[place]:>9.2f}   lowest {lows[place]:>9.2f}   last {closes[place]:>9.2f}   trades {int(trades[place]):>6,}")
        expected = at[place] + MINUTE
    if expected <= last:
        print(f"         {clock(expected, False)} to {clock(last + MINUTE, False)}   no trade")


def one_case(title, security, order_at, bars, minutes, daily, shown_from, shown_to):
    starts, ends, opens, closes, first_minutes, last_minutes = bars
    at, minute_opens = minutes[0], minutes[1]
    arrivals = np.array([order_at], dtype=np.int64)
    inside, as_it_starts, here, there, _ = designs.placed_in_the_bars(arrivals, starts, ends)
    day = max(int(np.searchsorted(daily[0], order_at, side="right")) - 1, 0)
    closes_of_the_day = (np.array([daily[2][day]]), np.array([daily[1][day]]), np.array([order_at < daily[1][day]]))
    minute = int(np.searchsorted(at, order_at, side="right")) - 1
    in_a_minute = minute >= 0 and order_at < at[minute] + MINUTE
    traded_then = (minute_opens[minute] if order_at == at[minute] else minutes[4][minute]) if in_a_minute else minute_opens[minute + 1]
    bar = int(here[0]) if inside[0] else int(there[0])
    print(f"\n{title}")
    print(f"   {security.split('@')[0].split(':')[1]}. The order reaches the broker at {clock(order_at)}. The hourly bar {'it comes in' if inside[0] else 'that follows'}: from {clock(starts[bar], False)}, first {opens[bar]:.2f}, last {closes[bar]:.2f}; its first trade is in the minute from {clock(first_minutes[bar], False)}, its last in the minute from {clock(last_minutes[bar], False)}.")
    print("      The one-minute bars:")
    for first, last in zip(shown_from, shown_to):
        minutes_shown(minutes, first, last)
    where = f"the last price of the minute from {clock(at[minute], False)}" if in_a_minute and order_at != at[minute] else (f"the first price of the minute from {clock(at[minute], False)}" if in_a_minute else f"no trade in its minute; the next trade is in the minute from {clock(at[minute + 1], False)}")
    print(f"      What was traded as the order came: {traded_then:.2f} ({where}).")
    for design in SHOWN:
        price, made_in = designs.handed(design, arrivals, inside, as_it_starts, here, there, bars, closes_of_the_day)
        when = (made_in[0] - order_at) / MINUTE
        timing = "after the order" if made_in[0] >= order_at else ("in the order's own minute" if order_at < made_in[0] + MINUTE else "BEFORE the order")
        print(f"      {design:78} {price[0]:>9.2f}   made in the minute from {clock(made_in[0])[5:16]}, {abs(when):>7.1f} minutes {timing:26} {100 * (price[0] / traded_then - 1):>+7.3f}% from what was traded")


def first_bar_where(condition):
    places = np.flatnonzero(condition)
    return int(places[0]) if len(places) else None


def main():
    sessions = shared.sessions_of_the_year()
    groups = shared.three_groups(sessions, say=False)
    busy = groups["the 20 that trade the most"][0]
    rows = shared.minute_rows([busy] + groups["the 20 that trade the least"], sessions)
    thin = rows.filter(pl.col("security") != busy).group_by("security").len().sort("len", "security")["security"][0]
    rows = rows.filter(pl.col("security").is_in([busy, thin]))
    hourly = shared.bars_built(rows, HOUR, 30 * MINUTE)
    daily = shared.daily_bars([busy, thin], sessions, rows)
    of = {}
    for security in (busy, thin):
        of[security] = (
            shared.arrays_of(hourly, security, ("start", "end", "open", "close", "first_minute", "last_minute")), shared.arrays_of(rows, security, ("at", "open", "high", "low", "close", "trades")),
            shared.arrays_of(daily, security, ("start", "end", "close")),
        )
    session_ends = set(shared.session_moments(sessions)[1].tolist())

    bars, minutes, days = of[thin]
    starts, ends, opens, closes, first_minutes, last_minutes = bars
    place = first_bar_where(first_minutes - starts >= 5 * MINUTE)
    one_case("Case 1. An order reaches the broker the moment a bar starts, and the bar's first trade comes minutes later.", thin, starts[place], bars, minutes, days, [starts[place] - 5 * MINUTE], [first_minutes[place] + MINUTE])
    print(f"      Today's product writes this fill at {clock(starts[place])}, the bar's start: {int((first_minutes[place] - starts[place]) // MINUTE)} minutes before the minute its trade was made in started. Counted from when the price is known, it is written at {clock(first_minutes[place] + MINUTE)} where the one-minute bars say so, and at {clock(ends[place])} where nothing finer than the hour is stated.")

    place = first_bar_where((last_minutes <= ends - 15 * MINUTE) & (np.append(starts[1:], 0) == ends))
    one_case("Case 2. An order comes inside a bar after the bar's last trade.", thin, last_minutes[place] + 5 * MINUTE + 20 * SECOND, bars, minutes, days, [last_minutes[place] - 2 * MINUTE], [first_minutes[place + 1] + MINUTE])

    bars, minutes, days = of[busy]
    starts, ends, opens, closes, first_minutes, last_minutes = bars
    at, minute_closes = minutes[0], minutes[4]
    one_case("Case 3. An order comes two seconds after a bar starts.", busy, starts[1] + 2 * SECOND, bars, minutes, days, [starts[1] - MINUTE, ends[1] - 2 * MINUTE], [starts[1] + 2 * MINUTE, ends[1] + MINUTE])

    twenty_in = minute_closes[np.minimum(np.searchsorted(at, starts + 19 * MINUTE), len(at) - 1)]
    place = first_bar_where((np.abs(twenty_in / opens - 1.0) >= 0.004) & (np.append(starts[1:], 0) == ends))
    one_case("Case 4. An order comes twenty minutes into a bar that has moved since it started, and goes on trading.", busy, starts[place] + 20 * MINUTE + 17 * SECOND, bars, minutes, days, [starts[place], starts[place] + 18 * MINUTE, ends[place] - 2 * MINUTE], [starts[place] + MINUTE, starts[place] + 21 * MINUTE, ends[place] + MINUTE])

    place = first_bar_where(np.isin(ends, list(session_ends)) & (np.arange(len(starts)) > place))
    one_case("Case 5. An order comes inside the last bar of a session.", busy, starts[place] + 30 * MINUTE, bars, minutes, days, [starts[place] + 29 * MINUTE, ends[place] - 2 * MINUTE, starts[place + 1]], [starts[place] + 31 * MINUTE, ends[place] - MINUTE, starts[place + 1] + MINUTE])
    day = int(np.searchsorted(days[0], starts[place], side="right")) - 1
    print(f"      The day's official close: {days[2][day]:.2f}.")
    a_limit_after_the_low(busy, shared.arrays_of(hourly, busy, ("start", "end", "open", "high", "low", "close", "first_minute")), minutes)


# Case 6: a purchase with a limit comes inside a bar, after the bar's lowest price. The first bar is taken in which the
# price had been below the limit before the order came, and never went back there in the rest of the bar.
def a_limit_after_the_low(security, bars, minutes):
    starts, ends, opens, highs, lows, closes, first_minutes = bars
    at, minute_opens, minute_highs, minute_lows, minute_closes, trades = minutes
    for place in range(len(starts)):
        first, last = int(np.searchsorted(at, starts[place])), int(np.searchsorted(at, ends[place])) - 1
        for minute in range(first + 30, last - 2):
            level = round(minute_closes[minute - 1] * 0.998, 2)
            reached = level - limits.PENETRATION
            if minute_lows[first:minute].min() <= reached and minute_lows[minute:last + 1].min() > reached and closes[place] > reached:
                order_at = at[minute] + 30 * SECOND
                print("\nCase 6. A purchase with a limit comes inside a bar, after the bar's lowest price.")
                print(f"   {security.split('@')[0].split(':')[1]}. The order reaches the broker at {clock(order_at)}: buy with a limit at {level:.2f}, 0.2% under the last price known ({minute_closes[minute - 1]:.2f}).")
                print(f"      The hourly bar it comes in: from {clock(starts[place], False)}, first {opens[place]:.2f}, highest {highs[place]:.2f}, lowest {lows[place]:.2f}, last {closes[place]:.2f}.")
                low_at = first + int(np.argmin(minute_lows[first:minute]))
                print(f"      Its lowest price, {minute_lows[low_at]:.2f}, was made in the minute from {clock(at[low_at], False)}, {int((order_at - at[low_at]) // MINUTE)} minutes before the order came. From the order's minute to the bar's end the lowest price is {minute_lows[minute:last + 1].min():.2f}: the limit is never reached again.")
                filled_in, price = limits.first_fill(limits.LIMIT, level, minute_opens, minute_highs, minute_lows, minute_closes, minute, last, limits.ITS_LAST_PRICE_ONLY)
                print(f"      On the one-minute bars, in what is left of the hour: {'filled at ' + format(price, '.2f') if filled_in >= 0 else 'not filled'}.")
                for rule in limits.RULES:
                    of_the_first = limits.of_its_first_bar(rule, order_at - starts[place], order_at < first_minutes[place] + MINUTE)
                    filled_in, price = limits.first_fill(limits.LIMIT, level, opens, highs, lows, closes, place, place, of_the_first)
                    print(f"      {rule:88} {'FILLED at ' + format(price, '.2f') + ', by a price made before the order came' if filled_in >= 0 else 'not filled in this bar'}")
                return


if __name__ == "__main__":
    main()

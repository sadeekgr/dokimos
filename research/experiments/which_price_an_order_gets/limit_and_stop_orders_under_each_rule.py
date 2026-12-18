# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/which_price_an_order_gets/limit_and_stop_orders_under_each_rule.py
#
# The same question as `what_each_design_hands_an_order.py`, for an order that waits for a level: a purchase with a limit
# below the price, and a purchase with a stop above it. The order reaches the broker inside a bar. What may that bar
# give it? Six rules are put to the same orders, on half-hour bars, hourly bars and the set's daily bars.
#
# The measure is the same order filled on the one-minute bars: there the minute the order comes in gives it its last
# price only, and every later minute all of itself. For each rule: how many orders it fills; how many of those the
# one-minute bars do not fill at all; how many fills of the one-minute bars it misses; what it paid against them; and
# what the orders earned, each filled one valued at the last price of the time it was valid for.
#
# A level is set from the last trade before the order came, which a strategy that reads the one-minute bars knows. An
# order on bars inside a session is valid until its session ends; one on daily bars, for three more sessions.
import sys

import numpy as np

import orders_and_bars as shared
from orders_and_bars import BY_CHANCE, MINUTE, TWO_SECONDS_IN

PENETRATION = 0.01
ALL_OF_IT, ITS_LAST_PRICE_ONLY, NOTHING_OF_IT = 0, 1, 2
BUILT = "the bar it comes in gives its last price only (built)"
NEXT_BAR = "the bar it comes in gives nothing"
ONE_MINUTE = "all of the bar up to 1 minute in, then its last price only"
TEN_MINUTES = "all of the bar up to 10 minutes in, then its last price only"
UNTIL_KNOWN = "all of the bar until the minute of its first trade has ended, then its last price only"
WHOLE_BAR = "all of the bar it comes in, whenever it comes"
RULES = (BUILT, NEXT_BAR, ONE_MINUTE, TEN_MINUTES, UNTIL_KNOWN, WHOLE_BAR)
LIMIT, STOP = "a purchase with a limit below the price", "a purchase with a stop above the price"


# The first bar from `first` to `last` that fills a purchase, and the price it gets there. `of_the_first` says what
# the first of them may give.
def first_fill(kind, level, opens, highs, lows, closes, first, last, of_the_first):
    if first > last:
        return -1, np.nan
    reached = level - PENETRATION if kind == LIMIT else level
    if of_the_first == ITS_LAST_PRICE_ONLY:
        if (closes[first] <= reached) if kind == LIMIT else (closes[first] >= reached):
            return first, closes[first]
    elif of_the_first == ALL_OF_IT:
        if kind == LIMIT:
            if opens[first] <= reached:
                return first, opens[first]
            if lows[first] <= reached:
                return first, level
        else:
            if opens[first] >= reached:
                return first, opens[first]
            if highs[first] >= reached:
                return first, level
    if first + 1 > last:
        return -1, np.nan
    came = lows[first + 1:last + 1] <= reached if kind == LIMIT else highs[first + 1:last + 1] >= reached
    if not came.any():
        return -1, np.nan
    place = first + 1 + int(np.argmax(came))
    beyond = opens[place] <= reached if kind == LIMIT else opens[place] >= reached
    return place, opens[place] if beyond else level


def of_its_first_bar(rule, into_the_bar, before_its_first_trade_is_known):
    if rule == BUILT:
        return ITS_LAST_PRICE_ONLY
    if rule == NEXT_BAR:
        return NOTHING_OF_IT
    if rule == ONE_MINUTE:
        return ALL_OF_IT if into_the_bar <= MINUTE else ITS_LAST_PRICE_ONLY
    if rule == TEN_MINUTES:
        return ALL_OF_IT if into_the_bar <= 10 * MINUTE else ITS_LAST_PRICE_ONLY
    if rule == UNTIL_KNOWN:
        return ALL_OF_IT if before_its_first_trade_is_known else ITS_LAST_PRICE_ONLY
    return ALL_OF_IT


def stretches_with_their_sessions(sessions, length, first_after, valid_for):
    opens, closes = sessions["session_start"].dt.epoch("ns").to_list(), sessions["session_end"].dt.epoch("ns").to_list()
    starts, lengths, valid_until = [], [], []
    for place in range(len(opens) - valid_for):
        if length is None:
            starts.append(opens[place])
            lengths.append(closes[place] - opens[place])
            valid_until.append(closes[place + valid_for])
            continue
        start = opens[place] + first_after
        while start + length <= closes[place]:
            starts.append(start)
            lengths.append(length)
            valid_until.append(closes[place + valid_for])
            start += length
    return np.array(starts, dtype=np.int64), np.array(lengths, dtype=np.int64), np.array(valid_until, dtype=np.int64)


# The orders of one security, for one kind and one distance: what the one-minute bars give each, and what each rule does.
def of_one_security(kind, distance, arrivals, valid_until, bars, minutes):
    starts, ends, opens, highs, lows, closes, first_minutes = bars
    at, minute_opens, minute_highs, minute_lows, minute_closes = minutes
    place = np.searchsorted(starts, arrivals, side="right") - 1
    here = np.maximum(place, 0)
    inside = (place >= 0) & (arrivals < ends[here])
    following = np.where(inside, place + 1, np.searchsorted(starts, arrivals, side="left"))
    last_bar = np.searchsorted(starts, valid_until, side="left") - 1
    minute = np.searchsorted(at, arrivals, side="right") - 1
    this = np.maximum(minute, 0)
    in_a_minute = (minute >= 0) & (arrivals < at[this] + MINUTE)
    last_minute = np.searchsorted(at, valid_until, side="left") - 1
    ended = np.searchsorted(at + MINUTE, arrivals, side="right") - 1
    counted = np.flatnonzero((ended >= 0) & (last_minute > minute) & (last_bar >= 0))
    by_the_minutes = np.full((len(counted), 2), np.nan)
    by_each_rule = {rule: np.full((len(counted), 2), np.nan) for rule in RULES}
    for row, order in enumerate(counted):
        arrival, reference = arrivals[order], minute_closes[ended[order]]
        level = round(reference * (1.0 - distance if kind == LIMIT else 1.0 + distance), 2)
        mark = minute_closes[last_minute[order]]
        if in_a_minute[order]:
            first, of_the_first = minute[order], ALL_OF_IT if arrival == at[minute[order]] else ITS_LAST_PRICE_ONLY
        else:
            first, of_the_first = minute[order] + 1, ALL_OF_IT
        filled_in, price = first_fill(kind, level, minute_opens, minute_highs, minute_lows, minute_closes, first, last_minute[order], of_the_first)
        if filled_in >= 0:
            by_the_minutes[row] = (price, mark / price - 1.0)
        for rule in RULES:
            if not inside[order]:
                first, of_the_first = following[order], ALL_OF_IT
            elif arrival == starts[place[order]]:
                first, of_the_first = place[order], ALL_OF_IT
            else:
                first = place[order]
                of_the_first = of_its_first_bar(rule, arrival - starts[first], arrival < first_minutes[first] + MINUTE)
            filled_in, price = first_fill(kind, level, opens, highs, lows, closes, first, last_bar[order], of_the_first)
            if filled_in >= 0:
                by_each_rule[rule][row] = (price, mark / price - 1.0)
    return by_the_minutes, by_each_rule


def one_table(kind, distance, pattern, group, securities, starts, lengths, valid_until, bars, rows, chance):
    of_the_minutes, of_each_rule = [], {rule: [] for rule in RULES}
    for security in securities:
        arrivals = shared.arrivals_of(pattern, starts, lengths, chance)
        by_the_minutes, by_each_rule = of_one_security(
            kind, distance, arrivals, valid_until, shared.arrays_of(bars, security, ("start", "end", "open", "high", "low", "close", "first_minute")), shared.arrays_of(rows, security, ("at", "open", "high", "low", "close")),
        )
        of_the_minutes.append(by_the_minutes)
        for rule in RULES:
            of_each_rule[rule].append(by_each_rule[rule])
    fine = np.concatenate(of_the_minutes)
    fine_filled, fine_gain = ~np.isnan(fine[:, 0]), np.nan_to_num(fine[:, 1])
    print(f"      {kind}, {100 * distance:.2f}% away, sent {pattern}; {group}: {len(fine):,} orders. The one-minute bars fill {100 * fine_filled.mean():.1f}%; an order earns {10_000 * fine_gain.mean():+.2f} hundredths of a percent.")
    for rule in RULES:
        coarse = np.concatenate(of_each_rule[rule])
        filled, gain = ~np.isnan(coarse[:, 0]), np.nan_to_num(coarse[:, 1])
        both = filled & fine_filled
        paid = 10_000 * (coarse[both, 0] / fine[both, 0] - 1.0).mean() if both.any() else 0.0
        more = 10_000 * (gain - fine_gain)
        print(
            f"         {rule:88} fills {100 * filled.mean():>5.1f}%; not filled by the minutes {100 * (filled & ~fine_filled).sum() / max(1, filled.sum()):>5.1f}% of them; misses {100 * (fine_filled & ~filled).sum() / max(1, fine_filled.sum()):>5.1f}% of the minutes' fills; "
            f"paid {paid:>+6.2f}; an order earns {10_000 * gain.mean():>+7.2f}, which is {more.mean():>+6.2f} ±{more.std(ddof=1) / np.sqrt(len(more)):.2f} against the minutes"
        )


def main():
    sessions = shared.sessions_of_the_year()
    groups = shared.three_groups(sessions)
    rows = shared.minute_rows([security for securities in groups.values() for security in securities], sessions)
    daily = shared.daily_bars(rows["security"].unique().to_list(), sessions, rows)
    chance = np.random.default_rng(shared.SEED)
    lengths = (("Half-hour bars", 30 * MINUTE, 0, 0, (0.0005, 0.002)), ("Hourly bars, from ten o'clock", 60 * MINUTE, 30 * MINUTE, 0, (0.0005, 0.002)), ("Daily bars, the set's own", None, 0, 3, (0.003, 0.01)))
    only = sys.argv[1] if len(sys.argv) > 1 else None
    for name, length, first_after, valid_for, distances in lengths:
        if only is not None and only.lower() not in name.lower():
            continue
        starts, stretch_lengths, valid_until = stretches_with_their_sessions(sessions, length, first_after, valid_for)
        bars = shared.bars_built(rows, length, first_after) if length is not None else daily
        print(f"\n{name}: {len(starts):,} stretches for each security; an order is valid {'until its session ends' if valid_for == 0 else f'for {valid_for} more sessions'}.")
        for pattern in (BY_CHANCE, TWO_SECONDS_IN):
            for kind in (LIMIT, STOP):
                for distance in distances:
                    for group, securities in groups.items():
                        one_table(kind, distance, pattern, group, securities, starts, stretch_lengths, valid_until, bars, rows, chance)


if __name__ == "__main__":
    main()

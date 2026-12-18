# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/which_price_an_order_gets/acting_on_what_was_seen_inside_the_bar.py
#
# Orders sent at a second drawn by chance cannot show whether a rule flatters a strategy: such orders know nothing. A
# strategy does. This one reads the one-minute bars while its orders fill on coarser bars, and acts on what it has seen
# since the coarse bar started:
#   hourly bars   five minutes into each hour from ten to one, it looks at the last one-minute price known. Where that
#                 is 0.05% or more above the hour's first price, it buys (it follows the rise). In a second run it buys
#                 where the price is 0.05% or more below (it buys the dip). It sells two hours after the hour started,
#                 with an order the broker has as that bar starts: every rule gives that sale the same price.
#   daily bars    at noon it does the same against the day's first price, at 0.3%, and sells with an order sent after
#                 the next session, which gets the first price of the session after that.
# What each rule hands the purchase:
#   the bar's first price        any rule that gives a first price to an order that comes this late: until the price is
#                                known where nothing finer is stated, a grace of ten minutes or more on hourly bars, the
#                                first half of the bar on daily bars
#   the bar's last price         the rule built: an order that comes inside a bar gets its last price
#   the next bar's first price   the bar it comes in gives nothing
#   the one-minute bars          the first price of the minute the order came as it started: the measure
import numpy as np
import polars as pl

import orders_and_bars as shared
from orders_and_bars import MINUTE

HOUR = 60 * MINUTE
HANDED = ("the bar's first price", "the bar's last price (built)", "the next bar's first price", "the one-minute bars: the measure")


def price_at_or_after(at, opens, moments):
    place = np.searchsorted(at, moments, side="left")
    return opens[np.minimum(place, len(at) - 1)], place < len(at)


def last_price_known(at, closes, moments):
    ended = np.searchsorted(at + MINUTE, moments, side="right") - 1
    return closes[np.maximum(ended, 0)], at[np.maximum(ended, 0)], ended >= 0


# One security on hourly bars: for each hour from ten to one, the prices its purchase can be handed, the price its sale
# gets, and what it had seen as it decided.
def hours_of_one_security(bars, minutes, sessions):
    starts, opens, closes, first_minutes = bars
    at, minute_opens, minute_closes = minutes
    place_of = {int(start): place for place, start in enumerate(starts)}
    moments, first_minutes_of_them, lines = [], [], []
    for session_from, session_to in sessions:
        for hour in range(4):
            start = session_from + 30 * MINUTE + hour * HOUR
            here, after, sold_in = place_of.get(start), place_of.get(start + HOUR), place_of.get(start + 2 * HOUR)
            if here is None or after is None or sold_in is None:
                continue
            moments.append(start + 5 * MINUTE)
            first_minutes_of_them.append(int(first_minutes[here]))
            lines.append((opens[here], closes[here], opens[after], opens[sold_in]))
    moments, first_minutes_of_them, lines = np.array(moments, dtype=np.int64), np.array(first_minutes_of_them, dtype=np.int64), np.array(lines, dtype=np.float64)
    seen, seen_in, any_seen = last_price_known(at, minute_closes, moments)
    by_the_minutes, there_is_one = price_at_or_after(at, minute_opens, moments)
    # It can compare only where the hour's first trade is known by then, and its last price seen is of this hour.
    usable = any_seen & there_is_one & (first_minutes_of_them + MINUTE <= moments) & (seen_in >= moments - 5 * MINUTE)
    return lines[usable, 0], lines[usable, 1], lines[usable, 2], by_the_minutes[usable], lines[usable, 3], seen[usable]


def days_of_one_security(daily, minutes, sessions):
    opens, closes = daily
    at, minute_opens, minute_closes = minutes
    moments, lines = [], []
    for place in range(len(sessions) - 2):
        session_from, session_to = sessions[place]
        if session_to - session_from < 6 * HOUR:
            continue
        moments.append(session_from + 150 * MINUTE)
        lines.append((opens[place], closes[place], opens[place + 1], opens[place + 2]))
    moments, lines = np.array(moments, dtype=np.int64), np.array(lines, dtype=np.float64)
    seen, seen_in, any_seen = last_price_known(at, minute_closes, moments)
    by_the_minutes, there_is_one = price_at_or_after(at, minute_opens, moments)
    usable = any_seen & there_is_one & (seen_in >= moments - 30 * MINUTE)
    return lines[usable, 0], lines[usable, 1], lines[usable, 2], by_the_minutes[usable], lines[usable, 3], seen[usable]


def one_table(name, parts, at_least):
    first, last, next_first, by_the_minutes, sold_at, seen = (np.concatenate([part[place] for part in parts]) for place in range(6))
    for what, chosen in (("it follows the rise", seen >= first * (1.0 + at_least)), ("it buys the dip", seen <= first * (1.0 - at_least))):
        measure = sold_at[chosen] / by_the_minutes[chosen] - 1.0
        print(f"   {name}, {what}: {chosen.sum():,} purchases of {len(chosen):,} moments. A purchase earns, in hundredths of a percent:")
        for handed, prices in zip(HANDED, (first, last, next_first, by_the_minutes)):
            earned = sold_at[chosen] / prices[chosen] - 1.0
            more = 10_000 * (earned - measure)
            print(f"      handed {handed:36} {10_000 * earned.mean():>+8.2f} ±{10_000 * earned.std(ddof=1) / np.sqrt(len(earned)):.2f}; against the measure {more.mean():>+8.2f} ±{more.std(ddof=1) / np.sqrt(len(more)):.2f}")


def main():
    sessions = shared.sessions_of_the_year()
    groups = shared.three_groups(sessions)
    rows = shared.minute_rows([security for securities in groups.values() for security in securities], sessions)
    hourly = shared.bars_built(rows, HOUR, 30 * MINUTE)
    daily = shared.daily_bars(rows["security"].unique().to_list(), sessions, rows)
    days = list(zip(sessions["session_start"].dt.epoch("ns").to_list(), sessions["session_end"].dt.epoch("ns").to_list()))
    for group, securities in groups.items():
        print(f"\n{group}")
        of_the_hours, of_the_days = [], []
        for security in securities:
            minutes = shared.arrays_of(rows, security, ("at", "open", "close"))
            of_the_hours.append(hours_of_one_security(shared.arrays_of(hourly, security, ("start", "open", "close", "first_minute")), minutes, days))
            its_days = daily.filter(pl.col("security") == security)
            if len(its_days) == len(days):
                of_the_days.append(days_of_one_security(shared.arrays_of(daily, security, ("open", "close")), minutes, days))
        one_table("Hourly bars, decided five minutes into the hour", of_the_hours, 0.0005)
        one_table("Daily bars, decided at noon", of_the_days, 0.003)


if __name__ == "__main__":
    main()

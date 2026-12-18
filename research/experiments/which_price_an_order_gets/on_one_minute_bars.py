# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/which_price_an_order_gets/on_one_minute_bars.py
#
# One-minute bars are the finest the set has, so they are what a run fills on where its orders must be priced closely.
# Nothing finer is there to measure against. So this script only sets two designs side by side, for orders at the
# market that come inside a minute:
#   this bar's last price       the last trade of the minute the order came in. The bars do not say whether that trade
#                               came before the order or after it. Where a minute holds n trades spread evenly, and the
#                               order comes at any second of it, all n lie before the order with a chance of 1 / (n + 1).
#                               The set states n for each bar.
#   the next bar's first price  the first trade of the next minute that traded: after the order, for sure. Where no
#                               later minute of the session traded, that is the next session's first trade; a third
#                               design hands the day's official close there.
# The orders: one at a second drawn by chance in every five minutes of every session, for each of the 60 securities.
import numpy as np

import orders_and_bars as shared
from orders_and_bars import BY_CHANCE, MINUTE, SECOND


def of_one_security(arrivals, minutes, daily):
    at, opens, closes, trades = minutes
    minute = np.searchsorted(at, arrivals, side="right") - 1
    this = np.maximum(minute, 0)
    in_a_minute = (minute >= 0) & (arrivals < at[this] + MINUTE)
    after = np.minimum(minute + 1, len(at) - 1)
    day_starts, day_ends, day_closes = daily
    day = np.maximum(np.searchsorted(day_starts, arrivals, side="right") - 1, 0)
    # An order that comes the very second a minute starts gets that minute's first price under both designs: left out.
    counted = (minute + 1 < len(at)) & (minute >= 0) & ~(in_a_minute & (arrivals == at[this]))
    last_of_this_bar = np.where(in_a_minute, closes[this], opens[after])
    first_of_the_next = opens[after]
    over_the_night = at[after] >= day_ends[day]
    first_or_the_close = np.where(over_the_night, day_closes[day], first_of_the_next)
    # The chance that every trade of the order's minute was made before the order came.
    all_before = np.where(in_a_minute, 1.0 / (np.nan_to_num(trades[this].astype(np.float64), nan=1.0) + 1.0), 0.0)
    one_trade = in_a_minute & (trades[this] == 1)
    wait = (at[after] - arrivals) / SECOND
    return tuple(each[counted] for each in (in_a_minute, all_before, one_trade, last_of_this_bar, first_of_the_next, first_or_the_close, over_the_night, wait))


def main():
    sessions = shared.sessions_of_the_year()
    groups = shared.three_groups(sessions)
    rows = shared.minute_rows([security for securities in groups.values() for security in securities], sessions)
    daily = shared.daily_bars(rows["security"].unique().to_list(), sessions, rows)
    starts, lengths = shared.stretches_of(sessions, 5 * MINUTE, 0)
    chance = np.random.default_rng(shared.SEED)
    for group, securities in groups.items():
        parts = []
        for security in securities:
            parts.append(of_one_security(shared.arrivals_of(BY_CHANCE, starts, lengths, chance), shared.arrays_of(rows, security, ("at", "open", "close", "trades")), shared.arrays_of(daily, security, ("start", "end", "close"))))
        in_a_minute, all_before, one_trade, last, first, first_or_close, over_the_night, wait = (np.concatenate([part[place] for part in parts]) for place in range(8))
        apart = np.abs(first / last - 1.0) * 100
        apart_with_the_close = np.abs(first_or_close / last - 1.0) * 100
        print(f"\n{group}: {len(last):,} orders, each at a second drawn by chance.")
        print(f"   {100 * in_a_minute.mean():.2f}% come in a minute that traded. The others come where the security has no bar: both designs hand them the next bar's first price.")
        print("   This bar's last price:")
        print(f"      the chance that this price was made before the order came, taken over all orders: {100 * all_before.mean():.2f}%. It is then less than a minute old.")
        print(f"      orders that come in a minute with a single trade, which is its first price and its last: {100 * one_trade.mean():.3f}%")
        print("   The next bar's first price:")
        print(f"      it is made after the order, for sure, in every case. The order waits for it, at the middle {np.median(wait):.0f} seconds; 9 in 10 under {np.quantile(wait, 0.9):.0f} seconds; 99 in 100 under {np.quantile(wait, 0.99) / 60:.1f} minutes.")
        print(f"      orders carried over the night, because no later minute of their session traded: {100 * over_the_night.mean():.3f}% ({int(over_the_night.sum()):,}). The price they get lies {np.median(apart[over_the_night]):.2f}% from this bar's last at the middle.")
        print("   The two prices side by side, all orders:")
        print(f"      the very same price: {100 * (apart == 0).mean():.1f}%; apart at the middle {np.median(apart):.4f}%; 9 in 10 within {np.quantile(apart, 0.9):.3f}%; 99 in 100 within {np.quantile(apart, 0.99):.3f}%; the most {apart.max():.2f}%")
        print(f"      with the day's official close in place of a night: 99 in 100 within {np.quantile(apart_with_the_close, 0.99):.3f}%; the most {apart_with_the_close.max():.2f}%")


if __name__ == "__main__":
    main()

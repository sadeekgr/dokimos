# An experiment, not the product. The designs that are compared: what an order at the market is handed by a table of
# bars, by the moment the broker has the order.
#
# A bar covers a stretch of time, from its start up to, and not including, its end. It states four prices: the first
# trade made in the stretch (the open), the highest, the lowest, and the last trade (the close). It does not state at
# which second of the stretch any of them was made.
#
# Every design but one gives a bar's first price to an order the broker has as the bar starts, or before: that trade is
# the first made at or after the order came. They differ in what an order gets that comes inside a bar:
#
#   THIS_BAR_S_LAST            that bar's last price. It is what the product does now and what the plan of changes
#                              keeps (PLAN §7.6: "the close is taken as a trade after the order arrived").
#   NEXT_BAR_S_FIRST           the next bar's first price, and nothing of the bar it came in: the only price a table of
#                              bars proves was made after the order.
#   NEXT_FIRST_OR_THE_CLOSE    the same; but where no bar of the order's own session follows, the day's official close,
#                              which is made as the session ends and so after the order too.
#   NEVER_A_FIRST              no order gets a first price: each gets the last price of the bar it comes in, and an
#                              order that waits as a bar starts gets that bar's last price.
#   GRACE                      the bar's first price for an order that comes up to some time into the bar (20 seconds,
#                              a minute, ten minutes, half the bar); after that the bar's last price.
#   UNTIL_KNOWN_NOTHING_FINER  the bar's first price for as long as that price is not known. A table that states nothing
#                              finer than its bars knows it only as the bar ends: so at any time in the bar.
#   UNTIL_KNOWN_BY_THE_MINUTES the same, where the first price is known as the minute of the bar's first trade ends.
#
# An order that comes where its security has no bar (nobody traded in that stretch, or the market is closed) gets the
# next bar there is: its first price, or under NEVER_A_FIRST its last.
#
# For each order a design gives two things: the price, and the one-minute bar the trade behind that price was made in.
import numpy as np

from orders_and_bars import MINUTE, SECOND

THIS_BAR_S_LAST = "this bar's last price (the product now, and the plan of changes)"
NEXT_BAR_S_FIRST = "the next bar's first price"
NEXT_FIRST_OR_THE_CLOSE = "the next bar's first price, or the day's official close"
NEVER_A_FIRST = "this bar's last price, and never a first price"
GRACE_20_SECONDS = "the bar's first price up to 20 seconds in, then its last"
GRACE_1_MINUTE = "the bar's first price up to 1 minute in, then its last"
GRACE_10_MINUTES = "the bar's first price up to 10 minutes in, then its last"
GRACE_HALF = "the bar's first price in its first half, then its last"
UNTIL_KNOWN_NOTHING_FINER = "the bar's first price at any time in the bar (until known, nothing finer)"
UNTIL_KNOWN_BY_THE_MINUTES = "the bar's first price until the minute of its first trade has ended"
DESIGNS = (
    THIS_BAR_S_LAST, NEXT_BAR_S_FIRST, NEXT_FIRST_OR_THE_CLOSE, NEVER_A_FIRST, GRACE_20_SECONDS, GRACE_1_MINUTE, GRACE_10_MINUTES, GRACE_HALF, UNTIL_KNOWN_NOTHING_FINER, UNTIL_KNOWN_BY_THE_MINUTES,
)
GRACE = {GRACE_20_SECONDS: 20 * SECOND, GRACE_1_MINUTE: MINUTE, GRACE_10_MINUTES: 10 * MINUTE}


# Where each order stands in its security's bars: the bar it comes inside of, if any, and the next bar after it.
def placed_in_the_bars(arrivals, starts, ends):
    place = np.searchsorted(starts, arrivals, side="right") - 1
    here = np.maximum(place, 0)
    inside = (place >= 0) & (arrivals < ends[here])
    as_it_starts = inside & (arrivals == starts[here])
    following = np.where(inside, place + 1, np.searchsorted(starts, arrivals, side="left"))
    there = np.minimum(following, len(starts) - 1)
    return inside, as_it_starts, here, there, following < len(starts)


# The price a design hands each order, and the start of the one-minute bar that price's trade was made in.
# `bars` are the columns of one security's bars; `closes_of_the_day` the official close of the session each order came
# in, the moment that session ends, and whether there is one.
def handed(design, arrivals, inside, as_it_starts, here, there, bars, closes_of_the_day):
    starts, ends, opens, closes, first_minutes, last_minutes = bars
    into_the_bar = arrivals - starts[here]
    if design in (THIS_BAR_S_LAST, NEXT_BAR_S_FIRST, NEXT_FIRST_OR_THE_CLOSE):
        first_price = as_it_starts
    elif design == NEVER_A_FIRST:
        first_price = np.zeros(len(arrivals), dtype=bool)
    elif design in GRACE:
        first_price = into_the_bar <= GRACE[design]
    elif design == GRACE_HALF:
        first_price = into_the_bar * 2 <= ends[here] - starts[here]
    elif design == UNTIL_KNOWN_NOTHING_FINER:
        first_price = np.ones(len(arrivals), dtype=bool)
    else:
        first_price = as_it_starts | (arrivals < first_minutes[here] + MINUTE)
    if design in (NEXT_BAR_S_FIRST, NEXT_FIRST_OR_THE_CLOSE):
        price_inside, made_inside = np.where(first_price, opens[here], opens[there]), np.where(first_price, first_minutes[here], first_minutes[there])
    else:
        price_inside, made_inside = np.where(first_price, opens[here], closes[here]), np.where(first_price, first_minutes[here], last_minutes[here])
    if design == NEXT_FIRST_OR_THE_CLOSE:
        official, session_end, there_is_one = closes_of_the_day
        no_bar_follows_today = inside & ~first_price & there_is_one & (starts[there] >= session_end)
        price_inside, made_inside = np.where(no_bar_follows_today, official, price_inside), np.where(no_bar_follows_today, session_end, made_inside)
    if design == NEVER_A_FIRST:
        price_outside, made_outside = closes[there], last_minutes[there]
    else:
        price_outside, made_outside = opens[there], first_minutes[there]
    return np.where(inside, price_inside, price_outside), np.where(inside, made_inside, made_outside)

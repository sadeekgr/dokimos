# An experiment, not the product. Stage 3 written afresh, part 3: the price an order gets at one price point.
#
# It is the product's rule (broker/fills.rs), stated for one price point at a time. It knows no clock and holds
# nothing: an order's type, its side and its level, and a bar as far as it is known, go in; a price, or none, comes out.
#
# A bar gives two price points, its first price and its other prices.
#   At the market:       the first price, for an order the broker had before the bar started. At the bar's other prices,
#                        its last price: for an order that came inside the bar, or one still waiting.
#   Waiting for a level: the first price, where the bar opens at the level or beyond it. At the bar's other prices, the
#                        order's own level where the bar's range reached it; for an order that came inside the bar, the
#                        bar's last price where that is at the level or beyond.
# A limit must be gone through by `penetration` before it counts as reached; a stop needs no more than to be touched.
BILLIONTH = 1e-9
FIRST_PRICE = 1


def at_or_below(price, level):
    return price <= level + abs(level) * BILLIONTH


def at_or_above(price, level):
    return price >= level - abs(level) * BILLIONTH


def at_or_beyond(price, level, waits_for_it_to_come_down):
    return at_or_below(price, level) if waits_for_it_to_come_down else at_or_above(price, level)


def price_it_gets(kind, buying, level, penetration, bar, price_point, had_before_the_bar_started):
    if kind == "market":
        if price_point == FIRST_PRICE:
            return bar.open if had_before_the_bar_started else None
        return bar.close
    comes_down = buying if kind == "limit" else not buying
    through = penetration if kind == "limit" else 0.0
    reached_at = level - through if comes_down else level + through
    if price_point == FIRST_PRICE:
        if had_before_the_bar_started and at_or_beyond(bar.open, level, comes_down) and at_or_beyond(bar.open, reached_at, comes_down):
            return bar.open
        return None
    if not had_before_the_bar_started:
        return bar.close if at_or_beyond(bar.close, reached_at, comes_down) else None
    furthest = bar.low if comes_down else bar.high
    return level if at_or_beyond(furthest, reached_at, comes_down) else None

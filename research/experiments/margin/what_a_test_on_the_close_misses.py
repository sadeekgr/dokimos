# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/margin/what_a_test_on_the_close_misses.py
#
# A broker that lends asks that the account's own money stay above a part of what it holds: 25% under the US rule. With
# daily bars, when should the engine test that? Two candidates:
#   on the close    as each day's bar ends, at its closing price.
#   on the low      against the day's lowest price too, as a stop order is tested today.
# A real broker watches all day. So a day that dips under the limit and comes back by the close is a forced sale in real
# life, and a test on the close never sees it. How often does that happen on our data?
#
# The case counted: one security bought with borrowed money and held for up to a year (252 sessions), the loan left as
# it was. With `own` of the purchase paid from the account's own money and 25% required while held, the account falls
# short once the price is under (1 - own) / 0.75 of the purchase price. Three accounts: one that paid half itself (the
# most the US rule lets it borrow at a purchase), and two already nearer the limit, at 35% and 30%. Each security of the
# set, bought on every 21st session. Prices are compared across days on the total-return index, which puts splits and
# dividends back in; a day's low is its close on that index times its low over its close.
import sys
from pathlib import Path

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "development"))

from dokimos.data.declarations import dataset_declared_in  # noqa: E402
from dokimos.information.context import AFTER_EVERY_BAR, Context, ServedDataset  # noqa: E402
from dokimos.information.working_copy import WorkingCopy  # noqa: E402

DATA = ROOT / "archive" / "data"
REQUIRED, HELD_FOR, BOUGHT_EVERY = 0.25, 252, 21


# The first place at or after `bought` where a price falls under the limit, within the days held; none as -1.
def first_under(prices, bought, limit):
    under = np.nonzero(prices[bought + 1: bought + 1 + HELD_FOR] < limit)[0]
    return -1 if under.size == 0 else bought + 1 + int(under[0])


def main():
    with WorkingCopy(DATA) as working_copy:
        shares = ServedDataset(dataset_declared_in(ROOT / "development" / "configs" / "datasets" / "sp500.json"), DATA / "refined" / "sp500", working_copy)
        everything = Context([shares], AFTER_EVERY_BAR)
        subjects = list(shares.name_of_each_code)
        index = everything.total_return_index("1day", subjects=subjects)
        bars = everything.bars("1day", values=("low", "close"), subjects=subjects)
        rows = index.join(bars, on=["security", "day"]).sort("security", "day")
        index_column = [column for column in index.columns if column not in ("security", "day")][0]
        print(f"{rows.height:,} daily bars of {rows['security'].n_unique()} securities, each with its place on the total-return index")
        dips = rows.select(((pl.col("close") - pl.col("low")) / pl.col("close")).alias("dip"))["dip"]
        print(f"how far a day's low lies under its close: half of the days {dips.median():.2%} or less, one day in a hundred {dips.quantile(0.99):.2%} or more, the most {dips.max():.1%}")
        of_each = [(group[index_column].to_numpy(), (group[index_column] * group["low"] / group["close"]).to_numpy()) for (security,), group in rows.group_by("security", maintain_order=True)]
        for own in (0.50, 0.35, 0.30):
            falls_short_under = (1.0 - own) / (1.0 - REQUIRED)
            purchases = on_the_low = on_the_close = only_on_the_low = the_same_day = 0
            days_later, worse_by = [], []
            for closes, lows in of_each:
                for bought in range(0, len(closes) - 1, BOUGHT_EVERY):
                    if not closes[bought] > 0:
                        continue
                    purchases += 1
                    limit = closes[bought] * falls_short_under
                    by_the_low, by_the_close = first_under(lows, bought, limit), first_under(closes, bought, limit)
                    on_the_low += by_the_low >= 0
                    on_the_close += by_the_close >= 0
                    only_on_the_low += by_the_low >= 0 and by_the_close < 0
                    if by_the_low >= 0 and by_the_close >= 0:
                        the_same_day += by_the_low == by_the_close
                        if by_the_close > by_the_low:
                            days_later.append(by_the_close - by_the_low)
                        worse_by.append(1.0 - closes[by_the_close] / limit)
            print(
                f"own money {own:.0%} at the purchase, so short under {falls_short_under:.1%} of the purchase price: {purchases:,} purchases; "
                f"{on_the_low:,} fall short on a low ({on_the_low / purchases:.1%}), {on_the_close:,} on a close ({on_the_close / purchases:.1%})"
            )
            print(
                f"   {only_on_the_low:,} fall short on a low and never on a close while held: a forced sale the close never sees ({only_on_the_low / max(on_the_low, 1):.1%} of those that fall short); "
                f"{the_same_day:,} are seen by both on the same day; {len(days_later):,} are seen by the close later, by {np.median(days_later) if days_later else 0:.0f} sessions at the middle and {max(days_later, default=0)} at most"
            )
            print(f"   where the close sees it, the closing price is under the limit by {np.median(worse_by):.2%} at the middle and {np.quantile(worse_by, 0.95):.1%} for one case in twenty")


main()

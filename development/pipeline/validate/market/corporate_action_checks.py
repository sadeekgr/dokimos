import polars as pl

from pipeline.shared.market.bar_tables import CLOSE, DAY, SECURITY
from pipeline.shared.market.corporate_action_tables import CASH_PER_SHARE, CURRENCY, EX_DATE

SHOWN = "cash_the_witness_shows"
PART_OF_THE_PRICE = "part_of_the_price"
CURRENCY_OF_THE_SECURITY = "currency_of_the_security"


# A dividend that states no currency, or whose security states none, is not listed.
def dividends_in_another_currency_than_their_security(dividends, securities):
    of_each_security = securities.select(SECURITY, pl.col(CURRENCY).alias(CURRENCY_OF_THE_SECURITY))
    in_another = pl.col(CURRENCY) != pl.col(CURRENCY_OF_THE_SECURITY)
    return dividends.join(of_each_security, on=SECURITY, how="left").filter(in_another).select(SECURITY, EX_DATE, CURRENCY, CURRENCY_OF_THE_SECURITY).sort(SECURITY, EX_DATE)


# The vendor's rounding makes a tiny step on most days, so no size is set and every day with no dividend is handed back.
def days_a_witness_shows_cash_and_the_set_has_no_dividend(shown, dividends, daily_bars):
    closes = daily_bars.select(SECURITY, DAY, CLOSE).sort(SECURITY, DAY)
    close_before = closes.select(SECURITY, pl.col(DAY).alias(EX_DATE), pl.col(CLOSE).shift(1).over(SECURITY).alias("close_before"))
    days = shown.select(SECURITY, EX_DATE, pl.col(CASH_PER_SHARE).alias(SHOWN)).join(dividends.select(SECURITY, EX_DATE), on=[SECURITY, EX_DATE], how="anti")
    days = days.join(close_before, on=[SECURITY, EX_DATE], how="left").with_columns((pl.col(SHOWN) / pl.col("close_before")).alias(PART_OF_THE_PRICE))
    return days.sort([pl.col(PART_OF_THE_PRICE).abs(), SECURITY, EX_DATE], descending=[True, False, False], nulls_last=True)


def dividends_a_witness_shows_nothing_for(shown, dividends):
    held = dividends.select(SECURITY, EX_DATE, CASH_PER_SHARE).join(shown.select(SECURITY, EX_DATE, pl.col(CASH_PER_SHARE).alias(SHOWN)), on=[SECURITY, EX_DATE])
    nearer_none = (pl.col(SHOWN) - pl.col(CASH_PER_SHARE)).abs() > pl.col(SHOWN).abs()
    return held.filter(nearer_none).sort(SECURITY, EX_DATE)

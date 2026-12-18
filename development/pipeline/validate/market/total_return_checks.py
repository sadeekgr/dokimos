import polars as pl

from pipeline.shared.market.bar_tables import CLOSE, DAY, SECURITY
from pipeline.shared.market.corporate_action_tables import (
    CASH_PER_SHARE, EX_DATE, NEW_SHARES_PER_OLD_SHARE, RECEIVED_PRICE, RECEIVED_SHARES_PER_SHARE_HELD, SHARES_PAID_PER_SHARE_HELD,
)

DAY_BEFORE = "day_before"
TOTAL_RETURN = "total_return"
WITNESS_RETURN = "witness_return"
KIND_OF_DAY = "kind_of_day"
GAP = "gap"
SPIN_OFF, SPLIT, STOCK_DIVIDEND, CASH_DIVIDEND, NO_CORPORATE_ACTION = "spin-off", "split", "stock dividend", "cash dividend", "no corporate action"


def each_close_with_the_one_before(bars):
    closes = bars.select(SECURITY, DAY, CLOSE).sort(SECURITY, DAY)
    return closes.with_columns(pl.col(DAY).shift(1).over(SECURITY).alias(DAY_BEFORE), pl.col(CLOSE).shift(1).over(SECURITY).alias("close_before"))


def total_return_of_each_day(daily_bars, cash_dividends, splits, stock_dividends, spin_offs):
    on_the_day = [SECURITY, pl.col(EX_DATE).alias(DAY)]
    cash = cash_dividends.group_by(on_the_day).agg(pl.col(CASH_PER_SHARE).sum().alias("cash"))
    split = splits.group_by(on_the_day).agg(pl.col(NEW_SHARES_PER_OLD_SHARE).product().alias("split"))
    stock = stock_dividends.group_by(on_the_day).agg((1 + pl.col(SHARES_PAID_PER_SHARE_HELD)).product().alias("stock"))
    handed_out = spin_offs.group_by(on_the_day).agg(
        (pl.col(RECEIVED_SHARES_PER_SHARE_HELD) * pl.col(RECEIVED_PRICE)).sum().alias("handed_out"), pl.col(RECEIVED_PRICE).is_null().any().alias("unpriced"),
    )
    days = each_close_with_the_one_before(daily_bars)
    for actions in (cash, split, stock, handed_out):
        days = days.join(actions, on=[SECURITY, DAY], how="left")
    worth = pl.col(CLOSE) * pl.col("split").fill_null(1.0) * pl.col("stock").fill_null(1.0) + pl.col("cash").fill_null(0.0) + pl.col("handed_out").fill_null(0.0)
    total_return = pl.when(~pl.col("unpriced").fill_null(False)).then(worth / pl.col("close_before") - 1)
    kind = (
        pl.when(pl.col("unpriced").is_not_null()).then(pl.lit(SPIN_OFF)).when(pl.col("split").is_not_null()).then(pl.lit(SPLIT))
        .when(pl.col("stock").is_not_null()).then(pl.lit(STOCK_DIVIDEND)).when(pl.col("cash").is_not_null()).then(pl.lit(CASH_DIVIDEND)).otherwise(pl.lit(NO_CORPORATE_ACTION))
    )
    return days.filter(pl.col("close_before").is_not_null()).select(SECURITY, DAY, DAY_BEFORE, total_return.alias(TOTAL_RETURN), kind.alias(KIND_OF_DAY)).sort(SECURITY, DAY)


def total_return_of_an_adjusted_series(adjusted_bars):
    days = each_close_with_the_one_before(adjusted_bars).filter(pl.col("close_before").is_not_null())
    return days.select(SECURITY, DAY, DAY_BEFORE, (pl.col(CLOSE) / pl.col("close_before") - 1).alias(WITNESS_RETURN))


# Only a day both hold after the same day before: where one series skips a day, its return spans two.
def total_return_against_a_witness(total_returns, witness_returns):
    both = total_returns.filter(pl.col(TOTAL_RETURN).is_not_null()).join(witness_returns, on=[SECURITY, DAY, DAY_BEFORE])
    both = both.with_columns((pl.col(TOTAL_RETURN) - pl.col(WITNESS_RETURN)).abs().alias(GAP))
    return both.sort([GAP, SECURITY, DAY], descending=[True, False, False])

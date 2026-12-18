import polars as pl

from pipeline.shared.market.bar_tables import DAY, DAY_OF_THE_MINUTE, SECURITY, START, VOLUME
from pipeline.shared.market.session_tables import SESSION_END, SESSION_START

SECURITIES_TRADING = "securities_trading"
SECURITIES_OF_THE_DAY = "securities_of_the_day"
SHARES = "shares"
BUSIEST_MINUTE = "busiest_minute"
FIRST_MINUTE_MOST_SECURITIES_TRADE = "first_minute_most_securities_trade"


def securities_and_shares_of_each_minute(minute_bars):
    bars = minute_bars.select(SECURITY, START, VOLUME, DAY_OF_THE_MINUTE.alias(DAY))
    of_each_minute = bars.group_by(DAY, START).agg(pl.col(SECURITY).n_unique().alias(SECURITIES_TRADING), pl.col(VOLUME).sum().alias(SHARES))
    of_each_day = bars.group_by(DAY).agg(pl.col(SECURITY).n_unique().alias(SECURITIES_OF_THE_DAY))
    return of_each_minute.join(of_each_day, on=DAY).sort(START)


def sessions_against_the_trading(sessions, minutes, least_percentage_trading_at_the_open, least_percentage_of_them_in_the_minute_after):
    in_order = minutes.sort(START)
    next_row_is_the_next_minute = pl.col(START).shift(-1).over(DAY) == pl.col(START).dt.offset_by("1m")
    trading_in_the_minute_after = pl.when(next_row_is_the_next_minute).then(pl.col(SECURITIES_TRADING).shift(-1).over(DAY)).otherwise(0)
    most_trade = pl.col(SECURITIES_TRADING) > least_percentage_trading_at_the_open / 100 * pl.col(SECURITIES_OF_THE_DAY)
    trading_goes_on = trading_in_the_minute_after >= least_percentage_of_them_in_the_minute_after / 100 * pl.col(SECURITIES_TRADING)
    marked = in_order.with_columns((most_trade & trading_goes_on).alias("most_trade_and_trading_goes_on"))
    shown = marked.group_by(DAY).agg(
        pl.col(START).sort_by([SHARES, START], descending=[True, False]).first().alias(BUSIEST_MINUTE),
        pl.col(START).filter(pl.col("most_trade_and_trading_goes_on")).min().alias(FIRST_MINUTE_MOST_SECURITIES_TRADE),
    )
    return sessions.select(DAY, SESSION_START, SESSION_END).join(shown, on=DAY, how="full", coalesce=True).sort(DAY)

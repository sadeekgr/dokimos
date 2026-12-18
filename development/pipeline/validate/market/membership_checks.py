import polars as pl

from pipeline.shared.market.bar_tables import DAY, SECURITY
from pipeline.shared.market.security_tables import FIRST_DAY, LAST_DAY

REASON = "reason"
NO_DAILY_BAR_AT_ALL = "the security has no daily bar"
BEFORE_ITS_FIRST_BAR = "before its first daily bar"
AFTER_ITS_LAST_BAR_WITH_AN_EXIT = "after its last daily bar, with an exit"
AFTER_ITS_LAST_BAR_WITH_NO_EXIT = "after its last daily bar, with no exit"
BETWEEN_TWO_OF_ITS_BARS = "between two of its daily bars"


# An empty first or last day of a stay is the edge of the set, so the sessions given must be the set's.
def member_days_with_no_daily_bar(membership, daily_bars, sessions, exits):
    in_the_stay = (pl.col(FIRST_DAY).is_null() | (pl.col(DAY) >= pl.col(FIRST_DAY))) & (pl.col(LAST_DAY).is_null() | (pl.col(DAY) <= pl.col(LAST_DAY)))
    member_days = membership.select(SECURITY, FIRST_DAY, LAST_DAY).join(sessions.select(DAY), how="cross").filter(in_the_stay).select(SECURITY, DAY)
    with_no_bar = member_days.join(daily_bars.select(SECURITY, DAY), on=[SECURITY, DAY], how="anti")
    bars_of_each_security = daily_bars.group_by(SECURITY).agg(pl.col(DAY).min().alias("first_bar"), pl.col(DAY).max().alias("last_bar"))
    securities_with_an_exit = exits.select(SECURITY).unique().with_columns(pl.lit(True).alias("has_an_exit"))
    reason = (
        pl.when(pl.col("first_bar").is_null()).then(pl.lit(NO_DAILY_BAR_AT_ALL))
        .when(pl.col(DAY) < pl.col("first_bar")).then(pl.lit(BEFORE_ITS_FIRST_BAR))
        .when((pl.col(DAY) > pl.col("last_bar")) & pl.col("has_an_exit")).then(pl.lit(AFTER_ITS_LAST_BAR_WITH_AN_EXIT))
        .when(pl.col(DAY) > pl.col("last_bar")).then(pl.lit(AFTER_ITS_LAST_BAR_WITH_NO_EXIT))
        .otherwise(pl.lit(BETWEEN_TWO_OF_ITS_BARS))
    )
    with_no_bar = with_no_bar.join(bars_of_each_security, on=SECURITY, how="left").join(securities_with_an_exit, on=SECURITY, how="left")
    return with_no_bar.with_columns(pl.col("has_an_exit").fill_null(False)).select(SECURITY, DAY, reason.alias(REASON)).sort(SECURITY, DAY)

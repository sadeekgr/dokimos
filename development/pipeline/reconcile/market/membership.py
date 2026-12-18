import polars as pl

from pipeline.reconcile.choice_among_sources import rows_chosen_among_sources
from pipeline.shared.market.bar_tables import DAY, SECURITY
from pipeline.shared.market.membership_tables import IN_THE_INDEX
from pipeline.shared.market.security_tables import FIRST_DAY, FIRST_DAY_KNOWN_AT, LAST_DAY, LAST_DAY_KNOWN_AT
from pipeline.shared.table import DOUBTS, SOURCE


# A source speaks of the market days from the first day it states to the last: on those days a security it states no
# stay for is out of the index.
def member_days_of_a_source(stays, securities, sessions):
    stays = stays.filter(pl.col(SECURITY).is_not_null())
    bounds = stays.select(
        pl.col(FIRST_DAY).min().alias("first_day_stated"),
        pl.when(pl.col(LAST_DAY).is_null().any()).then(None).otherwise(pl.col(LAST_DAY).max()).alias("last_day_stated"),
    )
    stated = (pl.col(DAY) >= pl.col("first_day_stated")) & (pl.col("last_day_stated").is_null() | (pl.col(DAY) <= pl.col("last_day_stated")))
    days_spoken_of = sessions.select(DAY).unique().join(bounds, how="cross").filter(stated).select(DAY)
    in_a_stay = (pl.col(DAY) >= pl.col(FIRST_DAY)) & (pl.col(LAST_DAY).is_null() | (pl.col(DAY) <= pl.col(LAST_DAY)))
    days_in = stays.select(SECURITY, FIRST_DAY, LAST_DAY).join(days_spoken_of, how="cross").filter(in_a_stay).select(SECURITY, DAY).unique()
    every_day = securities.select(SECURITY).unique().join(days_spoken_of, how="cross")
    days_in = days_in.with_columns(pl.lit(1, dtype=pl.Int8).alias(IN_THE_INDEX))
    return every_day.join(days_in, on=[SECURITY, DAY], how="left").with_columns(pl.col(IN_THE_INDEX).fill_null(0))


def member_days_chosen_among_sources(member_days_by_source, table, sources_of_the_same_vendor):
    return rows_chosen_among_sources(member_days_by_source, table, [IN_THE_INDEX], 0.0, sources_of_the_same_vendor)


def member_days_a_source_states_and_the_choice_leaves_out(member_days_by_source, chosen):
    stated_in = pl.concat([days.filter(pl.col(IN_THE_INDEX) == 1).select(pl.lit(source).alias(SOURCE), SECURITY, DAY) for source, days in member_days_by_source.items()])
    chosen_in = chosen.filter(pl.col(IN_THE_INDEX) == 1).select(SECURITY, DAY)
    return stated_in.join(chosen_in, on=[SECURITY, DAY], how="anti").sort(SECURITY, DAY, SOURCE)


# The member days must reach one market day beyond each end of the set: a stay that holds one began before the set or
# goes on after it, and that end is left empty.
# A group keeps the order of its rows, so a stay's sources come in the order of its days.
def stays_from_member_days(member_days, table, sessions, first_day, last_day):
    numbered = sessions.select(DAY).unique().sort(DAY).with_row_index("session")
    days_in = member_days.filter(pl.col(IN_THE_INDEX) == 1).join(numbered, on=DAY).sort(SECURITY, DAY)
    session = pl.col("session").cast(pl.Int64)
    begins_a_stay = (session - session.shift(1).over(SECURITY) != 1).fill_null(True)
    days_in = days_in.with_columns(begins_a_stay.cum_sum().over(SECURITY).alias("stay"))
    stays = days_in.group_by(SECURITY, "stay").agg(
        pl.col(DAY).min().alias(FIRST_DAY),
        pl.col(DAY).max().alias(LAST_DAY),
        pl.col(SOURCE).unique(maintain_order=True).str.join(", ").alias(SOURCE),
        pl.col(DOUBTS).explode().drop_nulls().unique().sort().alias(DOUBTS),
    )
    touches_the_set = (pl.col(LAST_DAY) >= first_day) & (pl.col(FIRST_DAY) <= last_day)
    stays = stays.filter(touches_the_set).with_columns(
        pl.when(pl.col(FIRST_DAY) >= first_day).then(pl.col(FIRST_DAY)).alias(FIRST_DAY),
        pl.when(pl.col(LAST_DAY) <= last_day).then(pl.col(LAST_DAY)).alias(LAST_DAY),
        pl.lit(None).alias(FIRST_DAY_KNOWN_AT),
        pl.lit(None).alias(LAST_DAY_KNOWN_AT),
    )
    return stays.select([pl.col(name).cast(dtype) for name, dtype in table.columns.items()]).sort(table.key)

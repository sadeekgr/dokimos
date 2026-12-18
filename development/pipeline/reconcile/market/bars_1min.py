import polars as pl

from pipeline.reconcile.choice_among_sources import another_group_agrees_on_something_else, no_other_vendor_agrees, other_vendors_give_it_too, rows_chosen_among_sources
from pipeline.shared.market.bar_tables import CLOSE, DAY, DAY_OF_THE_MINUTE, FROM_A_LESS_TRUSTED_SOURCE, HIGH, LOW, PRICES, SECURITY, START
from pipeline.shared.market.session_tables import SESSION_END
from pipeline.shared.table import DOUBTS, SOURCE, SOURCES_DIFFER, SOURCES_SPLIT



# A minute a source holds in several rows counts as not held by it: Hugging Face's rows of such a minute are parts of
# its trading in no stated order, so its first and last price cannot be told.
def bars_chosen_among_sources(bars_by_source, table, margin, sources_of_the_same_vendor):
    most_trusted = next(iter(bars_by_source))
    doubts = [
        pl.when(no_other_vendor_agrees(SOURCE) & other_vendors_give_it_too(SOURCE)).then(pl.lit(SOURCES_DIFFER)),
        pl.when(no_other_vendor_agrees(SOURCE) & (pl.col(SOURCE) != most_trusted)).then(pl.lit(FROM_A_LESS_TRUSTED_SOURCE)),
        pl.when(another_group_agrees_on_something_else(SOURCE)).then(pl.lit(SOURCES_SPLIT)),
    ]
    return rows_chosen_among_sources(bars_by_source, table, PRICES, margin, sources_of_the_same_vendor, doubts)


# A later bar at exactly the day's close, after the closing auction, from a less trusted source no other vendor
# confirms, is a trade agreed at the close and reported later, not trading in that minute.
# - No margin: the question is whether the price is the close, not how far two sources may be apart.
# - A real trade at exactly the closing price in such a minute is left out too.
def bars_without_reports_at_the_closing_price(bars, table, closes_by_day, sessions):
    after_the_close = bars.with_columns(DAY_OF_THE_MINUTE.alias(DAY)).join(sessions.select(DAY, SESSION_END), on=DAY).filter(pl.col(START) >= pl.col(SESSION_END))
    with_the_close = after_the_close.join(closes_by_day.select(SECURITY, DAY, pl.col(CLOSE).alias("official_close")).unique(), on=[SECURITY, DAY])
    holds_the_close = (pl.col("official_close") >= pl.col(LOW)) & (pl.col("official_close") <= pl.col(HIGH))
    only_repeats_the_close = holds_the_close & (pl.col(HIGH) == pl.col(LOW)) & pl.col(DOUBTS).list.contains(FROM_A_LESS_TRUSTED_SOURCE)
    first_bar_holding_the_close = pl.when(holds_the_close).then(pl.col(START)).min().over(SECURITY, DAY, "official_close")
    reports = with_the_close.filter(only_repeats_the_close & (pl.col(START) > first_bar_holding_the_close)).select(table.key).unique()
    return bars.join(reports, on=list(table.key), how="anti").sort(table.key)


# A bar that is not backed is left out, though it may be real: nothing here can verify it.
# A wrong range lets a wrong bar through, so a dataset on another scale must not be among the ranges.
def bars_backed_by_other_datasets(bars, table, ranges_by_day, margin):
    ranges = ranges_by_day.group_by(SECURITY, DAY).agg(pl.col(LOW).min(), pl.col(HIGH).max()).sort(SECURITY, DAY)
    shown_around = ranges.select(
        SECURITY, DAY,
        pl.min_horizontal(pl.col(LOW), pl.col(LOW).shift(1).over(SECURITY), pl.col(LOW).shift(-1).over(SECURITY)).alias("lowest_shown"),
        pl.max_horizontal(pl.col(HIGH), pl.col(HIGH).shift(1).over(SECURITY), pl.col(HIGH).shift(-1).over(SECURITY)).alias("highest_shown"),
    )
    unconfirmed_from_a_less_trusted_source = pl.col(DOUBTS).list.contains(FROM_A_LESS_TRUSTED_SOURCE)
    backed = (pl.col(LOW) >= pl.col("lowest_shown") * (1 - margin)) & (pl.col(HIGH) <= pl.col("highest_shown") * (1 + margin))
    bars = bars.with_columns(DAY_OF_THE_MINUTE.alias(DAY)).join(shown_around, on=[SECURITY, DAY], how="left")
    return bars.filter(~unconfirmed_from_a_less_trusted_source | backed.fill_null(False)).select(list(table.columns)).sort(table.key)

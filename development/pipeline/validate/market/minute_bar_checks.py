import polars as pl

from pipeline.shared.market.bar_tables import CLOSE, DAY, DAY_OF_THE_MINUTE, END, PRICES, SECURITY, START
from pipeline.shared.table import SOURCE

HELD_BY = "held_by"
BOTH, SET_ONLY, WITNESS_ONLY = "both", "the set only", "the witness only"
PRICE = "price"
MINUTES = "minutes"
PART_EQUAL = "part_equal"
BEYOND_THE_MARGIN = "beyond_the_margin"
LARGEST_GAP = "largest_gap"
GAP = "gap"


def of_the_witness(price):
    return f"{price}_of_the_witness"


# Only the session's minutes of the days the witness holds: a witness of the session holds nothing else.
def minute_bars_against_a_witness(minute_bars, witness_bars, daily_bars):
    sessions = daily_bars.select(SECURITY, DAY, pl.col(START).alias("session_start"), pl.col(END).alias("session_end"))
    in_the_session = (pl.col(START) >= pl.col("session_start")) & (pl.col(START) < pl.col("session_end"))
    witness = witness_bars.with_columns(DAY_OF_THE_MINUTE.alias(DAY)).join(sessions, on=[SECURITY, DAY]).filter(in_the_session)
    of_the_set = minute_bars.with_columns(DAY_OF_THE_MINUTE.alias(DAY)).join(witness.select(SECURITY, DAY).unique(), on=[SECURITY, DAY]).join(sessions, on=[SECURITY, DAY]).filter(in_the_session)
    both = of_the_set.select(SECURITY, DAY, START, *PRICES, SOURCE).join(
        witness.select(SECURITY, DAY, START, *[pl.col(price).alias(of_the_witness(price)) for price in PRICES]), on=[SECURITY, DAY, START], how="full", coalesce=True,
    )
    held_by = pl.when(pl.col(SOURCE).is_null()).then(pl.lit(WITNESS_ONLY)).when(pl.col(of_the_witness(CLOSE)).is_null()).then(pl.lit(SET_ONLY)).otherwise(pl.lit(BOTH))
    return both.with_columns(held_by.alias(HELD_BY)).sort(SECURITY, START)


def gap_from_the_witness(price):
    return (pl.col(price) / pl.col(of_the_witness(price)) - 1).abs()


def agreement_of_each_price_with_a_witness(compared, margin):
    both = compared.filter(pl.col(HELD_BY) == BOTH)
    each_price = [
        both.select(
            pl.lit(price).alias(PRICE), pl.len().alias(MINUTES), (pl.col(price) == pl.col(of_the_witness(price))).mean().alias(PART_EQUAL),
            (gap_from_the_witness(price) > margin).sum().alias(BEYOND_THE_MARGIN), gap_from_the_witness(price).max().alias(LARGEST_GAP),
        )
        for price in PRICES
    ]
    return pl.concat(each_price)


def largest_gaps_from_a_witness(compared, how_many):
    both = compared.filter(pl.col(HELD_BY) == BOTH)
    each_price = [
        both.select(SECURITY, START, pl.lit(price).alias(PRICE), pl.col(price).alias("of_the_set"), pl.col(of_the_witness(price)).alias("of_the_witness"), SOURCE, gap_from_the_witness(price).alias(GAP))
        for price in PRICES
    ]
    return pl.concat(each_price).sort([GAP, SECURITY, START, PRICE], descending=[True, False, False, False]).head(how_many)

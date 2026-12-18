import polars as pl

from pipeline.shared.market.bar_tables import DAY
from pipeline.shared.table import DOUBTS, SOURCE

YEAR = "year"
VALUE = "value"
ROWS = "rows"


def daily_values_by_year_and_source(daily_bars, values):
    by_value = [daily_bars.select(pl.col(DAY).dt.year().alias(YEAR), pl.lit(value).alias(VALUE), pl.col(f"{value}_source").alias(SOURCE)) for value in values]
    return pl.concat(by_value).group_by(YEAR, VALUE, SOURCE).agg(pl.len().alias(ROWS)).sort(YEAR, VALUE, SOURCE)


def doubts_by_year(rows, day_column=None):
    year = pl.col(day_column).dt.year() if day_column else pl.lit(None, dtype=pl.Int32)
    doubts = rows.select(year.alias(YEAR), pl.col(DOUBTS)).explode(DOUBTS).drop_nulls(DOUBTS)
    return doubts.group_by(YEAR, DOUBTS).agg(pl.len().alias(ROWS)).sort(YEAR, DOUBTS, nulls_last=False)

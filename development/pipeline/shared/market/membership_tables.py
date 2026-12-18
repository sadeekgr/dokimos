import polars as pl

from pipeline.shared.market.bar_tables import DAY, MEANING_OF_SECURITY, SECURITY, TICKER
from pipeline.shared.market.security_tables import FIRST_DAY, FIRST_DAY_KNOWN_AT, LAST_DAY, LAST_DAY_KNOWN_AT
from pipeline.shared.table import DOUBTS, MEANING_OF_DOUBTS, RANGE, SOURCE, Table, TimesOfValues, meanings_of_the_choice_doubts

IN_THE_INDEX = "in_the_index"

SOURCE_INDEX_MEMBERSHIP = Table(
    name="source index membership",
    columns={
        TICKER: pl.String,
        FIRST_DAY: pl.Date,
        LAST_DAY: pl.Date,
        SOURCE: pl.String,
    },
    # An empty last day: still in the index when the file ends.
    key=(TICKER, FIRST_DAY),
    columns_allowed_empty=(LAST_DAY,),
    row_problems={"last day before first day": pl.col(LAST_DAY) < pl.col(FIRST_DAY)},
    subject_column=TICKER,
    period_column=FIRST_DAY,
    period_end_column=LAST_DAY,
)

MEMBER_DAYS = Table(
    name="member days",
    columns={
        SECURITY: pl.String,
        DAY: pl.Date,
        IN_THE_INDEX: pl.Int8,
        SOURCE: pl.String,
        DOUBTS: pl.List(pl.String),
    },
    key=(SECURITY, DAY),
    row_problems={"in the index neither 1 nor 0": ~pl.col(IN_THE_INDEX).is_in([0, 1])},
    doubts=meanings_of_the_choice_doubts("whether the security was in the index on this day"),
)

before_the_stay = pl.int_range(pl.len()).over(SECURITY, order_by=FIRST_DAY) > 0
last_day_of_the_stay_before = pl.col(LAST_DAY).shift(1).over(SECURITY, order_by=FIRST_DAY)

INDEX_MEMBERSHIP = Table(
    name="index membership",
    columns={
        SECURITY: pl.String,
        FIRST_DAY: pl.Date,
        LAST_DAY: pl.Date,
        FIRST_DAY_KNOWN_AT: pl.Datetime("ns", "UTC"),
        LAST_DAY_KNOWN_AT: pl.Datetime("ns", "UTC"),
        SOURCE: pl.String,
        DOUBTS: pl.List(pl.String),
    },
    key=(SECURITY, FIRST_DAY),
    columns_allowed_empty=(FIRST_DAY, LAST_DAY, FIRST_DAY_KNOWN_AT, LAST_DAY_KNOWN_AT),
    row_problems={
        "last day before first day": pl.col(LAST_DAY) < pl.col(FIRST_DAY),
        "a stay that begins before the stay before it ends": before_the_stay & (last_day_of_the_stay_before.is_null() | (pl.col(FIRST_DAY) <= last_day_of_the_stay_before)),
    },
    doubts=meanings_of_the_choice_doubts("whether the security was in the index on one or more days of this stay"),
    meaning="One stay of a security in the index: the market days in a row it was a member, whatever its ticker.",
    column_meanings={
        SECURITY: MEANING_OF_SECURITY,
        FIRST_DAY: "The stay's first market day in the index. Empty: it was in the index on the market day before the set begins.",
        LAST_DAY: "The stay's last market day in the index. Empty: it is still in the index on the market day after the set ends.",
        FIRST_DAY_KNOWN_AT: "When the first day became known. Empty: no source has announcement dates; the stay is usable from its first day on.",
        LAST_DAY_KNOWN_AT: "When the last day became known. Empty: no source has announcement dates; the end is usable from the day after its last day on.",
        SOURCE: "The source the stays were chosen from.",
        DOUBTS: MEANING_OF_DOUBTS,
    },
    times=(TimesOfValues((FIRST_DAY, LAST_DAY), RANGE, "from first_day to last_day", "first_day_known_at and last_day_known_at, one for each end"),),
)

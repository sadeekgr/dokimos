import polars as pl

from pipeline.shared.market.bar_tables import TICKER
from pipeline.shared.table import DOUBTS, Table

SECURITY = "security"
FIRST_DAY = "first_day"
LAST_DAY = "last_day"
FIRST_DAY_KNOWN_AT = "first_day_known_at"
LAST_DAY_KNOWN_AT = "last_day_known_at"

FIRST_DAY_RESTS_ON_SILENCE = "first_day_rests_on_silence"
LAST_DAY_RESTS_ON_SILENCE = "last_day_rests_on_silence"
RENAME_DAY_DIFFERS_FROM_RECORD = "rename_day_differs_from_record"

SECURITIES = Table(
    name="securities",
    columns={
        SECURITY: pl.String,
        DOUBTS: pl.List(pl.String),
    },
    key=(SECURITY,),
    row_problems={"name not in the form COUNTRY:TICKER@YYYY-MM-DD": ~pl.col(SECURITY).str.contains(r"^[A-Z]{2}:[^\s:@]+@\d{4}-\d{2}-\d{2}$")},
)

TICKER_HISTORY = Table(
    name="ticker history",
    columns={
        SECURITY: pl.String,
        TICKER: pl.String,
        FIRST_DAY: pl.Date,
        LAST_DAY: pl.Date,
        FIRST_DAY_KNOWN_AT: pl.Datetime("ns", "UTC"),
        LAST_DAY_KNOWN_AT: pl.Datetime("ns", "UTC"),
        DOUBTS: pl.List(pl.String),
    },
    # An empty first day: the security already had this ticker when our data begins. An empty last day: it still
    # has it when our data ends. Neither is ever filled with the edge of the data.
    key=(SECURITY, FIRST_DAY),
    columns_allowed_empty=(FIRST_DAY, LAST_DAY, FIRST_DAY_KNOWN_AT, LAST_DAY_KNOWN_AT),
    row_problems={"last day before first day": pl.col(LAST_DAY) < pl.col(FIRST_DAY)},
    doubts={
        FIRST_DAY_RESTS_ON_SILENCE: "No rename record marks this first day. Only a long silence of the ticker before it says that a new share began here.",
        LAST_DAY_RESTS_ON_SILENCE: "No rename record marks this last day. Only a long silence of the ticker after it says that the share ended here.",
        RENAME_DAY_DIFFERS_FROM_RECORD: "The rename record is dated on another day. The day here is the one the bars show.",
    },
)

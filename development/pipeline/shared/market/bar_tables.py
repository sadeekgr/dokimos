import polars as pl

from pipeline.shared.table import Table

MARKET_TIME_ZONE = "America/New_York"

TICKER = "ticker"
START = "start"
DAY = "day"
OPEN = "open"
HIGH = "high"
LOW = "low"
CLOSE = "close"
VOLUME = "volume"
TRADES = "trades"

BAR_PROBLEMS = {
    "high below low": pl.col(HIGH) < pl.col(LOW),
    "open outside low to high": (pl.col(OPEN) < pl.col(LOW)) | (pl.col(OPEN) > pl.col(HIGH)),
    "close outside low to high": (pl.col(CLOSE) < pl.col(LOW)) | (pl.col(CLOSE) > pl.col(HIGH)),
    "price not above zero": pl.min_horizontal(OPEN, HIGH, LOW, CLOSE) <= 0,
    "volume below zero": pl.col(VOLUME) < 0,
    "trade count below zero": pl.col(TRADES) < 0,
}

MINUTE_BAR_PROBLEMS = {**BAR_PROBLEMS, "start not on a whole minute": pl.col(START) != pl.col(START).dt.truncate("1m")}

SOURCE_MINUTE_BARS = Table(
    name="source minute bars",
    columns={
        TICKER: pl.String,
        START: pl.Datetime("ns", "UTC"),
        DAY: pl.Date,
        OPEN: pl.Float64,
        HIGH: pl.Float64,
        LOW: pl.Float64,
        CLOSE: pl.Float64,
        VOLUME: pl.Float64,
        TRADES: pl.Int64,
    },
    key=(TICKER, START),
    column_formulas={DAY: pl.col(START).dt.convert_time_zone(MARKET_TIME_ZONE).dt.date()},
    columns_allowed_empty=(TRADES,),
    row_problems=MINUTE_BAR_PROBLEMS,
    subject_column=TICKER,
    period_column=DAY,
)

SOURCE_DAILY_BARS = Table(
    name="source daily bars",
    columns={
        TICKER: pl.String,
        DAY: pl.Date,
        OPEN: pl.Float64,
        HIGH: pl.Float64,
        LOW: pl.Float64,
        CLOSE: pl.Float64,
        VOLUME: pl.Float64,
        TRADES: pl.Int64,
    },
    key=(TICKER, DAY),
    columns_allowed_empty=(TRADES,),
    row_problems=BAR_PROBLEMS,
    subject_column=TICKER,
    period_column=DAY,
)

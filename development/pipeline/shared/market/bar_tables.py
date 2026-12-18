import polars as pl

from pipeline.shared.table import (
    DOUBTS, MEANING_OF_DOUBTS, MOMENT, RANGE, SOURCE, SOURCES_DIFFER, SOURCES_SPLIT, Table, TimesOfValues, meanings_of_the_choice_doubts,
)

MARKET_TIME_ZONE = "America/New_York"

TICKER = "ticker"
# Our tickers are spelled as Alpaca and the membership file spell them: a share class follows a dot (BF.B).
SHARE_CLASS_SEPARATOR = "."
SECURITY = "security"
MEANING_OF_SECURITY = "The security, by its name in securities."
START = "start"
DAY = "day"
OPEN = "open"
HIGH = "high"
LOW = "low"
CLOSE = "close"
VOLUME = "volume"
TRADES = "trades"
PRICES = (OPEN, HIGH, LOW, CLOSE)

DAY_OF_THE_MINUTE = pl.col(START).dt.convert_time_zone(MARKET_TIME_ZONE).dt.date()

FROM_A_LESS_TRUSTED_SOURCE = "from_a_less_trusted_source"

PRICE_AND_VOLUME_PROBLEMS = {
    "high below low": pl.col(HIGH) < pl.col(LOW),
    "open outside low to high": (pl.col(OPEN) < pl.col(LOW)) | (pl.col(OPEN) > pl.col(HIGH)),
    "close outside low to high": (pl.col(CLOSE) < pl.col(LOW)) | (pl.col(CLOSE) > pl.col(HIGH)),
    "price not above zero": pl.min_horizontal(OPEN, HIGH, LOW, CLOSE) <= 0,
    "volume below zero": pl.col(VOLUME) < 0,
}

BAR_PROBLEMS = {**PRICE_AND_VOLUME_PROBLEMS, "trade count below zero": pl.col(TRADES) < 0}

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
    column_formulas={DAY: DAY_OF_THE_MINUTE},
    columns_allowed_empty=(TRADES,),
    row_problems=MINUTE_BAR_PROBLEMS,
    subject_column=TICKER,
    period_column=DAY,
)

MINUTE_BARS = Table(
    name="minute bars",
    columns={
        SECURITY: pl.String,
        START: pl.Datetime("ns", "UTC"),
        OPEN: pl.Float64,
        HIGH: pl.Float64,
        LOW: pl.Float64,
        CLOSE: pl.Float64,
        VOLUME: pl.Float64,
        TRADES: pl.Int64,
        SOURCE: pl.String,
        DOUBTS: pl.List(pl.String),
    },
    key=(SECURITY, START),
    columns_allowed_empty=(TRADES,),
    row_problems=MINUTE_BAR_PROBLEMS,
    doubts={
        SOURCES_DIFFER: "Another vendor holds this minute too, and no two vendors agree on its prices within the margin. The bar is from the most trusted source that holds the minute.",
        SOURCES_SPLIT: "Two or more vendors agree on the bar taken, and two or more others agree on another bar. The bar more vendors agree on is taken; between equals, the very same numbers first, then the more trusted source.",
        FROM_A_LESS_TRUSTED_SOURCE: "The most trusted source holds no bar for this minute, and no other vendor confirms the bar taken. The source column names where it is from. Such a bar is in the set only when its prices lie within what the other datasets show for the security on that day, the day before and the day after.",
    },
    meaning="One minute in which the security traded. A minute with no trade has no row.",
    column_meanings={
        SECURITY: MEANING_OF_SECURITY,
        START: "The minute's start, in UTC. The bar holds the trades of the minute from its start.",
        OPEN: "The minute's first traded price, as traded: nothing is adjusted for a later split or dividend.",
        HIGH: "The minute's highest traded price, as traded.",
        LOW: "The minute's lowest traded price, as traded.",
        CLOSE: "The minute's last traded price, as traded.",
        VOLUME: "The shares traded in the minute. Parts of a share count.",
        TRADES: "The number of trades in the minute. Empty where the source gives no count.",
        SOURCE: "The source the bar was taken from.",
        DOUBTS: MEANING_OF_DOUBTS,
    },
    times=(TimesOfValues((OPEN, HIGH, LOW, CLOSE, VOLUME, TRADES), RANGE, "the minute from start", "at the minute's end, by rule: there is no column"),),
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

END = "end"
OPEN_KNOWN_AT = "open_known_at"
CLOSE_KNOWN_AT = "close_known_at"
DAILY_VALUES = (*PRICES, VOLUME)

OPEN_MINUTE_APPROXIMATE = "open_minute_approximate"
OPEN_MINUTE_NOT_FOUND = "open_minute_not_found"
CLOSE_MINUTE_UNCERTAIN = "close_minute_uncertain"
CLOSE_MINUTE_APPROXIMATE = "close_minute_approximate"
CLOSE_MINUTE_NOT_FOUND = "close_minute_not_found"
HIGH_NOT_REACHED_IN_MINUTE_BARS = "high_not_reached_in_minute_bars"
LOW_NOT_REACHED_IN_MINUTE_BARS = "low_not_reached_in_minute_bars"
MINUTE_BARS_BEYOND_HIGH = "minute_bars_beyond_high"
MINUTE_BARS_BEYOND_LOW = "minute_bars_beyond_low"
VOLUME_BELOW_THE_MINUTE_BARS_LEFT_OUT = "volume_below_the_minute_bars_left_out"
VOLUME_SOURCE = f"{VOLUME}_source"

DAILY_BARS = Table(
    name="daily bars",
    columns={
        SECURITY: pl.String,
        DAY: pl.Date,
        START: pl.Datetime("ns", "UTC"),
        END: pl.Datetime("ns", "UTC"),
        OPEN: pl.Float64,
        HIGH: pl.Float64,
        LOW: pl.Float64,
        CLOSE: pl.Float64,
        VOLUME: pl.Float64,
        OPEN_KNOWN_AT: pl.Datetime("ns", "UTC"),
        CLOSE_KNOWN_AT: pl.Datetime("ns", "UTC"),
        **{f"{value}_source": pl.String for value in DAILY_VALUES},
        DOUBTS: pl.List(pl.String),
    },
    key=(SECURITY, DAY),
    columns_allowed_empty=(OPEN_KNOWN_AT, CLOSE_KNOWN_AT, VOLUME, VOLUME_SOURCE),
    row_problems={
        **PRICE_AND_VOLUME_PROBLEMS,
        "volume or its source empty, and no volume was left out": (pl.col(VOLUME).is_null() | pl.col(VOLUME_SOURCE).is_null()) & ~pl.col(DOUBTS).list.contains(VOLUME_BELOW_THE_MINUTE_BARS_LEFT_OUT),
        "session does not end after it starts": pl.col(END) <= pl.col(START),
        "open known before the session starts": pl.col(OPEN_KNOWN_AT) <= pl.col(START),
        "close known before the session ends": pl.col(CLOSE_KNOWN_AT) < pl.col(END),
        "known time not on a whole minute": (pl.col(OPEN_KNOWN_AT) != pl.col(OPEN_KNOWN_AT).dt.truncate("1m")) | (pl.col(CLOSE_KNOWN_AT) != pl.col(CLOSE_KNOWN_AT).dt.truncate("1m")),
    },
    doubts={
        **{name: meaning for value in DAILY_VALUES for name, meaning in meanings_of_the_choice_doubts(f"the {value}", f"{value}_").items()},
        OPEN_MINUTE_APPROXIMATE: "No session minute holds the official open. It counts as known at the end of the first session minute that comes within the margin of it.",
        OPEN_MINUTE_NOT_FOUND: "No session minute holds the official open or comes within the margin of it. open_known_at is empty.",
        CLOSE_MINUTE_UNCERTAIN: "A minute soon after the session's close holds the official close, but it is not the busiest minute after the close, or it carries very little of the day's volume. It may not be the closing auction.",
        CLOSE_MINUTE_APPROXIMATE: "No minute soon after the session's close holds the official close. It counts as known at the end of the latest minute that comes within the margin of it, and not before the session's close.",
        CLOSE_MINUTE_NOT_FOUND: "No minute holds the official close or comes within the margin of it. close_known_at is empty.",
        HIGH_NOT_REACHED_IN_MINUTE_BARS: "The official high lies above every session minute, the open and the close, by more than the margin.",
        LOW_NOT_REACHED_IN_MINUTE_BARS: "The official low lies below every session minute, the open and the close, by more than the margin.",
        MINUTE_BARS_BEYOND_HIGH: "A session minute goes above the official high by more than the margin.",
        MINUTE_BARS_BEYOND_LOW: "A session minute goes below the official low by more than the margin.",
        VOLUME_BELOW_THE_MINUTE_BARS_LEFT_OUT: (
            "A source's volume for the day is under the least percentage of the session's minute volume that the set states a whole day holds: another security's day, or"
            " part of one. It was left out. The volume is chosen among the other sources; where none is left, it and its source are empty."
        ),
    },
    meaning="One regular session of one security: its official open, high, low, close and volume.",
    column_meanings={
        SECURITY: MEANING_OF_SECURITY,
        DAY: "The session's day, in New York.",
        START: "The session's open, in UTC: 09:30 in New York.",
        END: "The session's close, in UTC: 16:00 in New York, 13:00 on a half day.",
        OPEN: "The official open, the price of the opening auction, as traded: nothing is adjusted for a later split or dividend.",
        HIGH: "The session's highest price, as the daily sources give it.",
        LOW: "The session's lowest price, as the daily sources give it.",
        CLOSE: "The official close, the price of the closing auction, as traded.",
        VOLUME: "The shares traded in the session, as the daily sources give it. Empty only where every source's volume was left out (the doubt volume_below_the_minute_bars_left_out).",
        OPEN_KNOWN_AT: (
            "When the official open became known: the end of the first session minute whose range holds it, stored as the start of the next minute."
            " Empty where no minute comes near it."
        ),
        CLOSE_KNOWN_AT: (
            "When the official close became known: the end of the busiest minute, in the 30 minutes from the session's close, whose range holds it,"
            " stored as the start of the next minute. Empty where no minute comes near it."
        ),
        **{f"{value}_source": f"The source the {value} was taken from." for value in DAILY_VALUES},
        DOUBTS: MEANING_OF_DOUBTS,
    },
    times=(
        TimesOfValues((OPEN,), MOMENT, "start, the session's open", "open_known_at"),
        TimesOfValues((CLOSE,), MOMENT, "end, the session's close", "close_known_at"),
        TimesOfValues((HIGH, LOW, VOLUME), RANGE, "from start to end", "close_known_at"),
    ),
)

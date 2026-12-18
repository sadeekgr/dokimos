import polars as pl

from pipeline.shared.market.bar_tables import DAY, MARKET_TIME_ZONE
from pipeline.shared.table import MOMENT, Table, TimesOfValues

PRE_MARKET_START = "pre_market_start"
SESSION_START = "session_start"
SESSION_END = "session_end"
AFTER_HOURS_END = "after_hours_end"
MOMENTS_OF_A_DAY = (PRE_MARKET_START, SESSION_START, SESSION_END, AFTER_HOURS_END)

SESSION_PROBLEMS = {
    "session does not end after it starts": pl.col(SESSION_END) <= pl.col(SESSION_START),
    "session starts on another day": pl.col(SESSION_START).dt.convert_time_zone(MARKET_TIME_ZONE).dt.date() != pl.col(DAY),
}

SOURCE_SESSIONS = Table(
    name="source sessions",
    columns={DAY: pl.Date, SESSION_START: pl.Datetime("ns", "UTC"), SESSION_END: pl.Datetime("ns", "UTC")},
    key=(DAY,),
    row_problems=SESSION_PROBLEMS,
    period_column=DAY,
)

SESSIONS = Table(
    name="sessions",
    columns={DAY: pl.Date, **{moment: pl.Datetime("ns", "UTC") for moment in MOMENTS_OF_A_DAY}},
    key=(DAY,),
    row_problems={
        **SESSION_PROBLEMS,
        "pre-market starts after the session starts": pl.col(PRE_MARKET_START) > pl.col(SESSION_START),
        "after hours end before the session ends": pl.col(AFTER_HOURS_END) < pl.col(SESSION_END),
    },
    period_column=DAY,
    meaning=(
        "One market day of the exchange, with the four moments that divide it: pre-market from pre_market_start, the regular session from session_start to session_end,"
        " after hours until after_hours_end. The end of each span is not included. A day of the set's window with no row is closed throughout."
    ),
    column_meanings={
        DAY: "The market day, in New York.",
        PRE_MARKET_START: "When pre-market trading starts, in UTC: the time of day the set states, in New York. A bar that starts at this moment is inside the day's hours.",
        SESSION_START: "The regular session's open, in UTC, from the exchange's calendar.",
        SESSION_END: "The regular session's close, in UTC, from the exchange's calendar. It is earlier on a half day.",
        AFTER_HOURS_END: (
            "When after-hours trading ends, in UTC: the length of time the set states after the session's close, so it is earlier on a half day."
            " A bar that starts at this moment is outside the day's hours."
        ),
    },
    times=(TimesOfValues(MOMENTS_OF_A_DAY, MOMENT, "each is the moment itself", "not stored: the calendar gives no day on which a day's hours were announced"),),
)

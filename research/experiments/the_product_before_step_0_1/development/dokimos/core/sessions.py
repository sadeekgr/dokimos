from pathlib import Path

import polars as pl

from dokimos.core.moments import as_moments

DAY = "day"
PRE_MARKET_START = "pre_market_start"
SESSION_START = "session_start"
SESSION_END = "session_end"
AFTER_HOURS_END = "after_hours_end"

PRE_MARKET, REGULAR, AFTER_HOURS, CLOSED = "pre-market", "regular", "after-hours", "closed"
SESSION_TYPE = "session_type"
SESSION_TYPES = pl.Enum([PRE_MARKET, REGULAR, AFTER_HOURS, CLOSED])
TYPE_OF_THE_SPAN_EACH_MOMENT_BEGINS = {PRE_MARKET_START: PRE_MARKET, SESSION_START: REGULAR, SESSION_END: AFTER_HOURS, AFTER_HOURS_END: CLOSED}


def sessions_read_from(parquet_file):
    return as_moments(pl.read_parquet(parquet_file), list(TYPE_OF_THE_SPAN_EACH_MOMENT_BEGINS), Path(parquet_file).name).sort(DAY)


# The spans the moments of the sessions begin, in the order they begin. Where one day's hours end as the next day's
# begin, the earlier day's span comes first, so the moment begins the later day's.
def spans_of_the_sessions(sessions):
    spans_begun_by_each_moment = [
        sessions.select(
            pl.col(moment).alias("begins"), DAY, pl.lit(place, dtype=pl.UInt32).alias("place_in_the_day"), pl.lit(session_type, dtype=SESSION_TYPES).alias(SESSION_TYPE),
        )
        for place, (moment, session_type) in enumerate(TYPE_OF_THE_SPAN_EACH_MOMENT_BEGINS.items())
    ]
    return pl.concat(spans_begun_by_each_moment).sort("begins", DAY, "place_in_the_day")


def session_types(moments, sessions):
    spans = spans_of_the_sessions(sessions)
    spans_begun = spans["begins"].search_sorted(moments, side="right").cast(pl.Int64)
    in_the_days_the_sessions_state = (spans_begun > 0) & (spans_begun < spans.height)
    place_of_the_span = pl.select(pl.when(in_the_days_the_sessions_state).then(spans_begun - 1)).to_series()
    return spans[SESSION_TYPE].gather(place_of_the_span).alias(SESSION_TYPE)

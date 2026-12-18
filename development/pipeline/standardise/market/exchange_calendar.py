import exchange_calendars
import polars as pl

from pipeline.shared.market.bar_tables import DAY
from pipeline.shared.market.session_tables import SESSION_END, SESSION_START, SOURCE_SESSIONS


def sessions_of_an_exchange(exchange, first_day, last_day):
    calendar = exchange_calendars.get_calendar(exchange)
    first_known, last_known = calendar.first_session.date(), calendar.last_session.date()
    if first_day < first_known or last_day > last_known:
        raise ValueError(f"the calendar of {exchange} knows the days {first_known} to {last_known}, not all of {first_day} to {last_day}")
    schedule = calendar.schedule.loc[str(first_day):str(last_day)]
    if schedule["break_start"].notna().any():
        raise ValueError(f"{exchange} stops trading in the middle of a session, which the sessions table cannot state")
    sessions = pl.DataFrame({DAY: schedule.index, SESSION_START: schedule["open"], SESSION_END: schedule["close"]})
    return sessions.select([pl.col(column).cast(column_type) for column, column_type in SOURCE_SESSIONS.columns.items()]).sort(SOURCE_SESSIONS.key)

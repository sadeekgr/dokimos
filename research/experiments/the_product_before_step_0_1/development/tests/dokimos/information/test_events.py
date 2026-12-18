import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from dokimos.data.declarations import END_OF_THE_DAY_S_HOURS, Dataset, EventsTable, KnownTime, dataset_declared_in
from dokimos.data.universes import Universe
from dokimos.information.context import Context, ServedDataset
from dokimos.information.working_copy import WorkingCopy

DATA = Path(__file__).resolve().parents[4] / "archive" / "data"
REFINED_SET = DATA / "refined" / "sp500"
ITS_DECLARATION = Path(__file__).resolve().parents[3] / "configs" / "datasets" / "sp500.json"
MOMENT = pl.Datetime("ns", "UTC")
SESSIONS = {"day": pl.Date, "pre_market_start": MOMENT, "session_start": MOMENT, "session_end": MOMENT, "after_hours_end": MOMENT}

# A dataset that is no market set: funds, a calendar of days from eight to four, and the payouts each fund made.
# Monday the 22nd to Friday the 26th of November 2021, and Monday the 29th.
MONDAY, TUESDAY, WEDNESDAY, THURSDAY, FRIDAY, SATURDAY, NEXT_MONDAY, DAY_AFTER_THE_LAST_SESSION = [date(2021, 11, day) for day in (22, 23, 24, 25, 26, 27, 29, 30)]
PAYOUTS = EventsTable(name="payouts", subject="fund", takes_effect="paid_on", known_at="announced_at", values=("amount", "kind", "note"))
FUNDS = Dataset(name="funds", subjects_table="funds", subjects_column="fund", sessions_table="calendar", series=(), events=(PAYOUTS,))


def at(day, hour, minute=0):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=timezone.utc)


def nanoseconds(moment):
    return pl.Series([moment], dtype=MOMENT).dt.epoch("ns").item()


def funds_in(data_folder):
    folder = data_folder / "refined" / "funds"
    folder.mkdir(parents=True)
    pl.DataFrame({"fund": ["F1", "F2", "F3", "F4"]}).write_parquet(folder / "funds.parquet")
    days = [(day, at(day, 8), at(day, 8), at(day, 16), at(day, 16)) for day in (MONDAY, TUESDAY, WEDNESDAY, THURSDAY, FRIDAY, NEXT_MONDAY)]
    pl.DataFrame(days, schema=SESSIONS, orient="row").write_parquet(folder / "calendar.parquet")
    payouts = [
        ("F1", TUESDAY, at(MONDAY, 10), 1.0, "cash", None),
        ("F1", THURSDAY, None, 2.0, "cash", "never announced"),
        ("F1", FRIDAY, at(WEDNESDAY, 9), 3.0, "units", None),
        ("F2", WEDNESDAY, at(FRIDAY, 12), 6.0, "cash", "announced after it was paid"),
        ("F2", SATURDAY, None, 5.0, "units", "paid on a day with no session"),
        ("F3", DAY_AFTER_THE_LAST_SESSION, None, 9.0, "cash", None),
        ("F4", TUESDAY, at(THURSDAY, 10), 7.0, "cash", None),
        ("F4", WEDNESDAY, at(MONDAY, 12), 8.0, "cash", None),
        ("F4", DAY_AFTER_THE_LAST_SESSION, None, 9.5, "cash", None),
    ]
    columns = {"fund": pl.String, "paid_on": pl.Date, "announced_at": MOMENT, "amount": pl.Float64, "kind": pl.String, "note": pl.String}
    pl.DataFrame(payouts, schema=columns, orient="row").write_parquet(folder / "payouts.parquet")
    return folder


def amounts_known(funds, moment, **asked):
    return Context([funds], moment).events("payouts", values=("amount",), subjects=["F1", "F2", "F3"], **asked)["amount"].to_list()


def test_an_event_is_served_from_when_it_became_known_or_from_the_start_of_the_day_it_takes_effect_where_that_is_not_known(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        assert amounts_known(funds, nanoseconds(at(MONDAY, 10)) - 1) == []
        as_the_first_is_announced = Context([funds], at(MONDAY, 10)).events("payouts", subjects=["F1", "F2", "F3"])
        announced_event_is_seen_before_it_takes_effect = as_the_first_is_announced.rows() == [("F1", TUESDAY, 1.0, "cash", None)]
        assert announced_event_is_seen_before_it_takes_effect
        assert as_the_first_is_announced.schema == {"fund": pl.String, "paid_on": pl.Date, "amount": pl.Float64, "kind": pl.String, "note": pl.String}
        they_come_by_when_each_became_known = amounts_known(funds, at(WEDNESDAY, 9)) == [1.0, 3.0] and amounts_known(funds, nanoseconds(at(WEDNESDAY, 9)) - 1) == [1.0]
        assert they_come_by_when_each_became_known
        one_never_announced_is_served_as_its_day_starts = amounts_known(funds, nanoseconds(at(THURSDAY, 8)) - 1) == [1.0, 3.0] and amounts_known(funds, at(THURSDAY, 8)) == [1.0, 3.0, 2.0]
        assert one_never_announced_is_served_as_its_day_starts
        one_announced_after_its_day_waits_for_the_announcement = amounts_known(funds, nanoseconds(at(FRIDAY, 12)) - 1) == [1.0, 3.0, 2.0] and amounts_known(funds, at(FRIDAY, 12)) == [1.0, 3.0, 2.0, 6.0]
        assert one_announced_after_its_day_waits_for_the_announcement
        day_with_no_session_starts_as_the_next_session_does = amounts_known(funds, at(SATURDAY, 12)) == [1.0, 3.0, 2.0, 6.0] and amounts_known(funds, at(NEXT_MONDAY, 8)) == [1.0, 3.0, 2.0, 6.0, 5.0]
        assert day_with_no_session_starts_as_the_next_session_does
        long_after = Context([funds], datetime(2030, 1, 1, tzinfo=timezone.utc))
        day_after_the_last_session_never_starts = long_after.events("payouts", subjects=["F3"]).height == 0 and long_after.read_one_by_one == [("funds", "payouts", "F3", "payouts.parquet")]
        assert day_after_the_last_session_never_starts
        read_one_by_one_they_still_come_by_when_each_became_known = long_after.events("payouts", values=("amount",), subjects=["F4"])["amount"].to_list() == [8.0, 7.0]
        assert read_one_by_one_they_still_come_by_when_each_became_known and long_after.read_one_by_one[1:] == [("funds", "payouts", "F4", "payouts.parquet")]
        every_value_in_the_order_asked = long_after.events("payouts", values=("note", "amount"), subjects=["F2"]).rows()
        assert every_value_in_the_order_asked == [("F2", WEDNESDAY, "announced after it was paid", 6.0), ("F2", SATURDAY, "paid on a day with no session", 5.0)]
        its_bytes_lie_in_the_run_s_copy = [path.name for path in (working_copy.folder / funds.declared_as / "refined" / "funds").iterdir()] == ["payouts.arrow"]
        assert its_bytes_lie_in_the_run_s_copy


def test_a_read_of_events_says_which_it_served_by_the_rule_and_its_limits_count_from_when_each_became_known(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        on_thursday = Context([funds], at(THURSDAY, 8))
        on_thursday.events("payouts", values=("kind", "amount"), subjects=["F1", "F2"])
        assert on_thursday.served_by_the_fallback == [("funds", "payouts", "F1", THURSDAY, "kind"), ("funds", "payouts", "F1", THURSDAY, "amount")]
        on_thursday.events("payouts", subjects=["F1"])
        assert on_thursday.served_by_the_fallback[2:] == [("funds", "payouts", "F1", THURSDAY, "note")]
        at_noon_on_the_next_monday = at(NEXT_MONDAY, 12)
        last_known_of_each = amounts_known(funds, at_noon_on_the_next_monday, lookback=1) == [2.0, 5.0]
        those_known_in_the_last_three_days = amounts_known(funds, at_noon_on_the_next_monday, lookback=timedelta(days=3)) == [6.0, 5.0]
        assert last_known_of_each and those_known_in_the_last_three_days
        assert amounts_known(funds, at_noon_on_the_next_monday, lookback=timedelta(days=3) - timedelta(microseconds=1)) == [5.0]
        since_a_day_is_since_its_start = amounts_known(funds, at_noon_on_the_next_monday, since=THURSDAY) == [2.0, 6.0, 5.0]
        before_a_moment_leaves_out_one_known_at_it = amounts_known(funds, at_noon_on_the_next_monday, until=at(WEDNESDAY, 9)) == [1.0]
        assert since_a_day_is_since_its_start and before_a_moment_leaves_out_one_known_at_it
        assert amounts_known(funds, at_noon_on_the_next_monday, lookback=1, until=at(THURSDAY, 8)) == [3.0]


def test_events_are_read_for_the_universe_and_refused_where_the_table_or_the_value_is_not_declared(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        two_named = Universe(name="two", dataset="funds", subjects=("F2", "F3"))
        of_the_universe = Context([funds], datetime(2030, 1, 1, tzinfo=timezone.utc), universe=two_named).events("payouts", values=("amount",))
        assert of_the_universe.rows() == [("F2", WEDNESDAY, 6.0), ("F2", SATURDAY, 5.0)]
        context = Context([funds], at(NEXT_MONDAY, 12))
        with pytest.raises(ValueError, match="the events dividends: the datasets that can answer are none, and the read names none"):
            context.events("dividends", subjects=["F1"])
        with pytest.raises(ValueError, match="payouts serves amount, kind, note, each asked for once: asked for paid_on"):
            context.events("payouts", values=("paid_on",), subjects=["F1"])
        with pytest.raises(ValueError, match="this Context was given no universe"):
            context.events("payouts")
        with pytest.raises(KeyError, match="F9"):
            context.events("payouts", subjects=["F9"])


def test_a_value_of_an_event_with_a_known_time_of_its_own_is_empty_until_the_end_of_the_hours_of_its_own_day(tmp_path):
    folder = funds_in(tmp_path)
    handouts = [
        ("F1", TUESDAY, at(MONDAY, 10), 0.5, 8.0, THURSDAY),
        ("F1", FRIDAY, None, 0.25, 4.0, FRIDAY),
        ("F2", TUESDAY, None, 1.0, None, None),
        ("F3", WEDNESDAY, None, 2.0, 6.0, SATURDAY),
        ("F4", FRIDAY, None, 0.5, 9.0, WEDNESDAY),
    ]
    columns = {"fund": pl.String, "handed_on": pl.Date, "announced_at": MOMENT, "units": pl.Float64, "price": pl.Float64, "priced_on": pl.Date}
    pl.DataFrame(handouts, schema=columns, orient="row").write_parquet(folder / "handouts.parquet")
    price_by_a_rule_of_its_own_day = KnownTime(("price", "priced_on"), when_empty=END_OF_THE_DAY_S_HOURS, day="priced_on", served_from="price_served_from")
    table = EventsTable(name="handouts", subject="fund", takes_effect="handed_on", known_at="announced_at", values=("units",), known_later=(price_by_a_rule_of_its_own_day,))
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(Dataset(name="funds", subjects_table="funds", subjects_column="fund", sessions_table="calendar", series=(), events=(table,)), folder, working_copy)
        as_it_is_announced = Context([funds], at(MONDAY, 10))
        event_is_seen_with_its_price_still_empty = as_it_is_announced.events("handouts", subjects=["F1"]).rows() == [("F1", TUESDAY, 0.5, None, None)]
        assert event_is_seen_with_its_price_still_empty and as_it_is_announced.events("handouts", values=("price",), subjects=["F1"]).height == 0
        as_thursday_s_hours_end = nanoseconds(at(THURSDAY, 16))
        assert Context([funds], as_thursday_s_hours_end - 1).events("handouts", values=("price", "units"), subjects=["F1"]).rows() == [("F1", TUESDAY, None, 0.5)]
        priced = Context([funds], as_thursday_s_hours_end)
        assert priced.events("handouts", subjects=["F1"]).rows() == [("F1", TUESDAY, 0.5, 8.0, THURSDAY)]
        assert priced.served_by_the_fallback == [("funds", "handouts", "F1", TUESDAY, "price"), ("funds", "handouts", "F1", TUESDAY, "priced_on")]
        assert priced.events("handouts", values=("price",), subjects=["F1"]).rows() == [("F1", TUESDAY, 8.0)]
        on_friday = Context([funds], at(FRIDAY, 9))
        one_priced_on_its_own_day_waits_for_that_day_s_end = on_friday.events("handouts", values=("units", "price"), subjects=["F1"]).rows() == [("F1", TUESDAY, 0.5, 8.0), ("F1", FRIDAY, 0.25, None)]
        assert one_priced_on_its_own_day_waits_for_that_day_s_end
        priced_two_days_before_it_is_known, as_it_becomes_known = Context([funds], at(THURSDAY, 12)), Context([funds], at(FRIDAY, 8))
        no_value_of_an_event_is_served_before_the_event = priced_two_days_before_it_is_known.events("handouts", subjects=["F4"]).height == 0
        assert no_value_of_an_event_is_served_before_the_event and priced_two_days_before_it_is_known.events("handouts", values=("price",), subjects=["F4"]).height == 0
        assert as_it_becomes_known.events("handouts", subjects=["F4"]).rows() == [("F4", FRIDAY, 0.5, 9.0, WEDNESDAY)]
        long_after = Context([funds], datetime(2030, 1, 1, tzinfo=timezone.utc))
        every_one = long_after.events("handouts", values=("units", "price"), subjects=["F1", "F2", "F3"]).rows()
        one_never_priced_and_one_priced_on_a_day_with_no_session_keep_an_empty_price = every_one == [("F1", TUESDAY, 0.5, 8.0), ("F1", FRIDAY, 0.25, 4.0), ("F2", TUESDAY, 1.0, None), ("F3", WEDNESDAY, 2.0, None)]
        assert one_never_priced_and_one_priced_on_a_day_with_no_session_keep_an_empty_price
        their_rows_are_looked_at_one_by_one = long_after.read_one_by_one == [("funds", "handouts", "F2", "handouts.parquet"), ("funds", "handouts", "F3", "handouts.parquet")]
        assert their_rows_are_looked_at_one_by_one and long_after.events("handouts", values=("price",), subjects=["F2", "F3"]).height == 0
        limits_count_from_when_the_event_became_known = long_after.events("handouts", values=("price",), subjects=["F1"], until=at(FRIDAY, 8)).rows() == [("F1", TUESDAY, 8.0)]
        assert limits_count_from_when_the_event_became_known


# A handout of Friday, with no moment of its announcing stored, so served as Friday starts; the price of what it hands
# out is stored with a known time of its own, Monday's close, earlier than the event's.
def test_a_value_of_an_event_stored_with_a_known_time_of_its_own_is_never_served_before_the_event(tmp_path):
    folder = funds_in(tmp_path)
    columns = {"fund": pl.String, "handed_on": pl.Date, "announced_at": MOMENT, "units": pl.Float64, "price": pl.Float64, "price_known_at": MOMENT}
    pl.DataFrame([("F1", FRIDAY, None, 0.5, 8.0, at(MONDAY, 16))], schema=columns, orient="row").write_parquet(folder / "handouts.parquet")
    price_known_at_a_moment_of_its_own = KnownTime(("price",), column="price_known_at", served_from="price_served_from")
    table = EventsTable(name="handouts", subject="fund", takes_effect="handed_on", known_at="announced_at", values=("units",), known_later=(price_known_at_a_moment_of_its_own,))
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(Dataset(name="funds", subjects_table="funds", subjects_column="fund", sessions_table="calendar", events=(table,)), folder, working_copy)
        priced_before_the_event_is_known = Context([funds], at(TUESDAY, 12)).events("handouts", values=("price",), subjects=["F1"])
        as_the_event_is_served = Context([funds], at(FRIDAY, 8)).events("handouts", values=("price",), subjects=["F1"]).rows()
        assert priced_before_the_event_is_known.height == 0 and as_the_event_is_served == [("F1", FRIDAY, 8.0)]
    with pytest.raises(ValueError, match="price known later than the event is never served before it, so it is served from a column of the copy, which served_from names"):
        EventsTable(name="handouts", subject="fund", takes_effect="handed_on", known_at="announced_at", values=("units",), known_later=(KnownTime(("price",), column="price_known_at"),))


def test_an_event_announced_before_the_dataset_s_first_day_is_known_before_it(tmp_path):
    folder = funds_in(tmp_path)
    announced_the_week_before = pl.DataFrame(
        [("F1", MONDAY, datetime(2021, 11, 15, 9, 0, tzinfo=timezone.utc), 0.5, "cash", None)],
        schema={"fund": pl.String, "paid_on": pl.Date, "announced_at": MOMENT, "amount": pl.Float64, "kind": pl.String, "note": pl.String}, orient="row",
    )
    pl.concat([announced_the_week_before, pl.read_parquet(folder / "payouts.parquet")]).write_parquet(folder / "payouts.parquet")
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, folder, working_copy)
        friday_before_the_first_session = datetime(2021, 11, 19, 12, 0, tzinfo=timezone.utc)
        assert amounts_known(funds, friday_before_the_first_session) == [0.5]
        assert amounts_known(funds, at(NEXT_MONDAY, 12), until=friday_before_the_first_session) == [0.5]
        assert amounts_known(funds, datetime(2021, 11, 15, 8, 59, tzinfo=timezone.utc)) == []


def test_a_dataset_that_states_no_sessions_cannot_serve_an_event_from_the_start_of_its_day_and_events_in_several_files_are_not_read_yet(tmp_path):
    folder = funds_in(tmp_path)
    with_no_sessions = Dataset(name="funds", subjects_table="funds", subjects_column="fund", series=(), events=(PAYOUTS,))
    with WorkingCopy(tmp_path) as working_copy:
        with pytest.raises(ValueError, match="payouts serves a value from the start of the day it takes effect, and its dataset states no sessions"):
            Context([ServedDataset(with_no_sessions, folder, working_copy)], at(NEXT_MONDAY, 12)).events("payouts", subjects=["F1"])
        whole = pl.read_parquet(folder / "payouts.parquet")
        (folder / "payouts.parquet").unlink()
        (folder / "payouts").mkdir()
        whole.head(3).write_parquet(folder / "payouts" / "year=2021.parquet")
        whole.tail(3).write_parquet(folder / "payouts" / "year=2022.parquet")
        with pytest.raises(ValueError, match="payouts lies in 2 files: events cut into several files are not read yet"):
            Context([ServedDataset(FUNDS, folder, working_copy)], at(NEXT_MONDAY, 12)).events("payouts", subjects=["F1"])
        (folder / "payouts" / "year=2022.parquet").unlink()
        cut_into_one_file_it_is_read = Context([ServedDataset(FUNDS, folder, working_copy)], at(NEXT_MONDAY, 12)).events("payouts", values=("amount",), subjects=["F1"])["amount"].to_list()
        assert cut_into_one_file_it_is_read == [1.0, 3.0, 2.0]


def in_new_york(*moment):
    return datetime(*moment, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)


AMAZON, AGILENT = "US:AMZN@2021-01-04", "US:A@2021-01-04"


@pytest.fixture(scope="module")
def real_set():
    if not (REFINED_SET / "sessions.parquet").exists():
        pytest.skip(f"the refined set is not on this machine: {REFINED_SET}")
    with WorkingCopy(DATA) as working_copy:
        yield ServedDataset(dataset_declared_in(ITS_DECLARATION), REFINED_SET, working_copy)


# The reference: a plain Polars query on the table's Parquet file. An event is served from its known time, or where
# that is empty from the pre-market start of the first session on or after the day it takes effect. It is known once
# that moment is at or before now, and a read's limits count from it. The events come by security, then by it. A value
# with a known time of its own is served from the end of the hours of its own day, never before its event, and is
# empty until then; a row is shown once a value asked for is known.
def events_by_a_plain_polars_query(set_folder, table, securities, values, now, lookback=None, since=None, until=None):
    sessions = pl.read_parquet(set_folder / "sessions.parquet").sort("day")
    starts = sessions.select(pl.col("day").alias("session_day"), "pre_market_start")
    rows = pl.read_parquet(set_folder / f"{table.name}.parquet").filter(pl.col(table.subject).is_in(securities))
    with_the_start_of_their_day = rows.sort(table.takes_effect, maintain_order=True).join_asof(starts, left_on=table.takes_effect, right_on="session_day", strategy="forward")
    served = with_the_start_of_their_day.with_columns(pl.coalesce(table.known_at, "pre_market_start").dt.epoch("ns").alias("served_from"))
    event_is_known = pl.col("served_from") <= now
    value_asked_for_is_known = [event_is_known] if set(values) & set(table.values) else []
    for known in table.known_later:
        end_of_each_day_s_hours = sessions.select(pl.col("day").alias(known.day), pl.col("after_hours_end").dt.epoch("ns").alias(known.served_from))
        served = served.join(end_of_each_day_s_hours, on=known.day, how="left", maintain_order="left")
        it_is_known = ((pl.col(known.served_from) <= now) & event_is_known).fill_null(False)
        served = served.with_columns([pl.when(it_is_known).then(pl.col(value)).alias(value) for value in known.values])
        if set(values) & set(known.values):
            value_asked_for_is_known.append(it_is_known)
    if len(value_asked_for_is_known) > 1:
        served = served.with_columns([pl.when(event_is_known).then(pl.col(value)).alias(value) for value in table.values])
    served = served.filter(pl.any_horizontal(value_asked_for_is_known))
    if until is not None:
        served = served.filter(pl.col("served_from") < until)
    if since is not None:
        served = served.filter(pl.col("served_from") >= since)
    if isinstance(lookback, timedelta):
        served = served.filter(pl.col("served_from") >= min(now, until or now) - lookback // timedelta(microseconds=1) * 1000)
    in_order = served.sort(table.subject, "served_from", table.takes_effect, maintain_order=True)
    newest = in_order.group_by(table.subject, maintain_order=True).tail(lookback if isinstance(lookback, int) else in_order.height)
    return newest.select(table.subject, table.takes_effect, *values)


def test_on_the_real_set_the_events_of_each_table_read_are_the_ones_a_plain_polars_query_gives(real_set):
    chance, every_security = random.Random(20261125), real_set.name_of_each_code
    rows_of_each_table = {table.name: pl.read_parquet(REFINED_SET / f"{table.name}.parquet").height for table in real_set.declaration.events}
    assert rows_of_each_table == {"splits": 53, "spin_offs": 31, "cash_dividends": 9289, "stock_dividends": 0, "exits": 37}
    long_after = Context([real_set], in_new_york(2027, 6, 1, 12, 0))
    for table in real_set.declaration.events:
        every_event = long_after.events(table.name, subjects=every_security)
        assert every_event.height == rows_of_each_table[table.name] and every_event.columns == [table.subject, table.takes_effect, *table.every_value], table.name
        assert every_event.equals(events_by_a_plain_polars_query(REFINED_SET, table, every_security, table.every_value, long_after.now)), table.name
        for case in range(40):
            now = real_set.pre_market_starts[chance.randrange(len(real_set.pre_market_starts))] + chance.choice([-1, 0, chance.randrange(86_400_000_000_000)])
            securities = chance.choice([every_security, chance.sample(every_security, 60)])
            values = chance.sample(table.every_value, chance.randint(1, len(table.every_value)))
            lookback = chance.choice([None, None, 1, 4, timedelta(days=30), timedelta(days=400)])
            since = chance.choice([None, None, now - chance.randrange(400) * 86_400_000_000_000])
            until = chance.choice([None, None, None, now - chance.randrange(100) * 86_400_000_000_000])
            of_the_context = Context([real_set], now).events(table.name, values=values, subjects=securities, lookback=lookback, since=since, until=until)
            by_polars = events_by_a_plain_polars_query(REFINED_SET, table, securities, values, now, lookback, since, until)
            assert of_the_context.schema == by_polars.schema and of_the_context.equals(by_polars), (table.name, case, now, values, lookback, since, until)
    exits_with_no_price = set(pl.read_parquet(REFINED_SET / "exits.parquet").filter(pl.col("received_price_day").is_null())["security"].to_list())
    price_never_served_has_its_security_read_row_by_row = [("sp500", "exits", security, "exits.parquet") for security in every_security if security in exits_with_no_price]
    assert long_after.read_one_by_one == price_never_served_has_its_security_read_row_by_row and len(exits_with_no_price) == 15
    said_of_each_table = {table.name: sum(1 for said in long_after.served_by_the_fallback if said[1] == table.name) for table in real_set.declaration.events}
    value_of_each_event_with_no_known_time = {"splits": 53 * 1, "spin_offs": 31 * 4 + 31, "cash_dividends": 155 * 3, "stock_dividends": 0, "exits": 37 * 7 + 22}
    assert said_of_each_table == value_of_each_event_with_no_known_time


def test_on_the_real_set_a_split_is_served_as_its_ex_date_starts_and_a_declared_dividend_from_the_end_of_its_declaration_date(real_set):
    minute_before_pre_market, as_it_starts = Context([real_set], in_new_york(2022, 6, 6, 3, 59)), Context([real_set], in_new_york(2022, 6, 6, 4, 0))
    assert minute_before_pre_market.events("splits", subjects=[AMAZON]).height == 0
    assert as_it_starts.events("splits", subjects=[AMAZON]).rows() == [(AMAZON, date(2022, 6, 6), 20.0)]
    assert as_it_starts.served_by_the_fallback == [("sp500", "splits", AMAZON, date(2022, 6, 6), "new_shares_per_old_share")]
    as_the_17th_of_march_ends_in_new_york = nanoseconds(datetime(2021, 3, 18, 4, 0, tzinfo=timezone.utc))
    before, at_it = Context([real_set], as_the_17th_of_march_ends_in_new_york - 1), Context([real_set], as_the_17th_of_march_ends_in_new_york)
    assert before.events("cash_dividends", values=("cash_per_share",), subjects=[AGILENT], lookback=1).rows() == [(AGILENT, date(2021, 1, 4), 0.194)]
    known_eighteen_days_before_its_ex_date = at_it.events("cash_dividends", subjects=[AGILENT], lookback=1).rows() == [(AGILENT, date(2021, 4, 5), 0.194, "USD", date(2021, 4, 28))]
    assert known_eighteen_days_before_its_ex_date and at_it.served_by_the_fallback == []
    dividends = pl.read_parquet(REFINED_SET / "cash_dividends.parquet")
    known_as_their_ex_date_begins = dividends.filter(pl.col("known_at").dt.convert_time_zone("America/New_York").dt.date() >= pl.col("ex_date"))
    assert known_as_their_ex_date_begins.height == 22
    for security, ex_date, known_at in known_as_their_ex_date_begins.select("security", "ex_date", pl.col("known_at").dt.epoch("ns")).rows():
        not_before_it_is_declared = Context([real_set], known_at - 1).events("cash_dividends", values=("cash_per_share",), subjects=[security]).filter(pl.col("ex_date") == ex_date).height == 0
        assert not_before_it_is_declared and Context([real_set], known_at).events("cash_dividends", values=("cash_per_share",), subjects=[security]).filter(pl.col("ex_date") == ex_date).height == 1, security
    exits = pl.read_parquet(REFINED_SET / "exits.parquet")
    on_a_day_with_no_session = exits.filter(~pl.col("effective_date").is_in(real_set.days))
    assert on_a_day_with_no_session.height == 1
    security, its_day = on_a_day_with_no_session.select("security", "effective_date").row(0)
    as_the_next_session_starts = real_set.moment_a_limit_stands_for(its_day)
    assert Context([real_set], as_the_next_session_starts - 1).events("exits", subjects=[security]).height == 0 and Context([real_set], as_the_next_session_starts).events("exits", subjects=[security]).height == 1
    assert Context([real_set], in_new_york(2027, 6, 1, 12, 0)).events("stock_dividends", subjects=[AMAZON]).schema == {"security": pl.String, "ex_date": pl.Date, "shares_paid_per_share_held": pl.Float64}

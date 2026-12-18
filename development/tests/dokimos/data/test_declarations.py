import dataclasses
import json
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

from dokimos.data.declarations import (
    END_OF_THE_DAY_S_HOURS, Dataset, EventsTable, KnownTime, SeriesTable, WhatAHolderGets, dataset_declared_in,
)

REFINED_SET = Path(__file__).resolve().parents[4] / "archive" / "data" / "refined" / "sp500"
ITS_DECLARATION = Path(__file__).resolve().parents[3] / "configs" / "datasets" / "sp500.json"


def test_a_declaration_cannot_be_changed_once_made():
    declared = dataset_declared_in(ITS_DECLARATION)
    for part, name in ((declared, "name"), (declared.series[0], "start"), (declared.series[0].known_times[0], "column"), (declared.events[0], "known_at")):
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(part, name, "something else")


def test_a_dataset_s_declaration_is_read_from_its_file_whatever_it_names_its_tables_and_columns(tmp_path):
    written = {
        "name": "rates", "subjects_table": "instruments", "subjects_column": "id", "sessions": "calendar",
        "events": [{"name": "payouts", "subject": "instrument", "takes_effect": "paid_on", "known_at": "announced_at", "values": ["amount", "note"]}],
        "series": [{
            "name": "prices", "interval": "1day", "subject": "instrument", "time": "date", "start": "opens_at",
            "known_times": [{"values": ["price", "turnover"], "column": "published_at", "step": {"hours": 1, "minutes": 30}}],
        }],
    }
    (tmp_path / "rates.json").write_text(json.dumps(written), encoding="utf-8")
    prices = SeriesTable(name="prices", subject="instrument", time="date", start="opens_at", known_times=(KnownTime(("price", "turnover"), column="published_at", step=timedelta(minutes=90)),), interval="1day")
    payouts = EventsTable(name="payouts", subject="instrument", takes_effect="paid_on", known_at="announced_at", values=("amount", "note"))
    assert dataset_declared_in(tmp_path / "rates.json") == Dataset(name="rates", subjects_table="instruments", subjects_column="id", sessions="calendar", series=(prices,), events=(payouts,))
    (tmp_path / "misspelt.json").write_text(json.dumps({**written, "sesions_table": "calendar"}), encoding="utf-8")
    with pytest.raises(TypeError, match="sesions_table"):
        dataset_declared_in(tmp_path / "misspelt.json")
    with pytest.raises(ValueError, match="prices serves the session type of its rows, and rates states no sessions"):
        Dataset(name="rates", subjects_table="instruments", subjects_column="id", series=(dataclasses.replace(prices, session_type_from="opens_at"),))


# A table states by when each of its bars is known at the latest: a length of time after the bar's slot ends, or the
# end of its day's hours. The worked example states one of each. Each value's known time is stated once.
def test_a_table_states_by_when_its_bars_are_known_at_the_latest(tmp_path):
    minute_bars, daily_bars = dataset_declared_in(ITS_DECLARATION).series
    assert (minute_bars.known_by, daily_bars.known_by) == (timedelta(0), END_OF_THE_DAY_S_HOURS)
    written = {
        "name": "rates", "subjects_table": "instruments", "subjects_column": "id",
        "series": [{
            "name": "prices", "interval": "1hour", "subject": "instrument", "time": "at", "start": "at", "length": {"hours": 1},
            "known_by": {"after_its_slot_ends": {"minutes": 5}}, "known_times": [{"values": ["first"], "column": "at", "step": {"minutes": 1}}, {"values": ["last"], "column": "at", "step": {"minutes": 65}}],
        }],
    }
    (tmp_path / "rates.json").write_text(json.dumps(written), encoding="utf-8")
    prices = dataset_declared_in(tmp_path / "rates.json").series[0]
    assert (prices.known_by, prices.known_time_of("first").step, prices.known_time_of("last").step) == (timedelta(minutes=5), timedelta(minutes=1), timedelta(minutes=65))
    with pytest.raises(ValueError, match="prices states when volume is known 0 times: once is needed"):
        prices.known_time_of("volume")
    with pytest.raises(ValueError, match="plain states its bars as known by 'some time': it is a length of time after a slot ends, or the end of the day's hours"):
        SeriesTable(name="plain", subject="s", time="t", start="t", known_times=(), known_by="some time")
    with pytest.raises(ValueError, match="plain states its bars as known before their slot ends"):
        SeriesTable(name="plain", subject="s", time="t", start="t", known_times=(), known_by=timedelta(minutes=-1))


def test_a_declaration_that_states_a_bar_s_end_twice_what_is_handed_out_by_halves_or_a_known_time_by_halves_is_refused():
    with pytest.raises(ValueError, match="plain states the end of a bar twice: the column closes_at, and a length after its start"):
        SeriesTable(name="plain", subject="s", time="t", start="t", known_times=(), end="closes_at", length=timedelta(hours=8))
    with pytest.raises(ValueError, match="which_other names what is handed out, and no column states how many units of it"):
        WhatAHolderGets(other="which_other")
    for half_stated in ({"units_of_another": "units"}, {"price_of_one_of_them": "price"}):
        with pytest.raises(ValueError, match="what is handed out is stated as its units and the price of one of them: both, or neither"):
            WhatAHolderGets(**half_stated)
    for neither_a_column_nor_a_whole_rule in ({}, {"when_empty": END_OF_THE_DAY_S_HOURS}, {"served_from": "price_served_from"}):
        with pytest.raises(ValueError, match="price: a known time is a column, or a rule with the column of the copy its values are served from"):
            KnownTime(("price",), **neither_a_column_nor_a_whole_rule)


def test_the_worked_example_states_each_value_of_a_bar_once_with_where_its_known_time_comes_from():
    declared = dataset_declared_in(ITS_DECLARATION)
    assert (declared.name, declared.subjects_table, declared.subjects_column, declared.currency_column, declared.sessions) == ("sp500", "securities", "security", "currency", "sessions")
    minute_bars, daily_bars = declared.series
    assert (minute_bars.name, minute_bars.interval, daily_bars.name, daily_bars.interval) == ("bars_1min", "1min", "bars_1day", "1day")
    of_a_minute_bar = [(known.values, known.column, known.step, known.when_empty, known.served_from) for known in minute_bars.known_times]
    assert of_a_minute_bar == [(("open", "high", "low", "close", "volume", "trades"), "start", timedelta(minutes=1), None, None)]
    of_a_daily_bar = [(known.values, known.column, known.step, known.when_empty, known.served_from) for known in daily_bars.known_times]
    assert of_a_daily_bar == [
        (("open",), "open_known_at", timedelta(0), END_OF_THE_DAY_S_HOURS, "open_served_from"),
        (("high", "low", "close", "volume"), "close_known_at", timedelta(0), END_OF_THE_DAY_S_HOURS, "close_served_from"),
    ]
    assert (minute_bars.subject, daily_bars.subject, daily_bars.day, minute_bars.day) == ("security", "security", "day", None)
    minute_bar_is_told_by_its_start_and_a_daily_bar_by_its_day = (minute_bars.time, daily_bars.time) == ("start", "day")
    each_states_the_moment_a_bar_starts_in_the_column_start = (minute_bars.start, daily_bars.start) == ("start", "start")
    only_a_minute_bar_has_a_session_type = (minute_bars.session_type_from, daily_bars.session_type_from) == ("start", None)
    assert minute_bar_is_told_by_its_start_and_a_daily_bar_by_its_day and each_states_the_moment_a_bar_starts_in_the_column_start and only_a_minute_bar_has_a_session_type
    what_each_states_of_a_bar = [(bars.price_at_its_start, bars.price_at_its_end, bars.end, bars.length) for bars in (minute_bars, daily_bars)]
    its_open_its_close_and_its_end_a_minute_after_its_start_or_in_a_column = what_each_states_of_a_bar == [("open", "close", None, timedelta(minutes=1)), ("open", "close", "end", None)]
    assert its_open_its_close_and_its_end_a_minute_after_its_start_or_in_a_column
    assert {events.name: events.holder_gets for events in declared.events} == {
        "splits": WhatAHolderGets(units_for_each_held="new_shares_per_old_share"),
        "spin_offs": WhatAHolderGets(units_of_another="received_shares_per_share_held", price_of_one_of_them="received_price", other="received_security", paid_on="pay_date"),
        "cash_dividends": WhatAHolderGets(cash="cash_per_share", paid_on="pay_date"),
        "stock_dividends": WhatAHolderGets(units_added_to_each_held="shares_paid_per_share_held"),
        "exits": WhatAHolderGets(
            unit_is_given_up=True, cash="cash_per_share", units_of_another="received_shares_per_share_held", price_of_one_of_them="received_price", other="received_security",
            paid_on="pay_date",
        ),
    }
    only_an_exit_gives_up_the_unit = [events.name for events in declared.events if events.holder_gets.unit_is_given_up] == ["exits"]
    assert only_an_exit_gives_up_the_unit


def test_the_known_times_declared_for_the_daily_bars_are_the_columns_the_set_s_legend_names_and_the_minute_bars_sentence_is_as_it_was():
    legend_file = REFINED_SET / "legend.parquet"
    if not legend_file.exists():
        pytest.skip(f"the refined set is not on this machine: {legend_file}")
    minute_bars, daily_bars = dataset_declared_in(ITS_DECLARATION).series
    times = pl.read_parquet(legend_file).filter(pl.col("kind") == "times")
    stated_by_the_set = {
        value: meaning.split("Known: ")[1].removesuffix(".")
        for values, meaning in times.filter(pl.col("table") == daily_bars.name).select("name", "meaning").rows() for value in values.split(", ")
    }
    stated_by_the_declaration = {value: known.column for known in daily_bars.known_times for value in known.values}
    assert stated_by_the_declaration == stated_by_the_set and len(stated_by_the_set) == 5
    of_the_minute_bars = times.filter(pl.col("table") == minute_bars.name).select("name", "meaning").rows()
    assert of_the_minute_bars == [("open, high, low, close, volume, trades", "A range: the minute from start. Known: at the minute's end, by rule: there is no column.")]
    assert [", ".join(known.values) for known in minute_bars.known_times] == [values for values, meaning in of_the_minute_bars]


def test_the_events_declared_are_the_values_the_set_s_legend_says_are_known_with_each_event_and_a_spin_off_s_price_by_a_rule_of_its_own_day():
    legend_file = REFINED_SET / "legend.parquet"
    if not legend_file.exists():
        pytest.skip(f"the refined set is not on this machine: {legend_file}")
    declared = dataset_declared_in(ITS_DECLARATION)
    times = pl.read_parquet(legend_file).filter(pl.col("kind") == "times")
    assert [events.name for events in declared.events] == ["splits", "spin_offs", "cash_dividends", "stock_dividends", "exits"]
    with_no_known_time_stored = {}
    for events in declared.events:
        stated = times.filter(pl.col("table") == events.name).select("name", "meaning").rows()
        known_with_the_event = [names for names, meaning in stated if meaning == f"A moment: {events.takes_effect}. Known: {events.known_at}."]
        assert known_with_the_event == [", ".join(events.values)], events.name
        with_no_known_time_stored[events.name] = [names for names, meaning in stated if "Known: not stored" in meaning]
        assert set(events.values) < set(pl.read_parquet_schema(REFINED_SET / f"{events.name}.parquet")), events.name
    assert with_no_known_time_stored == {"splits": [], "spin_offs": ["received_price"], "cash_dividends": [], "stock_dividends": [], "exits": ["received_price"]}
    assert all("received_price" not in events.values for events in declared.events)
    served_by_a_rule_of_their_own = {events.name: events.known_later for events in declared.events if events.known_later}
    end_of_the_hours_of_the_price_s_day = KnownTime(("received_price",), when_empty=END_OF_THE_DAY_S_HOURS, day="received_price_day", served_from="received_price_served_from")
    assert served_by_a_rule_of_their_own == {"spin_offs": (end_of_the_hours_of_the_price_s_day,), "exits": (end_of_the_hours_of_the_price_s_day,)}
    legend_says_the_price_is_of_that_day_s_open = times.filter((pl.col("table") == "spin_offs") & (pl.col("name") == "received_price"))["meaning"].to_list()
    assert legend_says_the_price_is_of_that_day_s_open == ["A moment: the open of received_price_day. Known: not stored: no earlier than that session's open."]
    price_of_what_an_exit_handed_out_is_served_as_a_spin_off_s_is = "received_price" in declared.events[4].every_value and "received_price" in declared.events[1].every_value
    assert price_of_what_an_exit_handed_out_is_served_as_a_spin_off_s_is


def test_every_daily_known_time_of_march_2021_is_the_declared_step_after_the_start_of_a_minute_bar_that_holds_the_price():
    year, month = REFINED_SET / "bars_1day" / "year=2021.parquet", REFINED_SET / "bars_1min" / "month=2021-03.parquet"
    if not (year.exists() and month.exists()):
        pytest.skip(f"the refined set is not on this machine: {year}")
    of_the_minute_bars, of_the_daily_bars = dataset_declared_in(ITS_DECLARATION).series
    step_of_a_minute_bar = of_the_minute_bars.known_times[0].step
    minute_bars = pl.read_parquet(month, columns=["security", "start", "low", "high"])
    daily_bars = pl.read_parquet(year).filter(pl.col("day").is_between(date(2021, 3, 1), date(2021, 3, 31)))
    price_of_each_known_time = {"open_known_at": "open", "close_known_at": "close"}
    assert set(price_of_each_known_time) == {known.column for known in of_the_daily_bars.known_times}
    for known_at, price in price_of_each_known_time.items():
        known_by_its_nearest_minute = pl.col("doubts").list.contains(f"{price}_minute_approximate")
        known = daily_bars.filter(pl.col(known_at).is_not_null() & ~known_by_its_nearest_minute).select(
            "security", "day", pl.col(price).alias("price"), (pl.col(known_at) - step_of_a_minute_bar).cast(pl.Datetime("ns", "UTC")).alias("start"),
        )
        in_their_minute = known.join(minute_bars, on=["security", "start"], how="left")
        held_by_the_bar = (pl.col("low") <= pl.col("price")) & (pl.col("price") <= pl.col("high"))
        assert known.height > 13000 and in_their_minute.height == known.height
        assert in_their_minute.filter(held_by_the_bar).height == known.height, price

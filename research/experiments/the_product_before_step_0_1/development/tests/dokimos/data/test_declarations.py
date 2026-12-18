import dataclasses
import json
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

from dokimos.data.declarations import (
    END_OF_THE_DAY_S_HOURS, START_OF_THE_DAY_IT_TAKES_EFFECT, Dataset, EventsTable, KnownTime, SeriesTable, WhatAHolderGets, dataset_declared_in,
)

REFINED_SET = Path(__file__).resolve().parents[4] / "archive" / "data" / "refined" / "sp500"
ITS_DECLARATION = Path(__file__).resolve().parents[3] / "configs" / "datasets" / "sp500.json"


# The working copy keeps a copy of each file for each declaration, named by the declaration as it was made, so a
# declaration cannot be changed once made.
def test_a_declaration_cannot_be_changed_once_made():
    declared = dataset_declared_in(Path(__file__).resolve().parents[3] / "configs" / "datasets" / "sp500.json")
    for part, name in ((declared, "name"), (declared.series[0], "start"), (declared.series[0].known_times[0], "column"), (declared.events[0], "known_at")):
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(part, name, "something else")


def test_a_dataset_s_declaration_is_read_from_its_file_whatever_it_names_its_tables_and_columns(tmp_path):
    written = {
        "name": "rates", "subjects_table": "instruments", "subjects_column": "id",
        "events": [{"name": "payouts", "subject": "instrument", "takes_effect": "paid_on", "known_at": "announced_at", "values": ["amount", "note"]}],
        "series": [{
            "name": "prices", "interval": "1day", "subject": "instrument", "time": "date", "start": "opens_at",
            "known_times": [{"values": ["price", "turnover"], "column": "published_at", "step": {"hours": 1, "minutes": 30}}],
        }],
    }
    (tmp_path / "rates.json").write_text(json.dumps(written), encoding="utf-8")
    prices = SeriesTable(name="prices", subject="instrument", time="date", start="opens_at", known_times=(KnownTime(("price", "turnover"), column="published_at", step=timedelta(minutes=90)),), interval="1day")
    payouts = EventsTable(name="payouts", subject="instrument", takes_effect="paid_on", known_at="announced_at", values=("amount", "note"))
    assert dataset_declared_in(tmp_path / "rates.json") == Dataset(name="rates", subjects_table="instruments", subjects_column="id", series=(prices,), events=(payouts,))
    dataset_need_not_state_sessions = dataset_declared_in(tmp_path / "rates.json").sessions_table is None
    assert dataset_need_not_state_sessions and prices.day is None and prices.session_type_from is None
    event_is_served_from_its_known_time_or_the_start_of_its_day = [(known.values, known.column, known.step, known.when_empty, known.served_from) for known in payouts.known_times]
    assert event_is_served_from_its_known_time_or_the_start_of_its_day == [(("amount", "note"), "announced_at", timedelta(0), START_OF_THE_DAY_IT_TAKES_EFFECT, "served_from")]
    its_limits_count_from_when_it_is_served = (payouts.time, payouts.day, payouts.start) == ("paid_on", "paid_on", "served_from")
    assert its_limits_count_from_when_it_is_served and payouts.copy_lays_its_rows_by_when_they_are_served and not prices.copy_lays_its_rows_by_when_they_are_served
    (tmp_path / "misspelt.json").write_text(json.dumps({**written, "sesions_table": "calendar"}), encoding="utf-8")
    with pytest.raises(TypeError, match="sesions_table"):
        dataset_declared_in(tmp_path / "misspelt.json")


def test_a_declaration_states_the_price_of_a_bar_what_an_event_gives_a_holder_and_a_value_with_a_known_time_of_its_own(tmp_path):
    written = {
        "name": "funds", "subjects_table": "funds", "subjects_column": "fund", "sessions_table": "calendar",
        "events": [
            {"name": "payouts", "subject": "fund", "takes_effect": "paid_on", "known_at": "announced_at", "values": ["amount"], "holder_gets": {"cash": "amount"}},
            {
                "name": "handouts", "subject": "fund", "takes_effect": "handed_on", "known_at": "announced_at", "values": ["units_of_the_other"],
                "known_later": [{"values": ["price_of_the_other"], "when_empty": "the end of the day's hours", "day": "priced_on", "served_from": "price_served_from"}],
                "holder_gets": {"units_of_another": "units_of_the_other", "price_of_one_of_them": "price_of_the_other", "other": "which_other", "unit_is_given_up": True},
            },
            {"name": "notices", "subject": "fund", "takes_effect": "on", "known_at": "announced_at", "values": ["text"]},
        ],
        "series": [{
            "name": "values", "interval": "1day", "subject": "fund", "time": "date", "start": "opens_at", "price_at_its_end": "value",
            "price_at_its_start": "first_value", "length": {"hours": 8},
            "known_times": [{"values": ["value"], "column": "published_at"}],
        }],
    }
    (tmp_path / "funds.json").write_text(json.dumps(written), encoding="utf-8")
    declared = dataset_declared_in(tmp_path / "funds.json")
    payouts, handouts, notices = declared.events
    assert declared.series[0].price_at_its_end == "value" and SeriesTable(name="plain", subject="s", time="t", start="t", known_times=()).price_at_its_end is None
    bar_ends_a_length_after_its_start_or_at_the_moment_a_column_holds = (declared.series[0].price_at_its_start, declared.series[0].length, declared.series[0].end) == ("first_value", timedelta(hours=8), None)
    assert bar_ends_a_length_after_its_start_or_at_the_moment_a_column_holds
    assert SeriesTable(name="plain", subject="s", time="t", start="t", known_times=(), end="closes_at").length is None and payouts.end is None
    with pytest.raises(ValueError, match="plain states the end of a bar twice: the column closes_at, and a length after its start"):
        SeriesTable(name="plain", subject="s", time="t", start="t", known_times=(), end="closes_at", length=timedelta(hours=8))
    assert payouts.holder_gets == WhatAHolderGets(cash="amount") and payouts.holder_gets.columns == ("amount",) and notices.holder_gets is None
    assert handouts.holder_gets.columns == ("units_of_the_other", "price_of_the_other") and payouts.known_later == () and payouts.every_value == ("amount",)
    it_names_the_subject_handed_out_and_says_the_unit_is_given_up = (handouts.holder_gets.other, handouts.holder_gets.unit_is_given_up) == ("which_other", True)
    assert it_names_the_subject_handed_out_and_says_the_unit_is_given_up and (payouts.holder_gets.other, payouts.holder_gets.unit_is_given_up) == (None, False)
    with pytest.raises(ValueError, match="which_other names what is handed out, and no column states how many units of it"):
        WhatAHolderGets(other="which_other")
    price_is_known_by_a_rule_of_its_own_day = KnownTime(("price_of_the_other",), when_empty=END_OF_THE_DAY_S_HOURS, day="priced_on", served_from="price_served_from")
    never_before_the_event_itself = KnownTime(("price_of_the_other",), when_empty=END_OF_THE_DAY_S_HOURS, day="priced_on", served_from="price_served_from", never_before="served_from")
    assert handouts.known_later == (price_is_known_by_a_rule_of_its_own_day,) and handouts.known_times[1] == never_before_the_event_itself and handouts.known_times[0].never_before is None
    assert handouts.every_value == ("units_of_the_other", "price_of_the_other") and handouts.values == ("units_of_the_other",) and handouts.known_times[0].day is None
    every_column_stated = WhatAHolderGets(units_for_each_held="a", units_added_to_each_held="b", cash="c", units_of_another="d", price_of_one_of_them="e").columns
    assert every_column_stated == ("a", "b", "c", "d", "e") and WhatAHolderGets().columns == ()
    for half_stated in ({"units_of_another": "units"}, {"price_of_one_of_them": "price"}):
        with pytest.raises(ValueError, match="what is handed out is stated as its units and the price of one of them: both, or neither"):
            WhatAHolderGets(**half_stated)
    for neither_a_column_nor_a_whole_rule in ({}, {"when_empty": END_OF_THE_DAY_S_HOURS}, {"served_from": "price_served_from"}):
        with pytest.raises(ValueError, match="price: a known time is a column, or a rule with the column of the copy its values are served from"):
            KnownTime(("price",), **neither_a_column_nor_a_whole_rule)


def test_the_worked_example_states_each_value_of_a_bar_once_with_where_its_known_time_comes_from():
    declared = dataset_declared_in(ITS_DECLARATION)
    assert (declared.name, declared.subjects_table, declared.subjects_column, declared.sessions_table) == ("sp500", "securities", "security", "sessions")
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
    tables_the_declaration_names_are_the_set_s = (REFINED_SET / minute_bars.name).is_dir() and (REFINED_SET / daily_bars.name).is_dir()
    assert tables_the_declaration_names_are_the_set_s and (REFINED_SET / "securities.parquet").is_file() and (REFINED_SET / "sessions.parquet").is_file()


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

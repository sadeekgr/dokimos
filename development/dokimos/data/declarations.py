import json
from dataclasses import dataclass, replace
from datetime import timedelta
from pathlib import Path

END_OF_THE_DAY_S_HOURS = "the end of the day's hours"
START_OF_THE_DAY_IT_TAKES_EFFECT = "the start of the day it takes effect"


# Values known at `column` plus `step`. Where `column` is missing or can be empty, the rule `when_empty` serves in its
# place, and `day` names the day it counts from where that is not the table's own. `served_from` and `never_before` are
# columns of the working copy, not of the dataset.
@dataclass(frozen=True)
class KnownTime:
    values: tuple
    column: str = None
    step: timedelta = timedelta(0)
    when_empty: str = None
    served_from: str = None
    day: str = None
    never_before: str = None

    def __post_init__(self):
        if self.column is None and (self.when_empty is None or self.served_from is None):
            raise ValueError(f"{', '.join(self.values)}: a known time is a column, or a rule with the column of the copy its values are served from")


# `interval` is a bar's length as a read names it. A slot is the span one bar covers, whether or not a bar is there: a
# stretch of `length`, or, where the table states none, its day's session. `known_by` is the moment by which a slot's
# bar, if one comes, is known at the latest: a length of time after the slot ends, or the end of its day's hours. A
# table that states none cannot be filled on.
@dataclass(frozen=True)
class SeriesTable:
    name: str
    subject: str
    time: str
    start: str
    known_times: tuple
    interval: str = None
    day: str = None
    session_type_from: str = None
    price_at_its_end: str = None
    price_at_its_start: str = None
    price_at_its_highest: str = None
    price_at_its_lowest: str = None
    end: str = None
    length: timedelta = None
    known_by: object = None
    # The dataset's own order is the order a read needs: by subject, then by time.
    copy_lays_its_rows_by_when_they_are_served = False

    def __post_init__(self):
        if self.end is not None and self.length is not None:
            raise ValueError(f"{self.name} states the end of a bar twice: the column {self.end}, and a length after its start")
        if self.known_by is not None and self.known_by != END_OF_THE_DAY_S_HOURS and not isinstance(self.known_by, timedelta):
            raise ValueError(f"{self.name} states its bars as known by {self.known_by!r}: it is a length of time after a slot ends, or {END_OF_THE_DAY_S_HOURS}")
        if isinstance(self.known_by, timedelta) and self.known_by < timedelta(0):
            raise ValueError(f"{self.name} states its bars as known before their slot ends: by {self.known_by} after it")

    # The moment `value` is known is stated by one of the table's known times.
    def known_time_of(self, value):
        stating_it = [known for known in self.known_times if value in known.values]
        if len(stating_it) != 1:
            raise ValueError(f"{self.name} states when {value} is known {len(stating_it)} times: once is needed")
        return stating_it[0]


# For each unit held: units_for_each_held is how many it becomes (2 in a split of 2 for 1), units_added_to_each_held
# how many it gains (0.05 in a stock dividend of 5%). `other` says which subject of the dataset is handed out, where it
# is one.
@dataclass(frozen=True)
class WhatAHolderGets:
    units_for_each_held: str = None
    units_added_to_each_held: str = None
    cash: str = None
    units_of_another: str = None
    price_of_one_of_them: str = None
    other: str = None
    unit_is_given_up: bool = False
    paid_on: str = None

    def __post_init__(self):
        if (self.units_of_another is None) != (self.price_of_one_of_them is None):
            raise ValueError("what is handed out is stated as its units and the price of one of them: both, or neither")
        if self.other is not None and self.units_of_another is None:
            raise ValueError(f"{self.other} names what is handed out, and no column states how many units of it")

    @property
    def columns(self):
        stated = (self.units_for_each_held, self.units_added_to_each_held, self.cash, self.units_of_another, self.price_of_one_of_them, self.paid_on)
        return tuple(column for column in stated if column is not None)


# A read's limits count from the moment an event is served, so the copy lays the rows by it. A value known later is
# never served before its event, which it would tell of too soon.
@dataclass(frozen=True)
class EventsTable:
    name: str
    subject: str
    takes_effect: str
    known_at: str
    values: tuple
    known_later: tuple = ()
    holder_gets: WhatAHolderGets = None
    served_from = "served_from"
    interval = None
    session_type_from = None
    end = None
    copy_lays_its_rows_by_when_they_are_served = True

    def __post_init__(self):
        with_no_column_of_the_copy = [", ".join(later.values) for later in self.known_later if later.served_from is None]
        if with_no_column_of_the_copy:
            raise ValueError(
                f"{self.name}: {'; '.join(with_no_column_of_the_copy)} known later than the event is never served before it, so it is served from a column of the copy, which served_from names",
            )

    @property
    def time(self):
        return self.takes_effect

    @property
    def day(self):
        return self.takes_effect

    @property
    def start(self):
        return self.served_from

    @property
    def known_times(self):
        with_the_event = KnownTime(self.values, column=self.known_at, when_empty=START_OF_THE_DAY_IT_TAKES_EFFECT, served_from=self.served_from)
        return (with_the_event, *[replace(later, never_before=self.served_from) for later in self.known_later])

    @property
    def every_value(self):
        return tuple(value for known in self.known_times for value in known.values)


@dataclass(frozen=True)
class RevisedTable:
    name: str
    subject: str
    period: str
    known_at: str
    values: tuple
    interval = None
    session_type_from = None
    day = None
    end = None
    copy_lays_its_rows_by_when_they_are_served = True

    @property
    def time(self):
        return self.period

    @property
    def start(self):
        return self.known_at

    @property
    def known_times(self):
        return (KnownTime(self.values, column=self.known_at),)


@dataclass(frozen=True)
class UndatedTable:
    name: str
    subject: str
    values: tuple


# An empty first day means the stay began before the dataset, an empty last day that it goes on after it. An empty
# known_at counts from the day that end takes effect.
@dataclass(frozen=True)
class StaysTable:
    name: str
    subject: str
    first_day: str
    last_day: str
    first_day_known_at: str
    last_day_known_at: str


# `sessions`: the name of the table of its days, or "always open"; none where the dataset is no market. ticks are (the
# lowest price of a band, the tick in it), the bands rising.
@dataclass(frozen=True)
class Dataset:
    name: str
    subjects_table: str
    subjects_column: str
    series: tuple = ()
    stays: tuple = ()
    events: tuple = ()
    revised: tuple = ()
    undated: tuple = ()
    sessions: str = None
    ticks: tuple = ()
    # The column of the subjects table that states each security's currency: its prices and what its events pay are
    # in it.
    currency_column: str = None

    def __post_init__(self):
        if self.sessions is None:
            for table in self.series:
                if table.session_type_from is not None:
                    raise ValueError(f"{table.name} serves the session type of its rows, and {self.name} states no sessions")


def known_time_stated_as(stated):
    return KnownTime(values=tuple(stated.pop("values")), step=timedelta(**stated.pop("step", {})), **stated)


def events_table_stated_as(stated):
    known_later = tuple(known_time_stated_as(known) for known in stated.pop("known_later", []))
    holder_gets = WhatAHolderGets(**stated.pop("holder_gets")) if "holder_gets" in stated else None
    return EventsTable(values=tuple(stated.pop("values")), known_later=known_later, holder_gets=holder_gets, **stated)


def dataset_declared_in(json_file):
    stated = json.loads(Path(json_file).read_text(encoding="utf-8"))
    series = []
    for table in stated.pop("series", []):
        known_times = tuple(known_time_stated_as(known) for known in table.pop("known_times"))
        length = timedelta(**table.pop("length")) if "length" in table else None
        known_by = table.pop("known_by", None)
        if isinstance(known_by, dict):
            known_by = timedelta(**known_by["after_its_slot_ends"])
        series.append(SeriesTable(known_times=known_times, length=length, known_by=known_by, **table))
    stays = [StaysTable(**table) for table in stated.pop("stays", [])]
    events = [events_table_stated_as(table) for table in stated.pop("events", [])]
    revised = [RevisedTable(values=tuple(table.pop("values")), **table) for table in stated.pop("revised", [])]
    undated = [UndatedTable(values=tuple(table.pop("values")), **table) for table in stated.pop("undated", [])]
    ticks = tuple((float(lowest), float(tick)) for lowest, tick in stated.pop("ticks", []))
    return Dataset(series=tuple(series), stays=tuple(stays), events=tuple(events), revised=tuple(revised), undated=tuple(undated), ticks=ticks, **stated)

import json
from dataclasses import dataclass, replace
from datetime import timedelta
from pathlib import Path

END_OF_THE_DAY_S_HOURS = "the end of the day's hours"
START_OF_THE_DAY_IT_TAKES_EFFECT = "the start of the day it takes effect"


# Values that become known together: at the moment a column holds, plus a step. Where the dataset stores no such
# column, or the column can be empty, when_empty says what serves in its place, and served_from names the column of
# the working copy that holds the moment the values are served from, the one or the other. day names the column of the
# day that rule counts from, where it is not the table's own. never_before names a column of the working copy that
# holds a moment the values are never served before.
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


# A table that holds values of each subject at each time, such as bars. subject names the column of what a row is
# about, time the column that says which row of a subject it is, and start the column of the moment its period starts.
# interval is the length of a bar, as a read names it, where the table holds bars. day names the column of the day
# whose hours serve an empty known time. session_type_from names the column of moments a row's session type is told
# from, where one can be asked for. price_at_its_end names the value that is the price of one unit of the subject as
# the bar ends, where the table holds prices: a total return is built from it. price_at_its_start names the value that
# is the price as the bar starts, and price_at_its_highest and price_at_its_lowest those of its highest and lowest
# trades: a limit or a stop order fills on them. A bar ends at the moment the column `end` holds, or a `length` after
# its start: an order fills at a bar's start or before its end.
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
    # The dataset's own order is the order a read needs: by subject, then by time.
    copy_lays_its_rows_by_when_they_are_served = False

    def __post_init__(self):
        if self.end is not None and self.length is not None:
            raise ValueError(f"{self.name} states the end of a bar twice: the column {self.end}, and a length after its start")


# What an event gives the holder of one unit of its subject, each as the column that states it. units_for_each_held is
# how many units one held becomes (2 in a split of 2 for 1), and units_added_to_each_held how many it gains (0.05 in a
# stock dividend of 5%). cash is money. units_of_another is how many units of something else are handed out for each
# held, and price_of_one_of_them the price of one of those. other names the column that says which subject of the
# dataset that something else is, where it is one. unit_is_given_up says the event ends the holding itself, as when
# a share leaves the market.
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


# A table that holds events: each row is something that happened to a subject, with its values. takes_effect names
# the column of the day it takes effect, and known_at the column of the moment it became known. Where that is empty
# the event is served from the start of the day it takes effect, never before. A read sees an event from the moment
# it is served, and its limits count from that moment too, so the working copy lays the rows by it. known_later holds
# the values of an event that have a known time of their own; none of them is served before the event itself, which
# would tell of the event too soon. holder_gets says what the event gives the holder of one unit, where it gives
# anything.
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


# A table of values that are revised: each row is the values of a subject for a period as one release stated them,
# with the moment that release became known. A later row of the same subject and period takes its place. period names
# the column that says which period a row is of, and known_at the column of the moment it became known. A read sees
# the rows known at its moment, so the working copy lays them by it.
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


# A table that states no time: a row of values for each subject, as its source gave them when it was read. Nothing
# says when any of it became known, so it is served at every moment, and a read of it says it is not point-in-time.
@dataclass(frozen=True)
class UndatedTable:
    name: str
    subject: str
    values: tuple


# A table that holds stays: each row says a subject was something, such as a member of an index, from a first day to a
# last day. An empty first day means the stay began before the dataset, and an empty last day that it goes on after
# it. The two other columns hold when each end became known; where one is empty, that end counts from the day it
# takes effect.
@dataclass(frozen=True)
class StaysTable:
    name: str
    subject: str
    first_day: str
    last_day: str
    first_day_known_at: str
    last_day_known_at: str


# What a dataset states of itself: its name, the table and column that list its subjects, the tables it serves, the
# table of its sessions where it has one, and the tick sizes of its trading where it states them: (the lowest price of
# a band, the tick in it), the bands rising (§26.2, rule 7). Nothing else in the package knows any one dataset.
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
    sessions_table: str = None
    ticks: tuple = ()


# A step is written as the lengths that make it up: {"minutes": 1}.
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
        series.append(SeriesTable(known_times=known_times, length=length, **table))
    stays = [StaysTable(**table) for table in stated.pop("stays", [])]
    events = [events_table_stated_as(table) for table in stated.pop("events", [])]
    revised = [RevisedTable(values=tuple(table.pop("values")), **table) for table in stated.pop("revised", [])]
    undated = [UndatedTable(values=tuple(table.pop("values")), **table) for table in stated.pop("undated", [])]
    ticks = tuple((float(lowest), float(tick)) for lowest, tick in stated.pop("ticks", []))
    return Dataset(series=tuple(series), stays=tuple(stays), events=tuple(events), revised=tuple(revised), undated=tuple(undated), ticks=ticks, **stated)

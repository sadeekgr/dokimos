import bisect
import hashlib
import threading
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import polars as pl

from dokimos import _core
from dokimos.core.moments import MOMENT, as_moments
from dokimos.core.sessions import DAY, PRE_MARKET_START, SESSION_TYPE, SESSION_TYPES, session_types, sessions_read_from
START_OF_1970 = datetime(1970, 1, 1, tzinfo=timezone.utc)
ONE_MICROSECOND, ONE_DAY = timedelta(microseconds=1), timedelta(days=1)
# A read that names no number of bars may take every bar. With no `since` it starts before every bar, and with no
# `until` it ends after every bar.
EVERY_BAR = 2**62
BEFORE_EVERY_BAR, AFTER_EVERY_BAR = -(2**62), 2**62
LATEST_OF_EACH_PERIOD, EVERY_REVISION = "latest", "all"
TOTAL_RETURN_INDEX = "total_return_index"
# The columns of the tables the package works on itself. Such a table holds none of a dataset's own columns, so a
# dataset may give its columns these very names.
SUBJECT, STARTS, PRICE, COUNTS_FROM, COUNTS_UNTIL = "subject", "starts", "price", "counts_from", "counts_until"
TAKES_EFFECT, TAKES_EFFECT_FROM, UNITS, MONEY, NOT_TOLD, GROWTH = "takes_effect", "takes_effect_from", "units", "money", "not_told", "growth"


# A moment is a whole number of nanoseconds since the start of 1970 in UTC, or a Python moment that names its zone.
def nanoseconds_since_1970(moment):
    if isinstance(moment, int):
        return moment
    if moment.tzinfo is None:
        raise ValueError(f"{moment} names no time zone, so it is no moment")
    return (moment - START_OF_1970) // ONE_MICROSECOND * 1000


def nanoseconds_of(length):
    return length // ONE_MICROSECOND * 1000


# month=2021-03 holds days from 2021-03-01 on, and year=2021 from 2021-01-01 on.
def first_day_a_file_can_hold(parquet_file):
    numbers = [int(number) for number in parquet_file.stem.partition("=")[2].split("-")]
    return date(*(numbers + [1, 1])[:3])


def column_served_from(known):
    return known.served_from or known.column


def columns_a_read_uses(table):
    columns = [table.time, table.start, table.end]
    for known in table.known_times:
        columns += [*known.values, known.column, column_served_from(known)]
    return [column for column in dict.fromkeys(columns) if column is not None]


def known_times_wanted(table, values):
    served = [value for known in table.known_times for value in known.values] + ([SESSION_TYPE] if table.session_type_from else [])
    if not values or len(set(values)) < len(values) or any(value not in served for value in values):
        raise ValueError(f"{table.name} serves {', '.join(served)}, each asked for once: asked for {', '.join(values) or 'nothing'}")
    session_type_is_told_from = table.session_type_from if SESSION_TYPE in values else None
    return [known for known in table.known_times if set(known.values) & set(values) or known.column == session_type_is_told_from]


# The copy holds a column of text as codes. A read hands it out as the text the dataset holds.
def as_the_dataset_holds_it(column):
    return column.cast(pl.String) if isinstance(column.dtype, pl.Enum) else column


# One file of the working copy, mapped: its columns as Polars holds them, still the file's own bytes, with each
# subject as its code. rows_out_of_order is what the copy found when it made the file.
@dataclass(frozen=True)
class FileOfTheCopy:
    mapped: object
    rows: pl.DataFrame
    rows_out_of_order: dict


def its_rows_are_out_of_order(table, file, name, wanted):
    if file.rows_out_of_order[table.subject]:
        return True
    return any(name in file.rows_out_of_order[column] for column in [table.start, *[column_served_from(known) for known, latest in wanted]])


# The rows of one subject known at a moment are one stretch, which the index finds by halving. A row is shown when a
# wanted value of it is known, so the stretch shown ends where the latest known of the wanted values ends, or sooner,
# at the first bar that starts too late. It begins at the first bar that starts early enough. Both are found on the
# bars' starts as the known rows are found on their known times.
def last_rows_shown_found_by_halving(table, file, codes, wanted, still_wanted, earliest_start, start_too_late):
    after_the_last_known = [0] * len(codes)
    for known, latest in wanted:
        stretches = file.mapped.rows_known(table.subject, codes, column_served_from(known), latest)
        after_the_last_known = [max(so_far, after_those_known) for so_far, (first, after_those_known) in zip(after_the_last_known, stretches)]
    after_those_too_early = [after for first, after in file.mapped.rows_known(table.subject, codes, table.start, earliest_start - 1)]
    after_those_in_time = [after for first, after in file.mapped.rows_known(table.subject, codes, table.start, start_too_late - 1)]
    shown = {}
    for code, too_early, in_time, known in zip(codes, after_those_too_early, after_those_in_time, after_the_last_known):
        after_the_last = min(known, in_time)
        first_shown = min(max(too_early, after_the_last - still_wanted[code]), after_the_last)
        shown[code] = file.rows.slice(first_shown, after_the_last - first_shown)
    return shown


# Where a subject's rows are not in order, each row of the file is looked at.
def last_rows_shown_read_one_by_one(table, file, code, wanted, still_wanted, earliest_start, start_too_late):
    wanted_value_is_known = pl.any_horizontal([pl.col(column_served_from(known)).dt.epoch("ns") <= latest for known, latest in wanted])
    start = pl.col(table.start).dt.epoch("ns")
    of_the_subject = file.rows.filter((pl.col(table.subject) == code) & wanted_value_is_known & (start >= earliest_start) & (start < start_too_late))
    return of_the_subject.sort(table.start, table.time, maintain_order=True).tail(still_wanted[code])


# What each event gives the holder of one unit: the units that unit becomes, and money, which is the cash and the worth
# of what is handed out. Either is empty where the dataset does not say, or where a value of it is not known yet.
def what_each_event_gives_a_holder(table, events):
    gets, units, money = table.holder_gets, pl.lit(1.0), pl.lit(0.0)
    if gets.units_for_each_held is not None:
        units = units * pl.col(gets.units_for_each_held)
    if gets.units_added_to_each_held is not None:
        units = units * (1 + pl.col(gets.units_added_to_each_held))
    if gets.cash is not None:
        money = money + pl.col(gets.cash)
    if gets.units_of_another is not None:
        money = money + pl.col(gets.units_of_another) * pl.col(gets.price_of_one_of_them)
    return events.select(pl.col(table.subject).alias(SUBJECT), pl.col(table.takes_effect).alias(TAKES_EFFECT), units.alias(UNITS), money.alias(MONEY))


# The index of each subject over the bars of a read: 1 at its first bar, and at each later bar the worth of that 1
# with all a holder was given put back in. One unit held as a bar ends is worth, as the next ends, the units it has
# become at that bar's price, and the money it was given. Where what it was given cannot be told, the index is empty
# from that bar on.
def index_over_the_bars(bars, given_at_each_bar):
    with_what_was_given = bars.join(given_at_each_bar, on=[SUBJECT, STARTS], how="left", maintain_order="left")
    worth = pl.col(PRICE) * pl.col(UNITS).fill_null(1.0) + pl.col(MONEY).fill_null(0.0)
    growth = pl.when(~pl.col(NOT_TOLD).fill_null(False)).then(worth / pl.col(PRICE).shift(1))
    first_bar = pl.int_range(pl.len()).over(SUBJECT) == 0
    grown = with_what_was_given.with_columns(pl.when(first_bar).then(1.0).otherwise(growth).alias(GROWTH))
    told_so_far = pl.col(GROWTH).is_null().cum_sum().over(SUBJECT) == 0
    return grown.select(pl.when(told_so_far).then(pl.col(GROWTH).cum_prod().over(SUBJECT)).alias(TOTAL_RETURN_INDEX))[TOTAL_RETURN_INDEX]


# A dataset as a run has it open: what it declares of itself, where it lies, the code of each of its subjects, its
# sessions where it states any, and each file the run has read so far, mapped.
class ServedDataset:
    def __init__(self, declaration, folder, working_copy):
        self.declaration = declaration
        self.name = declaration.name
        self.folder = Path(folder).resolve()
        self.working_copy = working_copy
        self.declared_as = f"{declaration.name}-{hashlib.sha256(repr(declaration).encode()).hexdigest()[:16]}"
        self.names_of_the_subjects = pl.read_parquet(self.folder / f"{declaration.subjects_table}.parquet")[declaration.subjects_column]
        self.subjects_as_codes = pl.Enum(self.names_of_the_subjects)
        self.name_of_each_code = self.names_of_the_subjects.to_list()
        self.code_of_each_subject = {name: code for code, name in enumerate(self.name_of_each_code)}
        self.sessions, self.days, self.pre_market_starts = None, [], []
        if declaration.sessions_table is not None:
            self.sessions = sessions_read_from(self.folder / f"{declaration.sessions_table}.parquet")
            self.days = self.sessions[DAY].to_list()
            self.pre_market_starts = self.sessions[PRE_MARKET_START].dt.epoch("ns").to_list()
        self.one_opening_at_a_time = threading.Lock()
        self.files_of_each_table = {}
        self.files_opened = {}
        self.stays_of_each_table = {}
        self.first_days_of_each_table = {}
        self.rows_of_each_undated_table = {}

    def table_of_bars(self, interval):
        of_that_interval = [table for table in self.declaration.series if table.interval == interval]
        return of_that_interval[0] if of_that_interval else None

    def table_of_priced_bars(self, interval):
        table = self.table_of_bars(interval)
        return table if table is not None and table.price_at_its_end is not None else None

    def table_of_events(self, name):
        of_that_name = [table for table in self.declaration.events if table.name == name]
        return of_that_name[0] if of_that_name else None

    def table_of_revised_values(self, name):
        of_that_name = [table for table in self.declaration.revised if table.name == name]
        return of_that_name[0] if of_that_name else None

    def table_with_no_time(self, name):
        of_that_name = [table for table in self.declaration.undated if table.name == name]
        return of_that_name[0] if of_that_name else None

    # The rows of a table that states no time, read whole the first time a run asks for it.
    def rows_of_an_undated_table(self, table):
        if table.name not in self.rows_of_each_undated_table:
            self.rows_of_each_undated_table[table.name] = pl.read_parquet(self.folder / f"{table.name}.parquet", columns=[table.subject, *table.values])
        return self.rows_of_each_undated_table[table.name]

    def table_named(self, name):
        of_that_name = [table for table in (*self.declaration.series, *self.declaration.stays, *self.declaration.events) if table.name == name]
        if not of_that_name:
            raise ValueError(f"{self.name} declares no table {name}")
        return of_that_name[0]

    # A table is one Parquet file, which can hold any day, or a folder of them, each named by the first day it can hold.
    def files_oldest_first(self, table):
        if table.name not in self.files_of_each_table:
            one_file = self.folder / f"{table.name}.parquet"
            in_its_folder = sorted((first_day_a_file_can_hold(path), path) for path in (self.folder / table.name).glob("*.parquet"))
            files = [(date.min, one_file)] if one_file.is_file() else in_its_folder
            if not files:
                raise FileNotFoundError(f"{self.folder} holds no file of {table.name}")
            self.files_of_each_table[table.name] = files
        return self.files_of_each_table[table.name]

    # The latest day whose pre-market has started by a moment, or none before the dataset's first day.
    def day_begun_by(self, moment):
        days_begun = bisect.bisect_right(self.pre_market_starts, moment)
        return self.days[days_begun - 1] if days_begun else None

    # The moment a day starts: the moment its pre-market starts, or the next session's where the day has none. A day
    # after the dataset's last session never starts, and stands for a moment after every bar.
    def moment_a_day_starts(self, day):
        if self.sessions is None:
            raise ValueError(f"{self.name} states no sessions, so a day is no moment for it: {day}")
        sessions_before_the_day = bisect.bisect_left(self.days, day)
        no_session_is_left = sessions_before_the_day == len(self.days)
        return AFTER_EVERY_BAR if no_session_is_left else self.pre_market_starts[sessions_before_the_day]

    # The moment a limit stands for: a moment as it is, a day as the moment it starts. A day before the dataset's first
    # session is refused. The dataset states no hours for it, so nothing says where it lies among what became known
    # before that session; taken as that session's start, it would leave all of that out and say nothing of it.
    def moment_a_limit_stands_for(self, limit):
        if isinstance(limit, datetime) or isinstance(limit, int):
            return nanoseconds_since_1970(limit)
        if self.days and limit < self.days[0]:
            raise ValueError(f"{self.name} states no session before {self.days[0]}, so the day {limit} is no moment for it: give the limit as a moment")
        return self.moment_a_day_starts(limit)

    def moment_each_day_stands_for(self, days):
        each_day_once = days.drop_nulls().unique().to_list()
        moments = pl.Series([self.moment_a_day_starts(day) for day in each_day_once], dtype=pl.Int64).cast(MOMENT)
        return days.replace_strict(each_day_once, moments, default=None, return_dtype=MOMENT)

    # A bar lies in the file of its day, and no value of a day is known before that day's pre-market starts. So the
    # bars a read wants lie in the files of the days from the one its earliest start falls in to the one its latest
    # does. A dataset that states no sessions says nothing of when a day begins, so any of its files may hold them.
    # An event can be known long before the day it takes effect, so its day says nothing of when it is served either.
    def files_of_the_days_a_read_spans_newest_first(self, table, earliest_start, latest_start):
        files = self.files_oldest_first(table)
        if table.copy_lays_its_rows_by_when_they_are_served and len(files) > 1:
            raise ValueError(f"{table.name} lies in {len(files)} files: events cut into several files are not read yet")
        if self.sessions is None or table.copy_lays_its_rows_by_when_they_are_served:
            return list(reversed(files))
        first_days = [first_day for first_day, path in files]
        first_day_spanned, last_day_spanned = self.day_begun_by(earliest_start), self.day_begun_by(latest_start)
        if last_day_spanned is None:
            return []
        after_the_newest = bisect.bisect_right(first_days, last_day_spanned)
        oldest = 0 if first_day_spanned is None else max(bisect.bisect_right(first_days, first_day_spanned) - 1, 0)
        return list(reversed(files[oldest:after_the_newest]))

    def file_of_the_copy(self, table, parquet_file):
        with self.one_opening_at_a_time:
            if parquet_file not in self.files_opened:
                arrow_file = self.working_copy.arrow_file_of(parquet_file, table, self.subjects_as_codes, self.sessions, self.declared_as)
                mapped = _core.MappedFile(arrow_file)
                columns = [pl.Series(mapped.codes(table.subject)), *[as_the_dataset_holds_it(pl.Series(mapped.column(name))) for name in columns_a_read_uses(table)]]
                self.files_opened[parquet_file] = FileOfTheCopy(mapped, pl.DataFrame(columns), self.working_copy.rows_out_of_order[arrow_file])
            return self.files_opened[parquet_file]

    # Each stay with the two moments it counts between. It counts from the start of its first day, or from when that
    # day became known where that is later; and until the start of the session after its last day, or until that day
    # became known where that is later. An empty first day lies before the dataset, and an empty last day after it.
    def stays_as_moments(self, table):
        if table.name not in self.stays_of_each_table:
            stays = as_moments(pl.read_parquet(self.folder / f"{table.name}.parquet"), [table.first_day_known_at, table.last_day_known_at], table.name)
            first_days, last_days = stays[table.first_day].to_list(), stays[table.last_day].to_list()
            first_known = stays[table.first_day_known_at].dt.epoch("ns").fill_null(BEFORE_EVERY_BAR).to_list()
            last_known = stays[table.last_day_known_at].dt.epoch("ns").fill_null(BEFORE_EVERY_BAR).to_list()
            counts_from = [max(known, BEFORE_EVERY_BAR if day is None else self.moment_a_day_starts(day)) for day, known in zip(first_days, first_known)]
            counts_until = [AFTER_EVERY_BAR if day is None else max(known, self.moment_a_day_starts(day + ONE_DAY)) for day, known in zip(last_days, last_known)]
            self.stays_of_each_table[table.name] = pl.DataFrame({SUBJECT: stays[table.subject], COUNTS_FROM: counts_from, COUNTS_UNTIL: counts_until})
        return self.stays_of_each_table[table.name]

    # The day each subject's first row of a table falls in.
    def day_of_each_subject_s_first_row(self, table):
        if table.name not in self.first_days_of_each_table:
            files = [path for first_day, path in self.files_oldest_first(table)]
            first_starts = as_moments(pl.scan_parquet(files).group_by(table.subject).agg(pl.col(table.start).min()).collect(), [table.start], table.name)
            self.first_days_of_each_table[table.name] = {name: self.day_begun_by(start) for name, start in first_starts.with_columns(pl.col(table.start).dt.epoch("ns")).rows()}
        return self.first_days_of_each_table[table.name]

    # Who a universe holds at a moment, in the order of the dataset's subjects, and those among them it let through
    # on an age the dataset cannot tell: a subject whose first row lies on the dataset's first day was there before it.
    # Before the dataset's first day it holds nobody: the dataset says nothing of that time.
    def subjects_of_a_universe(self, universe, now):
        sessions_begun = bisect.bisect_right(self.pre_market_starts, now)
        if self.sessions is not None and sessions_begun == 0:
            return [], []
        if universe.subjects is not None:
            not_of_the_dataset = [name for name in universe.subjects if name not in self.code_of_each_subject]
            if not_of_the_dataset:
                raise KeyError(f"the universe {universe.name} names subjects {self.name} does not list: {', '.join(not_of_the_dataset)}")
            held = set(universe.subjects)
        else:
            table = self.table_named(universe.stays)
            stays = self.stays_as_moments(table)
            held = set(stays.filter((pl.col(COUNTS_FROM) <= now) & (pl.col(COUNTS_UNTIL) > now))[SUBJECT].to_list())
        of_unknown_age = set()
        if universe.min_age_sessions is not None:
            if self.sessions is None:
                raise ValueError(f"{self.name} states no sessions, so it tells no age in sessions")
            first_days = self.day_of_each_subject_s_first_row(self.table_named(universe.aged_by))
            old_enough = set()
            for name in held:
                first_day = first_days.get(name)
                sessions_since_its_first_row = -1 if first_day is None else sessions_begun - 1 - bisect.bisect_left(self.days, first_day)
                if sessions_since_its_first_row >= universe.min_age_sessions:
                    old_enough.add(name)
                elif sessions_since_its_first_row >= 0 and first_day == self.days[0]:
                    old_enough.add(name)
                    of_unknown_age.add(name)
            held = old_enough
        in_the_dataset_s_order = [name for name in self.name_of_each_code if name in held]
        return in_the_dataset_s_order, [name for name in in_the_dataset_s_order if name in of_unknown_age]

    def table_of_no_rows(self, table, values):
        types = pl.read_parquet_schema(self.files_oldest_first(table)[0][1])
        columns = {table.subject: types[table.subject], table.time: types[table.time]}
        for value in values:
            columns[value] = SESSION_TYPES if value == SESSION_TYPE else types[value]
        return pl.DataFrame(schema=columns)


# The datasets a strategy reads, as they were known at `now`, and the universe it declared, where it declared one.
# Inside a run it also holds the strategy's account as known at `now` (`portfolio`), and `state`, which is the
# strategy's own to write in and is handed back to it at its next decision. `delays` holds, for a dataset seen on a
# delayed feed, how late in nanoseconds (D94): it is read as known up to now less that delay, while the clock, the
# session type and the account stay at now.
class Context:
    def __init__(self, datasets, now, universe=None, portfolio=None, state=None, delays=None):
        self.datasets = {dataset.name: dataset for dataset in datasets}
        if len(self.datasets) < len(datasets):
            raise ValueError(f"two datasets of a Context share a name: {', '.join(dataset.name for dataset in datasets)}")
        if universe is not None and universe.dataset not in self.datasets:
            raise ValueError(f"the universe {universe.name} is of the dataset {universe.dataset}, which this Context does not hold")
        self.now = nanoseconds_since_1970(now)
        self.delays = delays or {}
        self.universe_given = universe
        self.portfolio = portfolio
        self.state = state
        self.of_unknown_age = []
        self.served_by_the_fallback = []
        self.already_said_of_the_fallback = set()
        self.read_one_by_one = []
        self.not_point_in_time = []

    # The moment up to which a dataset is seen: now, less its delay where it has one.
    def seen_up_to(self, served_dataset):
        return self.now - self.delays.get(served_dataset.name, 0)

    # The subjects the strategy may consider now. The read also says which of them it let through on an age the
    # dataset cannot tell.
    def universe(self):
        if self.universe_given is None:
            raise ValueError("this Context was given no universe")
        its_dataset = self.datasets[self.universe_given.dataset]
        names, self.of_unknown_age = its_dataset.subjects_of_a_universe(self.universe_given, self.seen_up_to(its_dataset))
        return names

    # The dataset a read means: the one it names, or the only one that can answer it.
    def dataset_meant(self, named, able_to_answer, what_is_asked):
        if named is None and len(able_to_answer) == 1:
            return self.datasets[able_to_answer[0]]
        if named in able_to_answer:
            return self.datasets[named]
        raise ValueError(f"{what_is_asked}: the datasets that can answer are {', '.join(able_to_answer) or 'none'}, and the read names {named or 'none'}")

    def session_type(self, dataset=None):
        stating_sessions = [name for name, each in self.datasets.items() if each.sessions is not None]
        sessions = self.dataset_meant(dataset, stating_sessions, "the session type of now").sessions
        return session_types(pl.Series([self.now], dtype=pl.Int64).cast(MOMENT), sessions).item()

    def last_rows_shown(self, served_dataset, table, file, parquet_file, codes, wanted, still_wanted, earliest_start, start_too_late):
        one_by_one = [code for code in codes if its_rows_are_out_of_order(table, file, served_dataset.name_of_each_code[code], wanted)]
        by_halving = [code for code in codes if code not in one_by_one]
        shown = last_rows_shown_found_by_halving(table, file, by_halving, wanted, still_wanted, earliest_start, start_too_late)
        for code in one_by_one:
            shown[code] = last_rows_shown_read_one_by_one(table, file, code, wanted, still_wanted, earliest_start, start_too_late)
            said = (served_dataset.name, table.name, served_dataset.name_of_each_code[code], parquet_file.name)
            if said not in self.read_one_by_one:
                self.read_one_by_one.append(said)
        return shown

    # A value with no known time of its own is served by its table's rule, from a moment of its day, and the read says so.
    def say_what_the_rule_served(self, served_dataset, table, rows, values, wanted):
        for known, latest in wanted:
            if known.when_empty is None:
                continue
            no_known_time_is_stored = pl.lit(True) if known.column is None else pl.col(known.column).is_null()
            served_by_the_rule = rows.filter(no_known_time_is_stored & (pl.col(known.served_from).dt.epoch("ns") <= latest))
            for code, time in served_by_the_rule.select(table.subject, table.time).rows():
                for value in values:
                    said = (served_dataset.name, table.name, served_dataset.name_of_each_code[code], time, value)
                    if value in known.values and said not in self.already_said_of_the_fallback:
                        self.already_said_of_the_fallback.add(said)
                        self.served_by_the_fallback.append(said)

    # What a read takes: the bars that start at or after `since` and before `until`, and of those the last ones: a
    # number of bars for each subject, or a length of time counted back from where the read ends, which is `until`, or
    # now where that is earlier. Every limit given holds, and a read with none takes every bar known.
    def limits_of_a_read(self, served_dataset, lookback, since, until):
        length_of_time = isinstance(lookback, timedelta)
        if lookback is not None and lookback < (timedelta(0) if length_of_time else 0):
            raise ValueError(f"a look-back of {lookback} goes forward, not back")
        earliest_start = BEFORE_EVERY_BAR if since is None else served_dataset.moment_a_limit_stands_for(since)
        start_too_late = AFTER_EVERY_BAR if until is None else served_dataset.moment_a_limit_stands_for(until)
        if length_of_time:
            earliest_start = max(earliest_start, min(self.seen_up_to(served_dataset), start_too_late) - nanoseconds_of(lookback))
        most_bars = EVERY_BAR if lookback is None or length_of_time else lookback
        return most_bars, earliest_start, start_too_late

    # The bars of an interval known at now. With no subjects named, the read takes those of the universe, from the
    # universe's dataset. Its limits count from each bar's start.
    def bars(self, interval, values, subjects=None, lookback=None, since=None, until=None, dataset=None):
        if subjects is None:
            subjects, dataset = self.universe(), dataset or self.universe_given.dataset
        serving_the_interval = [name for name, each in self.datasets.items() if each.table_of_bars(interval) is not None]
        served_dataset = self.dataset_meant(dataset, serving_the_interval, f"bars of {interval}")
        return self.rows_of_a_table(served_dataset, served_dataset.table_of_bars(interval), values, subjects, lookback, since, until)

    # The events of a table known at now, by subject and then by when each became known. With no values named, the
    # read takes every value the table declares. Its limits count from when an event became known.
    def events(self, name, values=None, subjects=None, lookback=None, since=None, until=None, dataset=None):
        if subjects is None:
            subjects, dataset = self.universe(), dataset or self.universe_given.dataset
        holding_the_table = [each_name for each_name, each in self.datasets.items() if each.table_of_events(name) is not None]
        served_dataset = self.dataset_meant(dataset, holding_the_table, f"the events {name}")
        table = served_dataset.table_of_events(name)
        return self.rows_of_a_table(served_dataset, table, table.every_value if values is None else values, subjects, lookback, since, until)

    # The values of a table of revised values known at now, by subject, then period, then when each became known.
    # With the latest of each period, a period comes once, as its last release known at now stated it: a release that
    # withdrew its value leaves it empty. With every revision, each release known at now is a row. The limits choose
    # periods: those from `since` to before `until`, and of those the last `lookback` of each subject.
    def series(self, name, values=None, subjects=None, lookback=None, since=None, until=None, revisions=LATEST_OF_EACH_PERIOD, dataset=None):
        if subjects is None:
            subjects, dataset = self.universe(), dataset or self.universe_given.dataset
        holding_the_table = [each_name for each_name, each in self.datasets.items() if each.table_of_revised_values(name) is not None]
        served_dataset = self.dataset_meant(dataset, holding_the_table, f"the series {name}")
        table = served_dataset.table_of_revised_values(name)
        values = table.values if values is None else values
        if revisions not in (LATEST_OF_EACH_PERIOD, EVERY_REVISION):
            raise ValueError(f"the revisions of {name} are read as {LATEST_OF_EACH_PERIOD} or {EVERY_REVISION}: asked for {revisions}")
        if lookback is not None and (not isinstance(lookback, int) or lookback < 0):
            raise ValueError(f"a look-back over {name} is a number of periods, nought or more: asked for {lookback}")
        known = self.rows_known(served_dataset, table, values, subjects, None, None, None)
        if known is None:
            types = pl.read_parquet_schema(served_dataset.files_oldest_first(table)[0][1])
            return pl.DataFrame(schema={column: types[column] for column in (table.subject, table.period, table.known_at, *values)})
        in_its_limits = known
        if since is not None:
            in_its_limits = in_its_limits.filter(pl.col(table.period) >= since)
        if until is not None:
            in_its_limits = in_its_limits.filter(pl.col(table.period) < until)
        if revisions == LATEST_OF_EACH_PERIOD:
            in_its_limits = in_its_limits.unique(subset=[table.subject, table.period], keep="last", maintain_order=True)
        rows = in_its_limits.sort(table.subject, table.period, table.known_at, maintain_order=True)
        if lookback is not None:
            periods_from_the_newest = pl.col(table.period).rank("dense", descending=True).over(table.subject)
            rows = rows.filter(periods_from_the_newest <= lookback)
        return pl.DataFrame([served_dataset.names_of_the_subjects.gather(rows[table.subject]).alias(table.subject), rows[table.period], rows[table.known_at], *[rows[value] for value in values]])

    # The values of a table that states no time, for the subjects asked, in the dataset's order. Nothing says when
    # they became known, so they are the same at every now, and the read says they are not point-in-time.
    def undated(self, name, values=None, subjects=None, dataset=None):
        if subjects is None:
            subjects, dataset = self.universe(), dataset or self.universe_given.dataset
        holding_the_table = [each_name for each_name, each in self.datasets.items() if each.table_with_no_time(name) is not None]
        served_dataset = self.dataset_meant(dataset, holding_the_table, f"the undated table {name}")
        table = served_dataset.table_with_no_time(name)
        values = table.values if values is None else values
        not_declared = [value for value in values if value not in table.values]
        if not values or len(set(values)) < len(values) or not_declared:
            raise ValueError(f"{table.name} serves {', '.join(table.values)}, each asked for once: asked for {', '.join(values) or 'nothing'}")
        code_of_each_asked = {subject: served_dataset.code_of_each_subject[subject] for subject in subjects}
        if (served_dataset.name, table.name) not in self.not_point_in_time:
            self.not_point_in_time.append((served_dataset.name, table.name))
        of_those_asked = served_dataset.rows_of_an_undated_table(table).filter(pl.col(table.subject).is_in(subjects))
        in_the_dataset_s_order = of_those_asked.sort(pl.col(table.subject).replace_strict(code_of_each_asked, return_dtype=pl.UInt32))
        return in_the_dataset_s_order.select(table.subject, *values)

    # What the holders of each subject were given in each bar of a read, by the events known at now: the units one
    # unit became, the money, and whether either cannot be told. An event counts in the first bar that starts at or
    # after the start of the day it takes effect. The bars are put in the order of their starts for speed alone: the
    # search finds the same bars as they come, by subject, in eleven times the time.
    def what_holders_were_given_at_each_bar(self, served_dataset, bars, subjects):
        given = [pl.DataFrame(schema={SUBJECT: bars[SUBJECT].dtype, TAKES_EFFECT: pl.Date, UNITS: pl.Float64, MONEY: pl.Float64})]
        for events_table in served_dataset.declaration.events:
            if events_table.holder_gets is None or events_table.holder_gets.unit_is_given_up:
                continue
            events = self.rows_known(served_dataset, events_table, events_table.holder_gets.columns, subjects, None, None, None)
            if events is not None:
                given.append(what_each_event_gives_a_holder(events_table, events))
        every_event = pl.concat(given)
        from_the_start_of_its_day = every_event.with_columns(served_dataset.moment_each_day_stands_for(every_event[TAKES_EFFECT]).alias(TAKES_EFFECT_FROM)).sort(TAKES_EFFECT_FROM)
        starts = bars.select(SUBJECT, STARTS).sort(STARTS)
        with_its_bar = from_the_start_of_its_day.join_asof(starts, left_on=TAKES_EFFECT_FROM, right_on=STARTS, by=SUBJECT, strategy="forward", check_sortedness=False)
        cannot_be_told = (pl.col(UNITS).is_null() | pl.col(MONEY).is_null()).any()
        return with_its_bar.group_by(SUBJECT, STARTS).agg(pl.col(UNITS).product(), pl.col(MONEY).sum(), cannot_be_told.alias(NOT_TOLD))

    # The total-return index of each subject over the bars of an interval known at now: 1 at the first bar the read
    # returns for it, and at each later bar the worth of that 1 with every split, payout and thing handed out put back
    # in, as the events known at now tell them. Its limits are those of the bars. Only the ratio of two of its values
    # says anything; its level depends on where the read starts.
    def total_return_index(self, interval, subjects=None, lookback=None, since=None, until=None, dataset=None):
        if subjects is None:
            subjects, dataset = self.universe(), dataset or self.universe_given.dataset
        stating_a_price = [name for name, each in self.datasets.items() if each.table_of_priced_bars(interval) is not None]
        served_dataset = self.dataset_meant(dataset, stating_a_price, f"the total return of bars of {interval}")
        table = served_dataset.table_of_priced_bars(interval)
        known = self.rows_known(served_dataset, table, (table.price_at_its_end,), subjects, lookback, since, until)
        if known is None:
            return served_dataset.table_of_no_rows(table, ()).with_columns(pl.lit(None, dtype=pl.Float64).alias(TOTAL_RETURN_INDEX))
        bars = known.select(pl.col(table.subject).alias(SUBJECT), pl.col(table.start).alias(STARTS), pl.col(table.price_at_its_end).alias(PRICE))
        index = index_over_the_bars(bars, self.what_holders_were_given_at_each_bar(served_dataset, bars, subjects))
        return pl.DataFrame([served_dataset.names_of_the_subjects.gather(known[table.subject]).alias(table.subject), known[table.time], index])

    def rows_of_a_table(self, served_dataset, table, values, subjects, lookback, since, until):
        rows = self.rows_known(served_dataset, table, values, subjects, lookback, since, until)
        if rows is None:
            return served_dataset.table_of_no_rows(table, values)
        handed_out = [served_dataset.names_of_the_subjects.gather(rows[table.subject]).alias(table.subject), rows[table.time]]
        for value in values:
            handed_out.append(session_types(rows[table.session_type_from], served_dataset.sessions) if value == SESSION_TYPE else rows[value])
        return pl.DataFrame(handed_out)

    # The rows of a table a read takes, as the copy holds them, each subject as its code: by subject, then by the
    # moment a row starts. A wanted value that is not yet known is empty. None where the read takes no row.
    def rows_known(self, served_dataset, table, values, subjects, lookback, since, until):
        most_bars, earliest_start, start_too_late = self.limits_of_a_read(served_dataset, lookback, since, until)
        wanted = [(known, self.seen_up_to(served_dataset) - nanoseconds_of(known.step)) for known in known_times_wanted(table, values)]
        still_wanted = {served_dataset.code_of_each_subject[subject]: most_bars for subject in subjects}
        shown_of_each_subject_in_each_file = {}
        for first_day, parquet_file in served_dataset.files_of_the_days_a_read_spans_newest_first(table, earliest_start, min(self.seen_up_to(served_dataset), start_too_late - 1)):
            short_of_bars = [code for code, bars_wanted in still_wanted.items() if bars_wanted > 0]
            if not short_of_bars:
                break
            held_by_the_file = served_dataset.working_copy.subjects_in(parquet_file, table)
            in_the_file = [code for code in short_of_bars if served_dataset.name_of_each_code[code] in held_by_the_file]
            if not in_the_file:
                continue
            file = served_dataset.file_of_the_copy(table, parquet_file)
            for code, shown in self.last_rows_shown(served_dataset, table, file, parquet_file, in_the_file, wanted, still_wanted, earliest_start, start_too_late).items():
                still_wanted[code] -= shown.height
                if shown.height > 0:
                    shown_of_each_subject_in_each_file[code, first_day] = shown
        if not shown_of_each_subject_in_each_file:
            return None
        by_subject_and_then_time = [shown_of_each_subject_in_each_file[code_and_day] for code_and_day in sorted(shown_of_each_subject_in_each_file)]
        rows = pl.concat(by_subject_and_then_time)
        if len(wanted) > 1:
            not_yet_known_is_empty = [
                pl.when(pl.col(column_served_from(known)).dt.epoch("ns") <= latest).then(pl.col(value)).alias(value)
                for known, latest in wanted for value in known.values if value in values
            ]
            rows = rows.with_columns(not_yet_known_is_empty)
        self.say_what_the_rule_served(served_dataset, table, rows, values, wanted)
        return rows

from datetime import timedelta
from pathlib import Path

import polars as pl


def find_files(folder, pattern):
    return sorted(Path(folder).glob(pattern))


def months_between(first_day, last_day):
    month, last = first_day.replace(day=1), last_day.replace(day=1)
    months = []
    while month <= last:
        months.append(f"{month:%Y-%m}")
        month = (month + timedelta(days=32)).replace(day=1)
    return months


def find_files_by_month(folder, pattern, months):
    files = []
    for month in months:
        found = find_files(folder, pattern.format(month=month))
        if not found:
            print(f"{folder}: no files for {month}; its days will be missing")
        files += found
    return files


def value_in_file_path(file, label):
    for part in Path(file).with_suffix("").parts:
        if part.startswith(f"{label}="):
            return part.removeprefix(f"{label}=")
    raise ValueError(f"{file} has no '{label}=' in its path")


def rows_in_file(file):
    ending = Path(file).suffix
    if ending == ".parquet":
        return pl.scan_parquet(file)
    if ending == ".csv":
        # A CSV file states no types: every column is read as text so that Polars guesses none.
        return pl.scan_csv(file, infer_schema=False)
    raise ValueError(f"{file}: no reader for a file ending in '{ending}'")


def read_columns(files, columns, columns_read_from_file_path=None):
    if not files:
        raise ValueError("read_columns was given no files")
    parts = []
    for file in files:
        rows = rows_in_file(file)
        present = rows.collect_schema()
        missing = [name for name in columns if name not in present]
        if missing:
            raise KeyError(f"{file} lacks the column(s) {missing}")
        part = rows.select([column_in_stated_type(name, present[name], dtype) for name, dtype in columns.items()])
        from_path = {name: value_in_file_path(file, label) for name, label in (columns_read_from_file_path or {}).items()}
        parts.append(part.with_columns([pl.lit(value).alias(name) for name, value in from_path.items()]))
    return pl.concat(parts)


def read_and_rename_columns(files, columns, columns_read_from_file_path=None):
    rows = read_columns(files, {theirs: dtype for theirs, dtype in columns.values()}, columns_read_from_file_path)
    # One of their columns may fill two of ours (the acquirer in a merger paid in shares is both the buyer
    # and the share received): renaming would keep only one of the two.
    ours_from_theirs = [pl.col(theirs).alias(ours) for ours, (theirs, _) in columns.items()]
    return rows.select(ours_from_theirs + list(columns_read_from_file_path or {}))


def column_in_stated_type(name, current_type, wanted_type):
    column = pl.col(name)
    if current_type == pl.String and wanted_type == pl.Date:
        return column.str.to_date("%Y-%m-%d")
    if current_type.is_float() and wanted_type.is_integer():
        # Without the rounding Polars cuts 2.7 to 2.
        column = column.round(mode="half_away_from_zero")
    return column.cast(wanted_type)


def in_table_form(rows, table, first_day, last_day, subjects=None, only_columns=None):
    if subjects is not None and table.subject_column:
        rows = rows.filter(pl.col(table.subject_column).is_in(list(subjects)))
    present = rows.collect_schema()
    not_given = [name for name in table.columns if name not in present and name not in table.column_formulas]
    rows = rows.with_columns([pl.lit(None, dtype=table.columns[name]).alias(name) for name in not_given])
    rows = rows.with_columns([formula.alias(name) for name, formula in table.column_formulas.items()])
    types = rows.collect_schema()
    rows = rows.select([column_in_stated_type(name, types[name], wanted) for name, wanted in table.columns.items()])
    if table.period_column:
        # A row with no date is kept in every read, so that it is counted and not lost.
        has_no_date = pl.col(table.period_column).is_null()
        period_end = pl.col(table.period_end_column or table.period_column)
        touches_the_period = (pl.col(table.period_column) <= last_day) & (period_end.is_null() | (period_end >= first_day))
        rows = rows.filter(touches_the_period | has_no_date)
    if only_columns is not None:
        # Much faster: only what those columns need is opened.
        return rows.select(only_columns).unique().sort(only_columns)
    # A table whose real rows can be alike needs a column that tells them apart.
    return rows.unique().sort(table.key)


def our_spelling_by_theirs(subjects, as_the_dataset_writes, folder):
    theirs_by_ours = {subject: as_the_dataset_writes(subject) for subject in subjects}
    ours_by_theirs = {}
    for ours, theirs in theirs_by_ours.items():
        if theirs == ours:
            continue
        written_like_another_subject = theirs in theirs_by_ours or list(theirs_by_ours.values()).count(theirs) > 1
        if written_like_another_subject:
            print(f"{folder}: {theirs} could be {ours} or another subject asked for; its rows are left as written")
        else:
            ours_by_theirs[theirs] = ours
    return ours_by_theirs


class RawDataset:
    table = None
    vendor = None
    restates_prices_at_splits = False
    folder = None
    file_pattern = None
    columns = None
    columns_read_from_file_path = {}

    def __init__(self, raw, files_read=None):
        self.raw = Path(raw)
        self.files_read = files_read

    def months_to_open(self, first_day, last_day):
        return months_between(first_day, last_day)

    # Only a month with no file is noticed: a file missing among others, or a shorter one, is not.
    def files_to_open(self, first_day, last_day):
        if "{month}" in self.file_pattern:
            return find_files_by_month(self.raw / self.folder, self.file_pattern, self.months_to_open(first_day, last_day))
        return find_files(self.raw / self.folder, self.file_pattern)

    def convert(self, rows):
        return rows

    def subject_as_written_here(self, subject):
        return subject

    def read(self, first_day, last_day, subjects=None, only_columns=None):
        files = self.files_to_open(first_day, last_day)
        if self.files_read is not None:
            self.files_read.update(files)
        rows = self.convert(read_and_rename_columns(files, self.columns, self.columns_read_from_file_path))
        if subjects is not None and self.table.subject_column:
            ours_by_theirs = our_spelling_by_theirs(subjects, self.subject_as_written_here, self.folder)
            if ours_by_theirs:
                rows = rows.with_columns(pl.col(self.table.subject_column).replace(ours_by_theirs))
        return in_table_form(rows, self.table, first_day, last_day, subjects, only_columns)


def vendor_of(datasets):
    vendors = {dataset.vendor for dataset in datasets}
    if len(vendors) != 1:
        raise ValueError(f"the datasets of one source must be of one vendor: {[dataset.__name__ for dataset in datasets]}")
    return vendors.pop()


def vendors_of(datasets_by_source):
    return {source: vendor_of(datasets) for source, datasets in datasets_by_source.items()}


def source_restates_prices_at_splits(datasets):
    return any(dataset.restates_prices_at_splits for dataset in datasets)

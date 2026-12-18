import os

import polars as pl
import pyarrow.parquet as pq

FILE_NAME_OF_EACH_PERIOD = {"month": "month={:%Y-%m}", "year": "year={:%Y}"}
PERIOD_OF_A_PIECE = "month"
# About as many rows as Polars puts in one: a reader of a few securities skips the rest of a month's file.
ROWS_IN_A_ROW_GROUP = 131072
# Polars' own level.
ZSTD_LEVEL = 3


def file_of_a_piece(folder, name, first_day, period):
    if period is None:
        return folder / f"{name}.parquet"
    return folder / name / f"{FILE_NAME_OF_EACH_PERIOD[period].format(first_day)}.parquet"


def is_a_time(dtype):
    return dtype == pl.Date or isinstance(dtype, pl.Datetime)


# Parquet names the values of a list by this path.
def text_values_of_each_column(columns):
    text = [name for name, dtype in columns.items() if dtype == pl.String]
    lists_of_text = [f"{name}.list.element" for name, dtype in columns.items() if isinstance(dtype, pl.List) and dtype.inner == pl.String]
    return [*text, *lists_of_text]


# Written beside the old file and swapped in, so that no half-written file is ever read.
def write_a_file(rows, table, path):
    if rows.schema != table.columns:
        raise ValueError(f"{path}: the rows are not the table {table.name}: {dict(rows.schema)}")
    in_order = rows.sort(list(table.key)).to_arrow()
    being_written = path.with_name(f"{path.name}.being_written")
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(
        in_order, being_written, compression="zstd", compression_level=ZSTD_LEVEL, row_group_size=ROWS_IN_A_ROW_GROUP,
        use_dictionary=text_values_of_each_column(table.columns),
        column_encoding={name: "DELTA_BINARY_PACKED" for name, dtype in table.columns.items() if is_a_time(dtype)},
    )
    os.replace(being_written, path)
    return path, rows.height


def write_the_pieces(pieces, folder, tables, period_of_each_file):
    written, waiting = [], {}
    for name, first_day, rows in pieces:
        period = period_of_each_file.get(name)
        path = file_of_a_piece(folder, name, first_day, period)
        if name in waiting and waiting[name][0] != path:
            earlier_path, parts = waiting.pop(name)
            written.append(write_a_file(pl.concat(parts), tables[name], earlier_path))
        if period in (None, PERIOD_OF_A_PIECE):
            written.append(write_a_file(rows, tables[name], path))
        else:
            waiting.setdefault(name, (path, []))[1].append(rows)
    for name, (path, parts) in waiting.items():
        written.append(write_a_file(pl.concat(parts), tables[name], path))
    return written

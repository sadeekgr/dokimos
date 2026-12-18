# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/fingerprint_of_rows/by_the_rows_alone.py
#
# A built set is known by a fingerprint of each of its files, and a rebuild compares those. Today the fingerprint is
# taken from the file's bytes. A data file holds more than its rows: how they are packed, and which library wrote it,
# with its version. So the same rows written another way give another fingerprint.
#
# Tried here: a fingerprint taken from the rows alone. The names and kinds of the columns, the number of rows, and then
# each column's values in order: numbers as the bytes of the numbers themselves, texts as their letters with their
# lengths, and which values are empty. Nothing of the file goes into it.
#
# Checked: the same rows written four ways give one fingerprint; any change to the rows gives another; and what it
# costs on a month of minute bars.
import hashlib
import sys
import tempfile
import time
from pathlib import Path

import polars as pl
import pyarrow.parquet

ROOT = Path(__file__).resolve().parents[3]
SET = ROOT / "archive" / "data" / "refined" / "sp500"
BETWEEN_TEXTS_OF_A_LIST = "\x1f"


def fingerprint_of_the_file(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()[:12]


def take_in_texts(digest, texts):
    digest.update(texts.is_null().cast(pl.UInt8).to_numpy().tobytes())
    digest.update(texts.str.len_bytes().fill_null(0).to_numpy().tobytes())
    digest.update(texts.fill_null("").str.join("").item().encode("utf-8"))


def take_in_a_column(digest, column):
    kind = column.dtype
    if kind == pl.String:
        take_in_texts(digest, column)
    elif isinstance(kind, pl.List) and kind.inner == pl.String:
        if column.list.eval(pl.element().str.contains(BETWEEN_TEXTS_OF_A_LIST, literal=True)).list.any().any():
            raise ValueError(f"{column.name} holds the mark this fingerprint puts between the texts of a list")
        digest.update(column.list.len().fill_null(0).to_numpy().tobytes())
        take_in_texts(digest, column.list.join(BETWEEN_TEXTS_OF_A_LIST))
    elif kind.is_numeric() or kind.is_temporal() or kind == pl.Boolean:
        numbers = column.cast(pl.UInt8) if kind == pl.Boolean else column.to_physical()
        digest.update(column.is_null().cast(pl.UInt8).to_numpy().tobytes())
        digest.update(numbers.fill_null(0).to_numpy().tobytes())
    else:
        raise ValueError(f"{column.name} is of a kind this fingerprint does not take in yet: {kind}")


def fingerprint_of_the_rows(table):
    digest = hashlib.sha256()
    for name, kind in table.schema.items():
        digest.update(f"{name}\0{kind}\0".encode("utf-8"))
    digest.update(table.height.to_bytes(8, "little"))
    for column in table.get_columns():
        take_in_a_column(digest, column.rechunk())
    return digest.hexdigest()[:12]


def written_four_ways(name):
    stored = SET / name
    table = pl.read_parquet(stored)
    with tempfile.TemporaryDirectory() as folder:
        again, packed_another_way, by_another_library = (Path(folder) / each for each in ("again.parquet", "packed_another_way.parquet", "by_another_library.parquet"))
        table.write_parquet(again)
        table.write_parquet(packed_another_way, compression="snappy")
        pyarrow.parquet.write_table(table.to_arrow(), by_another_library)
        files = (("as the set holds it", stored), ("written again by Polars", again), ("packed another way", packed_another_way), ("written by another library", by_another_library))
        print(f"{name}: {table.height:,} rows, written by '{pyarrow.parquet.ParquetFile(stored).metadata.created_by}'")
        for said, path in files:
            print(f"   {said:26} of the file {fingerprint_of_the_file(path)}   of the rows {fingerprint_of_the_rows(pl.read_parquet(path))}")
    return table


def changes_show(table):
    as_it_is = fingerprint_of_the_rows(table)
    number = [name for name, kind in table.schema.items() if kind == pl.Float64][0]
    text = [name for name, kind in table.schema.items() if kind == pl.String][0]
    row = pl.int_range(pl.len())
    changed = {
        "one number changed in its last digit": table.with_columns(pl.when(row == 7).then(pl.col(number) * (1 + 2.3e-16)).otherwise(pl.col(number)).alias(number)),
        "one number made empty": table.with_columns(pl.when(row == 7).then(None).otherwise(pl.col(number)).alias(number)),
        "one text changed by a letter": table.with_columns(pl.when(row == 7).then(pl.col(text) + "x").otherwise(pl.col(text)).alias(text)),
        "two rows swapped": pl.concat([table[1:2], table[0:1], table[2:]]),
        "the last row left out": table[:-1],
        "one column renamed": table.rename({number: number + "_"}),
    }
    for said, other in changed.items():
        print(f"   {said:38} {'another fingerprint' if fingerprint_of_the_rows(other) != as_it_is else 'THE SAME FINGERPRINT'}")


def main():
    written_four_ways("securities.parquet")
    daily = written_four_ways("bars_1day/year=2021.parquet")
    print("a change to the rows of the daily bars of 2021:")
    changes_show(daily)
    month = SET / "bars_1min" / "month=2023-06.parquet"
    started = time.perf_counter()
    fingerprint_of_the_file(month)
    of_the_file_took = time.perf_counter() - started
    started = time.perf_counter()
    table = pl.read_parquet(month)
    reading_took = time.perf_counter() - started
    started = time.perf_counter()
    fingerprint_of_the_rows(table)
    of_the_rows_took = time.perf_counter() - started
    print(f"a month of minute bars, {table.height:,} rows of {table.width} columns: of the file {of_the_file_took:.2f} s; of the rows {reading_took + of_the_rows_took:.2f} s ({reading_took:.2f} s to read them, {of_the_rows_took:.2f} s to take them in)")


main()

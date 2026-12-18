import hashlib
from pathlib import Path

import polars as pl

from pipeline.shared.file_tables import FILE_IDENTIFIERS, RAW_FILES_READ


# The word a column's kind is fingerprinted under. A kind with no word is refused.
WORD_OF_EACH_KIND = (
    (pl.String, "text"), (pl.Boolean, "true or false"), (pl.Date, "day"), (pl.Float64, "number, 64 bits"), (pl.Float32, "number, 32 bits"),
    (pl.Int64, "whole number, 64 bits"), (pl.Int32, "whole number, 32 bits"), (pl.Int16, "whole number, 16 bits"), (pl.Int8, "whole number, 8 bits"),
    (pl.UInt64, "whole number of nought or more, 64 bits"), (pl.UInt32, "whole number of nought or more, 32 bits"),
    (pl.UInt16, "whole number of nought or more, 16 bits"), (pl.UInt8, "whole number of nought or more, 8 bits"),
)


def fingerprint_of_a_file(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def word_of_a_kind(kind):
    for plain_kind, word in WORD_OF_EACH_KIND:
        if kind == plain_kind:
            return word
    if isinstance(kind, pl.Datetime):
        return f"moment, {kind.time_unit}, {kind.time_zone or 'no zone'}"
    if isinstance(kind, pl.Duration):
        return f"length of time, {kind.time_unit}"
    if isinstance(kind, pl.List):
        inner = word_of_a_kind(kind.inner)
        return None if inner is None else f"list of {inner}"
    return None


def take_in_numbers(digest, numbers):
    as_stored = numbers.to_numpy()
    digest.update(as_stored.astype(as_stored.dtype.newbyteorder("<"), copy=False).tobytes())


# Which values are empty, then the values, an empty one as nought: a number in its own bytes; a text as its length in
# bytes, then all the letters; a list as its count of elements, then all the elements as a column of their own.
def take_in(digest, column):
    kind = column.dtype
    take_in_numbers(digest, column.is_null().cast(pl.UInt8))
    if kind == pl.String:
        take_in_numbers(digest, column.str.len_bytes().fill_null(0).cast(pl.UInt32))
        digest.update(column.drop_nulls().str.join("").item().encode("utf-8"))
    elif isinstance(kind, pl.List):
        counts = column.list.len().fill_null(0).cast(pl.UInt32)
        take_in_numbers(digest, counts)
        take_in(digest, column.filter(counts > 0).explode())
    elif kind == pl.Boolean:
        take_in_numbers(digest, column.fill_null(False).cast(pl.UInt8))
    else:
        take_in_numbers(digest, column.to_physical().fill_null(0))


# The same rows give the same fingerprint however a file packs them, and whichever library wrote it.
def fingerprint_of_rows(table):
    words = [word_of_a_kind(kind) for kind in table.dtypes]
    with_no_word = [f"{name} ({kind})" for name, kind, word in zip(table.columns, table.dtypes, words) if word is None]
    if with_no_word:
        raise ValueError(f"a fingerprint of rows takes in texts, numbers, true or false, days, moments, lengths of time and lists of them, not {', '.join(with_no_word)}")
    digest = hashlib.sha256()
    digest.update(table.width.to_bytes(8, "little"))
    take_in(digest, pl.Series(table.columns, dtype=pl.String))
    take_in(digest, pl.Series(words, dtype=pl.String))
    digest.update(table.height.to_bytes(8, "little"))
    for column in table.get_columns():
        take_in(digest, column)
    return digest.hexdigest()


def raw_files_read(raw, files):
    raw = Path(raw).resolve()
    paths = sorted(Path(file).resolve() for file in files)
    rows = [(path.relative_to(raw).as_posix(), path.stat().st_size, fingerprint_of_a_file(path)) for path in paths]
    return pl.DataFrame(rows, schema=RAW_FILES_READ.columns, orient="row")


def table_of_a_file(folder, path):
    parts = path.relative_to(folder).parts
    return parts[0] if len(parts) > 1 else path.stem


def file_identifiers(folder, written, fingerprints, dataset, built_at):
    rows = []
    for path, number_of_rows in written:
        file = path.relative_to(folder).as_posix()
        rows.append((dataset, file, table_of_a_file(folder, path), number_of_rows, path.stat().st_size, fingerprints[file], built_at))
    return pl.DataFrame(rows, schema=FILE_IDENTIFIERS.columns, orient="row")


def remove_the_files_not_written(folder, written, leaving_out):
    kept = {path.resolve() for path, number_of_rows in written}
    removed = [path for path in sorted(folder.rglob("*")) if path.is_file() and path.resolve() not in kept and path.name not in leaving_out]
    for path in removed:
        path.unlink()
    for empty in sorted((path for path in folder.rglob("*") if path.is_dir() and not any(path.iterdir())), reverse=True):
        empty.rmdir()
    return [path.relative_to(folder).as_posix() for path in removed]

import polars as pl

MOMENT = pl.Datetime("ns", "UTC")


# A date, or a time that names no zone, would be read as UTC, hours from the moment it meant.
def check_moments_in(schema, columns, holder):
    for column in columns:
        dtype = schema[column]
        if not isinstance(dtype, pl.Datetime) or dtype.time_zone is None:
            raise ValueError(f"{holder} holds {column} as {dtype}: a moment is a time that names its zone, as {MOMENT}")


def as_moments(rows, columns, holder):
    check_moments_in(rows.schema, columns, holder)
    return rows.with_columns([pl.col(column).dt.convert_time_zone("UTC").dt.cast_time_unit("ns") for column in columns])

import polars as pl

MOMENT = pl.Datetime("ns", "UTC")


# A column read as moments holds times that name their zone. A date, or a time that names no zone, says no moment by
# itself: read as one, it would count from midnight, or from the clock, in UTC, hours from the moment it meant.
def check_moments_in(schema, columns, holder):
    for column in columns:
        dtype = schema[column]
        if not isinstance(dtype, pl.Datetime) or dtype.time_zone is None:
            raise ValueError(f"{holder} holds {column} as {dtype}: a moment is a time that names its zone, as {MOMENT}")


# The rows with each of the columns named as moments: nanoseconds since 1970 in UTC.
def as_moments(rows, columns, holder):
    check_moments_in(rows.schema, columns, holder)
    return rows.with_columns([pl.col(column).dt.convert_time_zone("UTC").dt.cast_time_unit("ns") for column in columns])

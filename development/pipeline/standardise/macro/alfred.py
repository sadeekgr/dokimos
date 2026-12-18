import gzip
import json
from datetime import date
from pathlib import Path

import polars as pl

from pipeline.shared.macro.observation_tables import FREQUENCY, OBSERVATIONS, PERIOD, RELEASED_ON, SEASONAL_ADJUSTMENT, SERIES, SERIES_TABLE, TITLE, UNITS, VALUE
from pipeline.shared.table import KNOWN_AT

FOLDER = "alfred"
FILE_PATTERN = "series_id=*.json.gz"
# ALFRED writes a value it does not have as a full stop, and a value still shown today as shown until this day.
NO_VALUE = "."
STILL_SHOWN = date(9999, 12, 31)
SHOWN_UNTIL = "shown_until"
SAME_PERIOD = [SERIES, PERIOD]


# Each fetch holds every series whole, with all its releases, so the newest alone serves.
def files_of_the_newest_fetch(raw):
    fetches = sorted(path for path in (Path(raw) / FOLDER).iterdir() if path.is_dir())
    if not fetches:
        raise FileNotFoundError(f"{Path(raw) / FOLDER} holds no fetch")
    return sorted(fetches[-1].glob(FILE_PATTERN))


def what_the_files_state(files):
    described, shown = [], []
    for file in files:
        stated = json.loads(gzip.open(file, "rt", encoding="utf-8").read())
        series = stated["series"]
        described.append((series["id"], series["title"], series["frequency"], series["units"], series["seasonal_adjustment"]))
        for each in stated["observations"]:
            shown.append((series["id"], each["date"], each["realtime_start"], each["realtime_end"], None if each["value"] == NO_VALUE else each["value"]))
    as_text = {SERIES: pl.String, PERIOD: pl.String, RELEASED_ON: pl.String, SHOWN_UNTIL: pl.String, VALUE: pl.String}
    as_shown = pl.DataFrame(shown, schema=as_text, orient="row").with_columns(pl.col(PERIOD, RELEASED_ON, SHOWN_UNTIL).str.to_date("%Y-%m-%d"), pl.col(VALUE).cast(pl.Float64))
    return pl.DataFrame(described, schema=SERIES_TABLE.columns, orient="row"), as_shown


# Where ALFRED stopped showing a period's value and showed no other from the next day on, the period was withdrawn
# that next day: a row with no value says so.
def rows_that_say_a_value_was_withdrawn(shown):
    in_order = shown.sort(SERIES, PERIOD, RELEASED_ON)
    next_release = pl.col(RELEASED_ON).shift(-1).over(SAME_PERIOD)
    day_after = pl.col(SHOWN_UNTIL).dt.offset_by("1d")
    nothing_follows_at_once = (pl.col(SHOWN_UNTIL) != STILL_SHOWN) & (next_release.is_null() | (next_release > day_after))
    return in_order.filter(nothing_follows_at_once).select(SERIES, PERIOD, day_after.alias(RELEASED_ON), pl.col(SHOWN_UNTIL), pl.lit(None, dtype=pl.Float64).alias(VALUE))


def observations_in_table_form(shown, time_zone):
    withdrawn = rows_that_say_a_value_was_withdrawn(shown)
    in_order = pl.concat([shown, withdrawn]).sort(SERIES, PERIOD, RELEASED_ON)
    repeats_the_value_before = pl.col(VALUE).eq_missing(pl.col(VALUE).shift(1).over(SAME_PERIOD)) & (pl.int_range(pl.len()).over(SAME_PERIOD) > 0)
    changed = in_order.filter(~repeats_the_value_before)
    end_of_the_day_it_was_released = pl.col(RELEASED_ON).dt.offset_by("1d").cast(pl.Datetime("ns")).dt.replace_time_zone(time_zone).dt.convert_time_zone("UTC")
    observations = changed.with_columns(end_of_the_day_it_was_released.alias(KNOWN_AT)).select(list(OBSERVATIONS.columns)).sort(list(OBSERVATIONS.key))
    counted = {"values the files show": shown.height, "of them with no value": shown[VALUE].null_count(), "rows added for a value withdrawn": withdrawn.height, "repeats left out": in_order.height - changed.height}
    return observations, counted


def series_and_observations_of_alfred(raw, time_zone, files_read=None):
    files = files_of_the_newest_fetch(raw)
    if files_read is not None:
        files_read.update(files)
    series, shown = what_the_files_state(files)
    observations, counted = observations_in_table_form(shown, time_zone)
    return series.sort(SERIES), observations, counted

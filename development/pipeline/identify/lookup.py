import polars as pl

LABEL = "label"
SUBJECT = "subject"
FROM_DAY = "from_day"
TO_DAY = "to_day"


def rows_with_subjects(rows, meanings, label_column, day_column, subject_column):
    rows = rows.with_row_index("row")
    meanings = meanings.rename({LABEL: label_column, SUBJECT: subject_column})
    starts_by_the_day = pl.col(FROM_DAY).is_null() | (pl.col(FROM_DAY) <= pl.col(day_column))
    lasts_to_the_day = pl.col(TO_DAY).is_null() | (pl.col(TO_DAY) >= pl.col(day_column))
    found = rows.select("row", label_column, day_column).join(meanings, on=label_column).filter(starts_by_the_day & lasts_to_the_day)
    found_once = found.filter(pl.len().over("row") == 1).select("row", subject_column)
    return rows.join(found_once, on="row", how="left", maintain_order="left").drop("row")

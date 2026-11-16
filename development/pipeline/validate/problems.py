import polars as pl

from pipeline.shared.table import DOUBTS


def count_problems(rows, table):
    columns_that_must_be_filled = [name for name in table.columns if name not in table.columns_allowed_empty]
    counts = {
        "rows": pl.len(),
        f"same {' and '.join(table.key)} twice": pl.struct(table.key).is_duplicated().sum(),
        "empty value": pl.any_horizontal(pl.col(columns_that_must_be_filled).is_null()).sum(),
    }
    counts.update({name: is_a_problem.sum() for name, is_a_problem in table.row_problems.items()})
    if DOUBTS in table.columns:
        every_doubt_has_a_meaning = pl.col(DOUBTS).list.eval(pl.element().is_in(list(table.doubts))).list.all()
        counts["doubt with no meaning stated"] = (~every_doubt_has_a_meaning).sum()
    return rows.select([count.alias(name) for name, count in counts.items()]).collect().row(0, named=True)

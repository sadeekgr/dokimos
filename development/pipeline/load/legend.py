import polars as pl

from pipeline.shared.file_tables import COLUMN, DOUBT, LEGEND, REASON, TABLE, TIMES


def what_a_table_lacks_for_the_legend(table):
    lacking = [] if table.meaning else ["what one row is"]
    lacking += [f"the meaning of the column {column}" for column in table.columns if not table.column_meanings.get(column)]
    lacking += [f"a meaning of {column}, which is no column" for column in table.column_meanings if column not in table.columns]
    lacking += [f"the meaning of the doubt {doubt}" for doubt, meaning in table.doubts.items() if not meaning]
    lacking += [f"the meaning of the reason {reason}" for reason, meaning in table.reasons.items() if not meaning]
    lacking += [f"a time of {value}, which is no column" for times in table.times for value in times.values if value not in table.columns]
    return lacking


def legend_of_the_tables(tables_by_name):
    rows = []
    for name, table in tables_by_name.items():
        rows.append((name, TABLE, name, table.meaning))
        rows += [(name, COLUMN, column, table.column_meanings[column]) for column in table.columns]
        rows += [(name, DOUBT, doubt, meaning) for doubt, meaning in table.doubts.items()]
        rows += [(name, REASON, reason, meaning) for reason, meaning in table.reasons.items()]
        rows += [(name, TIMES, ", ".join(times.values), f"A {times.kind}: {times.happened}. Known: {times.known}.") for times in table.times]
    return pl.DataFrame(rows, schema=LEGEND.columns, orient="row")

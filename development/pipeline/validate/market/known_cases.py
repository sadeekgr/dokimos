from dataclasses import dataclass

import polars as pl

NUMBER = "number"
TABLE = "table"
KEY = "key"
COLUMN = "column"
STATED = "stated"
FOUND = "found"
OUTCOME = "outcome"
WHY = "why"
AS_STATED = "as stated"
WITHIN_THE_MARGIN = "within the margin"
DIFFERS = "differs"
NO_ROW = "no row"
SEVERAL_ROWS = "several rows"
TABLE_NOT_BUILT = "table not built"
RESULTS = {NUMBER: pl.Int64, TABLE: pl.String, KEY: pl.String, COLUMN: pl.String, STATED: pl.String, FOUND: pl.String, OUTCOME: pl.String, WHY: pl.String}


@dataclass(frozen=True)
class KnownCase:
    table: str
    key: dict
    column: str
    value: object
    why: str


def what_a_case_names_that_its_table_lacks(case, tables):
    if case.table not in tables:
        return [f"table {case.table}"]
    return [f"column {column} of {case.table}" for column in [*case.key, case.column] if column not in tables[case.table].columns]


def is_a_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


# A case names one of a row's doubts, not all of them.
def outcome_of_the_one_row(found, stated, margin):
    if isinstance(found, list):
        return AS_STATED if stated in found else DIFFERS
    if found == stated:
        return AS_STATED
    if margin is not None and is_a_number(found) and is_a_number(stated) and abs(found - stated) <= margin * min(abs(found), abs(stated)):
        return WITHIN_THE_MARGIN
    return DIFFERS


def result_of_a_case(number, case, found, outcome):
    key = ", ".join(f"{column} {value}" for column, value in case.key.items())
    return number, case.table, key, case.column, str(case.value), None if found is None else str(found), outcome, case.why


def known_cases_against_the_rows(rows, cases_by_number, margin_of_each_column):
    results = []
    for number, case in cases_by_number.items():
        is_the_row = pl.all_horizontal([pl.col(column).eq_missing(pl.lit(value)) for column, value in case.key.items()])
        found = rows.filter(is_the_row).select(case.column).collect().to_series().to_list()
        if len(found) == 1:
            results.append(result_of_a_case(number, case, found[0], outcome_of_the_one_row(found[0], case.value, margin_of_each_column.get(case.column))))
        else:
            results.append(result_of_a_case(number, case, None, NO_ROW if not found else SEVERAL_ROWS))
    return pl.DataFrame(results, schema=RESULTS, orient="row")


def known_cases_of_a_table_not_built(cases_by_number):
    return pl.DataFrame([result_of_a_case(number, case, None, TABLE_NOT_BUILT) for number, case in cases_by_number.items()], schema=RESULTS, orient="row")


# The pieces of a table hold no row twice, so a case is found in one piece at most.
def known_cases_found_in_any_piece(results_of_each_piece):
    results = pl.concat(results_of_each_piece)
    return results.sort(NUMBER, pl.col(OUTCOME) == NO_ROW).unique(NUMBER, keep="first", maintain_order=True)

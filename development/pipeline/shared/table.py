from dataclasses import dataclass, field

DOUBTS = "doubts"
SOURCE = "source"
KNOWN_AT = "known_at"

ONE_SOURCE = "one_source"
SOURCES_DIFFER = "sources_differ"
SOURCES_SPLIT = "sources_split"

MOMENT = "moment"
RANGE = "range"

MEANING_OF_DOUBTS = "The doubts about this row: short names, each explained in this legend. Empty when there is nothing to say."
MEANING_OF_SOURCE = "The source this row's values were taken from."


# kind: MOMENT or RANGE. happened, known: the column or the rule each time comes from.
@dataclass(frozen=True)
class TimesOfValues:
    values: tuple
    kind: str
    happened: str
    known: str


@dataclass(frozen=True)
class Table:
    name: str
    columns: dict
    key: tuple
    column_formulas: dict = field(default_factory=dict)
    columns_allowed_empty: tuple = ()
    row_problems: dict = field(default_factory=dict)
    doubts: dict = field(default_factory=dict)
    subject_column: str = None
    period_column: str = None
    period_end_column: str = None
    meaning: str = ""
    column_meanings: dict = field(default_factory=dict)
    times: tuple = ()
    reasons: dict = field(default_factory=dict)


def meanings_of_the_choice_doubts(what_is_chosen, before_each_name=""):
    return {
        f"{before_each_name}{ONE_SOURCE}": f"Only one source gives {what_is_chosen}, or only sources of the same vendor.",
        f"{before_each_name}{SOURCES_DIFFER}": f"Two or more vendors give {what_is_chosen}, and no two of them agree within the margin. It is the most trusted source's.",
        f"{before_each_name}{SOURCES_SPLIT}": f"Two or more vendors agree on {what_is_chosen} as taken, and two or more others agree on something else. What more vendors agree on is taken; between equals, the very same numbers first, then the more trusted source.",
    }

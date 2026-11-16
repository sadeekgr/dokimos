from dataclasses import dataclass, field

DOUBTS = "doubts"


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

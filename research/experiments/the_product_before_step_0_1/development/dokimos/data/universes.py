import json
from dataclasses import dataclass
from pathlib import Path


# The subjects of one dataset that a strategy may consider at a moment. Its members come from a table of stays of the
# dataset, and are then those whose stay holds at that moment. Or it names them: it is then the same at every moment,
# and not point-in-time, since whoever chose the names knew which subjects lasted. min_age_sessions leaves a subject
# out until its first row in the table aged_by lies that many sessions back.
@dataclass(frozen=True)
class Universe:
    name: str
    dataset: str
    stays: str = None
    subjects: tuple = None
    min_age_sessions: int = None
    aged_by: str = None

    def __post_init__(self):
        if (self.stays is None) == (self.subjects is None):
            raise ValueError(f"the universe {self.name} takes its members from a table of stays or names them, one of the two")
        if (self.min_age_sessions is None) != (self.aged_by is None):
            raise ValueError(f"the universe {self.name} states an age together with the table that tells it, or neither")
        if self.min_age_sessions is not None and self.min_age_sessions < 1:
            raise ValueError(f"the universe {self.name} asks for an age of {self.min_age_sessions} sessions: one session is the least, since a subject has no row yet on the morning of its first day")

    @property
    def point_in_time(self):
        return self.subjects is None


def universe_declared_in(json_file):
    stated = json.loads(Path(json_file).read_text(encoding="utf-8"))
    if "subjects" in stated:
        stated["subjects"] = tuple(stated["subjects"])
    return Universe(**stated)

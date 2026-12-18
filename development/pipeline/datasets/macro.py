from pathlib import Path

from pipeline.load.legend import what_a_table_lacks_for_the_legend
from pipeline.load.written_set import WrittenSet
from pipeline.shared.macro.observation_tables import OBSERVATIONS, SERIES_TABLE
from pipeline.standardise.macro.alfred import series_and_observations_of_alfred


class MacroSet(WrittenSet):
    tables = {"series": SERIES_TABLE, "observations": OBSERVATIONS}
    period_of_each_file = {}
    # ALFRED gives a release's day with no clock time: it counts as known at that day's end in the United States.
    time_zone_of_a_release = "America/New_York"

    def __init__(self, raw):
        self.raw = Path(raw)
        self.files_read = set()
        lacking_for_the_legend = {name: lacking for name, table in self.tables_of_the_legend().items() if (lacking := what_a_table_lacks_for_the_legend(table))}
        if lacking_for_the_legend:
            raise ValueError(f"{type(self).__name__}: tables lack what the legend says of them: {lacking_for_the_legend}")

    def pieces_in_order(self):
        series, observations, counted = series_and_observations_of_alfred(self.raw, self.time_zone_of_a_release, self.files_read)
        print(f"{series.height} series, {observations.height} observations; {counted}")
        yield "series", None, series
        yield "observations", None, observations


# Run from development/: python -m pipeline.datasets.macro
if __name__ == "__main__":
    DATA = Path(__file__).resolve().parents[3] / "archive" / "data"
    MacroSet(DATA / "raw").write(DATA / "refined" / "macro")

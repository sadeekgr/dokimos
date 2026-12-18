import polars as pl

from pipeline.shared.table import KNOWN_AT, RANGE, Table, TimesOfValues

SERIES = "series"
TITLE = "title"
FREQUENCY = "frequency"
UNITS = "units"
SEASONAL_ADJUSTMENT = "seasonal_adjustment"
PERIOD = "period"
RELEASED_ON = "released_on"
VALUE = "value"

SERIES_TABLE = Table(
    name="series",
    columns={SERIES: pl.String, TITLE: pl.String, FREQUENCY: pl.String, UNITS: pl.String, SEASONAL_ADJUSTMENT: pl.String},
    key=(SERIES,),
    subject_column=SERIES,
    meaning="One series, as its source described it on the day the raw file was fetched. The description states no time: nothing says since when a title, a unit or an adjustment has held.",
    column_meanings={
        SERIES: "The series, by the name its source gives it.",
        TITLE: "What the series measures, in its source's words.",
        FREQUENCY: "How long a period of the series is: a day, a month or a quarter.",
        UNITS: "The unit of its values.",
        SEASONAL_ADJUSTMENT: "Whether its values are adjusted for the season, in its source's words.",
    },
)

OBSERVATIONS = Table(
    name="observations",
    columns={SERIES: pl.String, PERIOD: pl.Date, KNOWN_AT: pl.Datetime("ns", "UTC"), RELEASED_ON: pl.Date, VALUE: pl.Float64},
    key=(SERIES, PERIOD, KNOWN_AT),
    columns_allowed_empty=(VALUE,),
    subject_column=SERIES,
    period_column=PERIOD,
    meaning=(
        "One value of a series for one period, as one release stated it. A later row of the same series and period is a revision of it. "
        "A row with no value says that from that release on the source gave no value for the period. A release that repeats the value before it is no row."
    ),
    column_meanings={
        SERIES: "The series, by its name in series.",
        PERIOD: "The first day of the period the value is of.",
        KNOWN_AT: "When the value became known: the end of released_on where the figures are published. The source states the day and no clock time.",
        RELEASED_ON: "The first day the source showed this value for the period.",
        VALUE: "The value, in the unit its series states. Empty where the release gave none.",
    },
    times=(TimesOfValues(values=(VALUE,), kind=RANGE, happened=f"the period that starts on {PERIOD}", known=KNOWN_AT),),
)

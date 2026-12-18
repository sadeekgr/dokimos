import polars as pl

from pipeline.shared.table import MOMENT, RANGE, Table

DATASET = "dataset"
FILE = "file"
TABLE = "table"
ROWS = "rows"
SIZE = "size"
SHA256 = "sha256"
FINGERPRINT_OF_ROWS = "fingerprint_of_rows"
BUILT_AT = "built_at"
KIND = "kind"
NAME = "name"
MEANING = "meaning"
TIMES = "times"
COLUMN = "column"
DOUBT = "doubt"
REASON = "reason"

FILE_IDENTIFIERS = Table(
    name="file identifiers",
    columns={DATASET: pl.String, FILE: pl.String, TABLE: pl.String, ROWS: pl.Int64, SIZE: pl.Int64, FINGERPRINT_OF_ROWS: pl.String, BUILT_AT: pl.Datetime("ns", "UTC")},
    key=(FILE,),
    meaning="One file of the set, as the build that wrote the set left it.",
    column_meanings={
        DATASET: "The set's folder inside archive/data/.",
        FILE: "The file's path inside the set's folder.",
        TABLE: "The table the file holds.",
        ROWS: "The rows the file holds.",
        SIZE: "The file's size, in bytes.",
        FINGERPRINT_OF_ROWS: (
            "The fingerprint of its rows: the SHA-256 of its columns' names and kinds, its number of rows and each column's values, in order. The same rows give the same"
            " fingerprint however the file packs them."
        ),
        BUILT_AT: "When the build that wrote the set ended, in UTC.",
    },
)

RAW_FILES_READ = Table(
    name="raw files read",
    columns={FILE: pl.String, SIZE: pl.Int64, SHA256: pl.String},
    key=(FILE,),
    meaning="One raw file the build opened: what the set was made from.",
    column_meanings={FILE: "The file's path inside archive/data/raw/.", SIZE: "The file's size, in bytes.", SHA256: "Its fingerprint: the SHA-256 of its bytes."},
)

LEGEND = Table(
    name="legend",
    columns={TABLE: pl.String, KIND: pl.String, NAME: pl.String, MEANING: pl.String},
    key=(TABLE, KIND, NAME),
    meaning="One table, column, doubt, reason or statement of times of the set, with its meaning in a sentence.",
    column_meanings={
        TABLE: "The table it belongs to.",
        KIND: (
            f"{TABLE}: what one row of the table is; {COLUMN}: what a column holds; {DOUBT}: what a doubt in the column doubts says; {REASON}: why a row was left out;"
            f" {TIMES}: for some of the table's values, whether they happen at a {MOMENT} or over a {RANGE}, when, and when they became known."
        ),
        NAME: "The column's, the doubt's or the reason's name, the table's own, or for times the values they are for.",
        MEANING: "Its meaning, in a sentence.",
    },
)

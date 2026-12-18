import polars as pl

from pipeline.shared.market.bar_tables import DAY, MEANING_OF_SECURITY, SECURITY, TICKER
from pipeline.shared.table import DOUBTS, KNOWN_AT, MEANING_OF_DOUBTS, MOMENT, RANGE, Table, TimesOfValues

FIRST_DAY = "first_day"
LAST_DAY = "last_day"
FIRST_DAY_KNOWN_AT = "first_day_known_at"
LAST_DAY_KNOWN_AT = "last_day_known_at"

NAME = "name"
EXCHANGE = "exchange"
SECURITY_KIND = "security_kind"
CURRENCY = "currency"
COMPANY_NUMBER = "company_number"
SHARE_CLASS_FIGI = "share_class_figi"
LISTED_DAY = "listed_day"
DELISTED_DAY = "delisted_day"

TICKER_OF_THE_DAY = "ticker_of_the_day"
TICKER_OF_THE_DAY_FOR_RECORDS = "ticker_of_the_day_for_records"
LAST_TICKER = "last_ticker"

FIRST_DAY_RESTS_ON_SILENCE = "first_day_rests_on_silence"
LAST_DAY_RESTS_ON_SILENCE = "last_day_rests_on_silence"
RENAME_DAY_DIFFERS_FROM_RECORD = "rename_day_differs_from_record"
SECURITY_KINDS_DIFFER = "security_kinds_differ"
CURRENCIES_DIFFER = "currencies_differ"

CURRENCY_IS_NO_CODE = {"currency not three capital letters": ~pl.col(CURRENCY).str.contains(r"^[A-Z]{3}$")}

SECURITIES = Table(
    name="securities",
    columns={
        SECURITY: pl.String,
        SECURITY_KIND: pl.String,
        CURRENCY: pl.String,
        DOUBTS: pl.List(pl.String),
    },
    key=(SECURITY,),
    columns_allowed_empty=(SECURITY_KIND, CURRENCY),
    row_problems={"name not in the form COUNTRY:TICKER@YYYY-MM-DD": ~pl.col(SECURITY).str.contains(r"^[A-Z]{2}:[^\s:@]+@\d{4}-\d{2}-\d{2}$"), **CURRENCY_IS_NO_CODE},
    doubts={
        SECURITY_KINDS_DIFFER: "Its tickers are listed with different kinds, so no kind is stated.",
        CURRENCIES_DIFFER: "Its tickers are listed in different currencies, or a hand-entered row states another, so no currency is stated.",
    },
    meaning="One security, for good: only what never changes about it.",
    column_meanings={
        SECURITY: (
            "The security's name: its country, the ticker it first traded under in the set's window and the day of that first trade, or the window's"
            " first day if it traded before (US:FB@2021-01-04). It never changes; the tickers are in ticker_history."
        ),
        SECURITY_KIND: "The kind Massive's ticker lists state for the security, as Massive writes it: CS a common share, ETF a fund. Empty where no list row is the security's own.",
        CURRENCY: (
            "The currency its prices and its dividends are in, by its three-letter code: USD. It is the one Massive's ticker lists state for the security, or the one entered"
            " by hand where no list row is the security's own. Empty where none is stated."
        ),
        DOUBTS: MEANING_OF_DOUBTS,
    },
)

TICKER_HISTORY = Table(
    name="ticker history",
    columns={
        SECURITY: pl.String,
        TICKER: pl.String,
        FIRST_DAY: pl.Date,
        LAST_DAY: pl.Date,
        FIRST_DAY_KNOWN_AT: pl.Datetime("ns", "UTC"),
        LAST_DAY_KNOWN_AT: pl.Datetime("ns", "UTC"),
        DOUBTS: pl.List(pl.String),
    },
    key=(SECURITY, FIRST_DAY),
    columns_allowed_empty=(FIRST_DAY, LAST_DAY, FIRST_DAY_KNOWN_AT, LAST_DAY_KNOWN_AT),
    row_problems={"last day before first day": pl.col(LAST_DAY) < pl.col(FIRST_DAY)},
    doubts={
        FIRST_DAY_RESTS_ON_SILENCE: "No rename record marks this first day. Only a long silence of the ticker before it says that a new share began here.",
        LAST_DAY_RESTS_ON_SILENCE: "No rename record marks this last day. Only a long silence of the ticker after it says that the share ended here.",
        RENAME_DAY_DIFFERS_FROM_RECORD: "The rename record is dated on another day. The day here is the one the bars show.",
    },
    meaning="One stretch of days in which a security traded under one ticker.",
    column_meanings={
        SECURITY: MEANING_OF_SECURITY,
        TICKER: "The ticker the security traded under in this stretch.",
        FIRST_DAY: "The stretch's first traded day. Empty: the security had the ticker before the traded days read begin, with no long silence to mark a start.",
        LAST_DAY: "The stretch's last traded day. Empty: the security still traded under the ticker after the set's last day.",
        FIRST_DAY_KNOWN_AT: "When the first day became known. Empty: no source dates a change of ticker in advance.",
        LAST_DAY_KNOWN_AT: "When the last day became known. Empty: no source dates a change of ticker in advance.",
        DOUBTS: MEANING_OF_DOUBTS,
    },
    times=(TimesOfValues((TICKER,), RANGE, "from first_day to last_day", "first_day_known_at and last_day_known_at, one for each end"),),
)

SOURCE_TICKER_DETAILS = Table(
    name="source ticker details",
    columns={
        TICKER: pl.String,
        NAME: pl.String,
        EXCHANGE: pl.String,
        SECURITY_KIND: pl.String,
        CURRENCY: pl.String,
        COMPANY_NUMBER: pl.String,
        SHARE_CLASS_FIGI: pl.String,
        LISTED_DAY: pl.Date,
        DELISTED_DAY: pl.Date,
        KNOWN_AT: pl.Datetime("ns", "UTC"),
    },
    # A list holds a ticker once, so a row is about the last company that used it.
    # A listed day: the ticker was listed with these details on that day. Neither day: no longer listed, day not stated.
    key=(TICKER,),
    columns_allowed_empty=(NAME, EXCHANGE, SECURITY_KIND, CURRENCY, COMPANY_NUMBER, SHARE_CLASS_FIGI, LISTED_DAY, DELISTED_DAY, KNOWN_AT),
    row_problems={"listed and delisted at once": pl.col(LISTED_DAY).is_not_null() & pl.col(DELISTED_DAY).is_not_null(), **CURRENCY_IS_NO_CODE},
    subject_column=TICKER,
)

# A row is for the security that traded under the ticker on the day.
HAND_ENTERED_CURRENCIES = Table(
    name="hand-entered currencies",
    columns={TICKER: pl.String, DAY: pl.Date, CURRENCY: pl.String},
    key=(TICKER, DAY),
    row_problems=CURRENCY_IS_NO_CODE,
    subject_column=TICKER,
    period_column=DAY,
)

TICKER_DETAILS = Table(
    name="ticker details",
    columns={
        SECURITY: pl.String,
        TICKER: pl.String,
        DAY: pl.Date,
        NAME: pl.String,
        EXCHANGE: pl.String,
        COMPANY_NUMBER: pl.String,
        SHARE_CLASS_FIGI: pl.String,
        KNOWN_AT: pl.Datetime("ns", "UTC"),
        DOUBTS: pl.List(pl.String),
    },
    # A company can change its name or its exchange and keep its ticker.
    key=(SECURITY, TICKER, DAY),
    columns_allowed_empty=(NAME, EXCHANGE, COMPANY_NUMBER, SHARE_CLASS_FIGI, KNOWN_AT),
    meaning="What a list of tickers states about one ticker of a security, for one day. It says nothing about the ticker's other days.",
    column_meanings={
        SECURITY: MEANING_OF_SECURITY,
        TICKER: "The ticker the statement is about.",
        DAY: "The day the statement is for: the list's own date for a ticker still listed when the list was made, else the ticker's last traded day.",
        NAME: "The company's name, as the list writes it.",
        EXCHANGE: "The exchange the ticker is listed on, as a market identifier code: XNYS for the New York Stock Exchange, XNAS for Nasdaq.",
        COMPANY_NUMBER: "The number the SEC gives the company (its CIK). Empty where the list gives none.",
        SHARE_CLASS_FIGI: "A permanent identifier of the share class (its FIGI). Empty where the list gives none.",
        KNOWN_AT: "When the list last updated this row.",
        DOUBTS: MEANING_OF_DOUBTS,
    },
    times=(TimesOfValues((NAME, EXCHANGE, COMPANY_NUMBER, SHARE_CLASS_FIGI), MOMENT, "day", "known_at"),),
)

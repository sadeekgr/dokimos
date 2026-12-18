import polars as pl

from pipeline.shared.market.bar_tables import CLOSE, DAY, HIGH, LOW, MEANING_OF_SECURITY, OPEN, SECURITY, START, TICKER, TRADES, VOLUME
from pipeline.shared.market.corporate_action_tables import (
    BUYER_TICKER, CASH_PER_SHARE, EFFECTIVE_DATE, EX_DATE, NEW_SHARES_PER_OLD_SHARE, PAY_DATE, RECEIVED_SHARES_PER_SHARE_HELD, RECEIVED_TICKER, SHARES_PAID_PER_SHARE_HELD,
)
from pipeline.shared.market.security_tables import FIRST_DAY, LAST_DAY
from pipeline.shared.table import SOURCE, Table

REASON = "reason"
DATASET = "dataset"
TICKER_COLUMN = "ticker_column"
ROWS = "rows"

REPORT_AT_THE_CLOSING_PRICE = "report_at_the_closing_price"
BACKED_BY_NO_OTHER_DATASET = "backed_by_no_other_dataset"
PART_OF_A_MINUTE_HELD_IN_PARTS = "part_of_a_minute_held_in_parts"
VOLUME_BELOW_THE_MINUTE_BARS = "volume_below_the_minute_bars"
NO_SESSION_THAT_DAY = "no_session_that_day"
ON_THE_EX_DATE_OF_A_SPIN_OFF = "on_the_ex_date_of_a_spin_off"
OVERRULED_BY_A_HAND_ENTERED_RECORD = "overruled_by_a_hand_entered_record"
FILED_AGAIN_UNDER_ANOTHER_CUSIP = "filed_again_under_another_cusip"
ALONE_AND_SHOWN_BY_NO_WITNESS = "alone_and_shown_by_no_witness"
OF_A_SECURITY_THAT_TRADES_ON = "of_a_security_that_trades_on"
MERGED_WITH_ANOTHER_RECORD_OF_THE_EXIT = "merged_with_another_record_of_the_exit"

MEANING_OF_REASON = "Why the row was left out: a short name, explained in this legend."
MEANING_OF_THE_SOURCE_OF_A_ROW_LEFT_OUT = "The source the row was read from."
OVERRULED = "A document of the company's own shows the sources wrong on that day: a hand-entered record with that evidence takes the place of the value chosen."
ON_A_SPIN_OFF_S_EX_DATE = "The record falls on the ex-date of a spin-off of the same security: a source's factor for the spin-off, not a split or dividend of its own."


def reason_with_no_meaning(reasons):
    return {"reason with no meaning stated": ~pl.col(REASON).is_in(list(reasons))}


def table_of_rows_left_out(name, meaning, column_meanings, reasons, column_types):
    return Table(
        name=name,
        columns={**column_types, SOURCE: pl.String, REASON: pl.String},
        key=(*column_types, SOURCE, REASON),
        columns_allowed_empty=tuple(column_types)[2:],
        row_problems=reason_with_no_meaning(reasons),
        meaning=meaning,
        column_meanings={**column_meanings, SOURCE: MEANING_OF_THE_SOURCE_OF_A_ROW_LEFT_OUT, REASON: MEANING_OF_REASON},
        reasons=reasons,
    )


ROWS_WITHOUT_A_SECURITY = Table(
    name="rows without a security",
    columns={DATASET: pl.String, TICKER_COLUMN: pl.String, TICKER: pl.String, ROWS: pl.Int64, FIRST_DAY: pl.Date, LAST_DAY: pl.Date},
    key=(DATASET, TICKER_COLUMN, TICKER),
    columns_allowed_empty=(FIRST_DAY, LAST_DAY),
    meaning="One ticker of one raw dataset whose rows found no security of the set, so did not enter it: another company's under the ticker, or days outside every stretch the set keeps.",
    column_meanings={
        DATASET: "The raw dataset the rows were read from.",
        TICKER_COLUMN: "The column of that dataset that holds the ticker.",
        TICKER: "The ticker.",
        ROWS: "The rows left out.",
        FIRST_DAY: "The earliest day of those rows.",
        LAST_DAY: "The latest day of those rows.",
    },
)

BARS_1MIN_LEFT_OUT = table_of_rows_left_out(
    "minute bars left out",
    "One minute bar of a security that a source holds and the set leaves out.",
    {
        SECURITY: MEANING_OF_SECURITY, START: "The minute's start, in UTC.", OPEN: "The bar's open.", HIGH: "The bar's high.", LOW: "The bar's low.", CLOSE: "The bar's close.",
        VOLUME: "The bar's volume.", TRADES: "The bar's number of trades. Empty where the source gives none.",
    },
    {
        REPORT_AT_THE_CLOSING_PRICE: (
            "A bar after the session's close, from a less trusted source no other vendor confirms, whose prices are all a daily source's close of that day, after an"
            " earlier bar that holds the close: a trade agreed at the close and reported later, not trading in that minute."
        ),
        BACKED_BY_NO_OTHER_DATASET: (
            "A bar from a less trusted source no other vendor confirms, whose prices lie beyond the margin outside what the other datasets show for the security on its day"
            " and the neighbouring days they hold, or on a day they show nothing."
        ),
        PART_OF_A_MINUTE_HELD_IN_PARTS: "The source holds the minute in several rows, parts of its trading in no order it tells: the minute's open and close cannot be told, so the source does not hold it.",
        NO_SESSION_THAT_DAY: "The exchange held no session on the minute's day in New York, so the bar belongs to no session of the set.",
    },
    {SECURITY: pl.String, START: pl.Datetime("ns", "UTC"), OPEN: pl.Float64, HIGH: pl.Float64, LOW: pl.Float64, CLOSE: pl.Float64, VOLUME: pl.Float64, TRADES: pl.Int64},
)

DAILY_VALUES_LEFT_OUT = {OPEN: pl.Float64, HIGH: pl.Float64, LOW: pl.Float64, CLOSE: pl.Float64, VOLUME: pl.Float64}
DAILY_REASONS = {
    VOLUME_BELOW_THE_MINUTE_BARS: "The source's volume for the day is under the least percentage of the session's minute volume that the set states a whole day holds: another security's day, or part of one.",
    NO_SESSION_THAT_DAY: "The exchange held no session that day, so the daily bar chosen for it belongs to no session.",
}

BARS_1DAY_LEFT_OUT = Table(
    name="daily bars left out",
    columns={SECURITY: pl.String, DAY: pl.Date, **DAILY_VALUES_LEFT_OUT, **{f"{value}_source": pl.String for value in DAILY_VALUES_LEFT_OUT}, REASON: pl.String},
    key=(SECURITY, DAY, f"{VOLUME}_source", REASON),
    columns_allowed_empty=(*DAILY_VALUES_LEFT_OUT, *(f"{value}_source" for value in DAILY_VALUES_LEFT_OUT)),
    row_problems=reason_with_no_meaning(DAILY_REASONS),
    meaning="A source's daily volume, or a whole chosen daily bar, that the set leaves out.",
    column_meanings={
        SECURITY: MEANING_OF_SECURITY, DAY: "The session's day, in New York.",
        **{value: f"The {value} left out. Empty where only a volume is." for value in (OPEN, HIGH, LOW, CLOSE)},
        VOLUME: "The volume left out.",
        **{f"{value}_source": f"The source of the {value} left out. Empty where only a volume is." for value in (OPEN, HIGH, LOW, CLOSE)},
        f"{VOLUME}_source": "The source of the volume left out.",
        REASON: MEANING_OF_REASON,
    },
    reasons=DAILY_REASONS,
)

SPLITS_LEFT_OUT = table_of_rows_left_out(
    "splits left out",
    "One split record, or one chosen split, that the set leaves out.",
    {SECURITY: MEANING_OF_SECURITY, EX_DATE: "The ex-date the record gives.", NEW_SHARES_PER_OLD_SHARE: "The shares after the split for each share before, as the record gives them."},
    {ON_THE_EX_DATE_OF_A_SPIN_OFF: ON_A_SPIN_OFF_S_EX_DATE, OVERRULED_BY_A_HAND_ENTERED_RECORD: OVERRULED},
    {SECURITY: pl.String, EX_DATE: pl.Date, NEW_SHARES_PER_OLD_SHARE: pl.Float64},
)

CASH_DIVIDENDS_LEFT_OUT = table_of_rows_left_out(
    "cash dividends left out",
    "One cash dividend record, or one day's dividend, that the set leaves out.",
    {SECURITY: MEANING_OF_SECURITY, EX_DATE: "The ex-date the record gives.", CASH_PER_SHARE: "The cash per share the record, or the day, gives."},
    {
        ON_THE_EX_DATE_OF_A_SPIN_OFF: ON_A_SPIN_OFF_S_EX_DATE,
        FILED_AGAIN_UNDER_ANOTHER_CUSIP: "The same dividend, filed again by the source under another CUSIP: it is counted once.",
        ALONE_AND_SHOWN_BY_NO_WITNESS: "Only this source gives the day's dividend, a witness holds the day, and no witness shows such cash in its prices.",
        OVERRULED_BY_A_HAND_ENTERED_RECORD: OVERRULED,
    },
    {SECURITY: pl.String, EX_DATE: pl.Date, CASH_PER_SHARE: pl.Float64},
)

STOCK_DIVIDENDS_LEFT_OUT = table_of_rows_left_out(
    "stock dividends left out",
    "One chosen stock dividend that the set leaves out.",
    {SECURITY: MEANING_OF_SECURITY, EX_DATE: "The ex-date chosen.", SHARES_PAID_PER_SHARE_HELD: "The shares paid for each share held, as chosen."},
    {OVERRULED_BY_A_HAND_ENTERED_RECORD: OVERRULED},
    {SECURITY: pl.String, EX_DATE: pl.Date, SHARES_PAID_PER_SHARE_HELD: pl.Float64},
)

EXITS_LEFT_OUT = table_of_rows_left_out(
    "exits left out",
    "One record of a share given up that the set leaves out, or merges with another record of the same exit.",
    {
        SECURITY: MEANING_OF_SECURITY, EFFECTIVE_DATE: "The day the record gives.", CASH_PER_SHARE: "The cash per share the record gives; 0 when none.",
        RECEIVED_TICKER: "The ticker of the shares the record gives. Empty: nothing but cash.", RECEIVED_SHARES_PER_SHARE_HELD: "The shares per share the record gives; 0 when none.",
        PAY_DATE: "The pay date the record gives. Empty where it gives none.", BUYER_TICKER: "The buyer the record names. Empty where it names none.",
    },
    {
        OF_A_SECURITY_THAT_TRADES_ON: (
            "The security trades after the record's day, or after the window's last day, which leaves its last day empty. So the record is no exit of the set: a"
            " reorganisation of one share for one, a choice of cash, cash paid on top, a deal that did not close then, or one that closes after the window."
        ),
        MERGED_WITH_ANOTHER_RECORD_OF_THE_EXIT: "The source files the same exit more than once: its records are merged into one, with the earliest day and the latest pay date.",
    },
    {
        SECURITY: pl.String, EFFECTIVE_DATE: pl.Date, CASH_PER_SHARE: pl.Float64, RECEIVED_TICKER: pl.String, RECEIVED_SHARES_PER_SHARE_HELD: pl.Float64, PAY_DATE: pl.Date,
        BUYER_TICKER: pl.String,
    },
)

TABLES_OF_ROWS_LEFT_OUT = {
    "bars_1min_left_out": BARS_1MIN_LEFT_OUT, "bars_1day_left_out": BARS_1DAY_LEFT_OUT, "splits_left_out": SPLITS_LEFT_OUT,
    "cash_dividends_left_out": CASH_DIVIDENDS_LEFT_OUT, "stock_dividends_left_out": STOCK_DIVIDENDS_LEFT_OUT, "exits_left_out": EXITS_LEFT_OUT,
}

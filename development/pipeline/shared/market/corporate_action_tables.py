import polars as pl

from pipeline.shared.market.bar_tables import TICKER
from pipeline.shared.table import Table

EX_DATE = "ex_date"
CASH_PER_SHARE = "cash_per_share"
CURRENCY = "currency"
DECLARATION_DATE = "declaration_date"
PAY_DATE = "pay_date"
CUSIP = "cusip"
SOURCE_RECORD_ID = "source_record_id"
NEW_SHARES = "new_shares"
OLD_SHARES = "old_shares"
NEW_SHARES_PER_OLD_SHARE = "new_shares_per_old_share"
NEW_CUSIP = "new_cusip"
SHARES_PAID_PER_SHARE_HELD = "shares_paid_per_share_held"
RECEIVED_TICKER = "received_ticker"
RECEIVED_SHARES = "received_shares"
SHARES_HELD = "shares_held"
RECEIVED_SHARES_PER_SHARE_HELD = "received_shares_per_share_held"
RECEIVED_CUSIP = "received_cusip"
EFFECTIVE_DATE = "effective_date"
BUYER_TICKER = "buyer_ticker"
BUYER_CUSIP = "buyer_cusip"
NEW_TICKER = "new_ticker"
KIND = "kind"

RENAME = "rename"
SHARE_CLASS_CONVERSION = "share_class_conversion"
WHEN_ISSUED_TO_REGULAR = "when_issued_to_regular"
SECURITY_LINK_KINDS = (RENAME, SHARE_CLASS_CONVERSION, WHEN_ISSUED_TO_REGULAR)

SOURCE_CASH_DIVIDENDS = Table(
    name="source cash dividends",
    columns={
        TICKER: pl.String,
        EX_DATE: pl.Date,
        CASH_PER_SHARE: pl.Float64,
        CURRENCY: pl.String,
        DECLARATION_DATE: pl.Date,
        PAY_DATE: pl.Date,
        CUSIP: pl.String,
        SOURCE_RECORD_ID: pl.String,
    },
    # Two real dividends can have the same ticker, ex-date and amount (Ford, 2025-02-18: 0.15 regular and
    # 0.15 supplemental). Only the source's record id tells them apart, so it is part of the key.
    key=(TICKER, EX_DATE, SOURCE_RECORD_ID),
    columns_allowed_empty=(CURRENCY, DECLARATION_DATE, PAY_DATE, CUSIP, SOURCE_RECORD_ID),
    row_problems={"cash per share not above zero": pl.col(CASH_PER_SHARE) <= 0},
    subject_column=TICKER,
    period_column=EX_DATE,
)

SOURCE_SPLITS = Table(
    name="source splits",
    columns={
        TICKER: pl.String,
        EX_DATE: pl.Date,
        NEW_SHARES: pl.Float64,
        OLD_SHARES: pl.Float64,
        NEW_SHARES_PER_OLD_SHARE: pl.Float64,
        CUSIP: pl.String,
        NEW_CUSIP: pl.String,
        SOURCE_RECORD_ID: pl.String,
    },
    # Two real splits can have the same ticker and ex-date (Ashford, AINC, 2024-07-29: 1-for-10,000 and then
    # 10,000-for-1, to pay off the small holders). Only the source's record id tells them apart.
    key=(TICKER, EX_DATE, SOURCE_RECORD_ID),
    column_formulas={NEW_SHARES_PER_OLD_SHARE: pl.col(NEW_SHARES) / pl.col(OLD_SHARES)},
    columns_allowed_empty=(CUSIP, NEW_CUSIP, SOURCE_RECORD_ID),
    row_problems={
        "new shares not above zero": pl.col(NEW_SHARES) <= 0,
        "old shares not above zero": pl.col(OLD_SHARES) <= 0,
    },
    subject_column=TICKER,
    period_column=EX_DATE,
)

SOURCE_STOCK_DIVIDENDS = Table(
    name="source stock dividends",
    columns={
        TICKER: pl.String,
        EX_DATE: pl.Date,
        SHARES_PAID_PER_SHARE_HELD: pl.Float64,
        CUSIP: pl.String,
        SOURCE_RECORD_ID: pl.String,
    },
    key=(TICKER, EX_DATE),
    columns_allowed_empty=(CUSIP, SOURCE_RECORD_ID),
    row_problems={"shares paid per share held not above zero": pl.col(SHARES_PAID_PER_SHARE_HELD) <= 0},
    subject_column=TICKER,
    period_column=EX_DATE,
)

SOURCE_SPIN_OFFS = Table(
    name="source spin-offs",
    columns={
        TICKER: pl.String,
        EX_DATE: pl.Date,
        RECEIVED_TICKER: pl.String,
        RECEIVED_SHARES: pl.Float64,
        SHARES_HELD: pl.Float64,
        RECEIVED_SHARES_PER_SHARE_HELD: pl.Float64,
        PAY_DATE: pl.Date,
        CUSIP: pl.String,
        RECEIVED_CUSIP: pl.String,
        SOURCE_RECORD_ID: pl.String,
    },
    # One company can spin off two others on the same day (United Technologies, 2020-04-03: Carrier and Otis),
    # so the ticker and the ex-date alone do not name one spin-off.
    key=(TICKER, EX_DATE, RECEIVED_TICKER),
    column_formulas={RECEIVED_SHARES_PER_SHARE_HELD: pl.col(RECEIVED_SHARES) / pl.col(SHARES_HELD)},
    columns_allowed_empty=(PAY_DATE, CUSIP, RECEIVED_CUSIP, SOURCE_RECORD_ID),
    row_problems={
        "received shares not above zero": pl.col(RECEIVED_SHARES) <= 0,
        "shares held not above zero": pl.col(SHARES_HELD) <= 0,
    },
    subject_column=TICKER,
    period_column=EX_DATE,
)

SOURCE_MERGERS = Table(
    name="source mergers",
    columns={
        TICKER: pl.String,
        EFFECTIVE_DATE: pl.Date,
        BUYER_TICKER: pl.String,
        CASH_PER_SHARE: pl.Float64,
        RECEIVED_TICKER: pl.String,
        RECEIVED_SHARES: pl.Float64,
        SHARES_HELD: pl.Float64,
        RECEIVED_SHARES_PER_SHARE_HELD: pl.Float64,
        PAY_DATE: pl.Date,
        CUSIP: pl.String,
        BUYER_CUSIP: pl.String,
        RECEIVED_CUSIP: pl.String,
        SOURCE_RECORD_ID: pl.String,
    },
    # One merger can be stated as two records on the same day (Paramount, PARA, 2025-08-07: 15.00 in cash
    # in one record, 1 PSKY share in another). Only the source's record id tells them apart.
    key=(TICKER, EFFECTIVE_DATE, SOURCE_RECORD_ID),
    column_formulas={RECEIVED_SHARES_PER_SHARE_HELD: pl.col(RECEIVED_SHARES) / pl.col(SHARES_HELD)},
    columns_allowed_empty=(BUYER_TICKER, CASH_PER_SHARE, RECEIVED_TICKER, RECEIVED_SHARES, SHARES_HELD, RECEIVED_SHARES_PER_SHARE_HELD, PAY_DATE, CUSIP, BUYER_CUSIP, RECEIVED_CUSIP, SOURCE_RECORD_ID),
    row_problems={
        "neither cash nor shares received": pl.col(CASH_PER_SHARE).is_null() & pl.col(RECEIVED_SHARES).is_null(),
        "cash per share not above zero": pl.col(CASH_PER_SHARE) <= 0,
        "received shares not above zero": pl.col(RECEIVED_SHARES) <= 0,
        "shares held not above zero": pl.col(SHARES_HELD) <= 0,
    },
    subject_column=TICKER,
    period_column=EFFECTIVE_DATE,
)

SOURCE_UNIT_SPLITS = Table(
    name="source unit splits",
    columns={
        TICKER: pl.String,
        EFFECTIVE_DATE: pl.Date,
        RECEIVED_TICKER: pl.String,
        RECEIVED_SHARES: pl.Float64,
        SHARES_HELD: pl.Float64,
        RECEIVED_SHARES_PER_SHARE_HELD: pl.Float64,
        PAY_DATE: pl.Date,
        CUSIP: pl.String,
        RECEIVED_CUSIP: pl.String,
        SOURCE_RECORD_ID: pl.String,
    },
    # A unit is given up for several securities at once, so one record of a source is several rows here,
    # one for each security received. Rows with the same record id are received together.
    key=(TICKER, EFFECTIVE_DATE, SOURCE_RECORD_ID, RECEIVED_TICKER),
    column_formulas={RECEIVED_SHARES_PER_SHARE_HELD: pl.col(RECEIVED_SHARES) / pl.col(SHARES_HELD)},
    columns_allowed_empty=(RECEIVED_TICKER, PAY_DATE, CUSIP, RECEIVED_CUSIP, SOURCE_RECORD_ID),
    row_problems={
        "received shares not above zero": pl.col(RECEIVED_SHARES) <= 0,
        "shares held not above zero": pl.col(SHARES_HELD) <= 0,
    },
    subject_column=TICKER,
    period_column=EFFECTIVE_DATE,
)

SOURCE_SECURITY_LINKS = Table(
    name="source security links",
    columns={
        TICKER: pl.String,
        EFFECTIVE_DATE: pl.Date,
        NEW_TICKER: pl.String,
        KIND: pl.String,
        NEW_SHARES_PER_OLD_SHARE: pl.Float64,
        CUSIP: pl.String,
        NEW_CUSIP: pl.String,
        SOURCE_RECORD_ID: pl.String,
    },
    key=(TICKER, EFFECTIVE_DATE, NEW_TICKER),
    columns_allowed_empty=(NEW_SHARES_PER_OLD_SHARE, CUSIP, NEW_CUSIP, SOURCE_RECORD_ID),
    row_problems={
        "kind not one of the known kinds": ~pl.col(KIND).is_in(SECURITY_LINK_KINDS),
        "new shares per old share not above zero": pl.col(NEW_SHARES_PER_OLD_SHARE) <= 0,
    },
    period_column=EFFECTIVE_DATE,
)

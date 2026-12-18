from dataclasses import replace

import polars as pl

from pipeline.shared.market.bar_tables import MEANING_OF_SECURITY, SECURITY, TICKER
from pipeline.shared.market.security_tables import CURRENCY
from pipeline.shared.table import DOUBTS, KNOWN_AT, MEANING_OF_DOUBTS, MEANING_OF_SOURCE, MOMENT, SOURCE, Table, TimesOfValues, meanings_of_the_choice_doubts

EX_DATE = "ex_date"
CASH_PER_SHARE = "cash_per_share"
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

RECEIVED_SECURITY = "received_security"
BUYER_SECURITY = "buyer_security"
NEW_SECURITY = "new_security"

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

# A hand-entered dividend of no cash says that none was paid on that day.
HAND_ENTERED_CASH_DIVIDENDS = replace(SOURCE_CASH_DIVIDENDS, name="hand-entered cash dividends", row_problems={"cash per share below zero": pl.col(CASH_PER_SHARE) < 0})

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
    # A unit is given up for several securities at once: one record of a source is a row for each security received.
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

# A hand-entered stock dividend of no shares says that none was paid on that day.
HAND_ENTERED_STOCK_DIVIDENDS = replace(SOURCE_STOCK_DIVIDENDS, name="hand-entered stock dividends", row_problems={"shares paid per share held below zero": pl.col(SHARES_PAID_PER_SHARE_HELD) < 0})

HAND_ENTERED_SPLITS = replace(
    SOURCE_SPLITS, name="hand-entered splits", row_problems={"new shares below zero": pl.col(NEW_SHARES) < 0, "old shares not above zero": pl.col(OLD_SHARES) <= 0},
)

NOT_SEEN_IN_THE_PRICE = "not_seen_in_the_price"
NO_PRICE_TO_SET_IT_AGAINST = "no_price_to_set_it_against"
FAR_FROM_THE_LAST_PRICE = "far_from_the_last_price"

# Where what was received did not trade on the row's own day, its price is of a later day: nothing may read the
# price before received_price_day.
RECEIVED_PRICE = "received_price"
RECEIVED_PRICE_DAY = "received_price_day"
RECEIVED_PRICE_SOURCE = "received_price_source"
PRICE_OF_WHAT_WAS_RECEIVED = {RECEIVED_PRICE: pl.Float64, RECEIVED_PRICE_DAY: pl.Date, RECEIVED_PRICE_SOURCE: pl.String}
DOUBTS_ABOUT_THE_RECEIVED_PRICE = meanings_of_the_choice_doubts("the price of what was received", f"{RECEIVED_PRICE}_")
PROBLEMS_OF_A_RECEIVED_PRICE = {
    "received price not above zero": pl.col(RECEIVED_PRICE) <= 0,
    "received price, its day and its source not given together": (
        (pl.col(RECEIVED_PRICE).is_null() != pl.col(RECEIVED_PRICE_DAY).is_null()) | (pl.col(RECEIVED_PRICE).is_null() != pl.col(RECEIVED_PRICE_SOURCE).is_null())
    ),
}

KNOWN_AT_OF_A_RECORD = (
    "When the record became known: the end of its declaration date in New York, where a source gives one. Empty where none does; the record is"
    " then usable from the day it takes effect on."
)
MEANINGS_OF_WHAT_WAS_RECEIVED = {
    RECEIVED_TICKER: "The ticker of what the holder received, on the day it was received.",
    RECEIVED_SECURITY: "What the holder received, by its name in securities, where it is a security of the set. Empty where it is not.",
    RECEIVED_SHARES_PER_SHARE_HELD: "The shares received for each share held.",
    RECEIVED_PRICE_DAY: "The day of the received price.",
    RECEIVED_PRICE_SOURCE: "The source the received price was taken from.",
}

SPLITS = Table(
    name="splits",
    columns={
        SECURITY: pl.String,
        EX_DATE: pl.Date,
        NEW_SHARES_PER_OLD_SHARE: pl.Float64,
        KNOWN_AT: pl.Datetime("ns", "UTC"),
        SOURCE: pl.String,
        DOUBTS: pl.List(pl.String),
    },
    key=(SECURITY, EX_DATE),
    columns_allowed_empty=(KNOWN_AT,),
    row_problems={
        "new shares per old share not above zero": pl.col(NEW_SHARES_PER_OLD_SHARE) <= 0,
        "one new share per old share is no split": pl.col(NEW_SHARES_PER_OLD_SHARE) == 1,
    },
    doubts={
        **meanings_of_the_choice_doubts("the ratio of this split"),
        NOT_SEEN_IN_THE_PRICE: "From the last close before the ex-date to the open of the ex-date, the price moved less like the split than like no split at all.",
        NO_PRICE_TO_SET_IT_AGAINST: "The security has no daily bar on the ex-date, or none before it, so the split could not be set against the price.",
    },
    meaning="One split of a security.",
    column_meanings={
        SECURITY: MEANING_OF_SECURITY,
        EX_DATE: "The ex-date: the first session the share trades split.",
        NEW_SHARES_PER_OLD_SHARE: "The shares held after the split for each share held before.",
        KNOWN_AT: KNOWN_AT_OF_A_RECORD,
        SOURCE: MEANING_OF_SOURCE,
        DOUBTS: MEANING_OF_DOUBTS,
    },
    times=(TimesOfValues((NEW_SHARES_PER_OLD_SHARE,), MOMENT, "ex_date", "known_at"),),
)

SPIN_OFFS = Table(
    name="spin-offs",
    columns={
        SECURITY: pl.String,
        EX_DATE: pl.Date,
        RECEIVED_TICKER: pl.String,
        RECEIVED_SECURITY: pl.String,
        RECEIVED_SHARES_PER_SHARE_HELD: pl.Float64,
        **PRICE_OF_WHAT_WAS_RECEIVED,
        PAY_DATE: pl.Date,
        KNOWN_AT: pl.Datetime("ns", "UTC"),
        SOURCE: pl.String,
        DOUBTS: pl.List(pl.String),
    },
    # Two sources that spell the received ticker differently, or date the spin-off a day apart, give two spin-offs.
    key=(SECURITY, EX_DATE, RECEIVED_TICKER),
    columns_allowed_empty=(RECEIVED_SECURITY, *PRICE_OF_WHAT_WAS_RECEIVED, PAY_DATE, KNOWN_AT),
    row_problems={
        "received shares per share held not above zero": pl.col(RECEIVED_SHARES_PER_SHARE_HELD) <= 0,
        **PROBLEMS_OF_A_RECEIVED_PRICE,
        "received price of a day before the ex-date": pl.col(RECEIVED_PRICE_DAY) < pl.col(EX_DATE),
    },
    doubts={
        **meanings_of_the_choice_doubts("the shares received in this spin-off"),
        **DOUBTS_ABOUT_THE_RECEIVED_PRICE,
        NOT_SEEN_IN_THE_PRICE: "From the last close before the ex-date to the open of the ex-date, the price moved less like the spin-off than like no spin-off at all. The spin-off's size is what the received shares were worth at their open on the ex-date.",
        NO_PRICE_TO_SET_IT_AGAINST: "The security has no daily bar on the ex-date or none before it, or what was received has no price of the ex-date, so the spin-off could not be set against the price.",
    },
    meaning="One security handed out to the holders of another.",
    column_meanings={
        SECURITY: MEANING_OF_SECURITY,
        EX_DATE: "The ex-date: the first session the share trades without what is handed out.",
        **MEANINGS_OF_WHAT_WAS_RECEIVED,
        RECEIVED_PRICE: "The price of one received share: its open on the ex-date, or on the first later day it traded within reach. Empty where none is found.",
        PAY_DATE: "The day the received shares were paid. Empty where no source gives it.",
        KNOWN_AT: KNOWN_AT_OF_A_RECORD,
        SOURCE: MEANING_OF_SOURCE,
        DOUBTS: MEANING_OF_DOUBTS,
    },
    times=(
        TimesOfValues((RECEIVED_TICKER, RECEIVED_SECURITY, RECEIVED_SHARES_PER_SHARE_HELD, PAY_DATE), MOMENT, "ex_date", "known_at"),
        TimesOfValues((RECEIVED_PRICE,), MOMENT, "the open of received_price_day", "not stored: no earlier than that session's open"),
    ),
)

CASH_DIVIDENDS = Table(
    name="cash dividends",
    columns={
        SECURITY: pl.String,
        EX_DATE: pl.Date,
        CASH_PER_SHARE: pl.Float64,
        CURRENCY: pl.String,
        PAY_DATE: pl.Date,
        KNOWN_AT: pl.Datetime("ns", "UTC"),
        SOURCE: pl.String,
        DOUBTS: pl.List(pl.String),
    },
    key=(SECURITY, EX_DATE),
    columns_allowed_empty=(CURRENCY, PAY_DATE, KNOWN_AT),
    row_problems={"cash per share not above zero": pl.col(CASH_PER_SHARE) <= 0},
    doubts=meanings_of_the_choice_doubts("the cash paid per share on this day"),
    meaning="All the cash a security paid on one ex-date. Whoever held the share at the close before the ex-date gets it.",
    column_meanings={
        SECURITY: MEANING_OF_SECURITY,
        EX_DATE: "The ex-date: the first session the share trades without the dividend.",
        CASH_PER_SHARE: "All the cash paid per share for that day, regular and special together, as paid: nothing is changed for a later split.",
        CURRENCY: "The currency of the cash. Empty where no source states one.",
        PAY_DATE: "The day the cash was paid. Empty where no source gives it.",
        KNOWN_AT: KNOWN_AT_OF_A_RECORD,
        SOURCE: MEANING_OF_SOURCE,
        DOUBTS: MEANING_OF_DOUBTS,
    },
    times=(TimesOfValues((CASH_PER_SHARE, CURRENCY, PAY_DATE), MOMENT, "ex_date", "known_at"),),
)

STOCK_DIVIDENDS = Table(
    name="stock dividends",
    columns={
        SECURITY: pl.String,
        EX_DATE: pl.Date,
        SHARES_PAID_PER_SHARE_HELD: pl.Float64,
        KNOWN_AT: pl.Datetime("ns", "UTC"),
        SOURCE: pl.String,
        DOUBTS: pl.List(pl.String),
    },
    key=(SECURITY, EX_DATE),
    columns_allowed_empty=(KNOWN_AT,),
    row_problems={"shares paid per share held not above zero": pl.col(SHARES_PAID_PER_SHARE_HELD) <= 0},
    doubts={
        **meanings_of_the_choice_doubts("the shares paid in this stock dividend"),
        NOT_SEEN_IN_THE_PRICE: "From the last close before the ex-date to the open of the ex-date, the price moved less like the stock dividend than like none at all.",
        NO_PRICE_TO_SET_IT_AGAINST: "The security has no daily bar on the ex-date, or none before it, so the stock dividend could not be set against the price.",
    },
    meaning="Shares of the security itself paid to its holders on one ex-date.",
    column_meanings={
        SECURITY: MEANING_OF_SECURITY,
        EX_DATE: "The ex-date: the first session the share trades without the stock dividend.",
        SHARES_PAID_PER_SHARE_HELD: "The shares paid for each share held.",
        KNOWN_AT: KNOWN_AT_OF_A_RECORD,
        SOURCE: MEANING_OF_SOURCE,
        DOUBTS: MEANING_OF_DOUBTS,
    },
    times=(TimesOfValues((SHARES_PAID_PER_SHARE_HELD,), MOMENT, "ex_date", "known_at"),),
)

EXITS = Table(
    name="exits",
    columns={
        SECURITY: pl.String,
        EFFECTIVE_DATE: pl.Date,
        CASH_PER_SHARE: pl.Float64,
        RECEIVED_TICKER: pl.String,
        RECEIVED_SECURITY: pl.String,
        RECEIVED_SHARES_PER_SHARE_HELD: pl.Float64,
        **PRICE_OF_WHAT_WAS_RECEIVED,
        PAY_DATE: pl.Date,
        BUYER_TICKER: pl.String,
        BUYER_SECURITY: pl.String,
        KNOWN_AT: pl.Datetime("ns", "UTC"),
        SOURCE: pl.String,
        DOUBTS: pl.List(pl.String),
    },
    # A share is given up once, so the day is not in the key: two sources that date an exit a day apart give one exit.
    key=(SECURITY, RECEIVED_TICKER),
    columns_allowed_empty=(RECEIVED_TICKER, RECEIVED_SECURITY, *PRICE_OF_WHAT_WAS_RECEIVED, PAY_DATE, BUYER_TICKER, BUYER_SECURITY, KNOWN_AT),
    row_problems={
        "cash per share below zero": pl.col(CASH_PER_SHARE) < 0,
        "received shares per share held below zero": pl.col(RECEIVED_SHARES_PER_SHARE_HELD) < 0,
        "a received ticker with no shares": pl.col(RECEIVED_TICKER).is_not_null() & (pl.col(RECEIVED_SHARES_PER_SHARE_HELD) == 0),
        "a security given up on two days": pl.col(EFFECTIVE_DATE).n_unique().over(SECURITY) > 1,
        **PROBLEMS_OF_A_RECEIVED_PRICE,
        "a received price where nothing but cash was received": pl.col(RECEIVED_PRICE).is_not_null() & pl.col(RECEIVED_TICKER).is_null(),
    },
    doubts={
        **meanings_of_the_choice_doubts("what the holder received in this exit"),
        **DOUBTS_ABOUT_THE_RECEIVED_PRICE,
        FAR_FROM_THE_LAST_PRICE: "At the close of the security's last day, its price was nearer to double or to half of what the record says the holder received than to it. The record may count something twice, or state the shares for another number held.",
        NO_PRICE_TO_SET_IT_AGAINST: "The security has no traded daily bar, or what was received has no price of the security's last day, so what the holder received could not be set against the last price.",
    },
    meaning=(
        "One security given up, with one thing its holder received for it: cash, shares of another security, or both. A holder paid with two"
        " other securities has two rows, the cash on one of them."
    ),
    column_meanings={
        SECURITY: MEANING_OF_SECURITY,
        EFFECTIVE_DATE: "The day the security was given up.",
        CASH_PER_SHARE: "The cash received for each share given up; 0 when none.",
        **MEANINGS_OF_WHAT_WAS_RECEIVED,
        RECEIVED_TICKER: "The ticker of the shares received, on the day they were received. Empty: nothing but cash was received.",
        RECEIVED_SHARES_PER_SHARE_HELD: "The shares received for each share given up; 0 when none.",
        RECEIVED_PRICE: (
            "The price of one received share: its close on the security's last traded day, or its open on the first later day it traded within reach."
            " Empty where none is found."
        ),
        PAY_DATE: "The day the holder was paid. Empty where no source gives it.",
        BUYER_TICKER: "The buyer's ticker, as the source names it. Empty: the source names none, which does not mean the buyer is not listed.",
        BUYER_SECURITY: "The buyer, by its name in securities, where it is a security of the set. Empty where it is not.",
        KNOWN_AT: KNOWN_AT_OF_A_RECORD,
        SOURCE: MEANING_OF_SOURCE,
        DOUBTS: MEANING_OF_DOUBTS,
    },
    times=(
        TimesOfValues((CASH_PER_SHARE, RECEIVED_TICKER, RECEIVED_SECURITY, RECEIVED_SHARES_PER_SHARE_HELD, PAY_DATE, BUYER_TICKER, BUYER_SECURITY), MOMENT, "effective_date", "known_at"),
        TimesOfValues((RECEIVED_PRICE,), MOMENT, "the close or the open of received_price_day", "not stored: no earlier than that close or open"),
    ),
)


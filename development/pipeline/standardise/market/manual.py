from datetime import timedelta

import polars as pl

from pipeline.shared.market.bar_tables import DAY, TICKER
from pipeline.shared.market.corporate_action_tables import (
    BUYER_TICKER, CASH_PER_SHARE, CURRENCY, DECLARATION_DATE, EFFECTIVE_DATE, EX_DATE, HAND_ENTERED_CASH_DIVIDENDS, HAND_ENTERED_SPLITS, HAND_ENTERED_STOCK_DIVIDENDS, KIND, NEW_SHARES,
    NEW_SHARES_PER_OLD_SHARE, NEW_TICKER, OLD_SHARES, PAY_DATE, RECEIVED_SHARES, RECEIVED_TICKER, SHARE_CLASS_CONVERSION, SHARES_HELD, SHARES_PAID_PER_SHARE_HELD, SOURCE_MERGERS,
    SOURCE_SECURITY_LINKS, SOURCE_SPIN_OFFS,
)
from pipeline.shared.market.membership_tables import SOURCE_INDEX_MEMBERSHIP
from pipeline.shared.market.security_tables import FIRST_DAY, HAND_ENTERED_CURRENCIES, LAST_DAY, TICKER_OF_THE_DAY, TICKER_OF_THE_DAY_FOR_RECORDS
from pipeline.shared.table import SOURCE
from pipeline.standardise.raw_dataset import RawDataset


class ManualSpinOffs(RawDataset):
    table = SOURCE_SPIN_OFFS
    ticker_meaning = TICKER_OF_THE_DAY_FOR_RECORDS
    vendor = "manual"
    folder = "manual"
    file_pattern = "spin_offs.csv"
    columns = {
        TICKER: ("source_ticker", pl.String),
        EX_DATE: ("ex_date", pl.Date),
        RECEIVED_TICKER: ("new_ticker", pl.String),
        RECEIVED_SHARES: ("new_per_old", pl.Float64),
    }

    def convert(self, rows):
        for_one_share_held = pl.lit(1.0).alias(SHARES_HELD)
        return rows.with_columns(for_one_share_held)


class ManualCashDividends(RawDataset):
    table = HAND_ENTERED_CASH_DIVIDENDS
    ticker_meaning = TICKER_OF_THE_DAY_FOR_RECORDS
    vendor = "manual"
    folder = "manual"
    file_pattern = "cash_dividends.csv"
    columns = {
        TICKER: ("ticker", pl.String),
        EX_DATE: ("ex_date", pl.Date),
        CASH_PER_SHARE: ("cash_per_share", pl.Float64),
        CURRENCY: ("currency", pl.String),
        DECLARATION_DATE: ("declaration_date", pl.Date),
        PAY_DATE: ("pay_date", pl.Date),
    }


class ManualStockDividends(RawDataset):
    table = HAND_ENTERED_STOCK_DIVIDENDS
    ticker_meaning = TICKER_OF_THE_DAY_FOR_RECORDS
    vendor = "manual"
    folder = "manual"
    file_pattern = "stock_dividends.csv"
    columns = {
        TICKER: ("ticker", pl.String),
        EX_DATE: ("ex_date", pl.Date),
        SHARES_PAID_PER_SHARE_HELD: ("shares_paid_per_share_held", pl.Float64),
    }


class ManualSplits(RawDataset):
    table = HAND_ENTERED_SPLITS
    ticker_meaning = TICKER_OF_THE_DAY_FOR_RECORDS
    vendor = "manual"
    folder = "manual"
    file_pattern = "splits.csv"
    columns = {
        TICKER: ("ticker", pl.String),
        EX_DATE: ("ex_date", pl.Date),
        NEW_SHARES: ("new_shares", pl.Float64),
        OLD_SHARES: ("old_shares", pl.Float64),
    }


class ManualSecurityLinks(RawDataset):
    table = SOURCE_SECURITY_LINKS
    ticker_meaning = TICKER_OF_THE_DAY_FOR_RECORDS
    vendor = "manual"
    folder = "manual"
    file_pattern = "security_links.csv"
    columns = {
        TICKER: ("old_ticker", pl.String),
        EFFECTIVE_DATE: ("day", pl.Date),
        NEW_TICKER: ("new_ticker", pl.String),
        KIND: ("kind", pl.String),
        NEW_SHARES_PER_OLD_SHARE: ("new_per_old", pl.Float64),
    }


# A share class turned into another is given up for shares of the other class, as in a merger paid in shares.
class ManualShareClassConversions(RawDataset):
    table = SOURCE_MERGERS
    ticker_meaning = TICKER_OF_THE_DAY_FOR_RECORDS
    vendor = "manual"
    folder = "manual"
    file_pattern = "security_links.csv"
    columns = {
        TICKER: ("old_ticker", pl.String),
        EFFECTIVE_DATE: ("day", pl.Date),
        RECEIVED_TICKER: ("new_ticker", pl.String),
        RECEIVED_SHARES: ("new_per_old", pl.Float64),
        KIND: ("kind", pl.String),
    }

    def convert(self, rows):
        for_one_share_held = pl.lit(1.0).alias(SHARES_HELD)
        return rows.filter(pl.col(KIND) == SHARE_CLASS_CONVERSION).with_columns(for_one_share_held)


# A row with no cash and no shares says the holder received nothing.
class ManualExits(RawDataset):
    table = SOURCE_MERGERS
    ticker_meaning = TICKER_OF_THE_DAY_FOR_RECORDS
    vendor = "manual"
    folder = "manual"
    file_pattern = "exits.csv"
    columns = {
        TICKER: ("ticker", pl.String),
        EFFECTIVE_DATE: ("effective_date", pl.Date),
        BUYER_TICKER: ("buyer_ticker", pl.String),
        CASH_PER_SHARE: ("cash_per_share", pl.Float64),
        RECEIVED_TICKER: ("received_ticker", pl.String),
        RECEIVED_SHARES: ("received_shares_per_share_held", pl.Float64),
        PAY_DATE: ("pay_date", pl.Date),
    }

    def convert(self, rows):
        for_one_share_held = pl.lit(1.0).alias(SHARES_HELD)
        return rows.with_columns(for_one_share_held)


class ManualCurrencies(RawDataset):
    table = HAND_ENTERED_CURRENCIES
    ticker_meaning = TICKER_OF_THE_DAY
    vendor = "manual"
    folder = "manual"
    file_pattern = "currencies.csv"
    columns = {
        TICKER: ("ticker", pl.String),
        DAY: ("day", pl.Date),
        CURRENCY: ("currency", pl.String),
    }


class SP500Membership(RawDataset):
    table = SOURCE_INDEX_MEMBERSHIP
    ticker_meaning = TICKER_OF_THE_DAY
    vendor = "manual"
    folder = ""
    file_pattern = "sp500_membership.csv"
    columns = {
        TICKER: ("ticker", pl.String),
        FIRST_DAY: ("start", pl.Date),
        LAST_DAY: ("end", pl.Date),
        SOURCE: ("source", pl.String),
    }

    def convert(self, rows):
        # The file's end is the first day out of the index, so the last day in it is the day before.
        return rows.with_columns(pl.col(LAST_DAY) - timedelta(days=1))

from datetime import timedelta

import polars as pl

from pipeline.shared.market.bar_tables import CLOSE, DAY, HIGH, LOW, MARKET_TIME_ZONE, OPEN, SOURCE_DAILY_BARS, SOURCE_MINUTE_BARS, START, TICKER, TRADES, VOLUME
from pipeline.shared.market.corporate_action_tables import BUYER_CUSIP, BUYER_TICKER, CASH_PER_SHARE, CUSIP, EFFECTIVE_DATE, EX_DATE, KIND, NEW_CUSIP, NEW_SHARES, NEW_TICKER, OLD_SHARES, PAY_DATE, RECEIVED_CUSIP, RECEIVED_SHARES, RECEIVED_TICKER, RENAME, SHARES_HELD, SHARES_PAID_PER_SHARE_HELD, SOURCE_CASH_DIVIDENDS, SOURCE_MERGERS, SOURCE_RECORD_ID, SOURCE_SECURITY_LINKS, SOURCE_SPIN_OFFS, SOURCE_SPLITS, SOURCE_STOCK_DIVIDENDS, SOURCE_UNIT_SPLITS, WHEN_ISSUED_TO_REGULAR
from pipeline.shared.market.security_tables import TICKER_OF_THE_DAY, TICKER_OF_THE_DAY_FOR_RECORDS
from pipeline.standardise.raw_dataset import RawDataset, months_between


def time_from_alpaca_text(column_name):
    return pl.col(column_name).str.to_datetime("%Y-%m-%dT%H:%M:%SZ", time_unit="ns", time_zone="UTC")


class AlpacaMinuteBars(RawDataset):
    table = SOURCE_MINUTE_BARS
    ticker_meaning = TICKER_OF_THE_DAY
    vendor = "alpaca"
    folder = "alpaca/bars_1min"
    file_pattern = "month={month}/*.parquet"
    columns = {
        TICKER: ("symbol", pl.String),
        START: ("t", pl.String),
        OPEN: ("o", pl.Float64),
        HIGH: ("h", pl.Float64),
        LOW: ("l", pl.Float64),
        CLOSE: ("c", pl.Float64),
        VOLUME: ("v", pl.Float64),
        TRADES: ("n", pl.Int64),
    }

    def months_to_open(self, first_day, last_day):
        # Alpaca files a bar under the month of its UTC time: 19:30 in New York on 30 Nov is in December's folder.
        return months_between(first_day, last_day + timedelta(days=1))

    def convert(self, rows):
        return rows.with_columns(time_from_alpaca_text(START))


class AlpacaDailyBars(RawDataset):
    table = SOURCE_DAILY_BARS
    ticker_meaning = TICKER_OF_THE_DAY
    vendor = "alpaca"
    folder = "alpaca/bars_1day"
    file_pattern = "*.parquet"
    columns = {
        TICKER: ("symbol", pl.String),
        DAY: ("t", pl.String),
        OPEN: ("o", pl.Float64),
        HIGH: ("h", pl.Float64),
        LOW: ("l", pl.Float64),
        CLOSE: ("c", pl.Float64),
        VOLUME: ("v", pl.Float64),
        TRADES: ("n", pl.Int64),
    }

    def convert(self, rows):
        # Alpaca stamps a daily bar with midnight in New York, written in UTC: 2021-01-04T05:00:00Z.
        return rows.with_columns(time_from_alpaca_text(DAY).dt.convert_time_zone(MARKET_TIME_ZONE).dt.date())


class AlpacaCashDividends(RawDataset):
    table = SOURCE_CASH_DIVIDENDS
    ticker_meaning = TICKER_OF_THE_DAY_FOR_RECORDS
    vendor = "alpaca"
    folder = "alpaca/corporate_actions"
    file_pattern = "cash_dividends.parquet"
    columns = {
        TICKER: ("symbol", pl.String),
        EX_DATE: ("ex_date", pl.Date),
        CASH_PER_SHARE: ("rate", pl.Float64),
        PAY_DATE: ("payable_date", pl.Date),
        CUSIP: ("cusip", pl.String),
        SOURCE_RECORD_ID: ("id", pl.String),
    }


class AlpacaForwardSplits(RawDataset):
    table = SOURCE_SPLITS
    ticker_meaning = TICKER_OF_THE_DAY_FOR_RECORDS
    vendor = "alpaca"
    folder = "alpaca/corporate_actions"
    file_pattern = "forward_splits.parquet"
    columns = {
        TICKER: ("symbol", pl.String),
        EX_DATE: ("ex_date", pl.Date),
        NEW_SHARES: ("new_rate", pl.Float64),
        OLD_SHARES: ("old_rate", pl.Float64),
        CUSIP: ("cusip", pl.String),
        SOURCE_RECORD_ID: ("id", pl.String),
    }


class AlpacaReverseSplits(RawDataset):
    table = SOURCE_SPLITS
    ticker_meaning = TICKER_OF_THE_DAY_FOR_RECORDS
    vendor = "alpaca"
    folder = "alpaca/corporate_actions"
    file_pattern = "reverse_splits.parquet"
    columns = {
        TICKER: ("symbol", pl.String),
        EX_DATE: ("ex_date", pl.Date),
        NEW_SHARES: ("new_rate", pl.Float64),
        OLD_SHARES: ("old_rate", pl.Float64),
        CUSIP: ("old_cusip", pl.String),
        NEW_CUSIP: ("new_cusip", pl.String),
        SOURCE_RECORD_ID: ("id", pl.String),
    }


class AlpacaStockDividends(RawDataset):
    table = SOURCE_STOCK_DIVIDENDS
    ticker_meaning = TICKER_OF_THE_DAY_FOR_RECORDS
    vendor = "alpaca"
    folder = "alpaca/corporate_actions"
    file_pattern = "stock_dividends.parquet"
    columns = {
        TICKER: ("symbol", pl.String),
        EX_DATE: ("ex_date", pl.Date),
        SHARES_PAID_PER_SHARE_HELD: ("rate", pl.Float64),
        CUSIP: ("cusip", pl.String),
        SOURCE_RECORD_ID: ("id", pl.String),
    }


class AlpacaSpinOffs(RawDataset):
    table = SOURCE_SPIN_OFFS
    ticker_meaning = TICKER_OF_THE_DAY_FOR_RECORDS
    vendor = "alpaca"
    folder = "alpaca/corporate_actions"
    file_pattern = "spin_offs.parquet"
    columns = {
        TICKER: ("source_symbol", pl.String),
        EX_DATE: ("ex_date", pl.Date),
        RECEIVED_TICKER: ("new_symbol", pl.String),
        RECEIVED_SHARES: ("new_rate", pl.Float64),
        SHARES_HELD: ("source_rate", pl.Float64),
        PAY_DATE: ("payable_date", pl.Date),
        CUSIP: ("source_cusip", pl.String),
        RECEIVED_CUSIP: ("new_cusip", pl.String),
        SOURCE_RECORD_ID: ("id", pl.String),
    }


def empty_text_as_no_value(column_name):
    return pl.when(pl.col(column_name) == "").then(None).otherwise(pl.col(column_name)).alias(column_name)


# In a merger paid in shares Alpaca names in one field what is received, which is the buyer's own share. Where a
# right is received it names the right there, by a code that holds a digit (931CVR013): no buyer is named then.
# No ticker of a share holds a digit; one that did would lose its buyer here.
def buyer_where_its_symbol_is_a_ticker():
    symbol_is_a_code = pl.col(BUYER_TICKER).str.contains("[0-9]")
    return [pl.when(symbol_is_a_code).then(None).otherwise(pl.col(name)).alias(name) for name in (BUYER_TICKER, BUYER_CUSIP)]


class AlpacaCashMergers(RawDataset):
    table = SOURCE_MERGERS
    ticker_meaning = TICKER_OF_THE_DAY_FOR_RECORDS
    vendor = "alpaca"
    folder = "alpaca/corporate_actions"
    file_pattern = "cash_mergers.parquet"
    columns = {
        TICKER: ("acquiree_symbol", pl.String),
        EFFECTIVE_DATE: ("effective_date", pl.Date),
        BUYER_TICKER: ("acquirer_symbol", pl.String),
        CASH_PER_SHARE: ("rate", pl.Float64),
        PAY_DATE: ("payable_date", pl.Date),
        CUSIP: ("acquiree_cusip", pl.String),
        BUYER_CUSIP: ("acquirer_cusip", pl.String),
        SOURCE_RECORD_ID: ("id", pl.String),
    }

    def convert(self, rows):
        return rows.with_columns(empty_text_as_no_value(BUYER_TICKER)).with_columns(buyer_where_its_symbol_is_a_ticker())


class AlpacaStockMergers(RawDataset):
    table = SOURCE_MERGERS
    ticker_meaning = TICKER_OF_THE_DAY_FOR_RECORDS
    vendor = "alpaca"
    folder = "alpaca/corporate_actions"
    file_pattern = "stock_mergers.parquet"
    columns = {
        TICKER: ("acquiree_symbol", pl.String),
        EFFECTIVE_DATE: ("effective_date", pl.Date),
        BUYER_TICKER: ("acquirer_symbol", pl.String),
        RECEIVED_TICKER: ("acquirer_symbol", pl.String),
        RECEIVED_SHARES: ("acquirer_rate", pl.Float64),
        SHARES_HELD: ("acquiree_rate", pl.Float64),
        PAY_DATE: ("payable_date", pl.Date),
        CUSIP: ("acquiree_cusip", pl.String),
        BUYER_CUSIP: ("acquirer_cusip", pl.String),
        RECEIVED_CUSIP: ("acquirer_cusip", pl.String),
        SOURCE_RECORD_ID: ("id", pl.String),
    }

    def convert(self, rows):
        return rows.with_columns(empty_text_as_no_value(BUYER_TICKER), empty_text_as_no_value(RECEIVED_TICKER)).with_columns(buyer_where_its_symbol_is_a_ticker())


class AlpacaStockAndCashMergers(RawDataset):
    table = SOURCE_MERGERS
    ticker_meaning = TICKER_OF_THE_DAY_FOR_RECORDS
    vendor = "alpaca"
    folder = "alpaca/corporate_actions"
    file_pattern = "stock_and_cash_mergers.parquet"
    columns = {
        TICKER: ("acquiree_symbol", pl.String),
        EFFECTIVE_DATE: ("effective_date", pl.Date),
        BUYER_TICKER: ("acquirer_symbol", pl.String),
        CASH_PER_SHARE: ("cash_rate", pl.Float64),
        RECEIVED_TICKER: ("acquirer_symbol", pl.String),
        RECEIVED_SHARES: ("acquirer_rate", pl.Float64),
        SHARES_HELD: ("acquiree_rate", pl.Float64),
        PAY_DATE: ("payable_date", pl.Date),
        CUSIP: ("acquiree_cusip", pl.String),
        BUYER_CUSIP: ("acquirer_cusip", pl.String),
        RECEIVED_CUSIP: ("acquirer_cusip", pl.String),
        SOURCE_RECORD_ID: ("id", pl.String),
    }

    def convert(self, rows):
        return rows.with_columns(empty_text_as_no_value(BUYER_TICKER), empty_text_as_no_value(RECEIVED_TICKER)).with_columns(buyer_where_its_symbol_is_a_ticker())


class AlpacaUnitSplitNewSecurities(RawDataset):
    table = SOURCE_UNIT_SPLITS
    ticker_meaning = TICKER_OF_THE_DAY_FOR_RECORDS
    vendor = "alpaca"
    folder = "alpaca/corporate_actions"
    file_pattern = "unit_splits.parquet"
    columns = {
        TICKER: ("old_symbol", pl.String),
        EFFECTIVE_DATE: ("effective_date", pl.Date),
        RECEIVED_TICKER: ("new_symbol", pl.String),
        RECEIVED_SHARES: ("new_rate", pl.Float64),
        SHARES_HELD: ("old_rate", pl.Float64),
        PAY_DATE: ("payable_date", pl.Date),
        CUSIP: ("old_cusip", pl.String),
        RECEIVED_CUSIP: ("new_cusip", pl.String),
        SOURCE_RECORD_ID: ("id", pl.String),
    }


class AlpacaUnitSplitAlternateSecurities(RawDataset):
    table = SOURCE_UNIT_SPLITS
    ticker_meaning = TICKER_OF_THE_DAY_FOR_RECORDS
    vendor = "alpaca"
    folder = "alpaca/corporate_actions"
    file_pattern = "unit_splits.parquet"
    columns = {
        TICKER: ("old_symbol", pl.String),
        EFFECTIVE_DATE: ("effective_date", pl.Date),
        RECEIVED_TICKER: ("alternate_symbol", pl.String),
        RECEIVED_SHARES: ("alternate_rate", pl.Float64),
        SHARES_HELD: ("old_rate", pl.Float64),
        PAY_DATE: ("payable_date", pl.Date),
        CUSIP: ("old_cusip", pl.String),
        RECEIVED_CUSIP: ("alternate_cusip", pl.String),
        SOURCE_RECORD_ID: ("id", pl.String),
    }


class AlpacaNameChanges(RawDataset):
    table = SOURCE_SECURITY_LINKS
    ticker_meaning = TICKER_OF_THE_DAY_FOR_RECORDS
    vendor = "alpaca"
    folder = "alpaca/corporate_actions"
    file_pattern = "name_changes.parquet"
    # Alpaca states only the day it processed the change, which is not always the day the change took effect.
    columns = {
        TICKER: ("old_symbol", pl.String),
        EFFECTIVE_DATE: ("process_date", pl.Date),
        NEW_TICKER: ("new_symbol", pl.String),
        CUSIP: ("old_cusip", pl.String),
        NEW_CUSIP: ("new_cusip", pl.String),
        SOURCE_RECORD_ID: ("id", pl.String),
    }

    def convert(self, rows):
        # Alpaca also files here the day a when-issued line becomes the regular ticker. It is told by the symbol:
        # .WI at the end (OGN.WI), or five letters ending in V (GEHCV). A five-letter symbol that ends in V
        # for another reason would be taken for one.
        old_ticker_is_a_when_issued_line = pl.col(TICKER).str.contains(r"\.WI$|^[A-Z]{4}V$")
        return rows.with_columns(pl.when(old_ticker_is_a_when_issued_line).then(pl.lit(WHEN_ISSUED_TO_REGULAR)).otherwise(pl.lit(RENAME)).alias(KIND))

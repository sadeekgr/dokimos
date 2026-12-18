import polars as pl

from pipeline.shared.market.bar_tables import CLOSE, DAY, HIGH, LOW, OPEN, SHARE_CLASS_SEPARATOR, SOURCE_DAILY_BARS, TICKER, TRADES, VOLUME
from pipeline.shared.market.corporate_action_tables import CASH_PER_SHARE, CURRENCY, DECLARATION_DATE, EX_DATE, NEW_SHARES, OLD_SHARES, PAY_DATE, SOURCE_CASH_DIVIDENDS, SOURCE_RECORD_ID, SOURCE_SPLITS
from pipeline.shared.market.security_tables import (
    COMPANY_NUMBER, DELISTED_DAY, EXCHANGE, KNOWN_AT, LISTED_DAY, NAME, SECURITY_KIND, SHARE_CLASS_FIGI, SOURCE_TICKER_DETAILS, TICKER_OF_THE_DAY,
    TICKER_OF_THE_DAY_FOR_RECORDS,
)
from pipeline.standardise.raw_dataset import RawDataset


class MassiveDailyBars(RawDataset):
    table = SOURCE_DAILY_BARS
    ticker_meaning = TICKER_OF_THE_DAY
    vendor = "massive"
    folder = "massive/bars_1day"
    file_pattern = "day=*.parquet"
    columns = {
        TICKER: ("ticker", pl.String),
        DAY: ("day", pl.Date),
        OPEN: ("o", pl.Float64),
        HIGH: ("h", pl.Float64),
        LOW: ("l", pl.Float64),
        CLOSE: ("c", pl.Float64),
        VOLUME: ("v", pl.Float64),
        TRADES: ("n", pl.Int64),
    }


class MassiveCashDividends(RawDataset):
    table = SOURCE_CASH_DIVIDENDS
    ticker_meaning = TICKER_OF_THE_DAY_FOR_RECORDS
    vendor = "massive"
    folder = "massive/reference"
    file_pattern = "dividends.parquet"
    columns = {
        TICKER: ("ticker", pl.String),
        EX_DATE: ("ex_dividend_date", pl.Date),
        CASH_PER_SHARE: ("cash_amount", pl.Float64),
        CURRENCY: ("currency", pl.String),
        DECLARATION_DATE: ("declaration_date", pl.Date),
        PAY_DATE: ("pay_date", pl.Date),
        SOURCE_RECORD_ID: ("id", pl.String),
    }

    def subject_as_written_here(self, ticker):
        # This list writes a share class without its dot: BFB for BF.B. A plain ticker BFB would be written the same.
        return ticker.replace(SHARE_CLASS_SEPARATOR, "")


class MassiveSplits(RawDataset):
    table = SOURCE_SPLITS
    ticker_meaning = TICKER_OF_THE_DAY_FOR_RECORDS
    vendor = "massive"
    folder = "massive/reference"
    file_pattern = "splits.parquet"
    columns = {
        TICKER: ("ticker", pl.String),
        EX_DATE: ("execution_date", pl.Date),
        NEW_SHARES: ("split_to", pl.Float64),
        OLD_SHARES: ("split_from", pl.Float64),
        SOURCE_RECORD_ID: ("id", pl.String),
    }


def day_from_massive_text(column_name):
    # Massive writes a day as a moment, midnight in New York for some rows (2022-10-31T04:00:00Z) and midnight UTC
    # for others (2025-11-11T00:00:00Z): the date as written is the day in both.
    return pl.col(column_name).str.slice(0, 10).str.to_date("%Y-%m-%d")


def moment_from_massive_text(column_name):
    return pl.col(column_name).str.to_datetime("%Y-%m-%dT%H:%M:%S%.fZ", time_unit="ns", time_zone="UTC")


# The lists write a currency in small letters: usd.
CURRENCY_AS_A_CODE = pl.col(CURRENCY).str.to_uppercase()


class MassiveListedTickers(RawDataset):
    table = SOURCE_TICKER_DETAILS
    ticker_meaning = TICKER_OF_THE_DAY
    vendor = "massive"
    folder = "massive/reference"
    file_pattern = "tickers_stocks_active.parquet"
    # Every row of this file carries the moment the list was made, which is the day its tickers were listed.
    columns = {
        TICKER: ("ticker", pl.String),
        NAME: ("name", pl.String),
        EXCHANGE: ("primary_exchange", pl.String),
        SECURITY_KIND: ("type", pl.String),
        CURRENCY: ("currency_name", pl.String),
        COMPANY_NUMBER: ("cik", pl.String),
        SHARE_CLASS_FIGI: ("share_class_figi", pl.String),
        LISTED_DAY: ("last_updated_utc", pl.String),
        KNOWN_AT: ("last_updated_utc", pl.String),
    }

    def convert(self, rows):
        return rows.with_columns(day_from_massive_text(LISTED_DAY), moment_from_massive_text(KNOWN_AT), CURRENCY_AS_A_CODE)


class MassiveDelistedTickers(RawDataset):
    table = SOURCE_TICKER_DETAILS
    ticker_meaning = TICKER_OF_THE_DAY
    vendor = "massive"
    folder = "massive/reference"
    file_pattern = "tickers_stocks_delisted.parquet"
    columns = {
        TICKER: ("ticker", pl.String),
        NAME: ("name", pl.String),
        EXCHANGE: ("primary_exchange", pl.String),
        SECURITY_KIND: ("type", pl.String),
        CURRENCY: ("currency_name", pl.String),
        COMPANY_NUMBER: ("cik", pl.String),
        SHARE_CLASS_FIGI: ("share_class_figi", pl.String),
        DELISTED_DAY: ("delisted_utc", pl.String),
        KNOWN_AT: ("last_updated_utc", pl.String),
    }

    def convert(self, rows):
        return rows.with_columns(day_from_massive_text(DELISTED_DAY), moment_from_massive_text(KNOWN_AT), CURRENCY_AS_A_CODE)

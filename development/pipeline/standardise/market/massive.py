import polars as pl

from pipeline.shared.market.bar_tables import CLOSE, DAY, HIGH, LOW, OPEN, SOURCE_DAILY_BARS, TICKER, TRADES, VOLUME
from pipeline.shared.market.corporate_action_tables import CASH_PER_SHARE, CURRENCY, DECLARATION_DATE, EX_DATE, NEW_SHARES, OLD_SHARES, PAY_DATE, SOURCE_CASH_DIVIDENDS, SOURCE_RECORD_ID, SOURCE_SPLITS
from pipeline.standardise.raw_dataset import RawDataset


class MassiveDailyBars(RawDataset):
    table = SOURCE_DAILY_BARS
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


class MassiveSplits(RawDataset):
    table = SOURCE_SPLITS
    folder = "massive/reference"
    file_pattern = "splits.parquet"
    columns = {
        TICKER: ("ticker", pl.String),
        EX_DATE: ("execution_date", pl.Date),
        NEW_SHARES: ("split_to", pl.Float64),
        OLD_SHARES: ("split_from", pl.Float64),
        SOURCE_RECORD_ID: ("id", pl.String),
    }

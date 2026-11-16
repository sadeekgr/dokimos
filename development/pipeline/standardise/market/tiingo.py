import polars as pl

from pipeline.shared.market.bar_tables import CLOSE, DAY, HIGH, LOW, OPEN, SOURCE_DAILY_BARS, TICKER, VOLUME
from pipeline.shared.market.corporate_action_tables import CASH_PER_SHARE, EX_DATE, NEW_SHARES, OLD_SHARES, SOURCE_CASH_DIVIDENDS, SOURCE_SPLITS
from pipeline.standardise.raw_dataset import RawDataset


def date_from_tiingo_text(column_name):
    # Tiingo writes the trading day as 2021-01-04T00:00:00.000Z. It is a calendar date, not a moment:
    # moved to New York time it would become the evening of the day before. So the date is read as written.
    return pl.col(column_name).str.to_date("%Y-%m-%dT00:00:00.000Z")


class TiingoDailyBars(RawDataset):
    table = SOURCE_DAILY_BARS
    folder = "tiingo/bars_1day"
    file_pattern = "symbol=*.parquet"
    columns = {
        TICKER: ("symbol", pl.String),
        DAY: ("date", pl.String),
        OPEN: ("open", pl.Float64),
        HIGH: ("high", pl.Float64),
        LOW: ("low", pl.Float64),
        CLOSE: ("close", pl.Float64),
        VOLUME: ("volume", pl.Float64),
    }

    def convert(self, rows):
        return rows.with_columns(date_from_tiingo_text(DAY))


class TiingoCashDividends(RawDataset):
    table = SOURCE_CASH_DIVIDENDS
    folder = "tiingo/bars_1day"
    file_pattern = "symbol=*.parquet"
    columns = {
        TICKER: ("symbol", pl.String),
        EX_DATE: ("date", pl.String),
        CASH_PER_SHARE: ("divCash", pl.Float64),
    }

    def convert(self, rows):
        is_a_day_with_a_dividend = pl.col(CASH_PER_SHARE) != 0
        return rows.filter(is_a_day_with_a_dividend).with_columns(date_from_tiingo_text(EX_DATE))


class TiingoSplits(RawDataset):
    table = SOURCE_SPLITS
    folder = "tiingo/bars_1day"
    file_pattern = "symbol=*.parquet"
    columns = {
        TICKER: ("symbol", pl.String),
        EX_DATE: ("date", pl.String),
        NEW_SHARES: ("splitFactor", pl.Float64),
    }

    def convert(self, rows):
        is_a_day_with_a_split_factor = pl.col(NEW_SHARES) != 1
        for_one_old_share = pl.lit(1.0).alias(OLD_SHARES)
        return rows.filter(is_a_day_with_a_split_factor).with_columns(date_from_tiingo_text(EX_DATE), for_one_old_share)

import polars as pl

from pipeline.shared.market.bar_tables import CLOSE, DAY, HIGH, LOW, OPEN, SOURCE_DAILY_BARS, TICKER, TRADES, VOLUME
from pipeline.standardise.raw_dataset import RawDataset


class IbkrDailyBarsSplitAdjusted(RawDataset):
    table = SOURCE_DAILY_BARS
    folder = "ibkr/bars_1day"
    file_pattern = "market=US/symbol=*/trades.parquet"
    columns = {
        DAY: ("date", pl.Date),
        OPEN: ("open", pl.Float64),
        HIGH: ("high", pl.Float64),
        LOW: ("low", pl.Float64),
        CLOSE: ("close", pl.Float64),
        VOLUME: ("volume", pl.Float64),
        TRADES: ("barCount", pl.Int64),
    }
    columns_read_from_file_path = {TICKER: "symbol"}


class IbkrDailyBarsSplitAndDividendAdjusted(IbkrDailyBarsSplitAdjusted):
    file_pattern = "market=US/symbol=*/adjusted_last.parquet"

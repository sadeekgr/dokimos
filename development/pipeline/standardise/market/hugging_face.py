import polars as pl

from pipeline.shared.market.bar_tables import CLOSE, HIGH, LOW, OPEN, SOURCE_MINUTE_BARS, START, TICKER, VOLUME
from pipeline.shared.market.security_tables import TICKER_OF_THE_DAY
from pipeline.standardise.raw_dataset import RawDataset


class HuggingFaceMinuteBars(RawDataset):
    table = SOURCE_MINUTE_BARS
    ticker_meaning = TICKER_OF_THE_DAY
    # The bars are Finnhub's. Hugging Face only hosts the files.
    vendor = "finnhub"
    folder = "finnhub_hf/bars_1min"
    file_pattern = "month={month}.parquet"
    columns = {
        TICKER: ("ticker", pl.String),
        START: ("timestamp", pl.Datetime("ns", "UTC")),
        OPEN: ("open", pl.Float64),
        HIGH: ("high", pl.Float64),
        LOW: ("low", pl.Float64),
        CLOSE: ("close", pl.Float64),
        VOLUME: ("volume", pl.Float64),
    }

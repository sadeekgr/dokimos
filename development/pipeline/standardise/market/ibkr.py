import polars as pl

from pipeline.shared.market.bar_tables import CLOSE, DAY, HIGH, LOW, OPEN, SOURCE_DAILY_BARS, SOURCE_MINUTE_BARS, START, TICKER, TRADES, VOLUME
from pipeline.shared.market.security_tables import LAST_TICKER
from pipeline.standardise.raw_dataset import RawDataset


class IbkrDailyBarsSplitAdjusted(RawDataset):
    table = SOURCE_DAILY_BARS
    ticker_meaning = LAST_TICKER
    vendor = "ibkr"
    restates_prices_at_splits = True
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


# Each minute is stamped with its start.
class IbkrMinuteBarsOfTheSession(RawDataset):
    table = SOURCE_MINUTE_BARS
    ticker_meaning = LAST_TICKER
    vendor = "ibkr"
    restates_prices_at_splits = True
    folder = "ibkr/bars_1min_rth"
    file_pattern = "market=US/symbol=*/month=*.parquet"
    columns = {
        START: ("date", pl.Datetime("ns", "UTC")),
        OPEN: ("open", pl.Float64),
        HIGH: ("high", pl.Float64),
        LOW: ("low", pl.Float64),
        CLOSE: ("close", pl.Float64),
        VOLUME: ("volume", pl.Float64),
        TRADES: ("barCount", pl.Int64),
    }
    columns_read_from_file_path = {TICKER: "symbol"}


# Sampled days, all in one file made after the last of them: it holds every split IBKR knew then.
class IbkrSampledMinuteBars(RawDataset):
    table = SOURCE_MINUTE_BARS
    ticker_meaning = LAST_TICKER
    vendor = "ibkr"
    restates_prices_at_splits = True
    folder = "ibkr"
    file_pattern = "spot_bars.parquet"
    columns = {
        TICKER: ("ticker", pl.String),
        START: ("ts", pl.Datetime("ns", "UTC")),
        OPEN: ("o", pl.Float64),
        HIGH: ("h", pl.Float64),
        LOW: ("l", pl.Float64),
        CLOSE: ("c", pl.Float64),
        VOLUME: ("v", pl.Float64),
    }

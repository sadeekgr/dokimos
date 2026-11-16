import polars as pl

from pipeline.shared.market.bar_tables import CLOSE, DAY, HIGH, LOW, OPEN, SOURCE_DAILY_BARS, TICKER, VOLUME
from pipeline.standardise.raw_dataset import RawDataset

FEED_AND_SYMBOL = "tradingview_feed_and_symbol"
FEEDS_OF_US_SHARES = ("Cboe One", "OTC")


class TradingViewDailyBars(RawDataset):
    table = SOURCE_DAILY_BARS
    folder = "tradingview"
    file_pattern = "bars_1day*/*.parquet"
    columns = {
        TICKER: ("ticker", pl.String),
        DAY: ("day", pl.Date),
        OPEN: ("open", pl.Float64),
        HIGH: ("high", pl.Float64),
        LOW: ("low", pl.Float64),
        CLOSE: ("close", pl.Float64),
        VOLUME: ("volume", pl.Float64),
        FEED_AND_SYMBOL: ("tv_symbol", pl.String),
    }

    def convert(self, rows):
        # TradingView matched some tickers to another instrument: under DOW it holds "IG:DOW", the Dow Jones index.
        # The text before the colon is the feed. Only rows from the feeds of US shares are kept.
        feed = pl.col(FEED_AND_SYMBOL).str.split(":").list.first()
        return rows.filter(feed.is_in(FEEDS_OF_US_SHARES))

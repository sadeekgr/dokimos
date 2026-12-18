import polars as pl

from pipeline.shared.market.bar_tables import CLOSE, DAY, HIGH, LOW, OPEN, SOURCE_DAILY_BARS, TICKER, VOLUME
from pipeline.shared.market.security_tables import LAST_TICKER
from pipeline.standardise.raw_dataset import RawDataset

FEED_AND_SYMBOL = "tradingview_feed_and_symbol"
# As this download names them. Another download can name its feeds otherwise, and their rows would be left out.
FEEDS_OF_US_SHARES = ("Cboe One", "OTC")


class TradingViewDailyBars(RawDataset):
    table = SOURCE_DAILY_BARS
    ticker_meaning = LAST_TICKER
    vendor = "tradingview"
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
        feed = pl.col(FEED_AND_SYMBOL).str.split(":").list.first()
        return rows.filter(feed.is_in(FEEDS_OF_US_SHARES))

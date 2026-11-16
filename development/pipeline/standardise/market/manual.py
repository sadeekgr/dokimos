import polars as pl

from pipeline.shared.market.bar_tables import TICKER
from pipeline.shared.market.corporate_action_tables import EFFECTIVE_DATE, EX_DATE, KIND, NEW_SHARES_PER_OLD_SHARE, NEW_TICKER, RECEIVED_SHARES, RECEIVED_TICKER, SHARES_HELD, SOURCE_SECURITY_LINKS, SOURCE_SPIN_OFFS
from pipeline.standardise.raw_dataset import RawDataset


class ManualSpinOffs(RawDataset):
    table = SOURCE_SPIN_OFFS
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


class ManualSecurityLinks(RawDataset):
    table = SOURCE_SECURITY_LINKS
    folder = "manual"
    file_pattern = "security_links.csv"
    columns = {
        TICKER: ("old_ticker", pl.String),
        EFFECTIVE_DATE: ("day", pl.Date),
        NEW_TICKER: ("new_ticker", pl.String),
        KIND: ("kind", pl.String),
        NEW_SHARES_PER_OLD_SHARE: ("new_per_old", pl.Float64),
    }

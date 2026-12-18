import polars as pl

from pipeline.identify.market.ticker_lookups import rows_with_securities
from pipeline.shared.market.bar_tables import DAY, TICKER
from pipeline.shared.market.security_tables import CURRENCIES_DIFFER, CURRENCY, LISTED_DAY, SECURITIES, SECURITY, SECURITY_KIND, SECURITY_KINDS_DIFFER, TICKER_DETAILS
from pipeline.shared.table import DOUBTS


# A list holds a ticker once, so its row is about the last company that used it: the one that traded under it on the
# ticker's last traded day. A ticker listed today that stopped trading before our days end has been taken by another
# company since (SATS, PARA), so its row finds no security.
# Our traded days end before the lists were made: a ticker that changed hands in between is read as its old holder's.
def ticker_details_with_securities(details, lookup, traded_days):
    last_trades = traded_days.group_by(TICKER).agg(pl.col(DAY).max().alias("last_traded_day"))
    last_trades = last_trades.with_columns(pl.col("last_traded_day").max().alias("last_day_of_the_data"))
    is_listed = pl.col(LISTED_DAY).is_not_null()
    still_trades = pl.col("last_traded_day") == pl.col("last_day_of_the_data")
    day_of_its_last_holder = pl.when(~is_listed | still_trades).then(pl.col("last_traded_day"))
    details = details.join(last_trades, on=TICKER, how="left").with_columns(day_of_its_last_holder.alias("day_of_its_last_holder")).sort(TICKER)
    return rows_with_securities(details, lookup, TICKER, "day_of_its_last_holder", SECURITY).drop("day_of_its_last_holder", "last_day_of_the_data")


def ticker_details_table(details_with_securities):
    day_the_details_are_stated_for = pl.coalesce(pl.col(LISTED_DAY), pl.col("last_traded_day"))
    no_doubts = pl.lit([], dtype=TICKER_DETAILS.columns[DOUBTS])
    rows = details_with_securities.filter(pl.col(SECURITY).is_not_null()).with_columns(day_the_details_are_stated_for.alias(DAY), no_doubts.alias(DOUBTS))
    return rows.select([pl.col(column).cast(column_type) for column, column_type in TICKER_DETAILS.columns.items()]).sort(TICKER_DETAILS.key)


# The one value its rows state, or none with the doubt where they state several.
def securities_with_the_one_stated(securities, stated, column, doubt_where_several):
    each_stated = stated.filter(pl.col(SECURITY).is_not_null() & pl.col(column).is_not_null()).group_by(SECURITY).agg(pl.col(column).unique().alias("each_stated"))
    the_one = pl.when(pl.col("each_stated").list.len() == 1).then(pl.col("each_stated").list.first())
    doubts = pl.when(pl.col("each_stated").list.len() > 1).then(pl.concat_list(pl.col(DOUBTS), pl.lit(doubt_where_several))).otherwise(pl.col(DOUBTS))
    return securities.drop(column).join(each_stated, on=SECURITY, how="left").with_columns(the_one.alias(column), doubts.alias(DOUBTS)).drop("each_stated")


# A hand-entered currency counts as one more row of the security's own: with a list row that states another, none is
# stated.
def securities_with_their_kinds_and_currencies(securities, details_with_securities, hand_entered_currencies):
    securities = securities_with_the_one_stated(securities, details_with_securities, SECURITY_KIND, SECURITY_KINDS_DIFFER)
    currencies = pl.concat([details_with_securities.select(SECURITY, CURRENCY), hand_entered_currencies.select(SECURITY, CURRENCY)])
    securities = securities_with_the_one_stated(securities, currencies, CURRENCY, CURRENCIES_DIFFER)
    return securities.select(list(SECURITIES.columns)).sort(SECURITIES.key)

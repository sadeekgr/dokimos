from datetime import timedelta

import polars as pl

from pipeline.shared.market.bar_tables import DAY, TICKER
from pipeline.shared.market.corporate_action_tables import EFFECTIVE_DATE
from pipeline.shared.market.security_tables import FIRST_DAY, LAST_DAY, LAST_TICKER, SECURITY, TICKER_OF_THE_DAY, TICKER_OF_THE_DAY_FOR_RECORDS
from pipeline.shared.market.left_out_tables import DATASET, ROWS, ROWS_WITHOUT_A_SECURITY, TICKER_COLUMN

FROM_DAY = "from_day"
TO_DAY = "to_day"


def lookup_by_ticker_of_the_day(ticker_history):
    return ticker_history.select(SECURITY, TICKER, pl.col(FIRST_DAY).alias(FROM_DAY), pl.col(LAST_DAY).alias(TO_DAY))


def lookup_by_last_ticker(ticker_history):
    lives = ticker_history.group_by(SECURITY).agg(
        pl.col(TICKER).sort_by(FIRST_DAY, nulls_last=False).last(),
        pl.col(FIRST_DAY).sort(nulls_last=False).first().alias(FROM_DAY),
        pl.col(LAST_DAY).sort(nulls_last=True).last().alias(TO_DAY),
    )
    return lives.sort(TICKER, TO_DAY, nulls_last=True).unique(TICKER, keep="last", maintain_order=True)


def latest_day_for_a_record_after_each_market_day(traded_days, sessions_a_record_may_follow):
    market_days = traded_days.select(DAY).unique().sort(DAY)
    latest_day = pl.col(DAY).shift(-sessions_a_record_may_follow).fill_null(pl.col(DAY).last())
    return market_days.select(DAY, latest_day.alias("latest_day_for_a_record"))


def trades_with_the_previous_and_next_trade(traded_days):
    trades = traded_days.select(TICKER, DAY).unique().sort(TICKER, DAY)
    return trades.with_columns(pl.col(DAY).shift(1).over(TICKER).alias("previous_trade"), pl.col(DAY).shift(-1).over(TICKER).alias("next_trade"))


# The two lookups below are for records, never for prices.
# - A record dated on a day nobody traded its ticker belongs to the company that traded under it just before, for
#   sessions_a_record_may_follow market days: a merger is dated after the last trade, and a record on a rename day is
#   filed under the old ticker.
# - After those days it belongs to the company that trades under the ticker next, if that company had another
#   ticker before: some dividends are filed under a ticker the company took later (Anthem's of 2021 under ELV).
#   A late record of the earlier company would land on the later one; the files hold dividends dated 3 to 12
#   market days after a last trade.
# - traded_days must hold every company that used a ticker, ours or not, and one ticker that trades every market day.
def lookup_days_after_trading_stops(ticker_history, traded_days, sessions_a_record_may_follow):
    latest_days = latest_day_for_a_record_after_each_market_day(traded_days, sessions_a_record_may_follow).rename({DAY: LAST_DAY})
    trades = trades_with_the_previous_and_next_trade(traded_days).select(TICKER, pl.col(DAY).alias(LAST_DAY), "next_trade")
    ended = ticker_history.filter(pl.col(LAST_DAY).is_not_null()).join(latest_days, on=LAST_DAY).join(trades, on=[TICKER, LAST_DAY], how="left")
    day_after = pl.col(LAST_DAY) + timedelta(days=1)
    up_to = pl.min_horizontal(pl.col("latest_day_for_a_record"), pl.col("next_trade") - timedelta(days=1))
    return ended.select(SECURITY, TICKER, day_after.alias(FROM_DAY), up_to.alias(TO_DAY)).filter(pl.col(FROM_DAY) <= pl.col(TO_DAY))


def lookup_days_before_trading_starts(ticker_history, traded_days, sessions_a_record_may_follow):
    latest_days = latest_day_for_a_record_after_each_market_day(traded_days, sessions_a_record_may_follow).rename({DAY: "previous_trade"})
    trades = trades_with_the_previous_and_next_trade(traded_days).select(TICKER, pl.col(DAY).alias(FIRST_DAY), "previous_trade")
    first_day_of_the_security = pl.col(FIRST_DAY).sort(nulls_last=False).first().over(SECURITY)
    had_another_ticker_before = pl.col(FIRST_DAY).is_not_null() & first_day_of_the_security.ne_missing(pl.col(FIRST_DAY))
    started = ticker_history.filter(had_another_ticker_before).join(trades, on=[TICKER, FIRST_DAY], how="left").join(latest_days, on="previous_trade", how="left")
    after_the_days_of_the_previous_company = pl.col("latest_day_for_a_record") + timedelta(days=1)
    day_before = pl.col(FIRST_DAY) - timedelta(days=1)
    return started.select(SECURITY, TICKER, after_the_days_of_the_previous_company.alias(FROM_DAY), day_before.alias(TO_DAY)).filter(
        pl.col(FROM_DAY).is_null() | (pl.col(FROM_DAY) <= pl.col(TO_DAY))
    )


def lookup_for_each_ticker_meaning(ticker_history, traded_days, sessions_a_record_may_follow):
    by_ticker_of_the_day = lookup_by_ticker_of_the_day(ticker_history)
    for_records = pl.concat([
        by_ticker_of_the_day,
        lookup_days_after_trading_stops(ticker_history, traded_days, sessions_a_record_may_follow),
        lookup_days_before_trading_starts(ticker_history, traded_days, sessions_a_record_may_follow),
    ])
    return {TICKER_OF_THE_DAY: by_ticker_of_the_day, TICKER_OF_THE_DAY_FOR_RECORDS: for_records, LAST_TICKER: lookup_by_last_ticker(ticker_history)}


def rows_with_securities(rows, lookup, ticker_column, day_column, security_column):
    rows = rows.with_row_index("row")
    lookup = lookup.select(pl.col(TICKER).alias(ticker_column), pl.col(SECURITY).alias(security_column), FROM_DAY, TO_DAY)
    starts_by_the_day = pl.col(FROM_DAY).is_null() | (pl.col(FROM_DAY) <= pl.col(day_column))
    lasts_to_the_day = pl.col(TO_DAY).is_null() | (pl.col(TO_DAY) >= pl.col(day_column))
    has_a_day = pl.col(day_column).is_not_null()
    found = rows.select("row", ticker_column, day_column).join(lookup, on=ticker_column).filter(has_a_day & starts_by_the_day & lasts_to_the_day)
    found_once = found.filter(pl.len().over("row") == 1).select("row", security_column)
    return rows.join(found_once, on="row", how="left", maintain_order="left").drop("row")


# A period is not looked up day by day: it can run past its security's days under the ticker, as a company bought
# stays in an index after its last trade.
def periods_with_securities(rows, lookup, ticker_column, first_day_column, last_day_column, security_column):
    rows = rows.with_row_index("row")
    lookup = lookup.select(pl.col(TICKER).alias(ticker_column), pl.col(SECURITY).alias(security_column), FROM_DAY, TO_DAY)
    starts_by_the_period_s_end = pl.col(FROM_DAY).is_null() | pl.col(last_day_column).is_null() | (pl.col(FROM_DAY) <= pl.col(last_day_column))
    lasts_to_the_period_s_start = pl.col(TO_DAY).is_null() | pl.col(first_day_column).is_null() | (pl.col(TO_DAY) >= pl.col(first_day_column))
    met = rows.select("row", ticker_column, first_day_column, last_day_column).join(lookup, on=ticker_column).filter(starts_by_the_period_s_end & lasts_to_the_period_s_start)
    securities_met = met.group_by("row").agg(pl.col(security_column).unique())
    met_once = securities_met.filter(pl.col(security_column).list.len() == 1).select("row", pl.col(security_column).list.first())
    return rows.join(met_once, on="row", how="left", maintain_order="left").drop("row")


def count_rows_without_a_security(rows, ticker_column, day_column, security_column):
    without_a_security = pl.col(ticker_column).is_not_null() & pl.col(security_column).is_null()
    return rows.filter(without_a_security).group_by(ticker_column).agg(
        pl.len().alias("rows"), pl.col(day_column).min().alias("earliest_day"), pl.col(day_column).max().alias("latest_day")
    ).sort(ticker_column)


def rows_without_a_security_of_a_dataset(rows, dataset, ticker_column, day_column, security_column):
    counted = count_rows_without_a_security(rows, ticker_column, day_column, security_column)
    named = [pl.lit(dataset).alias(DATASET), pl.lit(ticker_column).alias(TICKER_COLUMN), pl.col(ticker_column).alias(TICKER)]
    days = [pl.col("earliest_day").cast(pl.Date).alias(FIRST_DAY), pl.col("latest_day").cast(pl.Date).alias(LAST_DAY)]
    return counted.select(*named, pl.col("rows").cast(pl.Int64).alias(ROWS), *days)


def rows_without_a_security_together(parts):
    if not parts:
        return pl.DataFrame(schema=ROWS_WITHOUT_A_SECURITY.columns)
    together = pl.concat(parts).group_by(DATASET, TICKER_COLUMN, TICKER).agg(pl.col(ROWS).sum(), pl.col(FIRST_DAY).min(), pl.col(LAST_DAY).max())
    return together.select(list(ROWS_WITHOUT_A_SECURITY.columns)).sort(ROWS_WITHOUT_A_SECURITY.key)


def records_after_trading_stopped_with_no_name_change_or_merger(records, ticker_column, day_column, days_after_trading_stops, links, mergers):
    events = pl.concat([links.select(TICKER, pl.col(EFFECTIVE_DATE).alias("event_day")), mergers.select(TICKER, pl.col(EFFECTIVE_DATE).alias("event_day"))])
    event_in_the_days = pl.col("event_day").is_between(pl.col(FROM_DAY), pl.col(TO_DAY))
    supported = days_after_trading_stops.join(events, on=TICKER).filter(event_in_the_days).select(TICKER, FROM_DAY).unique()
    unsupported = days_after_trading_stops.join(supported, on=[TICKER, FROM_DAY], how="anti").select(pl.col(TICKER).alias(ticker_column), FROM_DAY, TO_DAY)
    record_in_the_days = pl.col(day_column).is_between(pl.col(FROM_DAY), pl.col(TO_DAY))
    return records.join(unsupported, on=ticker_column).filter(record_in_the_days).drop(FROM_DAY, TO_DAY)

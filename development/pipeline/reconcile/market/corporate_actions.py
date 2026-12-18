import math

import polars as pl

from pipeline.reconcile.choice_among_sources import (
    doubts_about_the_choice, rows_chosen_among_sources, rows_of_each_source_side_by_side, rows_with_every_value, rows_with_the_values_most_vendors_agree_on,
)
from pipeline.reconcile.market.bars_1day import minute_is_in_the_session
from pipeline.shared.market.bar_tables import CLOSE, DAY, OPEN, SECURITY, START, TICKER, VOLUME
from pipeline.shared.market.corporate_action_tables import (
    CASH_PER_SHARE, CURRENCY, CUSIP, DECLARATION_DATE, DOUBTS_ABOUT_THE_RECEIVED_PRICE, EFFECTIVE_DATE, EX_DATE, FAR_FROM_THE_LAST_PRICE, NEW_SHARES_PER_OLD_SHARE, NO_PRICE_TO_SET_IT_AGAINST,
    NOT_SEEN_IN_THE_PRICE, PAY_DATE, RECEIVED_PRICE, RECEIVED_PRICE_DAY, RECEIVED_PRICE_SOURCE, RECEIVED_SECURITY, RECEIVED_SHARES_PER_SHARE_HELD, RECEIVED_TICKER, SHARES_PAID_PER_SHARE_HELD,
    SOURCE_RECORD_ID,
)
from pipeline.shared.market.security_tables import FIRST_DAY, LAST_DAY
from pipeline.shared.table import DOUBTS, KNOWN_AT, ONE_SOURCE, SOURCE, SOURCES_DIFFER, SOURCES_SPLIT


# Some sources file a spin-off as a split (a price factor) or as a cash dividend (the worth received); it is neither.
# A real split or dividend on the very day of a spin-off would be left out too.
def records_that_state_no_spin_off(records, spin_offs):
    return records.join(spin_offs.select(SECURITY, EX_DATE).unique(), on=[SECURITY, EX_DATE], how="anti")


def records_on_the_ex_date_of_a_spin_off(records, spin_offs):
    return records.join(spin_offs.select(SECURITY, EX_DATE).unique(), on=[SECURITY, EX_DATE], how="semi")


def splits_chosen_among_sources(splits_by_source, table, margin, sources_of_the_same_vendor):
    return rows_chosen_among_sources(splits_by_source, table, [NEW_SHARES_PER_OLD_SHARE], margin, sources_of_the_same_vendor)


# A source can file one spin-off twice, once with no pay date.
def spin_offs_filed_twice_counted_once(spin_offs, table):
    given = spin_offs.collect_schema().names()
    what_a_record_states = [name for name in table.columns if name in given and name != PAY_DATE]
    return spin_offs.group_by(what_a_record_states).agg(pl.col(PAY_DATE).max())


def spin_offs_chosen_among_sources(spin_offs_by_source, table, margin, sources_of_the_same_vendor):
    counted_once = {source: spin_offs_filed_twice_counted_once(spin_offs, table) for source, spin_offs in spin_offs_by_source.items()}
    return rows_chosen_among_sources(counted_once, table, [RECEIVED_SHARES_PER_SHARE_HELD], margin, sources_of_the_same_vendor)


def price_moves_into_each_day(daily_bars):
    bars = daily_bars.select(SECURITY, DAY, OPEN, CLOSE).sort(SECURITY, DAY)
    price_before_over_price_after = pl.col(CLOSE).shift(1).over(SECURITY) / pl.col(OPEN)
    return bars.select(SECURITY, pl.col(DAY).alias(EX_DATE), OPEN, price_before_over_price_after.alias("price_before_over_price_after"))


# A record that should move the price by little is seen or not by chance: an ordinary night moves it as much.
# One with the wrong meaning passes if the price moved by it: a spin-off's factor filed as a split.
def doubts_from_the_price(price_before_over_price_after_of_the_record):
    move_of_the_price, move_of_the_record = pl.col("price_before_over_price_after").log(), price_before_over_price_after_of_the_record.log()
    nearer_to_the_record_than_to_no_move = (move_of_the_price - move_of_the_record).abs() < move_of_the_price.abs()
    return pl.concat_list(
        pl.when(nearer_to_the_record_than_to_no_move.is_null()).then(pl.lit(NO_PRICE_TO_SET_IT_AGAINST)),
        pl.when(~nearer_to_the_record_than_to_no_move).then(pl.lit(NOT_SEEN_IN_THE_PRICE)),
    ).list.drop_nulls()


def splits_set_against_the_price(splits, table, daily_bars):
    splits = splits.join(price_moves_into_each_day(daily_bars), on=[SECURITY, EX_DATE], how="left")
    new_doubts = doubts_from_the_price(pl.col(NEW_SHARES_PER_OLD_SHARE))
    return splits.with_columns(pl.col(DOUBTS).list.concat(new_doubts).alias(DOUBTS)).select(list(table.columns)).sort(table.key)


# The two opens need not be at the same moment: a new share often opens late, and the price has moved by then.
# A received price of a later day is of another moment, so it is not used.
def spin_offs_set_against_the_price(spin_offs, table, daily_bars):
    spin_offs = spin_offs.join(price_moves_into_each_day(daily_bars), on=[SECURITY, EX_DATE], how="left")
    open_of_what_was_received = pl.when(pl.col(RECEIVED_PRICE_DAY) == pl.col(EX_DATE)).then(pl.col(RECEIVED_PRICE))
    worth_of_the_received_shares = pl.col(RECEIVED_SHARES_PER_SHARE_HELD) * open_of_what_was_received
    new_doubts = doubts_from_the_price((pl.col(OPEN) + worth_of_the_received_shares) / pl.col(OPEN))
    return spin_offs.with_columns(pl.col(DOUBTS).list.concat(new_doubts).alias(DOUBTS)).select(list(table.columns)).sort(table.key)


# One dividend can be filed under a company's old and its new cusip and ticker. Two equal records under one cusip
# stay two: a regular and a special dividend can be of one amount.
def dividend_records_filed_under_several_cusips_counted_once(records):
    what_a_record_states = [name for name in records.collect_schema().names() if name not in (CUSIP, TICKER, SOURCE_RECORD_ID)]
    filed_under_several_cusips = pl.col(CUSIP).drop_nulls().n_unique().over(what_a_record_states) > 1
    records = records.with_columns(filed_under_several_cusips.alias("filed_under_several_cusips"))
    counted_once = records.filter(pl.col("filed_under_several_cusips")).unique(subset=what_a_record_states, keep="first", maintain_order=True)
    return pl.concat([records.filter(~pl.col("filed_under_several_cusips")), counted_once]).drop("filed_under_several_cusips")


# One source gives a day's dividend in parts (a regular and a special one), another the day's total, so the sources
# are compared by the day's cash.
# - A declaration date has no clock time and most dividends are announced after the close: it counts as known at the
#   date's end.
# - The rounding takes away only what adding in binary leaves (0.1 + 0.2 = 0.30000000000000004).
def cash_of_each_day(records, time_zone):
    every_part_is_declared = pl.col(DECLARATION_DATE).is_not_null().all()
    parts_state_one_currency = pl.col(CURRENCY).drop_nulls().n_unique() == 1
    days = records.group_by(SECURITY, EX_DATE).agg(
        pl.col(CASH_PER_SHARE).sort().sum().round(10),
        pl.when(parts_state_one_currency).then(pl.col(CURRENCY).drop_nulls().first()).alias(CURRENCY),
        pl.col(PAY_DATE).max(),
        pl.when(every_part_is_declared).then(pl.col(DECLARATION_DATE).max()).alias("day_the_last_part_was_declared"),
    )
    end_of_that_day = pl.col("day_the_last_part_was_declared").dt.offset_by("1d").cast(pl.Datetime("ns")).dt.replace_time_zone(time_zone).dt.convert_time_zone("UTC")
    return days.with_columns(end_of_that_day.alias(KNOWN_AT)).drop("day_the_last_part_was_declared")


# On each ex-date a vendor's series lowered for every later dividend falls against its plain series by the dividend's
# part of the price before.
def dividends_shown_by_an_adjusted_series(bars, bars_adjusted_for_dividends, daily_bars):
    adjusted = bars_adjusted_for_dividends.select(SECURITY, DAY, pl.col(CLOSE).alias("adjusted_close"))
    kept = bars.select(SECURITY, DAY, CLOSE).join(adjusted, on=[SECURITY, DAY]).select(SECURITY, DAY, (pl.col("adjusted_close") / pl.col(CLOSE)).alias("part_of_the_price_kept"))
    days = daily_bars.select(SECURITY, DAY, CLOSE).join(kept, on=[SECURITY, DAY], how="left").sort(SECURITY, DAY)
    part_of_the_price_paid = 1 - pl.col("part_of_the_price_kept").shift(1).over(SECURITY) / pl.col("part_of_the_price_kept")
    cash = part_of_the_price_paid * pl.col(CLOSE).shift(1).over(SECURITY)
    return days.select(SECURITY, pl.col(DAY).alias(EX_DATE), cash.alias(CASH_PER_SHARE)).filter(pl.col(CASH_PER_SHARE).is_finite())


# A dividend one source alone gives can be another company's under a ticker it once had, a preferred share's, or
# one on a wrong day: the sources cannot tell, a witness can. A witness that misses a real dividend gets it left out.
def lone_dividends_no_witness_shows(dividends_by_source, witnesses):
    day = [SECURITY, EX_DATE]
    if not dividends_by_source or not witnesses:
        return pl.LazyFrame(schema={SOURCE: pl.String, SECURITY: pl.String, EX_DATE: pl.Date, CASH_PER_SHARE: pl.Float64})
    given = pl.concat([dividends.select(pl.lit(source).alias(SOURCE), *day, CASH_PER_SHARE) for source, dividends in dividends_by_source.items()])
    lone = given.filter(pl.len().over(day) == 1)
    for witness, shown in witnesses.items():
        lone = lone.join(shown.select(*day, pl.col(CASH_PER_SHARE).alias(f"shown_by_{witness}")), on=day, how="left")
    shown_by_each = [pl.col(f"shown_by_{witness}") for witness in witnesses]
    witness_holds_the_day = pl.any_horizontal([shown.is_not_null() for shown in shown_by_each])
    no_witness_shows_it = pl.all_horizontal([((shown - pl.col(CASH_PER_SHARE)).abs() > shown.abs()).fill_null(True) for shown in shown_by_each])
    return lone.filter(witness_holds_the_day & no_witness_shows_it).select(SOURCE, *day, CASH_PER_SHARE)


def cash_dividends_chosen_among_sources(dividends_by_source, table, margin, sources_of_the_same_vendor, witnesses):
    return rows_chosen_among_sources(
        dividends_by_source, table, [CASH_PER_SHARE], margin, sources_of_the_same_vendor, witnesses=witnesses, witness_within_the_margin_gives_the_very_same=True,
        values_come_along_from_any_source_that_agrees=True,
    )


# A hand-entered record is entered only where a company's own document shows the sources wrong, so it overrules
# them with no doubt. One of no value says that nothing happened that day.
def records_with_the_hand_entered_ones(records, hand_entered, table, source, value):
    with_a_value = rows_with_every_value(hand_entered.filter(pl.col(value) > 0), table, [name for name in table.columns if name not in (SOURCE, DOUBTS)])
    as_rows_of_the_table = with_a_value.with_columns(pl.lit(source).alias(SOURCE), pl.lit([], dtype=pl.List(pl.String)).alias(DOUBTS)).select([pl.col(name).cast(dtype) for name, dtype in table.columns.items()])
    return pl.concat([records.join(hand_entered, on=list(table.key), how="anti"), as_rows_of_the_table]).sort(table.key)


def cash_dividends_with_the_hand_entered_ones(dividends, hand_entered, table, source):
    return records_with_the_hand_entered_ones(dividends, hand_entered, table, source, CASH_PER_SHARE)


def stock_dividends_chosen_among_sources(stock_dividends_by_source, table, margin, sources_of_the_same_vendor):
    return rows_chosen_among_sources(stock_dividends_by_source, table, [SHARES_PAID_PER_SHARE_HELD], margin, sources_of_the_same_vendor)


# After a stock dividend a holder has one share and what was paid for it: the price falls as at a split of that
# many new shares for one.
def stock_dividends_set_against_the_price(stock_dividends, table, daily_bars):
    stock_dividends = stock_dividends.join(price_moves_into_each_day(daily_bars), on=[SECURITY, EX_DATE], how="left")
    new_doubts = doubts_from_the_price(1 + pl.col(SHARES_PAID_PER_SHARE_HELD))
    return stock_dividends.with_columns(pl.col(DOUBTS).list.concat(new_doubts).alias(DOUBTS)).select(list(table.columns)).sort(table.key)


def stock_dividends_with_the_hand_entered_ones(stock_dividends, hand_entered, table, source):
    return records_with_the_hand_entered_ones(stock_dividends, hand_entered, table, source, SHARES_PAID_PER_SHARE_HELD)


def splits_with_the_hand_entered_ones(splits, hand_entered, table, source):
    return records_with_the_hand_entered_ones(splits, hand_entered, table, source, NEW_SHARES_PER_OLD_SHARE)


# Empty: the security still trades at the end of the days the history was made from.
def days_each_security_last_traded(ticker_history):
    return ticker_history.group_by(SECURITY).agg(pl.col(LAST_DAY).sort_by(FIRST_DAY, nulls_last=False).last())


def security_trades_after_the_record():
    return (pl.col(LAST_DAY) > pl.col(EFFECTIVE_DATE)).fill_null(True)


# The bars, not the record, tell whether a share was given up: sources also file as a merger a change of legal
# form, a merger on a day it did not happen, and cash for a share that goes on under a new ticker.
# - A record dated before its security's last trade is no exit, also where only its date is a day early.
# - Cash such a record pays to a holder who keeps the share is in no table unless it is entered by hand.
def records_of_a_share_given_up(records, last_day_of_each_security):
    return records.join(last_day_of_each_security, on=SECURITY, how="left").filter(~security_trades_after_the_record()).drop(LAST_DAY)


def records_of_a_security_that_trades_on(records, last_day_of_each_security):
    return records.join(last_day_of_each_security, on=SECURITY, how="left").filter(security_trades_after_the_record()).drop(LAST_DAY)


def what_the_holder_received_in_numbers(records, table):
    stated = [name for name in table.columns if name not in (SOURCE, DOUBTS)]
    return rows_with_every_value(records, table, stated).with_columns(pl.col(CASH_PER_SHARE).fill_null(0.0), pl.col(RECEIVED_SHARES_PER_SHARE_HELD).fill_null(0.0))


def what_an_exit_record_received(given):
    return [name for name in (SECURITY, CASH_PER_SHARE, RECEIVED_TICKER, RECEIVED_SECURITY, RECEIVED_SHARES_PER_SHARE_HELD) if name in given]


def exit_records_filed_more_than_once(records):
    return records.filter(pl.len().over(what_an_exit_record_received(records.collect_schema().names())) > 1)


# A source can file one exit twice, also on two days, and once with no buyer.
def exit_records_filed_twice_counted_once(records, table):
    given = records.collect_schema().names()
    what_was_received = what_an_exit_record_received(given)
    whatever_else = [name for name in table.columns if name in given and name not in (*what_was_received, EFFECTIVE_DATE, PAY_DATE)]
    as_the_earliest_record_states_it = [pl.col(name).sort_by([EFFECTIVE_DATE, name]).drop_nulls().first() for name in whatever_else]
    return records.group_by(what_was_received).agg(pl.col(EFFECTIVE_DATE).min(), pl.col(PAY_DATE).max(), *as_the_earliest_record_states_it)


def exits_chosen_among_sources(exits_by_source, table, margin, sources_of_the_same_vendor):
    return rows_chosen_among_sources(exits_by_source, table, [CASH_PER_SHARE, RECEIVED_SHARES_PER_SHARE_HELD], margin, sources_of_the_same_vendor)


WORTH = "worth"
LAST_DAY_WITH_A_BAR = "last_day_with_a_bar"
LAST_CLOSE = "last_close"
LAST_DAY_TO_LOOK = "last_day_to_look"
DOUBTS_ABOUT_THE_PRICE = "doubts_about_the_price"


# A vendor can hold a day nobody traded, at the price of the day before: such a bar is no price.
def bars_with_a_trade(bars):
    return bars.filter(pl.col(VOLUME) > 0)


def last_traded_close_of_each_security(daily_bars):
    closes = bars_with_a_trade(daily_bars).select(SECURITY, DAY, CLOSE)
    return closes.group_by(SECURITY).agg(pl.col(DAY).max().alias(LAST_DAY_WITH_A_BAR), pl.col(CLOSE).sort_by(DAY).last().alias(LAST_CLOSE))


# A source can hold a minute in parts, in an order it does not tell: their volumes add up, and a price is known only
# where every part gives the same.
def minutes_with_their_parts_together(minute_bars):
    return minute_bars.group_by(TICKER, DAY, START).agg(
        *[pl.when(pl.col(price).n_unique() == 1).then(pl.col(price).first()).alias(price) for price in (OPEN, CLOSE)], pl.col(VOLUME).sum(),
    )


# What trades outside the session is not the day's open or close.
def session_days_of_minute_bars(minute_bars, sessions):
    of_the_session = bars_with_a_trade(minute_bars).join(sessions, on=DAY).filter(minute_is_in_the_session())
    minutes = minutes_with_their_parts_together(of_the_session)
    return minutes.group_by(TICKER, DAY).agg(pl.col(OPEN).sort_by(START).first(), pl.col(CLOSE).sort_by(START).last(), pl.col(VOLUME).sum())


def last_day_to_look_from_each_day(sessions, sessions_to_look_ahead):
    days = sessions.select(DAY).sort(DAY)
    return days.with_columns(pl.col(DAY).shift(-sessions_to_look_ahead).fill_null(pl.col(DAY).max()).alias(LAST_DAY_TO_LOOK))


def first_bar_of_each_row_within_reach(rows, bars, what_was_received, key, day_of_the_own_price):
    within_reach = pl.col(RECEIVED_PRICE_DAY).is_between(pl.col(day_of_the_own_price), pl.col(LAST_DAY_TO_LOOK))
    reached = rows.join(bars, on=what_was_received).filter(within_reach)
    return reached.filter(pl.col(RECEIVED_PRICE_DAY) == pl.col(RECEIVED_PRICE_DAY).min().over(key))


def price_is_of_the_own_day(day_of_the_own_price):
    return pl.col(RECEIVED_PRICE_DAY) == pl.col(day_of_the_own_price)


def prices_from_the_bars_of_the_set(rows, key, day_of_the_own_price, price_on_that_day, daily_bars):
    bars = bars_with_a_trade(daily_bars).select(
        pl.col(SECURITY).alias(RECEIVED_SECURITY), pl.col(DAY).alias(RECEIVED_PRICE_DAY), OPEN, CLOSE, f"{OPEN}_source", f"{CLOSE}_source", pl.col(DOUBTS).alias("doubts_of_the_bar"),
    )
    first = first_bar_of_each_row_within_reach(rows.filter(pl.col(RECEIVED_SECURITY).is_not_null()), bars, RECEIVED_SECURITY, key, day_of_the_own_price)
    of_the_own_day = price_is_of_the_own_day(day_of_the_own_price)
    value_taken = pl.when(of_the_own_day).then(pl.lit(price_on_that_day)).otherwise(pl.lit(OPEN))
    doubts = [pl.when(pl.col("doubts_of_the_bar").list.contains(value_taken + f"_{doubt}")).then(pl.lit(f"{RECEIVED_PRICE}_{doubt}")) for doubt in (ONE_SOURCE, SOURCES_DIFFER, SOURCES_SPLIT)]
    return first.select(
        *key,
        pl.when(of_the_own_day).then(pl.col(price_on_that_day)).otherwise(pl.col(OPEN)).alias(RECEIVED_PRICE),
        RECEIVED_PRICE_DAY,
        pl.when(of_the_own_day).then(pl.col(f"{price_on_that_day}_source")).otherwise(pl.col(f"{OPEN}_source")).alias(RECEIVED_PRICE_SOURCE),
        pl.concat_list(doubts).list.drop_nulls().alias(DOUBTS_ABOUT_THE_PRICE),
    )


# A source whose first bar is later than another's does not hold the day of the price, so it is not chosen among.
def prices_chosen_among_the_sources(rows, key, day_of_the_own_price, price_on_that_day, traded_days_by_source, margin, sources_of_the_same_vendor):
    not_in_the_set = rows.filter(pl.col(RECEIVED_SECURITY).is_null())
    of_the_own_day = price_is_of_the_own_day(day_of_the_own_price)
    first_bar_of_each_source = {}
    for source, days in traded_days_by_source.items():
        bars = bars_with_a_trade(days).select(pl.col(TICKER).alias(RECEIVED_TICKER), pl.col(DAY).alias(RECEIVED_PRICE_DAY), OPEN, CLOSE)
        first = first_bar_of_each_row_within_reach(not_in_the_set, bars, RECEIVED_TICKER, key, day_of_the_own_price)
        first_bar_of_each_source[source] = first.select(*key, RECEIVED_PRICE_DAY, pl.when(of_the_own_day).then(pl.col(price_on_that_day)).otherwise(pl.col(OPEN)).alias(RECEIVED_PRICE))
    earliest_day = pl.concat(list(first_bar_of_each_source.values())).group_by(key).agg(pl.col(RECEIVED_PRICE_DAY).min())
    key_and_day = [*key, RECEIVED_PRICE_DAY]
    of_the_earliest_day = {source: first.join(earliest_day, on=key_and_day, how="semi") for source, first in first_bar_of_each_source.items()}
    sources = list(of_the_earliest_day)
    side_by_side = rows_of_each_source_side_by_side(of_the_earliest_day, key_and_day, {source: [RECEIVED_PRICE] for source in sources}, sources)
    chosen = rows_with_the_values_most_vendors_agree_on(
        side_by_side, values_compared=[RECEIVED_PRICE], values_that_come_along=[], sources_by_trust=sources, witnesses=(), sources_of_the_same_vendor=sources_of_the_same_vendor, margin=margin,
        source_column=RECEIVED_PRICE_SOURCE,
    )
    doubts = doubts_about_the_choice(RECEIVED_PRICE_SOURCE, *DOUBTS_ABOUT_THE_RECEIVED_PRICE)
    day_of_a_price = pl.when(pl.col(RECEIVED_PRICE).is_not_null()).then(pl.col(RECEIVED_PRICE_DAY)).alias(RECEIVED_PRICE_DAY)
    return chosen.select(*key, RECEIVED_PRICE, day_of_a_price, RECEIVED_PRICE_SOURCE, pl.concat_list(doubts).list.drop_nulls().alias(DOUBTS_ABOUT_THE_PRICE))


# The price is taken at the moment of the row's own price, so that what the holder gave and got are of one moment.
# - A later day's open is looked for only within the sessions given: beyond them a ticker may be another company's.
# - The sources must file under the ticker traded that day, keep prices as traded, and come without the days the
#   ticker is a security of the set: those bars are that security's.
# - A source's stray first bar, days before the share really traded, would be taken, with the doubt of one source.
def rows_with_the_price_of_what_was_received(
    rows, table, day_of_the_own_price, price_on_that_day, daily_bars, traded_days_by_source, sessions, sessions_to_look_ahead, margin, sources_of_the_same_vendor,
):
    key = list(table.key)
    not_priced = rows.drop(RECEIVED_PRICE, RECEIVED_PRICE_DAY, RECEIVED_PRICE_SOURCE, strict=False)
    reach = last_day_to_look_from_each_day(sessions, sessions_to_look_ahead).rename({DAY: day_of_the_own_price})
    what_a_price_is_found_by = list(dict.fromkeys([*key, RECEIVED_TICKER, RECEIVED_SECURITY, day_of_the_own_price]))
    to_price = not_priced.filter(pl.col(RECEIVED_TICKER).is_not_null()).select(what_a_price_is_found_by).join(reach, on=day_of_the_own_price)
    prices = [prices_from_the_bars_of_the_set(to_price, key, day_of_the_own_price, price_on_that_day, daily_bars)]
    if traded_days_by_source:
        prices.append(prices_chosen_among_the_sources(to_price, key, day_of_the_own_price, price_on_that_day, traded_days_by_source, margin, sources_of_the_same_vendor))
    priced = not_priced.join(pl.concat(prices), on=key, how="left")
    with_the_doubts_about_the_price = pl.when(pl.col(DOUBTS_ABOUT_THE_PRICE).is_null()).then(pl.col(DOUBTS)).otherwise(pl.col(DOUBTS).list.concat(pl.col(DOUBTS_ABOUT_THE_PRICE)))
    return priced.with_columns(with_the_doubts_about_the_price.alias(DOUBTS)).drop(DOUBTS_ABOUT_THE_PRICE)


# The open: a spin-off is set against the move from the close before the ex-date to its open.
def spin_offs_with_the_price_of_what_was_received(spin_offs, table, daily_bars, traded_days_by_source, sessions, sessions_to_look_ahead, margin, sources_of_the_same_vendor):
    priced = rows_with_the_price_of_what_was_received(spin_offs, table, EX_DATE, OPEN, daily_bars, traded_days_by_source, sessions, sessions_to_look_ahead, margin, sources_of_the_same_vendor)
    return priced.select(list(table.columns)).sort(table.key)


def exits_with_the_price_of_what_was_received(exits, table, daily_bars, traded_days_by_source, sessions, sessions_to_look_ahead, margin, sources_of_the_same_vendor):
    with_their_last_day = exits.join(last_traded_close_of_each_security(daily_bars), on=SECURITY, how="left")
    priced = rows_with_the_price_of_what_was_received(
        with_their_last_day, table, LAST_DAY_WITH_A_BAR, CLOSE, daily_bars, traded_days_by_source, sessions, sessions_to_look_ahead, margin, sources_of_the_same_vendor,
    )
    return priced.select(list(table.columns)).sort(table.key)


# Everything the rows of a security hold is received together, so each of its rows gets the worth of all of them.
# A received price of a later day is of another moment and leaves the worth empty.
def worth_of_each_exit_at_the_last_close(exits, daily_bars):
    priced = exits.join(last_traded_close_of_each_security(daily_bars), on=SECURITY, how="left")
    close_of_what_was_received = pl.when(pl.col(RECEIVED_PRICE_DAY) == pl.col(LAST_DAY_WITH_A_BAR)).then(pl.col(RECEIVED_PRICE))
    nothing_but_cash = pl.col(RECEIVED_SHARES_PER_SHARE_HELD) == 0
    worth_of_the_row = pl.col(CASH_PER_SHARE) + pl.when(nothing_but_cash).then(0.0).otherwise(pl.col(RECEIVED_SHARES_PER_SHARE_HELD) * close_of_what_was_received)
    part_has_no_price = worth_of_the_row.is_null().any().over(SECURITY)
    worth = pl.when(~part_has_no_price).then(worth_of_the_row.sum().over(SECURITY))
    return priced.with_columns(worth.alias(WORTH))


# Only a fault of counting is looked for, and it gives double or half: a record counted twice, a choice between
# two payments counted as both, shares stated for two held read as for one. A right worth can lie some way from a
# last close that an auction or late news moved.
def exits_set_against_the_price(exits, table, daily_bars):
    priced = worth_of_each_exit_at_the_last_close(exits, daily_bars)
    distance = (pl.col(WORTH) / pl.col(LAST_CLOSE)).log().abs()
    nearer_to_the_worth_than_to_double_or_half = distance < math.log(2) / 2
    new_doubts = pl.concat_list(
        pl.when(nearer_to_the_worth_than_to_double_or_half.is_null()).then(pl.lit(NO_PRICE_TO_SET_IT_AGAINST)),
        pl.when(~nearer_to_the_worth_than_to_double_or_half).then(pl.lit(FAR_FROM_THE_LAST_PRICE)),
    ).list.drop_nulls()
    return priced.with_columns(pl.col(DOUBTS).list.concat(new_doubts).alias(DOUBTS)).select(list(table.columns)).sort(table.key)

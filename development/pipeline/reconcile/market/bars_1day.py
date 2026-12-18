import polars as pl

from pipeline.reconcile.choice_among_sources import doubts_about_the_choice, rows_of_each_source_side_by_side, rows_with_the_values_most_vendors_agree_on
from pipeline.shared.market.bar_tables import (
    CLOSE, CLOSE_KNOWN_AT, CLOSE_MINUTE_APPROXIMATE, CLOSE_MINUTE_NOT_FOUND, CLOSE_MINUTE_UNCERTAIN, DAY, DAY_OF_THE_MINUTE, END, HIGH, HIGH_NOT_REACHED_IN_MINUTE_BARS, LOW,
    LOW_NOT_REACHED_IN_MINUTE_BARS, MINUTE_BARS_BEYOND_HIGH, MINUTE_BARS_BEYOND_LOW, OPEN, OPEN_KNOWN_AT, OPEN_MINUTE_APPROXIMATE, OPEN_MINUTE_NOT_FOUND,
    SECURITY, START, VOLUME, VOLUME_BELOW_THE_MINUTE_BARS_LEFT_OUT,
)
from pipeline.shared.market.corporate_action_tables import EX_DATE, NEW_SHARES_PER_OLD_SHARE
from pipeline.shared.market.session_tables import SESSION_END, SESSION_START
from pipeline.shared.table import DOUBTS

SECURITY_AND_DAY = (SECURITY, DAY)


def days_with_the_values_of_each_source(bars_by_source, sources_by_trust_of_each_value, witnesses_of_each_value):
    giving = [source for source in bars_by_source if any(source in sources for sources in sources_by_trust_of_each_value.values())]
    values_of_each_source = {
        source: [value for value, sources in sources_by_trust_of_each_value.items() if source in sources or source in witnesses_of_each_value.get(value, ())]
        for source in bars_by_source
    }
    return rows_of_each_source_side_by_side(bars_by_source, SECURITY_AND_DAY, values_of_each_source, giving)


def daily_values_chosen_among_sources(bars_by_source, sources_by_trust_of_each_value, witnesses_of_each_value, margin_of_each_value, sources_of_the_same_vendor):
    days = days_with_the_values_of_each_source(bars_by_source, sources_by_trust_of_each_value, witnesses_of_each_value)
    doubts = []
    for value, sources in sources_by_trust_of_each_value.items():
        days = rows_with_the_values_most_vendors_agree_on(
            days, values_compared=[value], values_that_come_along=[], sources_by_trust=sources, witnesses=witnesses_of_each_value.get(value, ()),
            sources_of_the_same_vendor=sources_of_the_same_vendor, margin=margin_of_each_value[value], source_column=f"{value}_source",
        )
        doubts += doubts_about_the_choice(f"{value}_source", f"{value}_one_source", f"{value}_sources_differ", f"{value}_sources_split")
    days = days.with_columns(pl.concat_list(doubts).list.drop_nulls().alias(DOUBTS))
    return days.select(*SECURITY_AND_DAY, *sources_by_trust_of_each_value, *[f"{value}_source" for value in sources_by_trust_of_each_value], DOUBTS).sort(SECURITY_AND_DAY)


# The source divides every earlier price by each later split.
# - A split after the last day the bars reach is not in them yet, so the bars must be given as far as the
#   source's files go, not cut at the end of the set.
# - The same split given by two sources must be given once.
# - What the source restates for another reason, such as a spin-off, stays on its scale here.
def bars_with_later_splits_undone(bars, splits, prices, volume):
    reached_by_the_bars = pl.col(DAY).max().alias("last_day_of_the_bars")
    later_splits = bars.select(*SECURITY_AND_DAY, reached_by_the_bars).unique().join(splits, on=SECURITY).filter((pl.col(EX_DATE) > pl.col(DAY)) & (pl.col(EX_DATE) <= pl.col("last_day_of_the_bars")))
    new_shares_per_old_share = later_splits.group_by(SECURITY_AND_DAY).agg(pl.col(NEW_SHARES_PER_OLD_SHARE).product().alias("new_shares_per_old_share_since"))
    bars = bars.join(new_shares_per_old_share, on=list(SECURITY_AND_DAY), how="left").with_columns(pl.col("new_shares_per_old_share_since").fill_null(1.0))
    on_the_traded_scale = [pl.col(price) * pl.col("new_shares_per_old_share_since") for price in prices] + [pl.col(volume) / pl.col("new_shares_per_old_share_since")]
    return bars.with_columns(on_the_traded_scale).drop("new_shares_per_old_share_since")


SHIFT = "shift"


# Some sources lower every earlier price at a spin-off, each by its own number, and no record says so: only the
# prices do, set against a source that keeps them as traded.
# - The median of the days on each side is used, so that one bad price neither makes a shift nor hides one.
# - The other source must be as traded itself, so a source is set only against more trusted ones.
def shifts_of_a_source_at_spin_offs(bars, bars_of_each_more_trusted_source, spin_offs, days_on_each_side, margin):
    ex_dates = spin_offs.select(SECURITY, EX_DATE).unique()
    of_the_source = bars.select(SECURITY, DAY, CLOSE).drop_nulls().unique()
    read_against_each = []
    for place_in_trust, as_traded in enumerate(bars_of_each_more_trusted_source):
        both = of_the_source.join(as_traded.select(SECURITY, DAY, pl.col(CLOSE).alias("close_as_traded")).drop_nulls().unique(), on=[SECURITY, DAY])
        around = both.join(ex_dates, on=SECURITY).with_columns((pl.col("close_as_traded") / pl.col(CLOSE)).alias("as_traded_over_the_source"))
        day_by_day = pl.col("as_traded_over_the_source").sort_by(DAY)
        before = around.filter(pl.col(DAY) < pl.col(EX_DATE)).group_by(SECURITY, EX_DATE).agg(day_by_day.tail(days_on_each_side).median().alias("before"))
        from_the_ex_date = around.filter(pl.col(DAY) >= pl.col(EX_DATE)).group_by(SECURITY, EX_DATE).agg(day_by_day.head(days_on_each_side).median().alias("from_the_ex_date"))
        shift = (pl.col("before") / pl.col("from_the_ex_date")).alias(SHIFT)
        read_against_each.append(before.join(from_the_ex_date, on=[SECURITY, EX_DATE]).select(SECURITY, EX_DATE, shift, pl.lit(place_in_trust).alias("place_in_trust")))
    if not read_against_each:
        return pl.LazyFrame(schema={SECURITY: pl.String, EX_DATE: pl.Date, SHIFT: pl.Float64})
    against_the_most_trusted = pl.concat(read_against_each).sort("place_in_trust").unique(subset=[SECURITY, EX_DATE], keep="first", maintain_order=True)
    return against_the_most_trusted.filter((pl.col(SHIFT) - 1).abs() > margin).select(SECURITY, EX_DATE, SHIFT)


# The volume stays: a spin-off changes no number of shares.
def bars_with_their_shifts_at_spin_offs_undone(bars, shifts, prices):
    later_shifts = bars.select(*SECURITY_AND_DAY).unique().join(shifts, on=SECURITY).filter(pl.col(EX_DATE) > pl.col(DAY))
    shift_since = later_shifts.group_by(SECURITY_AND_DAY).agg(pl.col(SHIFT).product().alias("shift_since"))
    bars = bars.join(shift_since, on=list(SECURITY_AND_DAY), how="left").with_columns(pl.col("shift_since").fill_null(1.0))
    return bars.with_columns([pl.col(price) * pl.col("shift_since") for price in prices]).drop("shift_since")


def minute_holds(price):
    return (pl.col(LOW) <= pl.col(price)) & (pl.col(price) <= pl.col(HIGH))


def minute_comes_within_the_margin_of(price, margin):
    return (pl.col(LOW) <= pl.col(price) * (1 + margin)) & (pl.col(HIGH) >= pl.col(price) * (1 - margin))


def minute_is_in_the_session():
    return (pl.col(START) >= pl.col(SESSION_START)) & (pl.col(START) < pl.col(SESSION_END))


def start_of_the_busiest_minute(among):
    busiest = pl.col(VOLUME) == pl.col(VOLUME).filter(among).max()
    return pl.col(START).filter(among & busiest).min()


def minute_bars_with_their_day_and_session(minute_bars, sessions):
    return minute_bars.select(SECURITY, START, LOW, HIGH, VOLUME).with_columns(DAY_OF_THE_MINUTE.alias(DAY)).join(sessions, on=DAY)


def session_high_and_low_of_the_minute_bars(minute_bars, sessions):
    session_minutes = minute_bars_with_their_day_and_session(minute_bars, sessions).filter(minute_is_in_the_session())
    return session_minutes.group_by(SECURITY_AND_DAY).agg(pl.col(HIGH).max(), pl.col(LOW).min())


SESSION_MINUTE_VOLUME = "session_minute_volume"


def session_volume_of_the_minute_bars(minute_bars, sessions):
    session_minutes = minute_bars_with_their_day_and_session(minute_bars, sessions).filter(minute_is_in_the_session())
    return session_minutes.group_by(SECURITY_AND_DAY).agg(pl.col(VOLUME).sum().alias(SESSION_MINUTE_VOLUME))


# A day with no session minute is not judged: nothing shows what traded.
def daily_volumes_below_the_minute_bars(bars, session_volume, least_percentage):
    with_the_minutes = bars.select(*SECURITY_AND_DAY, VOLUME).join(session_volume, on=list(SECURITY_AND_DAY))
    return with_the_minutes.filter(pl.col(VOLUME) < least_percentage / 100 * pl.col(SESSION_MINUTE_VOLUME)).sort(SECURITY_AND_DAY)


def bars_with_these_volumes_left_out(bars, volumes_left_out):
    left_out = volumes_left_out.select(*SECURITY_AND_DAY).unique().with_columns(pl.lit(True).alias("left_out"))
    bars = bars.join(left_out, on=list(SECURITY_AND_DAY), how="left")
    return bars.with_columns(pl.when(pl.col("left_out")).then(None).otherwise(pl.col(VOLUME)).alias(VOLUME)).drop("left_out")


def daily_bars_with_a_doubt_where_a_volume_was_left_out(days, volumes_left_out_of_each_source):
    if not volumes_left_out_of_each_source:
        return days
    left_out = pl.concat([volumes.select(*SECURITY_AND_DAY) for volumes in volumes_left_out_of_each_source]).unique().with_columns(pl.lit(True).alias("left_out"))
    days = days.join(left_out, on=list(SECURITY_AND_DAY), how="left")
    new_doubts = pl.concat_list(pl.when(pl.col("left_out")).then(pl.lit(VOLUME_BELOW_THE_MINUTE_BARS_LEFT_OUT))).list.drop_nulls()
    return days.with_columns(pl.col(DOUBTS).list.concat(new_doubts).alias(DOUBTS)).drop("left_out").sort(SECURITY_AND_DAY)


# The official open and close are auction prices, known at the end of the minute bar that shows them.
# - A minute can hold the open's price before the auction has run, or only hours later by chance: the bars cannot tell.
# - Of the minutes after the close that hold the close, the busiest is taken: the closing auction is the day's
#   largest trade.
def daily_bars_with_the_times_their_open_and_close_were_known(days, table, minute_bars, sessions, minutes_after_the_close, least_percentage_of_the_volume, margin):
    official = days.select(*SECURITY_AND_DAY, pl.col(OPEN).alias("official_open"), pl.col(CLOSE).alias("official_close"))
    bars = minute_bars_with_their_day_and_session(minute_bars, sessions).join(official, on=list(SECURITY_AND_DAY))
    end_of_the_minute = pl.col(START) + pl.duration(minutes=1)
    end_of_the_look = pl.col(SESSION_END) + pl.duration(minutes=minutes_after_the_close)
    from_the_close = pl.col(START) >= pl.col(SESSION_END)
    holds_the_close = from_the_close & (pl.col(START) < end_of_the_look) & minute_holds("official_close")
    nears_the_close = (pl.col(START) >= pl.col(SESSION_START)) & (pl.col(START) < end_of_the_look) & minute_comes_within_the_margin_of("official_close", margin)
    found = bars.group_by(SECURITY_AND_DAY).agg(
        end_of_the_minute.filter(minute_is_in_the_session() & minute_holds("official_open")).min().alias("open_shown_at"),
        end_of_the_minute.filter(minute_is_in_the_session() & minute_comes_within_the_margin_of("official_open", margin)).min().alias("open_neared_at"),
        start_of_the_busiest_minute(holds_the_close).alias("closing_minute"),
        pl.col(VOLUME).filter(holds_the_close).max().alias("volume_of_the_closing_minute"),
        start_of_the_busiest_minute(from_the_close).alias("busiest_minute_after_the_close"),
        end_of_the_minute.filter(nears_the_close).max().alias("close_neared_at"),
    )
    session = sessions.select(DAY, pl.col(SESSION_START).alias(START), pl.col(SESSION_END).alias(END))
    days = days.join(session, on=DAY).join(found, on=list(SECURITY_AND_DAY), how="left")
    open_shown, open_neared = pl.col("open_shown_at").is_not_null(), pl.col("open_neared_at").is_not_null()
    close_shown, close_neared = pl.col("closing_minute").is_not_null(), pl.col("close_neared_at").is_not_null()
    not_the_busiest = pl.col("closing_minute") != pl.col("busiest_minute_after_the_close")
    carries_very_little = pl.col("volume_of_the_closing_minute") < least_percentage_of_the_volume / 100 * pl.col(VOLUME)
    new_doubts = pl.concat_list(
        pl.when(~open_shown & open_neared).then(pl.lit(OPEN_MINUTE_APPROXIMATE)),
        pl.when(~open_shown & ~open_neared).then(pl.lit(OPEN_MINUTE_NOT_FOUND)),
        pl.when(close_shown & (not_the_busiest | carries_very_little)).then(pl.lit(CLOSE_MINUTE_UNCERTAIN)),
        pl.when(~close_shown & close_neared).then(pl.lit(CLOSE_MINUTE_APPROXIMATE)),
        pl.when(~close_shown & ~close_neared).then(pl.lit(CLOSE_MINUTE_NOT_FOUND)),
    ).list.drop_nulls()
    days = days.with_columns(
        pl.coalesce("open_shown_at", "open_neared_at").alias(OPEN_KNOWN_AT),
        pl.coalesce(pl.col("closing_minute") + pl.duration(minutes=1), pl.when(close_neared).then(pl.max_horizontal("close_neared_at", END))).alias(CLOSE_KNOWN_AT),
        pl.col(DOUBTS).list.concat(new_doubts).alias(DOUBTS),
    )
    return days.select([pl.col(name).cast(dtype) for name, dtype in table.columns.items()]).sort(table.key)


# The open and the close count with the minutes: an auction can set the day's high or low, and the closing auction
# is in no session minute.
def daily_bars_checked_against_the_minute_bars(days, minute_bars, sessions, margin):
    reach = session_high_and_low_of_the_minute_bars(minute_bars, sessions).select(*SECURITY_AND_DAY, pl.col(HIGH).alias("highest_minute"), pl.col(LOW).alias("lowest_minute"))
    days = days.join(reach, on=list(SECURITY_AND_DAY), how="left")
    highest_shown, lowest_shown = pl.max_horizontal("highest_minute", OPEN, CLOSE), pl.min_horizontal("lowest_minute", OPEN, CLOSE)
    has_session_minutes = pl.col("highest_minute").is_not_null()
    new_doubts = pl.concat_list(
        pl.when(has_session_minutes & (highest_shown < pl.col(HIGH) * (1 - margin))).then(pl.lit(HIGH_NOT_REACHED_IN_MINUTE_BARS)),
        pl.when(has_session_minutes & (lowest_shown > pl.col(LOW) * (1 + margin))).then(pl.lit(LOW_NOT_REACHED_IN_MINUTE_BARS)),
        pl.when(pl.col("highest_minute") > pl.col(HIGH) * (1 + margin)).then(pl.lit(MINUTE_BARS_BEYOND_HIGH)),
        pl.when(pl.col("lowest_minute") < pl.col(LOW) * (1 - margin)).then(pl.lit(MINUTE_BARS_BEYOND_LOW)),
    ).list.drop_nulls()
    return days.with_columns(pl.col(DOUBTS).list.concat(new_doubts).alias(DOUBTS)).drop("lowest_minute", "highest_minute").sort(SECURITY_AND_DAY)

from datetime import timedelta

import polars as pl

from pipeline.shared.market.bar_tables import DAY, TICKER
from pipeline.shared.market.corporate_action_tables import EFFECTIVE_DATE, KIND, NEW_TICKER, RENAME
from pipeline.shared.market.security_tables import (
    FIRST_DAY, FIRST_DAY_KNOWN_AT, FIRST_DAY_RESTS_ON_SILENCE, LAST_DAY, LAST_DAY_KNOWN_AT, LAST_DAY_RESTS_ON_SILENCE,
    RENAME_DAY_DIFFERS_FROM_RECORD, SECURITIES, SECURITY, TICKER_HISTORY,
)
from pipeline.shared.table import DOUBTS

RENAME_DAY = "rename_day"
FIRST_DAY_SEEN = "first_day_seen"
LAST_DAY_SEEN = "last_day_seen"
SILENT_SESSIONS_BEFORE = "silent_sessions_before"
SECURITY_NUMBER = "security_number"


def renames_to_another_ticker(links):
    return links.filter((pl.col(KIND) == RENAME) & (pl.col(TICKER) != pl.col(NEW_TICKER)))


def tickers_reached_through_renames(tickers, links):
    renamed_pairs = renames_to_another_ticker(links).select(TICKER, NEW_TICKER).collect().rows()
    reached = set(tickers)
    while True:
        added = {ticker for pair in renamed_pairs if reached.intersection(pair) for ticker in pair} - reached
        if not added:
            return sorted(reached)
        reached |= added


def renames_dated_from_the_bars(days, links):
    # A record's date can be late (IIVI to COHR is dated 2022-10-18; COHR traded from 2022-09-08). So the day is
    # taken from the bars: the new ticker's first traded day after the old ticker's last one before the record's
    # date. This corrects a late date only if the old ticker stops trading. If another security takes the old
    # ticker on the same day (IAC in 2020), the bars cannot show the day and the record's date stands.
    # A rename whose new ticker never trades after that keeps an empty rename day, so that it can be counted.
    renames = renames_to_another_ticker(links).select(TICKER, NEW_TICKER, EFFECTIVE_DATE).unique()
    days = days.sort(DAY)

    day_before_the_record = pl.col(EFFECTIVE_DATE) - timedelta(days=1)
    renames = renames.with_columns(day_before_the_record.alias("day_before_the_record")).sort("day_before_the_record")
    days_of_the_old_ticker = days.rename({DAY: "old_ticker_last_day"})
    renames = renames.join_asof(
        days_of_the_old_ticker, left_on="day_before_the_record", right_on="old_ticker_last_day", by=TICKER, strategy="backward", check_sortedness=False
    )

    day_after_the_old_ticker_stopped = pl.col("old_ticker_last_day") + timedelta(days=1)
    search_from = pl.coalesce(day_after_the_old_ticker_stopped, pl.col(EFFECTIVE_DATE))
    renames = renames.with_columns(search_from.alias("search_from")).sort("search_from")
    days_of_the_new_ticker = days.rename({TICKER: NEW_TICKER, DAY: RENAME_DAY})
    renames = renames.join_asof(
        days_of_the_new_ticker, left_on="search_from", right_on=RENAME_DAY, by=NEW_TICKER, strategy="forward", check_sortedness=False
    )

    return renames.select(TICKER, NEW_TICKER, EFFECTIVE_DATE, RENAME_DAY)


# What ticker_stretches assumes, and where it can go wrong:
# - A ticker that is silent for sessions_of_silence_that_separate sessions or more and then trades again has changed
#   hands. No length is safe: in 2020 Luckin Coffee (LK) did not trade for 30 sessions and stayed one company, and
#   AI went from one company to an unrelated one in 31. So each stretch keeps the silent sessions before it, and a
#   first or last day that rests on a silence alone is marked.
# - A ticker can also change hands with no silence at all (CB in 2016, IAC in 2020, DOC in 2024). Only a rename
#   record shows that. Where the records miss one, two securities stay in one stretch.
# - A session is a day on which any of the tickers given traded, so the days must hold a ticker that trades every day.
# - A start or an end is known only with that many sessions of bars before or after it; otherwise its day stays empty.
# To do: take who held a ticker on a day from a source that states it (Massive's ticker list by date, the SEC's
# Form 25), and keep silence as a check only.
def ticker_stretches(days, renames, sessions_of_silence_that_separate):
    cuts_of_the_old_ticker = renames.select(TICKER, pl.col(RENAME_DAY).alias("cut"))
    cuts_of_the_new_ticker = renames.select(pl.col(NEW_TICKER).alias(TICKER), pl.col(RENAME_DAY).alias("cut"))
    cuts = pl.concat([cuts_of_the_old_ticker, cuts_of_the_new_ticker]).drop_nulls("cut").unique().sort("cut")

    sessions = days.select(DAY).unique().sort(DAY).with_row_index("session")
    days = days.join(sessions, on=DAY).sort(DAY)
    days = days.join_asof(
        cuts.rename({"cut": "latest_cut"}), left_on=DAY, right_on="latest_cut", by=TICKER, strategy="backward", check_sortedness=False
    )
    days = days.join_asof(
        cuts.rename({"cut": "next_cut"}), left_on=DAY, right_on="next_cut", by=TICKER, strategy="forward", allow_exact_matches=False, check_sortedness=False
    )
    days = days.sort(TICKER, DAY)

    session = pl.col("session").cast(pl.Int64)
    silent_sessions_before = session - session.shift(1, fill_value=-1).over(TICKER) - 1
    silent_sessions_after = session.shift(-1).over(TICKER).fill_null(session.max() + 1) - session - 1
    cut_since_last_trade = pl.col("latest_cut").ne_missing(pl.col("latest_cut").shift(1).over(TICKER))
    days = days.with_columns(
        silent_sessions_before.alias(SILENT_SESSIONS_BEFORE),
        silent_sessions_after.alias("silent_sessions_after"),
        cut_since_last_trade.alias("cut_since_last_trade"),
    )

    cut_before_next_trade = pl.col("cut_since_last_trade").shift(-1).over(TICKER).fill_null(pl.col("next_cut").is_not_null())
    long_silence_before = pl.col(SILENT_SESSIONS_BEFORE) >= sessions_of_silence_that_separate
    long_silence_after = pl.col("silent_sessions_after") >= sessions_of_silence_that_separate
    days = days.with_columns(
        (pl.col("cut_since_last_trade") | long_silence_before).alias("first_day_is_known"),
        (cut_before_next_trade | long_silence_after).alias("last_day_is_known"),
        (long_silence_before & ~pl.col("cut_since_last_trade")).alias(FIRST_DAY_RESTS_ON_SILENCE),
        (long_silence_after & ~cut_before_next_trade).alias(LAST_DAY_RESTS_ON_SILENCE),
    )

    is_first_day_of_the_ticker = pl.int_range(pl.len()).over(TICKER) == 0
    days = days.with_columns((pl.col("first_day_is_known") | is_first_day_of_the_ticker).cum_sum().over(TICKER).alias("stretch"))

    stretches = days.group_by(TICKER, "stretch").agg(
        pl.col(DAY).min().alias(FIRST_DAY_SEEN),
        pl.col(DAY).max().alias(LAST_DAY_SEEN),
        pl.when(pl.col("first_day_is_known").sort_by(DAY).first()).then(pl.col(DAY).min()).alias(FIRST_DAY),
        pl.when(pl.col("last_day_is_known").sort_by(DAY).last()).then(pl.col(DAY).max()).alias(LAST_DAY),
        pl.col(SILENT_SESSIONS_BEFORE).sort_by(DAY).first(),
        pl.col(FIRST_DAY_RESTS_ON_SILENCE).sort_by(DAY).first(),
        pl.col(LAST_DAY_RESTS_ON_SILENCE).sort_by(DAY).last(),
    )
    return stretches.drop("stretch").sort(TICKER, FIRST_DAY_SEEN)


def security_number_of(stretch, tied_to):
    while tied_to[stretch] != stretch:
        stretch = tied_to[stretch]
    return stretch


def security_numbers(number_of_stretches, ties):
    tied_to = list(range(number_of_stretches))
    for stretch_before, stretch_after in ties:
        tied_to[security_number_of(stretch_after, tied_to)] = security_number_of(stretch_before, tied_to)
    return [security_number_of(stretch, tied_to) for stretch in range(number_of_stretches)]


def report_renames_that_tie_nothing(renames):
    why = (
        pl.when(pl.col(RENAME_DAY).is_null()).then(pl.lit("the new ticker does not trade after it"))
        .when(pl.col("stretch_before").is_null()).then(pl.lit("the old ticker has no bars before it"))
        .otherwise(pl.lit("another rename claims the same stretch"))
    )
    tying_nothing = renames.filter(~pl.col("ties_two_stretches")).select(TICKER, NEW_TICKER, EFFECTIVE_DATE, why)
    for old_ticker, new_ticker, date, reason in tying_nothing.rows():
        print(f"identify: the rename of {old_ticker} to {new_ticker} dated {date} ties nothing: {reason}")


def stretches_joined_into_securities(stretches, renames):
    stretches = stretches.sort(TICKER, FIRST_DAY_SEEN).with_row_index("stretch").collect()
    stretch_starts = stretches.select(pl.col(TICKER).alias(NEW_TICKER), pl.col(FIRST_DAY_SEEN).alias(RENAME_DAY), pl.col("stretch").alias("stretch_after"))
    stretch_ends = stretches.select(TICKER, LAST_DAY_SEEN, pl.col("stretch").alias("stretch_before")).sort(LAST_DAY_SEEN)

    renames = renames.collect().join(stretch_starts, on=[NEW_TICKER, RENAME_DAY], how="left").sort(RENAME_DAY)
    renames = renames.join_asof(
        stretch_ends, left_on=RENAME_DAY, right_on=LAST_DAY_SEEN, by=TICKER, strategy="backward", allow_exact_matches=False, check_sortedness=False
    )
    # A share has one ticker at a time. Two renames into one stretch, or out of one, cannot both be right,
    # and nothing says which is. So neither is used, and both are reported. One of the two is probably right,
    # so a true tie is lost each time: that is the price of not guessing.
    ties_two_stretches = pl.col("stretch_before").is_not_null() & pl.col("stretch_before").is_unique() & pl.col("stretch_after").is_unique()
    renames = renames.with_columns(ties_two_stretches.alias("ties_two_stretches"))
    report_renames_that_tie_nothing(renames)

    ties = renames.filter("ties_two_stretches").select("stretch_before", "stretch_after").rows()
    dated_differently = renames.filter(pl.col(RENAME_DAY) != pl.col(EFFECTIVE_DATE))
    their_stretches = pl.concat([dated_differently["stretch_after"], dated_differently["stretch_before"].drop_nulls()])
    return stretches.with_columns(
        pl.Series(SECURITY_NUMBER, security_numbers(stretches.height, ties)),
        pl.col("stretch").is_in(their_stretches.implode()).alias(RENAME_DAY_DIFFERS_FROM_RECORD),
    ).drop("stretch").lazy()


def report_wanted_periods_that_fit_no_security_or_several(periods, matches):
    for ticker, wanted_from, wanted_to in periods.join(matches, on=[TICKER, "wanted_from"], how="anti").rows():
        print(f"identify: no security found for {ticker}, wanted from {wanted_from} to {wanted_to}")
    securities_that_fit = matches.group_by(TICKER, "wanted_from", "wanted_to").agg(pl.col(SECURITY_NUMBER).n_unique().alias("securities"))
    for ticker, wanted_from, wanted_to, securities in securities_that_fit.filter(pl.col("securities") > 1).rows():
        print(f"identify: {ticker}, wanted from {wanted_from} to {wanted_to}, fits {securities} securities; all of them are kept")


def stretches_of_wanted_securities(stretches, wanted, first_day, last_day):
    touches_the_window = (pl.col(FIRST_DAY_SEEN) <= last_day) & (pl.col(LAST_DAY_SEEN) >= first_day)
    last_day_if_inside_the_window = pl.when(pl.col(LAST_DAY) <= last_day).then(pl.col(LAST_DAY))
    stretches = stretches.filter(touches_the_window).with_columns(last_day_if_inside_the_window.alias(LAST_DAY)).collect()

    periods = wanted.select(TICKER, pl.col(FIRST_DAY).alias("wanted_from"), pl.col(LAST_DAY).alias("wanted_to")).collect()
    starts_before_the_period_ends = pl.col("wanted_to").is_null() | (pl.col(FIRST_DAY_SEEN) <= pl.col("wanted_to"))
    ends_after_the_period_starts = pl.col(LAST_DAY_SEEN) >= pl.col("wanted_from")
    matches = periods.join(stretches, on=TICKER).filter(starts_before_the_period_ends & ends_after_the_period_starts)
    report_wanted_periods_that_fit_no_security_or_several(periods, matches)
    return stretches.join(matches.select(SECURITY_NUMBER).unique(), on=SECURITY_NUMBER).lazy()


def stretches_with_security_names(stretches, first_day, country):
    first_stretch_of_each_security = stretches.sort(FIRST_DAY_SEEN, TICKER).group_by(SECURITY_NUMBER, maintain_order=True).first()
    first_day_in_the_window = pl.max_horizontal(pl.col(FIRST_DAY_SEEN), pl.lit(first_day))
    name = pl.concat_str(pl.lit(f"{country}:"), pl.col(TICKER), pl.lit("@"), first_day_in_the_window.dt.to_string("%Y-%m-%d"))
    names = first_stretch_of_each_security.select(SECURITY_NUMBER, name.alias(SECURITY))
    return stretches.join(names, on=SECURITY_NUMBER)


def ticker_history_rows(stretches):
    doubts = pl.concat_list(
        pl.when(pl.col(FIRST_DAY).is_not_null() & pl.col(FIRST_DAY_RESTS_ON_SILENCE)).then(pl.lit(FIRST_DAY_RESTS_ON_SILENCE)),
        pl.when(pl.col(LAST_DAY).is_not_null() & pl.col(LAST_DAY_RESTS_ON_SILENCE)).then(pl.lit(LAST_DAY_RESTS_ON_SILENCE)),
        pl.when(pl.col(RENAME_DAY_DIFFERS_FROM_RECORD)).then(pl.lit(RENAME_DAY_DIFFERS_FROM_RECORD)),
    ).list.drop_nulls()
    rows = stretches.with_columns(
        pl.lit(None).alias(FIRST_DAY_KNOWN_AT),
        pl.lit(None).alias(LAST_DAY_KNOWN_AT),
        doubts.alias(DOUBTS),
    )
    return rows.select([pl.col(column).cast(column_type) for column, column_type in TICKER_HISTORY.columns.items()]).sort(TICKER_HISTORY.key)


def securities_table(ticker_history):
    no_doubts = pl.lit([], dtype=SECURITIES.columns[DOUBTS]).alias(DOUBTS)
    return ticker_history.select(SECURITY).unique().with_columns(no_doubts).sort(SECURITIES.key)


def securities_and_ticker_history(traded_days, links, wanted, first_day, last_day, country, sessions_of_silence_that_separate):
    days = traded_days.select(TICKER, DAY).unique().sort(DAY)
    renames = renames_dated_from_the_bars(days, links)
    stretches = ticker_stretches(days, renames, sessions_of_silence_that_separate)
    stretches = stretches_joined_into_securities(stretches, renames)
    stretches = stretches_of_wanted_securities(stretches, wanted, first_day, last_day)
    stretches = stretches_with_security_names(stretches, first_day, country)
    ticker_history = ticker_history_rows(stretches)
    return securities_table(ticker_history), ticker_history

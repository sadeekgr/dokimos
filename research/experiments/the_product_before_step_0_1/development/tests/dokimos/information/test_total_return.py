import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from dokimos.data.declarations import END_OF_THE_DAY_S_HOURS, Dataset, EventsTable, KnownTime, SeriesTable, WhatAHolderGets, dataset_declared_in
from dokimos.data.universes import Universe
from dokimos.information.context import Context, ServedDataset
from dokimos.information.working_copy import WorkingCopy

DATA = Path(__file__).resolve().parents[4] / "archive" / "data"
REFINED_SET = DATA / "refined" / "sp500"
ITS_DECLARATION = Path(__file__).resolve().parents[3] / "configs" / "datasets" / "sp500.json"
MOMENT = pl.Datetime("ns", "UTC")
SESSIONS = {"day": pl.Date, "pre_market_start": MOMENT, "session_start": MOMENT, "session_end": MOMENT, "after_hours_end": MOMENT}
INDEX = "total_return_index"

# A dataset that is no market set: funds, a calendar of days from eight to four, each fund's value of the day,
# published as the day ends, and what its holders were given. Monday the 22nd to Friday the 26th of November 2021, and
# Monday the 29th.
MONDAY, TUESDAY, WEDNESDAY, THURSDAY, FRIDAY, SATURDAY, NEXT_MONDAY, DAY_AFTER_THE_LAST_SESSION = [date(2021, 11, day) for day in (22, 23, 24, 25, 26, 27, 29, 30)]
VALUES = SeriesTable(name="values", subject="fund", time="date", start="opens_at", known_times=(KnownTime(("value",), column="published_at"),), interval="1day", price_at_its_end="value")
PAYOUTS = EventsTable(name="payouts", subject="fund", takes_effect="paid_on", known_at="announced_at", values=("amount",), holder_gets=WhatAHolderGets(cash="amount"))
REGROUPINGS = EventsTable(name="regroupings", subject="fund", takes_effect="on", known_at="announced_at", values=("units_after",), holder_gets=WhatAHolderGets(units_for_each_held="units_after"))
BONUSES = EventsTable(name="bonuses", subject="fund", takes_effect="on", known_at="announced_at", values=("units_added",), holder_gets=WhatAHolderGets(units_added_to_each_held="units_added"))
HANDOUTS = EventsTable(
    name="handouts", subject="fund", takes_effect="handed_on", known_at="announced_at", values=("units",),
    known_later=(KnownTime(("price",), when_empty=END_OF_THE_DAY_S_HOURS, day="priced_on", served_from="price_served_from"),),
    holder_gets=WhatAHolderGets(units_of_another="units", price_of_one_of_them="price"),
)
NOTICES = EventsTable(name="notices", subject="fund", takes_effect="on", known_at="announced_at", values=("text",))
CLOSURES = EventsTable(name="closures", subject="fund", takes_effect="on", known_at="announced_at", values=("text",), holder_gets=WhatAHolderGets(unit_is_given_up=True))
FUNDS = Dataset(name="funds", subjects_table="funds", subjects_column="fund", sessions_table="calendar", series=(VALUES,), events=(PAYOUTS, REGROUPINGS, NOTICES, CLOSURES, BONUSES, HANDOUTS))
EVERY_FUND = ["F1", "F2", "F3", "F4", "F5"]


def at(day, hour, minute=0):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=timezone.utc)


def nanoseconds(moment):
    return pl.Series([moment], dtype=MOMENT).dt.epoch("ns").item()


def funds_in(data_folder):
    folder = data_folder / "refined" / "funds"
    folder.mkdir(parents=True)
    pl.DataFrame({"fund": EVERY_FUND}).write_parquet(folder / "funds.parquet")
    days = [(day, at(day, 8), at(day, 8), at(day, 16), at(day, 16)) for day in (MONDAY, TUESDAY, WEDNESDAY, THURSDAY, FRIDAY, NEXT_MONDAY)]
    pl.DataFrame(days, schema=SESSIONS, orient="row").write_parquet(folder / "calendar.parquet")
    value_of_each_day = {
        "F1": {MONDAY: 100.0, TUESDAY: 110.0, WEDNESDAY: 121.0, THURSDAY: 60.5, FRIDAY: 66.0, NEXT_MONDAY: 66.0},
        "F2": {MONDAY: 50.0, TUESDAY: 50.0, THURSDAY: 45.0, FRIDAY: 45.0, NEXT_MONDAY: 45.0},
        "F3": {MONDAY: 10.0, TUESDAY: 10.0, WEDNESDAY: 10.0, THURSDAY: 10.0, FRIDAY: 10.0, NEXT_MONDAY: 10.0},
        "F4": {MONDAY: 20.0, TUESDAY: 16.0, WEDNESDAY: 16.0, THURSDAY: 16.0, FRIDAY: 18.0, NEXT_MONDAY: 18.0},
        "F5": {MONDAY: 30.0, TUESDAY: 30.0, WEDNESDAY: 33.0, THURSDAY: 33.0, FRIDAY: 33.0, NEXT_MONDAY: 33.0},
    }
    values = [(fund, day, at(day, 8), value, at(day, 16)) for fund, of_each_day in value_of_each_day.items() for day, value in of_each_day.items()]
    pl.DataFrame(values, schema={"fund": pl.String, "date": pl.Date, "opens_at": MOMENT, "value": pl.Float64, "published_at": MOMENT}, orient="row").write_parquet(folder / "values.parquet")
    friday_before = datetime(2021, 11, 19, 9, 0, tzinfo=timezone.utc)
    payouts = [
        ("F1", TUESDAY, at(MONDAY, 10), 1.0),
        ("F1", THURSDAY, None, 3.0),
        ("F2", WEDNESDAY, None, 5.0),
        ("F2", THURSDAY, None, 2.5),
        ("F2", SATURDAY, None, 0.9),
        ("F3", MONDAY, friday_before, 4.0),
        ("F3", WEDNESDAY, at(FRIDAY, 12), 2.0),
        ("F3", DAY_AFTER_THE_LAST_SESSION, at(MONDAY, 10), 9.0),
        ("F5", WEDNESDAY, None, None),
    ]
    pl.DataFrame(payouts, schema={"fund": pl.String, "paid_on": pl.Date, "announced_at": MOMENT, "amount": pl.Float64}, orient="row").write_parquet(folder / "payouts.parquet")
    events = {"fund": pl.String, "on": pl.Date, "announced_at": MOMENT}
    pl.DataFrame([("F1", THURSDAY, None, 2.0), ("F3", THURSDAY, None, 3.0)], schema={**events, "units_after": pl.Float64}, orient="row").write_parquet(folder / "regroupings.parquet")
    pl.DataFrame([("F3", THURSDAY, None, 0.1)], schema={**events, "units_added": pl.Float64}, orient="row").write_parquet(folder / "bonuses.parquet")
    pl.DataFrame([("F2", TUESDAY, None, "a notice gives a holder nothing")], schema={**events, "text": pl.String}, orient="row").write_parquet(folder / "notices.parquet")
    pl.DataFrame([("F2", NEXT_MONDAY, None, "what the end of a unit pays is not put back in yet")], schema={**events, "text": pl.String}, orient="row").write_parquet(folder / "closures.parquet")
    handouts = {"fund": pl.String, "handed_on": pl.Date, "announced_at": MOMENT, "units": pl.Float64, "price": pl.Float64, "priced_on": pl.Date}
    pl.DataFrame([("F4", TUESDAY, at(MONDAY, 10), 0.5, 8.0, THURSDAY)], schema=handouts, orient="row").write_parquet(folder / "handouts.parquet")
    return folder


# 1 at the first bar, then each bar's growth after the other.
def grown_by(*growths):
    index = [1.0]
    for growth in growths:
        index.append(None if growth is None or index[-1] is None else index[-1] * growth)
    return index


def index_of(funds, fund, moment, **asked):
    return Context([funds], moment).total_return_index("1day", subjects=[fund], **asked)[INDEX].to_list()


LONG_AFTER = datetime(2030, 1, 1, tzinfo=timezone.utc)


def test_the_index_is_1_at_the_first_bar_and_then_the_worth_of_that_1_with_all_a_holder_was_given_put_back_in(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        of_every_fund = Context([funds], LONG_AFTER).total_return_index("1day", subjects=EVERY_FUND)
        assert of_every_fund.schema == {"fund": pl.String, "date": pl.Date, INDEX: pl.Float64} and of_every_fund["fund"].unique(maintain_order=True).to_list() == EVERY_FUND
        assert of_every_fund.filter(pl.col("fund") == "F2")["date"].to_list() == [MONDAY, TUESDAY, THURSDAY, FRIDAY, NEXT_MONDAY]
        cash_is_put_back_in, units_times_the_price_and_the_cash_of_one_day = (110.0 + 1.0) / 100.0, (60.5 * 2.0 + 3.0) / 121.0
        assert index_of(funds, "F1", LONG_AFTER) == grown_by(cash_is_put_back_in, 121.0 / 110.0, units_times_the_price_and_the_cash_of_one_day, 66.0 / 60.5, 1.0)
        event_on_a_day_with_no_bar_counts_in_the_next_bar_with_that_bar_s_own, one_on_a_day_with_no_session_too = (45.0 + (5.0 + 2.5)) / 50.0, (45.0 + 0.9) / 45.0
        assert index_of(funds, "F2", LONG_AFTER) == grown_by(1.0, event_on_a_day_with_no_bar_counts_in_the_next_bar_with_that_bar_s_own, 1.0, one_on_a_day_with_no_session_too)
        three_units_for_one_and_a_tenth_more_on_one_day = 10.0 * (3.0 * (1 + 0.1)) / 10.0
        one_on_the_first_bar_s_day_is_not_counted_nor_one_after_the_last_bar = index_of(funds, "F3", LONG_AFTER) == grown_by(1.0, (10.0 + 2.0) / 10.0, three_units_for_one_and_a_tenth_more_on_one_day, 1.0, 1.0)
        assert one_on_the_first_bar_s_day_is_not_counted_nor_one_after_the_last_bar
        what_was_handed_out_counts_at_its_price = (16.0 + 0.5 * 8.0) / 20.0
        assert index_of(funds, "F4", LONG_AFTER) == grown_by(what_was_handed_out_counts_at_its_price, 1.0, 1.0, 18.0 / 16.0, 1.0)
        where_what_was_given_cannot_be_told_it_is_empty_from_that_bar_on = index_of(funds, "F5", LONG_AFTER) == [1.0, 1.0, None, None, None, None]
        assert where_what_was_given_cannot_be_told_it_is_empty_from_that_bar_on
        read_together_each_fund_has_the_index_it_has_alone = of_every_fund[INDEX].to_list() == [value for fund in EVERY_FUND for value in index_of(funds, fund, LONG_AFTER)]
        assert read_together_each_fund_has_the_index_it_has_alone


def test_the_index_holds_only_what_was_known_at_now_and_a_past_bar_s_changes_when_an_event_of_it_becomes_known(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        before_any_value_is_published = Context([funds], nanoseconds(at(MONDAY, 16)) - 1).total_return_index("1day", subjects=EVERY_FUND)
        assert before_any_value_is_published.height == 0 and before_any_value_is_published.schema == {"fund": pl.String, "date": pl.Date, INDEX: pl.Float64}
        assert index_of(funds, "F1", at(MONDAY, 16)) == [1.0]
        bar_counts_once_its_price_is_known = index_of(funds, "F1", nanoseconds(at(TUESDAY, 16)) - 1) == [1.0] and index_of(funds, "F1", at(TUESDAY, 16)) == [1.0, 111.0 / 100.0]
        assert bar_counts_once_its_price_is_known
        with_the_bonus_units = 10.0 * (3.0 * (1 + 0.1)) / 10.0
        payout_not_yet_announced_is_not_counted = index_of(funds, "F3", nanoseconds(at(FRIDAY, 12)) - 1) == grown_by(1.0, 1.0, with_the_bonus_units)
        once_announced_it_changes_the_bar_it_was_paid_in = index_of(funds, "F3", at(FRIDAY, 12)) == grown_by(1.0, (10.0 + 2.0) / 10.0, with_the_bonus_units)
        assert payout_not_yet_announced_is_not_counted and once_announced_it_changes_the_bar_it_was_paid_in
        at_the_end_of_thursday_s_hours = nanoseconds(at(THURSDAY, 16))
        handed_out_and_not_yet_priced = index_of(funds, "F4", at(WEDNESDAY, 16)) == [1.0, None, None] and index_of(funds, "F4", at_the_end_of_thursday_s_hours - 1) == [1.0, None, None]
        priced = Context([funds], at_the_end_of_thursday_s_hours)
        assert handed_out_and_not_yet_priced and priced.total_return_index("1day", subjects=["F4"])[INDEX].to_list() == [1.0, 1.0, 1.0, 1.0]
        assert ("funds", "handouts", "F4", TUESDAY, "price") in priced.served_by_the_fallback and priced.read_one_by_one == []
        event_is_seen_before_its_price = Context([funds], at(MONDAY, 10)).events("handouts", subjects=["F4"]).rows() == [("F4", TUESDAY, 0.5, None)]
        assert event_is_seen_before_its_price and priced.events("handouts", subjects=["F4"]).rows() == [("F4", TUESDAY, 0.5, 8.0)]
        asked_alone_the_price_shows_once_it_is_known = Context([funds], at_the_end_of_thursday_s_hours - 1).events("handouts", values=("price",), subjects=["F4"]).height == 0
        assert asked_alone_the_price_shows_once_it_is_known and priced.events("handouts", values=("price",), subjects=["F4"]).rows() == [("F4", TUESDAY, 8.0)]


def test_the_limits_of_the_index_are_those_of_its_bars_and_what_was_given_before_or_in_the_first_bar_returned_is_not_counted(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        split_and_the_cash_of_thursday = (60.5 * 2.0 + 3.0) / 121.0
        assert index_of(funds, "F1", LONG_AFTER, since=WEDNESDAY) == grown_by(split_and_the_cash_of_thursday, 66.0 / 60.5, 1.0)
        assert index_of(funds, "F1", LONG_AFTER, since=THURSDAY) == grown_by(66.0 / 60.5, 1.0)
        assert index_of(funds, "F1", LONG_AFTER, lookback=3) == grown_by(66.0 / 60.5, 1.0) and index_of(funds, "F1", LONG_AFTER, lookback=1) == [1.0]
        assert index_of(funds, "F1", LONG_AFTER, until=THURSDAY) == grown_by(111.0 / 100.0, 121.0 / 110.0)
        assert index_of(funds, "F1", LONG_AFTER, since=TUESDAY, until=at(THURSDAY, 9)) == grown_by(121.0 / 110.0, split_and_the_cash_of_thursday)
        counted_back_from_now = index_of(funds, "F1", at(FRIDAY, 8), lookback=timedelta(days=2)) == grown_by(split_and_the_cash_of_thursday)
        assert counted_back_from_now and index_of(funds, "F1", at(FRIDAY, 9), lookback=timedelta(days=2)) == [1.0]
        assert index_of(funds, "F1", LONG_AFTER, since=DAY_AFTER_THE_LAST_SESSION) == []
        of_the_universe = Context([funds], LONG_AFTER, universe=Universe(name="two", dataset="funds", subjects=("F4", "F2"))).total_return_index("1day", lookback=2)
        assert of_the_universe.rows() == [("F2", FRIDAY, 1.0), ("F2", NEXT_MONDAY, (45.0 + 0.9) / 45.0), ("F4", FRIDAY, 1.0), ("F4", NEXT_MONDAY, 1.0)]
        context = Context([funds], LONG_AFTER)
        with pytest.raises(ValueError, match="the total return of bars of 1hour: the datasets that can answer are none, and the read names none"):
            context.total_return_index("1hour", subjects=["F1"])
        with pytest.raises(ValueError, match="this Context was given no universe"):
            context.total_return_index("1day")
        with pytest.raises(KeyError, match="F9"):
            context.total_return_index("1day", subjects=["F9"])
        with pytest.raises(ValueError, match="a look-back of -1 goes forward, not back"):
            context.total_return_index("1day", subjects=["F1"], lookback=-1)


def test_a_dataset_of_another_shape_has_its_index_and_bars_that_state_no_price_have_none(tmp_path):
    folder = funds_in(tmp_path)
    tanks = tmp_path / "refined" / "tanks"
    tanks.mkdir()
    pl.DataFrame({"tank": ["T1", "T2"]}).write_parquet(tanks / "tanks.parquet")
    readings = [("T1", at(MONDAY, 9), 4.0), ("T1", at(MONDAY, 10), 5.0), ("T1", at(MONDAY, 11), 2.5), ("T2", at(MONDAY, 9), 8.0), ("T2", at(MONDAY, 10), 8.0)]
    pl.DataFrame(readings, schema={"tank": pl.String, "at": MOMENT, "level": pl.Float64}, orient="row").write_parquet(tanks / "levels.parquet")
    levels = SeriesTable(name="levels", subject="tank", time="at", start="at", known_times=(KnownTime(("level",), column="at", step=timedelta(hours=1)),), interval="1hour", price_at_its_end="level")
    with_no_sessions_and_no_events = Dataset(name="tanks", subjects_table="tanks", subjects_column="tank", series=(levels,))
    unpriced = SeriesTable(name="values", subject="fund", time="date", start="opens_at", known_times=VALUES.known_times, interval="1day")
    with WorkingCopy(tmp_path) as working_copy:
        funds, served_tanks = ServedDataset(FUNDS, folder, working_copy), ServedDataset(with_no_sessions_and_no_events, tanks, working_copy)
        together = Context([funds, served_tanks], at(MONDAY, 11))
        level_of_eleven_is_not_known_before_noon = together.total_return_index("1hour", subjects=["T1", "T2"]).rows()
        assert level_of_eleven_is_not_known_before_noon == [("T1", at(MONDAY, 9), 1.0), ("T1", at(MONDAY, 10), 5.0 / 4.0), ("T2", at(MONDAY, 9), 1.0), ("T2", at(MONDAY, 10), 1.0)]
        assert Context([funds, served_tanks], at(MONDAY, 12)).total_return_index("1hour", subjects=["T1"], dataset="tanks")[INDEX].to_list() == [1.0, 5.0 / 4.0, 5.0 / 4.0 * (2.5 / 5.0)]
        assert Context([funds, served_tanks], LONG_AFTER).total_return_index("1day", subjects=["F2"], lookback=2)[INDEX].to_list() == [1.0, (45.0 + 0.9) / 45.0]
        with pytest.raises(ValueError, match="the total return of bars of 1hour: the datasets that can answer are tanks, and the read names funds"):
            together.total_return_index("1hour", subjects=["T1"], dataset="funds")
        stating_no_price = ServedDataset(Dataset(name="funds", subjects_table="funds", subjects_column="fund", sessions_table="calendar", series=(unpriced,)), folder, working_copy)
        assert Context([stating_no_price], LONG_AFTER).bars("1day", values=("value",), subjects=["F1"], lookback=1)["value"].to_list() == [66.0]
        with pytest.raises(ValueError, match="the total return of bars of 1day: the datasets that can answer are none, and the read names none"):
            Context([stating_no_price], LONG_AFTER).total_return_index("1day", subjects=["F1"])


def in_new_york(*moment):
    return datetime(*moment, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)


IBM, LENNAR, NVIDIA, COLGATE, FUND = "US:IBM@2021-01-04", "US:LEN@2021-01-04", "US:NVDA@2021-01-04", "US:CL@2021-01-04", "US:SPY@2021-01-04"


@pytest.fixture(scope="module")
def real_set():
    if not (REFINED_SET / "sessions.parquet").exists():
        pytest.skip(f"the refined set is not on this machine: {REFINED_SET}")
    with WorkingCopy(DATA) as working_copy:
        yield ServedDataset(dataset_declared_in(ITS_DECLARATION), REFINED_SET, working_copy)


# What the holders of each security were given on each day, as known at now, by a plain Polars query on the set's
# Parquet files: the shares one share became, and the money. An event is known from its known time, or from the
# pre-market start of the first session on or after its ex-date; a spin-off's price from the end of the hours of the
# day the price is of.
def what_was_given_by_a_plain_polars_query(set_folder, now):
    sessions = pl.read_parquet(set_folder / "sessions.parquet").sort("day")
    starts = sessions.select(pl.col("day").alias("session_day"), "pre_market_start")
    end_of_each_day_s_hours = sessions.select(pl.col("day").alias("received_price_day"), pl.col("after_hours_end").dt.epoch("ns").alias("price_known_from"))
    given = []
    for name in ("splits", "stock_dividends", "cash_dividends", "spin_offs"):
        events = pl.read_parquet(set_folder / f"{name}.parquet").sort("ex_date", maintain_order=True).join_asof(starts, left_on="ex_date", right_on="session_day", strategy="forward")
        known = events.filter(pl.coalesce("known_at", "pre_market_start").dt.epoch("ns") <= now)
        if name == "splits":
            shares, money = pl.col("new_shares_per_old_share"), pl.lit(0.0)
        elif name == "stock_dividends":
            shares, money = 1 + pl.col("shares_paid_per_share_held"), pl.lit(0.0)
        elif name == "cash_dividends":
            shares, money = pl.lit(1.0), pl.col("cash_per_share")
        else:
            known = known.join(end_of_each_day_s_hours, on="received_price_day", how="left")
            price_once_known = pl.when(pl.col("price_known_from") <= now).then(pl.col("received_price"))
            shares, money = pl.lit(1.0), pl.col("received_shares_per_share_held") * price_once_known
        given.append(known.select("security", "ex_date", shares.alias("shares"), money.alias("money")))
    return pl.concat(given)


# The reference: the daily bars whose close is known at now, within the read's limits; each event counted in the
# security's first bar on or after its ex-date; and the index worked out bar by bar in plain Python.
def index_by_a_plain_polars_query(set_folder, securities, now, lookback=None, since=None, until=None):
    end_of_each_day_s_hours = pl.read_parquet(set_folder / "sessions.parquet").select("day", pl.col("after_hours_end").dt.epoch("ns").alias("hours_end"))
    bars = pl.read_parquet(sorted((set_folder / "bars_1day").glob("*.parquet")), columns=["security", "day", "start", "close", "close_known_at"]).filter(pl.col("security").is_in(securities))
    bars = bars.join(end_of_each_day_s_hours, on="day", how="left").with_columns(pl.col("start").dt.epoch("ns").alias("starts_at"))
    known = bars.filter(pl.coalesce(pl.col("close_known_at").dt.epoch("ns"), "hours_end") <= now)
    if until is not None:
        known = known.filter(pl.col("starts_at") < until)
    if since is not None:
        known = known.filter(pl.col("starts_at") >= since)
    if isinstance(lookback, timedelta):
        known = known.filter(pl.col("starts_at") >= min(now, until or now) - lookback // timedelta(microseconds=1) * 1000)
    in_order = known.sort("security", "day")
    read = in_order.group_by("security", maintain_order=True).tail(lookback if isinstance(lookback, int) else in_order.height).select("security", "day", "close")
    days = read.select("security", pl.col("day").alias("counted_on"), "day").sort("day")
    given = what_was_given_by_a_plain_polars_query(set_folder, now).filter(pl.col("security").is_in(securities)).sort("ex_date")
    counted = given.join_asof(days, left_on="ex_date", right_on="day", by="security", strategy="forward", check_sortedness=False).filter(pl.col("counted_on").is_not_null())
    given_on_each_day = {}
    for security, day, shares, money in counted.select("security", "counted_on", "shares", "money").rows():
        given_on_each_day.setdefault((security, day), []).append((shares, money))
    index, security_before, close_before, so_far = [], None, None, None
    for security, day, close in read.rows():
        if security != security_before:
            so_far = 1.0
        elif so_far is not None:
            shares, money = 1.0, 0.0
            for shares_of_one, money_of_one in given_on_each_day.get((security, day), []):
                shares = None if shares is None or shares_of_one is None else shares * shares_of_one
                money = None if money is None or money_of_one is None else money + money_of_one
            so_far = None if shares is None or money is None else so_far * ((close * shares + money) / close_before)
        index.append(so_far)
        security_before, close_before = security, close
    return read.select("security", "day").with_columns(pl.Series(INDEX, index, dtype=pl.Float64))


def two_agree(of_the_context, by_polars):
    same_rows = of_the_context.select("security", "day").equals(by_polars.select("security", "day"))
    empty_in_the_same_places = of_the_context[INDEX].is_null().equals(by_polars[INDEX].is_null())
    furthest_apart = ((of_the_context[INDEX] - by_polars[INDEX]).abs() / by_polars[INDEX]).max() or 0.0
    return same_rows and empty_in_the_same_places and furthest_apart < 1e-12


def test_on_the_real_set_the_index_is_the_one_a_plain_polars_query_and_plain_arithmetic_give(real_set):
    chance, every_security = random.Random(20261125), real_set.name_of_each_code
    spin_offs = pl.read_parquet(REFINED_SET / "spin_offs.parquet")
    those_that_handed_something_out = spin_offs["security"].unique().sort().to_list()
    at_the_end = Context([real_set], in_new_york(2027, 6, 1, 12, 0))
    of_every_security = at_the_end.total_return_index("1day", subjects=every_security)
    assert of_every_security.height == 761744 and of_every_security.schema == {"security": pl.String, "day": pl.Date, INDEX: pl.Float64}
    assert two_agree(of_every_security, index_by_a_plain_polars_query(REFINED_SET, every_security, at_the_end.now))
    every_spin_off_is_priced_by_then = of_every_security[INDEX].null_count() == 0
    assert every_spin_off_is_priced_by_then and at_the_end.read_one_by_one == []
    one_nanosecond, one_day = 1, 86_400_000_000_000
    moments_a_price_is_served_from = [real_set.sessions.filter(pl.col("day") == day)["after_hours_end"].dt.epoch("ns").item() for day in spin_offs["received_price_day"].to_list()]
    for case in range(120):
        now = real_set.pre_market_starts[chance.randrange(len(real_set.pre_market_starts))] + chance.choice([-one_nanosecond, 0, chance.randrange(one_day)])
        securities = chance.choice([chance.sample(every_security, 40), those_that_handed_something_out])
        if case % 3 == 0:
            now, securities = chance.choice(moments_a_price_is_served_from) - chance.choice([one_nanosecond, 0]), those_that_handed_something_out
        lookback = chance.choice([None, None, 1, 2, 30, 253, timedelta(days=30), timedelta(days=400)])
        since = chance.choice([None, None, now - chance.randrange(400) * one_day])
        until = chance.choice([None, None, None, now - chance.randrange(100) * one_day])
        of_the_context = Context([real_set], now).total_return_index("1day", subjects=securities, lookback=lookback, since=since, until=until)
        assert two_agree(of_the_context, index_by_a_plain_polars_query(REFINED_SET, securities, now, lookback, since, until)), (case, now, lookback, since, until)


def test_on_the_real_set_a_spin_off_counts_once_its_price_is_known_a_split_leaves_no_jump_and_a_dividend_declared_before_its_day_counts_in_it(real_set):
    since_two_days_before = dict(subjects=[IBM], since=date(2021, 11, 2))
    as_its_close_is_known = Context([real_set], in_new_york(2021, 11, 4, 16, 30))
    assert as_its_close_is_known.bars("1day", values=("close",), **since_two_days_before)["close"].to_list() == [126.18, 127.13, 120.85]
    shares_of_kyndryl_are_not_yet_priced = as_its_close_is_known.total_return_index("1day", **since_two_days_before)[INDEX].to_list() == [1.0, 127.13 / 126.18, None]
    assert shares_of_kyndryl_are_not_yet_priced
    assert Context([real_set], in_new_york(2021, 11, 4, 19, 59)).total_return_index("1day", **since_two_days_before)[INDEX].to_list()[2] is None
    as_that_day_s_hours_end = Context([real_set], in_new_york(2021, 11, 4, 20, 0))
    fifth_of_a_kyndryl_share_at_its_open = (120.85 + 0.2 * 28.41) / 127.13
    assert as_that_day_s_hours_end.total_return_index("1day", **since_two_days_before)[INDEX].to_list() == [1.0, 127.13 / 126.18, 127.13 / 126.18 * fifth_of_a_kyndryl_share_at_its_open]
    assert ("sp500", "spin_offs", IBM, date(2021, 11, 4), "received_price") in as_that_day_s_hours_end.served_by_the_fallback
    without_the_spin_off_the_day_is_a_false_loss_of_one_in_twenty = 120.85 / 127.13 < 0.951 and fifth_of_a_kyndryl_share_at_its_open > 0.995
    assert without_the_spin_off_the_day_is_a_false_loss_of_one_in_twenty

    millrose_first_trades_on_the_7th_of_february = dict(subjects=[LENNAR], since=date(2025, 1, 17), until=date(2025, 2, 8))
    not_yet_priced = Context([real_set], in_new_york(2025, 2, 7, 19, 59)).total_return_index("1day", **millrose_first_trades_on_the_7th_of_february)[INDEX].to_list()
    priced = Context([real_set], in_new_york(2025, 2, 7, 20, 0)).total_return_index("1day", **millrose_first_trades_on_the_7th_of_february)[INDEX].to_list()
    assert len(priced) == 15 and not_yet_priced == [1.0] + [None] * 14 and None not in priced

    split_of_ten_for_one = Context([real_set], in_new_york(2024, 6, 10, 17, 0))
    closes = split_of_ten_for_one.bars("1day", values=("close",), subjects=[NVIDIA], lookback=2)["close"].to_list()
    assert closes[1] < closes[0] / 9 and split_of_ten_for_one.total_return_index("1day", subjects=[NVIDIA], lookback=2)[INDEX].to_list() == [1.0, closes[1] * 10.0 / closes[0]]

    dividend = pl.read_parquet(REFINED_SET / "cash_dividends.parquet").filter((pl.col("security") == COLGATE) & (pl.col("ex_date") == date(2024, 4, 19)))
    cash, declared = dividend["cash_per_share"].item(), dividend["known_at"].dt.epoch("ns").item()
    its_day_and_the_one_before = dict(subjects=[COLGATE], since=date(2024, 4, 18), until=date(2024, 4, 20))
    as_its_day_ends = Context([real_set], in_new_york(2024, 4, 19, 20, 0))
    close_before, close_of_its_day = as_its_day_ends.bars("1day", values=("close",), **its_day_and_the_one_before)["close"].to_list()
    declared_five_weeks_before_its_ex_date = declared == nanoseconds(in_new_york(2024, 3, 15, 0, 0))
    assert declared_five_weeks_before_its_ex_date and as_its_day_ends.total_return_index("1day", **its_day_and_the_one_before)[INDEX].to_list() == [1.0, (close_of_its_day + cash) / close_before]


def test_on_the_real_minute_bars_a_dividend_is_put_back_in_at_the_first_bar_of_its_ex_date(real_set):
    from_the_evening_before, into_the_morning = in_new_york(2021, 3, 18, 19, 0), in_new_york(2021, 3, 19, 4, 30)
    index = Context([real_set], in_new_york(2021, 3, 19, 12, 0)).total_return_index("1min", subjects=[FUND], since=from_the_evening_before, until=into_the_morning)
    minutes = pl.read_parquet(REFINED_SET / "bars_1min" / "month=2021-03.parquet", columns=["security", "start", "close"])
    of_the_fund = minutes.filter((pl.col("security") == FUND) & (pl.col("start") >= from_the_evening_before) & (pl.col("start") < into_the_morning)).sort("start")
    dividend = pl.read_parquet(REFINED_SET / "cash_dividends.parquet").filter((pl.col("security") == FUND) & (pl.col("ex_date") == date(2021, 3, 19)))["cash_per_share"].item()
    as_pre_market_starts = in_new_york(2021, 3, 19, 4, 0)
    first_bar_of_the_ex_date = of_the_fund.filter(pl.col("start") >= as_pre_market_starts)["start"][0]
    by_hand, close_before = [1.0], of_the_fund["close"][0]
    for start, close in of_the_fund.select("start", "close").rows()[1:]:
        put_back_in = dividend if start == first_bar_of_the_ex_date else 0.0
        by_hand.append(by_hand[-1] * ((close * 1.0 + put_back_in) / close_before))
        close_before = close
    assert index.columns == ["security", "start", "total_return_index"] and index["start"].to_list() == of_the_fund["start"].to_list() and index.height > 40
    assert index["total_return_index"].to_list() == by_hand and dividend > 1.2
    bars_on_each_side = (of_the_fund["start"] < as_pre_market_starts).sum(), (of_the_fund["start"] >= as_pre_market_starts).sum()
    assert min(bars_on_each_side) > 5


# The reference for the minute bars of one month: the bars known at now, a minute after each starts, within the read's
# limits; each event counted in the security's first bar that starts at or after the pre-market start of the first
# session on or after its ex-date; and the index worked out bar by bar in plain Python.
def minute_index_by_a_plain_polars_query(set_folder, month, securities, now, lookback, since, until):
    one_minute = 60_000_000_000
    starts = pl.read_parquet(set_folder / "sessions.parquet").sort("day").select(pl.col("day").alias("session_day"), pl.col("pre_market_start").dt.epoch("ns").alias("takes_effect_from"))
    bars = pl.read_parquet(set_folder / "bars_1min" / f"month={month}.parquet", columns=["security", "start", "close"]).filter(pl.col("security").is_in(securities))
    known = bars.with_columns(pl.col("start").dt.epoch("ns").alias("starts_at")).filter((pl.col("starts_at") + one_minute <= now) & (pl.col("starts_at") >= since))
    if until is not None:
        known = known.filter(pl.col("starts_at") < until)
    if isinstance(lookback, timedelta):
        known = known.filter(pl.col("starts_at") >= min(now, until or now) - lookback // timedelta(microseconds=1) * 1000)
    in_order = known.sort("security", "start")
    read = in_order.group_by("security", maintain_order=True).tail(lookback if isinstance(lookback, int) else in_order.height)
    given = what_was_given_by_a_plain_polars_query(set_folder, now).filter(pl.col("security").is_in(securities)).sort("ex_date").join_asof(starts, left_on="ex_date", right_on="session_day", strategy="forward")
    bars_to_count_in = read.select("security", pl.col("starts_at").alias("counted_in"), "starts_at").sort("starts_at")
    counted = given.sort("takes_effect_from").join_asof(bars_to_count_in, left_on="takes_effect_from", right_on="starts_at", by="security", strategy="forward", check_sortedness=False)
    given_in_each_bar = {}
    for security, bar, shares, money in counted.filter(pl.col("counted_in").is_not_null()).select("security", "counted_in", "shares", "money").rows():
        given_in_each_bar.setdefault((security, bar), []).append((shares, money))
    index, security_before, close_before, so_far = [], None, None, None
    for security, bar, close in read.select("security", "starts_at", "close").rows():
        if security != security_before:
            so_far = 1.0
        elif so_far is not None:
            shares, money = 1.0, 0.0
            for shares_of_one, money_of_one in given_in_each_bar.get((security, bar), []):
                shares = None if shares is None or shares_of_one is None else shares * shares_of_one
                money = None if money is None or money_of_one is None else money + money_of_one
            so_far = None if shares is None or money is None else so_far * ((close * shares + money) / close_before)
        index.append(so_far)
        security_before, close_before = security, close
    return read.select("security", "start").with_columns(pl.Series(INDEX, index, dtype=pl.Float64))


def test_on_the_real_minute_bars_of_a_month_the_index_is_the_one_a_plain_polars_query_and_plain_arithmetic_give(real_set):
    chance = random.Random(20261126)
    split_and_dividends_in_march_2021 = ["US:AAP@2021-01-04", "US:ADP@2021-01-04", "US:AEE@2021-01-04", "US:APH@2021-01-04", "US:AVGO@2021-01-04", "US:BBY@2021-01-04", "US:BDX@2021-01-04", FUND]
    splits = pl.read_parquet(REFINED_SET / "splits.parquet").filter(pl.col("ex_date").is_between(date(2021, 3, 1), date(2021, 3, 31)))
    assert splits.select("security", "ex_date", "new_shares_per_old_share").rows() == [("US:APH@2021-01-04", date(2021, 3, 5), 2.0)]
    as_march_starts, as_it_ends = nanoseconds(in_new_york(2021, 3, 1, 4, 0)), nanoseconds(in_new_york(2021, 4, 1, 0, 0))
    one_minute, one_hour = 60_000_000_000, 3_600_000_000_000
    furthest_apart, rows_compared, with_something_given = 0.0, 0, 0
    for case in range(60):
        to_the_minute = as_march_starts + chance.randrange((as_it_ends - as_march_starts) // one_minute) * one_minute
        now = to_the_minute + chance.choice([-1, 0, 0, chance.randrange(one_minute)])
        securities = chance.choice([split_and_dividends_in_march_2021, chance.sample(split_and_dividends_in_march_2021, 3), ["US:APH@2021-01-04"]])
        since = chance.choice([as_march_starts, as_march_starts, now - chance.randrange(1, 200) * one_hour])
        since = max(since, as_march_starts)
        until = chance.choice([None, None, None, now - chance.randrange(1, 30) * one_hour])
        lookback = chance.choice([None, None, 1, 5, 400, 3000, timedelta(hours=7), timedelta(days=4)])
        of_the_context = Context([real_set], now).total_return_index("1min", subjects=securities, lookback=lookback, since=since, until=until)
        by_polars = minute_index_by_a_plain_polars_query(REFINED_SET, "2021-03", securities, now, lookback, since, until)
        assert of_the_context.select("security", "start").equals(by_polars.select("security", "start")), (case, now, lookback, since, until)
        assert of_the_context[INDEX].is_null().equals(by_polars[INDEX].is_null()), (case, now, lookback, since, until)
        apart = ((of_the_context[INDEX] - by_polars[INDEX]).abs() / by_polars[INDEX]).max() or 0.0
        furthest_apart, rows_compared = max(furthest_apart, apart), rows_compared + by_polars.height
        closes = pl.read_parquet(REFINED_SET / "bars_1min" / "month=2021-03.parquet", columns=["security", "start", "close"]).join(by_polars, on=["security", "start"])
        bare = closes.with_columns((pl.col("close") / pl.col("close").first().over("security")).alias("bare"))
        with_something_given += 1 if bare.filter(((pl.col(INDEX) / pl.col("bare")) - 1).abs() > 1e-9).height > 0 else 0
    assert furthest_apart < 1e-12 and rows_compared > 200_000 and with_something_given > 10
    only_march_is_copied = sorted(path.name for path in (real_set.working_copy.folder / real_set.declared_as / "refined" / "sp500" / "bars_1min").iterdir()) == ["month=2021-03.arrow"]
    assert only_march_is_copied


def test_on_the_real_set_the_fund_s_index_is_its_closes_with_each_dividend_put_back_in_on_its_ex_date(real_set):
    at_the_end = Context([real_set], in_new_york(2027, 6, 1, 12, 0))
    index = at_the_end.total_return_index("1day", subjects=[FUND])
    closes = at_the_end.bars("1day", values=("close",), subjects=[FUND])
    dividends = at_the_end.events("cash_dividends", values=("cash_per_share",), subjects=[FUND])
    cash_of_each_ex_date = dict(dividends.select("ex_date", "cash_per_share").rows())
    assert index.height == 1316 and len(cash_of_each_ex_date) == 21 and index["day"].equals(closes["day"])
    by_hand, close_before = [1.0], closes["close"][0]
    for day, close in closes.select("day", "close").rows()[1:]:
        by_hand.append(by_hand[-1] * ((close * 1.0 + cash_of_each_ex_date.get(day, 0.0)) / close_before))
        close_before = close
    assert index[INDEX].to_list() == by_hand
    over_the_set_s_five_years_and_a_quarter = index[INDEX][-1]
    assert 1.894 < over_the_set_s_five_years_and_a_quarter < 1.896 and closes["close"][-1] / closes["close"][0] < 1.78

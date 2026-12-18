import bisect
import dataclasses
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from dokimos.broker.profiles import BrokerProfile, broker_profile_declared_in
from dokimos.data.declarations import END_OF_THE_DAY_S_HOURS, Dataset, EventsTable, KnownTime, SeriesTable, StaysTable, WhatAHolderGets, dataset_declared_in
from dokimos.data.universes import Universe
from dokimos.engine.run import CashRate, Order, Decided, DecidedInTheRun, account_replayed, rate_a_bill_at_a_discount_earns
from dokimos.information.context import Context, ServedDataset
from dokimos.information.working_copy import WorkingCopy

DATA = Path(__file__).resolve().parents[4] / "archive" / "data"
REFINED_SET = DATA / "refined" / "sp500"
CONFIGS = Path(__file__).resolve().parents[3] / "configs"
MOMENT = pl.Datetime("ns", "UTC")
WHAT_A_FILL_WAS = ("moment", "security", "units", "price", "decided_at", "received_at")
SESSIONS = {"day": pl.Date, "pre_market_start": MOMENT, "session_start": MOMENT, "session_end": MOMENT, "after_hours_end": MOMENT}
DECISIONS = {"moment": MOMENT, "security": pl.String, "share": pl.Float64}

# A dataset that is no market set: funds, a calendar of days from eight to four with an hour before and after, each
# fund's first and last value of the day, the last published five minutes after the day ends, one fund's values by the
# hour, and what holders were given. Monday the 22nd to Wednesday the 24th of November 2021.
MONDAY, TUESDAY, WEDNESDAY = [date(2021, 11, day) for day in (22, 23, 24)]
ONE_MINUTE, ONE_HOUR = timedelta(minutes=1), timedelta(hours=1)
DAYS = SeriesTable(
    name="days", subject="fund", time="date", start="opens_at", interval="1day", price_at_its_start="first", price_at_its_end="last", end="closes_at",
    known_times=(KnownTime(("first",), column="opens_at", step=ONE_MINUTE), KnownTime(("last",), column="published_at")),
)
HOURS = SeriesTable(
    name="hours", subject="fund", time="at", start="at", interval="1hour", price_at_its_start="first", price_at_its_end="last", length=ONE_HOUR,
    known_times=(KnownTime(("first", "last"), column="at", step=ONE_HOUR),),
)
PAYOUTS = EventsTable(name="payouts", subject="fund", takes_effect="paid_on", known_at="announced_at", values=("amount",), holder_gets=WhatAHolderGets(cash="amount"))
REGROUPINGS = EventsTable(name="regroupings", subject="fund", takes_effect="on", known_at="announced_at", values=("units_after",), holder_gets=WhatAHolderGets(units_for_each_held="units_after"))
HANDOUTS = EventsTable(
    name="handouts", subject="fund", takes_effect="handed_on", known_at="announced_at", values=("units",),
    known_later=(KnownTime(("price",), when_empty=END_OF_THE_DAY_S_HOURS, day="priced_on", served_from="price_served_from"),),
    holder_gets=WhatAHolderGets(units_of_another="units", price_of_one_of_them="price"),
)
CLOSURES = EventsTable(name="closures", subject="fund", takes_effect="closed_on", known_at="announced_at", values=("why",), holder_gets=WhatAHolderGets(unit_is_given_up=True))
FUNDS = Dataset(name="funds", subjects_table="funds", subjects_column="fund", sessions_table="calendar", series=(DAYS, HOURS), events=(PAYOUTS, REGROUPINGS, HANDOUTS, CLOSURES))
ANY_FRACTION_OF_A_UNIT = BrokerProfile(name="any_fraction", fills_in={"regular": ["market"]}, ways={"units": "fractional"})


def at(day, hour, minute=0):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=timezone.utc)


def decided(*decisions):
    return pl.DataFrame(list(decisions), schema=DECISIONS, orient="row")


def funds_in(data_folder):
    folder = data_folder / "refined" / "funds"
    folder.mkdir(parents=True)
    pl.DataFrame({"fund": ["F1", "F2", "F3", "F4", "F5", "F6"]}).write_parquet(folder / "funds.parquet")
    days = [(day, at(day, 7), at(day, 8), at(day, 16), at(day, 17)) for day in (MONDAY, TUESDAY, WEDNESDAY)]
    pl.DataFrame(days, schema=SESSIONS, orient="row").write_parquet(folder / "calendar.parquet")
    first_and_last_of_each_day = {
        "F1": {MONDAY: (100.0, 110.0), TUESDAY: (120.0, 121.0), WEDNESDAY: (60.0, 66.0)},
        "F2": {MONDAY: (50.0, 50.0), TUESDAY: (40.0, 44.0), WEDNESDAY: (44.0, 55.0)},
        "F3": {MONDAY: (10.0, 10.0), WEDNESDAY: (12.0, 12.0)},
        "F4": {MONDAY: (20.0, 20.0), TUESDAY: (20.0, 20.0), WEDNESDAY: (20.0, 20.0)},
        "F5": {MONDAY: (5.0, 5.0), TUESDAY: (5.0, 4.0)},
        "F6": {MONDAY: (30.0, 30.0), TUESDAY: (30.0, 30.0)},
    }
    values = [(fund, day, at(day, 8), at(day, 16), first, last, at(day, 16, 5)) for fund, of_each_day in first_and_last_of_each_day.items() for day, (first, last) in of_each_day.items()]
    columns = {"fund": pl.String, "date": pl.Date, "opens_at": MOMENT, "closes_at": MOMENT, "first": pl.Float64, "last": pl.Float64, "published_at": MOMENT}
    pl.DataFrame(values, schema=columns, orient="row").write_parquet(folder / "days.parquet")
    by_the_hour = [("F1", at(MONDAY, 7), 98.0, 99.0), ("F1", at(MONDAY, 8), 100.0, 103.0), ("F1", at(MONDAY, 15), 109.0, 110.5), ("F1", at(MONDAY, 16), 110.0, 111.0), ("F1", at(TUESDAY, 8), 120.0, 122.0)]
    pl.DataFrame(by_the_hour, schema={"fund": pl.String, "at": MOMENT, "first": pl.Float64, "last": pl.Float64}, orient="row").write_parquet(folder / "hours.parquet")
    payouts = [("F1", TUESDAY, None, 2.0), ("F4", TUESDAY, None, None)]
    pl.DataFrame(payouts, schema={"fund": pl.String, "paid_on": pl.Date, "announced_at": MOMENT, "amount": pl.Float64}, orient="row").write_parquet(folder / "payouts.parquet")
    announced_after_it_took_effect = [("F1", WEDNESDAY, at(WEDNESDAY, 12), 2.0), ("F6", TUESDAY, None, None)]
    pl.DataFrame(announced_after_it_took_effect, schema={"fund": pl.String, "on": pl.Date, "announced_at": MOMENT, "units_after": pl.Float64}, orient="row").write_parquet(folder / "regroupings.parquet")
    handouts = {"fund": pl.String, "handed_on": pl.Date, "announced_at": MOMENT, "units": pl.Float64, "price": pl.Float64, "priced_on": pl.Date}
    on_a_day_after_the_last_session = ("F1", date(2021, 11, 25), at(MONDAY, 9), 1.0, 1.0, None)
    priced_on_a_day_with_no_session = ("F3", WEDNESDAY, None, 0.5, 6.0, date(2021, 11, 27))
    handed_out = [("F2", WEDNESDAY, None, 0.5, 8.0, WEDNESDAY), on_a_day_after_the_last_session, priced_on_a_day_with_no_session]
    pl.DataFrame(handed_out, schema=handouts, orient="row").write_parquet(folder / "handouts.parquet")
    closed = [("F5", WEDNESDAY, None, "wound up")]
    pl.DataFrame(closed, schema={"fund": pl.String, "closed_on": pl.Date, "announced_at": MOMENT, "why": pl.String}, orient="row").write_parquet(folder / "closures.parquet")
    return folder


def test_an_account_is_replayed_over_a_dataset_s_bars_with_what_its_events_give_and_valued_at_each_official_close(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        held = account_replayed(funds, decided((at(MONDAY, 8), "F1", 1.0)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        assert held.fills.select(WHAT_A_FILL_WAS).rows() == [(at(MONDAY, 8), "F1", 10.0, 100.0, at(MONDAY, 8), at(MONDAY, 8))]
        assert held.fills.schema == {
            "moment": MOMENT, "security": pl.String, "units": pl.Float64, "price": pl.Float64, "decided_at": MOMENT, "received_at": MOMENT,
            "kind": pl.String, "fee": pl.Float64, "price_shown": pl.Float64, "in_its_bar": pl.String, "order": pl.String,
        }
        share_wanted_is_a_market_order_with_no_name = held.fills.select("kind", "fee", "price_shown", "order").rows() == [("market", 0.0, 100.0, None)]
        assert share_wanted_is_a_market_order_with_no_name and held.cases_that_cannot_be_told.height == 0
        payout_and_two_units_for_one_whether_or_not_anybody_knew = [(at(MONDAY, 16), 0.0, 1100.0), (at(TUESDAY, 16), 20.0, 20.0 + 10.0 * 121.0), (at(WEDNESDAY, 16), 20.0, 20.0 + 20.0 * 66.0)]
        assert held.at_each_close.rows() == payout_and_two_units_for_one_whether_or_not_anybody_knew
        assert held.at_each_close.schema == {"moment": MOMENT, "cash": pl.Float64, "worth": pl.Float64}
        assert held.units_held.rows() == [(at(MONDAY, 16), "F1", 10.0), (at(TUESDAY, 16), "F1", 10.0), (at(WEDNESDAY, 16), "F1", 20.0)]
        assert held.units_held.schema == {"moment": MOMENT, "security": pl.String, "units": pl.Float64}
        assert held.orders_that_traded_nothing.height == 0 and held.orders_that_traded_nothing.schema == {"decided_at": MOMENT, "security": pl.String}

        everything_in_it_each_day = decided(*[(at(day, 8, 1), "F1", 1.0) for day in (MONDAY, TUESDAY, WEDNESDAY)])
        put_back_in = account_replayed(funds, everything_in_it_each_day, ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        bought_at_the_first_close, payout_buys_at_the_close_of_its_day = 1000.0 / 110.0, (1000.0 / 110.0 * 2.0) / 121.0
        assert put_back_in.fills.select("moment", "units", "price").rows() == [(at(MONDAY, 16), bought_at_the_first_close, 110.0), (at(TUESDAY, 16), payout_buys_at_the_close_of_its_day, 121.0)]
        held_on_tuesday = bought_at_the_first_close + payout_buys_at_the_close_of_its_day
        assert put_back_in.at_each_close.rows() == [(at(MONDAY, 16), 0.0, bought_at_the_first_close * 110.0), (at(TUESDAY, 16), 0.0, held_on_tuesday * 121.0), (at(WEDNESDAY, 16), 0.0, held_on_tuesday * 2.0 * 66.0)]
        with_nothing_to_spend_no_order_is_made = put_back_in.orders_that_traded_nothing.height == 0
        assert with_nothing_to_spend_no_order_is_made

        from_tuesday = account_replayed(funds, decided((at(TUESDAY, 8), "F1", 1.0)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        it_is_valued_from_its_first_decision_on = from_tuesday.at_each_close["moment"].to_list() == [at(TUESDAY, 16), at(WEDNESDAY, 16)]
        assert it_is_valued_from_its_first_decision_on and from_tuesday.at_each_close["cash"].to_list() == [0.0, 0.0]
        until_tuesday = account_replayed(funds, decided((at(MONDAY, 8), "F1", 1.0), (at(MONDAY, 16, 5), "F1", 0.0)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day", until=at(TUESDAY, 8))
        no_bar_after_its_end_is_read = until_tuesday.orders_that_traded_nothing.rows() == [(at(MONDAY, 16, 5), "F1")]
        payout_whose_day_starts_before_the_end_is_paid_and_shown_in_a_last_row = until_tuesday.at_each_close.rows() == [(at(MONDAY, 16), 0.0, 1100.0), (at(TUESDAY, 7), 20.0, 20.0 + 1100.0)]
        assert no_bar_after_its_end_is_read and payout_whose_day_starts_before_the_end_is_paid_and_shown_in_a_last_row


def test_at_one_instant_sales_fill_before_purchases_and_a_holding_is_sized_at_its_last_official_price_known(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        as_monday_s_last_values_are_published = at(MONDAY, 16, 5)
        out_of_one_and_into_the_other = decided((at(MONDAY, 8), "F2", 1.0), (as_monday_s_last_values_are_published, "F1", 1.0), (as_monday_s_last_values_are_published, "F2", 0.0))
        switched = account_replayed(funds, out_of_one_and_into_the_other, ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        sale_pays_for_the_purchase_which_spends_what_it_brought = [
            (at(MONDAY, 8), "F2", 20.0, 50.0, at(MONDAY, 8), at(MONDAY, 8)),
            (at(TUESDAY, 8), "F2", -20.0, 40.0, as_monday_s_last_values_are_published, as_monday_s_last_values_are_published),
            (at(TUESDAY, 8), "F1", 800.0 / 120.0, 120.0, as_monday_s_last_values_are_published, as_monday_s_last_values_are_published),
        ]
        assert switched.fills.select(WHAT_A_FILL_WAS).rows() == sale_pays_for_the_purchase_which_spends_what_it_brought
        assert switched.at_each_close.rows() == [(at(MONDAY, 16), 0.0, 1000.0), (at(TUESDAY, 16), 0.0, 800.0 / 120.0 * 121.0), (at(WEDNESDAY, 16), 0.0, 800.0 / 120.0 * 2.0 * 66.0)]
        not_held_as_it_hands_something_out_it_stops_nothing = switched.units_held.filter(pl.col("moment") == at(WEDNESDAY, 16)).rows() == [(at(WEDNESDAY, 16), "F1", 800.0 / 120.0 * 2.0)]
        assert not_held_as_it_hands_something_out_it_stops_nothing

        half_in_each = decided((at(MONDAY, 8), "F3", 0.5), (at(MONDAY, 8), "F1", 0.5))
        two_held = account_replayed(funds, half_in_each, ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        assert two_held.fills.select("security", "units", "price").rows() == [("F3", 50.0, 10.0), ("F1", 5.0, 100.0)]
        day_with_no_bar_is_valued_at_the_last_official_price = two_held.at_each_close.rows() == [
            (at(MONDAY, 16), 0.0, 5.0 * 110.0 + 50.0 * 10.0), (at(TUESDAY, 16), 10.0, 10.0 + 5.0 * 121.0 + 50.0 * 10.0), (at(WEDNESDAY, 16), 10.0, 10.0 + 10.0 * 66.0 + 50.0 * 12.0),
        ]
        assert day_with_no_bar_is_valued_at_the_last_official_price
        assert two_held.units_held.head(2).rows() == [(at(MONDAY, 16), "F1", 5.0), (at(MONDAY, 16), "F3", 50.0)]
        price_never_served_is_no_price = two_held.handed_out_with_no_price.rows() == [(at(WEDNESDAY, 7), "F3")]
        assert price_never_served_is_no_price

        before_wednesday_s_last_value = at(WEDNESDAY, 7, 30)
        halved_after_two_units_for_one = account_replayed(funds, decided((at(MONDAY, 8), "F1", 1.0), (before_wednesday_s_last_value, "F1", 0.5)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        cash, each_of_the_twenty_units_at_half_of_tuesday_s_last = 20.0, 121.0 / 2.0
        sized_at_the_price_of_the_units_it_now_holds = (0.5 * cash - 0.5 * (20.0 * each_of_the_twenty_units_at_half_of_tuesday_s_last)) / 60.0
        assert halved_after_two_units_for_one.fills.select("moment", "units", "price").rows()[1] == (at(WEDNESDAY, 8), sized_at_the_price_of_the_units_it_now_holds, 60.0)


def test_orders_fill_on_finer_bars_than_the_account_is_valued_on_and_only_in_the_session_types_the_profile_names(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        before_the_session = decided((at(MONDAY, 7, 30), "F1", 1.0))
        by_the_hour = account_replayed(funds, before_the_session, ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1hour", valued_on="1day")
        assert by_the_hour.fills.select(WHAT_A_FILL_WAS).rows() == [(at(MONDAY, 8), "F1", 10.0, 100.0, at(MONDAY, 7, 30), at(MONDAY, 7, 30))]
        valued_at_the_day_s_last_value_not_at_an_hour_s = by_the_hour.at_each_close.rows() == [(at(MONDAY, 16), 0.0, 1100.0), (at(TUESDAY, 16), 20.0, 1230.0), (at(WEDNESDAY, 16), 20.0, 1340.0)]
        assert valued_at_the_day_s_last_value_not_at_an_hour_s
        early_too = BrokerProfile(name="early_too", fills_in={"pre-market": ["market"], "regular": ["market"]}, ways={"units": "fractional"})
        assert account_replayed(funds, before_the_session, early_too, 1000, filled_on="1hour", valued_on="1day").fills.select("moment", "price").rows() == [(at(MONDAY, 8), 99.0)]
        slow = dataclasses.replace(ANY_FRACTION_OF_A_UNIT, ways={"units": "fractional", "latency": {"fixed": {"seconds": 45 * 60}}})
        broker_has_it_inside_the_first_hour = account_replayed(funds, before_the_session, slow, 1000, filled_on="1hour", valued_on="1day").fills.select(WHAT_A_FILL_WAS).rows()
        assert broker_has_it_inside_the_first_hour == [(at(MONDAY, 9), "F1", 1000.0 / 103.0, 103.0, at(MONDAY, 7, 30), at(MONDAY, 8, 15))]
        halved_inside_the_first_hour = decided((at(MONDAY, 7, 30), "F1", 1.0), (at(MONDAY, 8, 30), "F1", 0.5))
        valued_by_the_hour = account_replayed(funds, halved_inside_the_first_hour, ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1hour", valued_on="1hour")
        hour_s_value_is_known_an_hour_after_it_starts_so_the_hour_before_sizes_it = valued_by_the_hour.fills.select("moment", "units", "price").rows()[1] == (at(MONDAY, 9), -(0.5 * 10.0 * 99.0) / 103.0, 103.0)
        assert hour_s_value_is_known_an_hour_after_it_starts_so_the_hour_before_sizes_it
        held_then = 10.0 - 495.0 / 103.0
        bar_that_states_its_length_ends_that_long_after_its_start = valued_by_the_hour.at_each_close.rows() == [
            (at(MONDAY, 8), 1000.0, 1000.0), (at(MONDAY, 9), 495.0, 495.0 + held_then * 103.0), (at(MONDAY, 16), 495.0, 495.0 + held_then * 110.5),
            (at(MONDAY, 17), 495.0, 495.0 + held_then * 111.0), (at(TUESDAY, 9), 495.0 + held_then * 2.0, 495.0 + held_then * 2.0 + held_then * 122.0),
            (at(WEDNESDAY, 7), 495.0 + held_then * 2.0, 495.0 + held_then * 2.0 + (held_then * 2.0) * (122.0 / 2.0)),
        ]
        assert bar_that_states_its_length_ends_that_long_after_its_start
        whole_units = BrokerProfile(name="whole_units", fills_in={"regular": ["market"]})
        with_a_remainder = account_replayed(funds, before_the_session, whole_units, 1070, filled_on="1hour", valued_on="1day")
        assert with_a_remainder.fills["units"].to_list() == [10.0] and with_a_remainder.at_each_close["cash"].to_list() == [70.0, 90.0, 90.0]
    other = tmp_path / "with_no_sessions"
    folder = funds_in(other)
    with WorkingCopy(other) as working_copy:
        stating_no_sessions = ServedDataset(Dataset(name="funds", subjects_table="funds", subjects_column="fund", series=(DAYS, HOURS)), folder, working_copy)
        every_bar_fills = account_replayed(stating_no_sessions, decided((at(MONDAY, 7, 30), "F1", 1.0)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1hour", valued_on="1day")
        assert every_bar_fills.fills.select("moment", "price").rows() == [(at(MONDAY, 8), 99.0)] and every_bar_fills.at_each_close["cash"].to_list() == [0.0, 0.0, 0.0]


# F4, at 20 every day, pays a stock dividend of five units for each hundred held as Tuesday starts.
BONUSES = EventsTable(name="bonuses", subject="fund", takes_effect="on", known_at="announced_at", values=("added",), holder_gets=WhatAHolderGets(units_added_to_each_held="added"))


def test_a_stock_dividend_adds_its_share_of_the_units_held_as_its_day_starts(tmp_path):
    folder = funds_in(tmp_path)
    pl.DataFrame([("F4", TUESDAY, None, 0.05)], schema={"fund": pl.String, "on": pl.Date, "announced_at": MOMENT, "added": pl.Float64}, orient="row").write_parquet(folder / "bonuses.parquet")
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(Dataset(name="funds", subjects_table="funds", subjects_column="fund", sessions_table="calendar", series=(DAYS,), events=(BONUSES,)), folder, working_copy)
        held = account_replayed(funds, decided((at(MONDAY, 8), "F4", 1.0)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        fifty_bought_on_monday_are_fifty_two_and_a_half_from_tuesday = held.units_held.select("moment", "units").rows() == [(at(MONDAY, 16), 50.0), (at(TUESDAY, 16), 52.5), (at(WEDNESDAY, 16), 52.5)]
        assert fifty_bought_on_monday_are_fifty_two_and_a_half_from_tuesday and held.at_each_close["worth"].to_list() == [1000.0, 1050.0, 1050.0]


def test_a_replay_stops_where_a_holding_is_given_what_the_account_cannot_take_and_refuses_what_it_cannot_replay(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        handed_out_and_paid_in_cash = account_replayed(funds, decided((at(MONDAY, 8), "F2", 1.0)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        half_a_unit_at_8_for_each_held_owed_from_wednesday_s_start_and_paid_as_its_hours_end = handed_out_and_paid_in_cash.at_each_close.rows() == [
            (at(MONDAY, 16), 0.0, 1000.0), (at(TUESDAY, 16), 0.0, 20.0 * 44.0), (at(WEDNESDAY, 16), 0.0, 20.0 * 55.0 + 20.0 * 0.5 * 8.0), (at(WEDNESDAY, 17), 80.0, 80.0 + 20.0 * 55.0),
        ]
        assert half_a_unit_at_8_for_each_held_owed_from_wednesday_s_start_and_paid_as_its_hours_end and handed_out_and_paid_in_cash.handed_out_with_no_price.height == 0
        for fund in ("F4", "F6"):
            with pytest.raises(ValueError, match=fr"{fund} is given something at 2021-11-23 07:00:00\+00:00 the account cannot take: units or cash its dataset leaves empty"):
                account_replayed(funds, decided((at(MONDAY, 8), fund, 1.0)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        bought_after_it = account_replayed(funds, decided((at(TUESDAY, 8), "F4", 1.0)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        assert bought_after_it.fills["units"].to_list() == [50.0]
        wound_up_for_nothing = account_replayed(funds, decided((at(MONDAY, 8), "F5", 1.0)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        unit_is_given_up_as_its_day_starts = wound_up_for_nothing.at_each_close.rows() == [(at(MONDAY, 16), 0.0, 1000.0), (at(TUESDAY, 16), 0.0, 800.0), (at(WEDNESDAY, 7), 0.0, 0.0)]
        held_until_it_is_wound_up = wound_up_for_nothing.units_held.select("moment", "units").rows() == [(at(MONDAY, 16), 200.0), (at(TUESDAY, 16), 200.0), (at(WEDNESDAY, 7), 0.0)]
        assert unit_is_given_up_as_its_day_starts and held_until_it_is_wound_up
        sold_before_it_is_wound_up = account_replayed(funds, decided((at(MONDAY, 8), "F5", 1.0), (at(MONDAY, 16, 5), "F5", 0.0)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        assert sold_before_it_is_wound_up.fills["units"].to_list() == [200.0, -200.0] and sold_before_it_is_wound_up.at_each_close["cash"].to_list() == [0.0, 1000.0]
        one_decision = decided((at(MONDAY, 8), "F1", 1.0))
        with pytest.raises(ValueError, match="funds states no bars of 1week with their open, their close and when a bar ends, so no order fills on them"):
            account_replayed(funds, one_decision, ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1week", valued_on="1day")
        with pytest.raises(ValueError, match="funds states no bars of 1week with the price at their end and when a bar ends, so no account is valued on them"):
            account_replayed(funds, one_decision, ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1week")
        with pytest.raises(ValueError, match="decisions are a moment in UTC to the nanosecond, a security and a share, in that order"):
            account_replayed(funds, pl.DataFrame({"moment": [at(MONDAY, 8)], "security": ["F1"], "share": [1]}), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        with pytest.raises(ValueError, match="a replay needs a decision, and none is given"):
            account_replayed(funds, decided(), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        for no_share_of_an_account in (1.5, -0.1):
            with pytest.raises(ValueError, match="a share of the account lies between nought and one: selling short and borrowing are not built"):
                account_replayed(funds, decided((at(MONDAY, 8), "F1", no_share_of_an_account)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        with pytest.raises(KeyError, match="funds lists no F8, F9"):
            account_replayed(funds, decided((at(MONDAY, 8), "F9", 1.0), (at(MONDAY, 8), "F8", 1.0), (at(MONDAY, 8), "F1", 1.0)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        with pytest.raises(ValueError, match="funds holds no bar of 1hour or of 1day for F3"):
            account_replayed(funds, decided((at(MONDAY, 8), "F3", 1.0)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1hour", valued_on="1day")
    for stating_less in ({"price_at_its_start": None}, {"price_at_its_end": None}, {"end": None}):
        lacking = tmp_path / f"without_{'_'.join(stating_less)}"
        folder = funds_in(lacking)
        with WorkingCopy(lacking) as working_copy:
            declared = Dataset(name="funds", subjects_table="funds", subjects_column="fund", sessions_table="calendar", series=(dataclasses.replace(DAYS, **stating_less), HOURS))
            with pytest.raises(ValueError, match="funds states no bars of 1day with"):
                account_replayed(ServedDataset(declared, folder, working_copy), decided((at(MONDAY, 8), "F1", 1.0)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
    published_backwards = tmp_path / "published_backwards"
    folder = funds_in(published_backwards)
    days = pl.read_parquet(folder / "days.parquet")
    tuesday_s_before_monday_s = pl.when((pl.col("fund") == "F1") & (pl.col("date") == TUESDAY)).then(pl.lit(at(MONDAY, 12)).cast(MOMENT)).otherwise(pl.col("published_at"))
    days.with_columns(tuesday_s_before_monday_s.alias("published_at")).write_parquet(folder / "days.parquet")
    with WorkingCopy(published_backwards) as working_copy:
        with pytest.raises(ValueError, match="days holds prices of one security known before the prices of earlier bars: an account is not valued on them yet"):
            account_replayed(ServedDataset(FUNDS, folder, working_copy), decided((at(MONDAY, 8), "F1", 1.0)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
    with_an_empty_first_value = tmp_path / "with_an_empty_first_value"
    folder = funds_in(with_an_empty_first_value)
    hours = pl.read_parquet(folder / "hours.parquet")
    hours.with_columns(pl.when(pl.col("at") == at(MONDAY, 15)).then(None).otherwise(pl.col("first")).alias("first")).write_parquet(folder / "hours.parquet")
    with WorkingCopy(with_an_empty_first_value) as working_copy:
        with pytest.raises(ValueError, match="the bars' open holds an empty value"):
            account_replayed(ServedDataset(FUNDS, folder, working_copy), decided((at(MONDAY, 8), "F1", 1.0)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1hour", valued_on="1day")


def test_a_dataset_may_give_its_columns_the_very_names_the_package_gives_the_columns_it_works_on(tmp_path):
    folder = tmp_path / "refined" / "awkward"
    folder.mkdir(parents=True)
    pl.DataFrame({"subject": ["a", "b"]}).write_parquet(folder / "things.parquet")
    days = [(day, at(day, 8), at(day, 8), at(day, 16), at(day, 16)) for day in (MONDAY, TUESDAY)]
    pl.DataFrame(days, schema=SESSIONS, orient="row").write_parquet(folder / "calendar.parquet")
    prices = [("a", at(MONDAY, 8), 10.0, at(MONDAY, 16)), ("a", at(TUESDAY, 8), 12.0, at(TUESDAY, 16)), ("b", at(MONDAY, 8), 5.0, at(MONDAY, 16)), ("b", at(TUESDAY, 8), 5.0, at(TUESDAY, 16))]
    pl.DataFrame(prices, schema={"units": pl.String, "starts": MOMENT, "money": pl.Float64, "growth": MOMENT}, orient="row").write_parquet(folder / "prices.parquet")
    pl.DataFrame([("a", at(MONDAY, 8), 10.0, at(MONDAY, 16))], schema={"len": pl.String, "starts": MOMENT, "money": pl.Float64, "growth": MOMENT}, orient="row").write_parquet(folder / "weeks.parquet")
    gifts = {"units": pl.String, "not_told": pl.Date, "takes_effect_from": MOMENT, "price": pl.Float64}
    pl.DataFrame([("a", TUESDAY, at(MONDAY, 10), 3.0)], schema=gifts, orient="row").write_parquet(folder / "gifts.parquet")
    members = {"counts_from": pl.String, "counts_until": pl.Date, "subject": pl.Date, "starts": MOMENT, "price": MOMENT}
    pl.DataFrame([("a", None, None, None, None), ("b", TUESDAY, None, None, None)], schema=members, orient="row").write_parquet(folder / "members.parquet")
    named_as_the_package_names_its_own = Dataset(
        name="awkward", subjects_table="things", subjects_column="subject", sessions_table="calendar",
        series=(SeriesTable(
            name="prices", subject="units", time="starts", start="starts", interval="1day", price_at_its_start="money", price_at_its_end="money", length=timedelta(hours=8),
            known_times=(KnownTime(("money",), column="growth"),),
        ), SeriesTable(
            name="weeks", subject="len", time="starts", start="starts", interval="1week", price_at_its_start="money", price_at_its_end="money", length=timedelta(hours=8),
            known_times=(KnownTime(("money",), column="growth"),),
        )),
        events=(EventsTable(name="gifts", subject="units", takes_effect="not_told", known_at="takes_effect_from", values=("price",), holder_gets=WhatAHolderGets(cash="price")),),
        stays=(StaysTable(name="members", subject="counts_from", first_day="counts_until", last_day="subject", first_day_known_at="starts", last_day_known_at="price"),),
    )
    with WorkingCopy(tmp_path) as working_copy:
        awkward = ServedDataset(named_as_the_package_names_its_own, folder, working_copy)
        long_after = Context([awkward], datetime(2030, 1, 1, tzinfo=timezone.utc))
        index = long_after.total_return_index("1day", subjects=["a", "b"])
        assert index.columns == ["units", "starts", "total_return_index"] and index["total_return_index"].to_list() == [1.0, (12.0 + 3.0) / 10.0, 1.0, 1.0]
        assert long_after.bars("1day", values=("money",), subjects=["a"])["money"].to_list() == [10.0, 12.0]
        assert long_after.events("gifts", subjects=["a"]).rows() == [("a", TUESDAY, 3.0)]
        members_universe = Universe(name="members", dataset="awkward", stays="members")
        held_on_monday, held_on_tuesday = Context([awkward], at(MONDAY, 12), universe=members_universe).universe(), Context([awkward], at(TUESDAY, 8), universe=members_universe).universe()
        assert (held_on_monday, held_on_tuesday) == (["a"], ["a", "b"])
        held = account_replayed(awkward, decided((at(MONDAY, 8), "a", 1.0)), ANY_FRACTION_OF_A_UNIT, 100, filled_on="1day", valued_on="1day")
        assert held.fills.select("units", "price").rows() == [(10.0, 10.0)] and held.at_each_close.rows() == [(at(MONDAY, 16), 0.0, 100.0), (at(TUESDAY, 16), 30.0, 30.0 + 10.0 * 12.0)]
        by_the_week = account_replayed(awkward, decided((at(MONDAY, 8), "a", 1.0)), ANY_FRACTION_OF_A_UNIT, 100, filled_on="1week", valued_on="1week", until=at(MONDAY, 20))
        assert by_the_week.fills.select("units", "price").rows() == [(10.0, 10.0)] and by_the_week.at_each_close.rows() == [(at(MONDAY, 16), 0.0, 100.0)]


# A strategy that wants, at each moment named, the shares stated for it, and keeps what its Context showed it: the
# account, the last values of F1 it could read, and how many decisions its state has counted.
class StrategyThatRemembers:
    def __init__(self, wanted_at_each_moment):
        self.wanted_at_each_moment, self.seen = wanted_at_each_moment, []

    def __call__(self, context):
        context.state["decisions"] = context.state.get("decisions", 0) + 1
        account = context.portfolio
        last_values = context.bars("1day", values=("last",), subjects=["F1"], lookback=2)
        orders = account.orders_not_yet_filled.select("security", "money", "sells_every_unit").rows()
        self.seen.append((context.now, account.cash, account.units, account.worth_of_each_holding, account.fills.height, orders, last_values["last"].to_list(), context.state["decisions"]))
        return self.wanted_at_each_moment.get(context.now, {})


def half_in_each_of_the_universe(context):
    return {subject: 0.5 for subject in context.universe()}


def wanting_nothing(context):
    return None


def wanting_what_the_run_may_not_hold(context):
    return {"F9": 1.0}


def wanting_more_than_the_account(context):
    return {"F1": 1.5}


def failing_to_decide(context):
    raise RuntimeError(f"no decision at {context.now}")


def test_decisions_made_inside_the_run_read_the_context_of_their_moment_with_the_account_in_it(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        nanoseconds = [pl.Series([moment], dtype=MOMENT).dt.epoch("ns").item() for moment in (at(MONDAY, 8), at(TUESDAY, 7, 30))]
        strategy = StrategyThatRemembers({nanoseconds[0]: {"F1": 1.0}, nanoseconds[1]: {"F1": 1.0}})
        moments = [at(MONDAY, 8), at(MONDAY, 16, 4), at(MONDAY, 16, 5), at(TUESDAY, 7, 30), at(TUESDAY, 9)]
        inside = account_replayed(funds, DecidedInTheRun(decide=strategy, at=moments, securities=("F1",)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        bought, then_with_the_payout = (at(MONDAY, 8), "F1", 10.0, 100.0, at(MONDAY, 8), at(MONDAY, 8)), (at(TUESDAY, 8), "F1", 20.0 / 120.0, 120.0, at(TUESDAY, 7, 30), at(TUESDAY, 7, 30))
        assert inside.fills.select(WHAT_A_FILL_WAS).rows() == [bought, then_with_the_payout]
        given_in_another_order = account_replayed(funds, decided((at(TUESDAY, 7, 30), "F1", 1.0), (at(MONDAY, 8), "F1", 1.0)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        decisions_made_beforehand_are_taken_in_the_order_of_their_moments = given_in_another_order.fills.equals(inside.fills)
        assert decisions_made_beforehand_are_taken_in_the_order_of_their_moments
        two_of_the_universe = DecidedInTheRun(decide=half_in_each_of_the_universe, at=[at(MONDAY, 8)], securities=("F1", "F3"), universe=Universe(name="two", dataset="funds", subjects=("F3", "F1")))
        assert account_replayed(funds, two_of_the_universe, ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day").fills.select("security", "units").rows() == [("F1", 5.0), ("F3", 50.0)]
        as_decided_beforehand = account_replayed(funds, decided((at(MONDAY, 8), "F1", 1.0), (at(TUESDAY, 7, 30), "F1", 1.0)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        same_account_as_the_same_decisions_made_beforehand = inside.fills.equals(as_decided_beforehand.fills) and inside.at_each_close.equals(as_decided_beforehand.at_each_close)
        assert same_account_as_the_same_decisions_made_beforehand
        before_anything = (nanoseconds[0], 1000.0, {}, {}, 0, [], [], 1)
        minute_before_monday_s_last_value_is_published_it_is_valued_at_its_fill_and_no_last_value_is_shown = (
            pl.Series([at(MONDAY, 16, 4)], dtype=MOMENT).dt.epoch("ns").item(), 0.0, {"F1": 10.0}, {"F1": 10.0 * 100.0}, 1, [], [], 2,
        )
        once_published = (pl.Series([at(MONDAY, 16, 5)], dtype=MOMENT).dt.epoch("ns").item(), 0.0, {"F1": 10.0}, {"F1": 10.0 * 110.0}, 1, [], [110.0], 3)
        payout_is_cash_as_tuesday_starts = (nanoseconds[1], 20.0, {"F1": 10.0}, {"F1": 1100.0}, 1, [], [110.0], 4)
        its_order_has_filled_at_the_open = (pl.Series([at(TUESDAY, 9)], dtype=MOMENT).dt.epoch("ns").item(), 0.0, {"F1": 10.0 + 20.0 / 120.0}, {"F1": (10.0 + 20.0 / 120.0) * 110.0}, 2, [], [110.0], 5)
        assert strategy.seen == [
            before_anything, minute_before_monday_s_last_value_is_published_it_is_valued_at_its_fill_and_no_last_value_is_shown, once_published,
            payout_is_cash_as_tuesday_starts, its_order_has_filled_at_the_open,
        ]
        waiting = StrategyThatRemembers({nanoseconds[0]: {"F1": 1.0}})
        account_replayed(funds, DecidedInTheRun(decide=waiting, at=[at(MONDAY, 7, 30), at(MONDAY, 7, 45)], securities=("F1",)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        account_replayed(funds, DecidedInTheRun(decide=StrategyThatRemembers({}), at=[at(MONDAY, 7, 30)], securities=("F1",)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        bought_before_the_open = StrategyThatRemembers({pl.Series([at(MONDAY, 7, 30)], dtype=MOMENT).dt.epoch("ns").item(): {"F1": 1.0}})
        account_replayed(funds, DecidedInTheRun(decide=bought_before_the_open, at=[at(MONDAY, 7, 30), at(MONDAY, 7, 45)], securities=("F1",)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        order_made_and_not_yet_filled_is_in_the_account = bought_before_the_open.seen[1][5] == [("F1", 1000.0, False)]
        assert order_made_and_not_yet_filled_is_in_the_account
        two_funds = StrategyThatRemembers({nanoseconds[0]: {"F1": 0.5, "F3": 0.5}})
        named_but_not_wanted_at_first = account_replayed(funds, DecidedInTheRun(decide=two_funds, at=[at(MONDAY, 8)], securities=("F3", "F1")), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        assert named_but_not_wanted_at_first.fills.select("security", "units").rows() == [("F1", 5.0), ("F3", 50.0)]
        for deciding, refused in (
            (wanting_what_the_run_may_not_hold, r"the decision of 2021-11-22 08:00:00\+00:00 names F9, which the run was not told it may hold"),
            (wanting_more_than_the_account, r"the decision of 2021-11-22 08:00:00\+00:00 wants \{'F1': 1.5\}: a share of the account lies between nought and one"),
        ):
            with pytest.raises(ValueError, match=refused):
                account_replayed(funds, DecidedInTheRun(decide=deciding, at=[at(MONDAY, 8)], securities=("F1",)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        strategy_may_want_nothing = account_replayed(funds, DecidedInTheRun(decide=wanting_nothing, at=[at(MONDAY, 8)], securities=("F1",)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        assert strategy_may_want_nothing.fills.height == 0 and strategy_may_want_nothing.at_each_close["worth"].to_list() == [1000.0, 1000.0, 1000.0]
        with pytest.raises(RuntimeError, match="no decision at"):
            account_replayed(funds, DecidedInTheRun(decide=failing_to_decide, at=[at(MONDAY, 8)], securities=("F1",)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        with pytest.raises(ValueError, match="a replay needs a decision, and none is given"):
            account_replayed(funds, DecidedInTheRun(decide=failing_to_decide, at=[], securities=("F1",)), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")
        with pytest.raises(KeyError, match="funds lists no F9"):
            account_replayed(funds, DecidedInTheRun(decide=failing_to_decide, at=[at(MONDAY, 8)], securities=("F1", "F9")), ANY_FRACTION_OF_A_UNIT, 1000, filled_on="1day", valued_on="1day")


def in_new_york(*moment):
    return datetime(*moment, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)


FUND, NVIDIA, AMAZON = "US:SPY@2021-01-04", "US:NVDA@2021-01-04", "US:AMZN@2021-01-04"


@pytest.fixture(scope="module")
def real_set():
    if not (REFINED_SET / "sessions.parquet").exists():
        pytest.skip(f"the refined set is not on this machine: {REFINED_SET}")
    with WorkingCopy(DATA) as working_copy:
        yield ServedDataset(dataset_declared_in(CONFIGS / "datasets" / "sp500.json"), REFINED_SET, working_copy)


def test_on_the_real_set_everything_held_in_the_fund_with_each_dividend_put_back_in_is_its_total_return_index(real_set):
    first_profile = broker_profile_declared_in(CONFIGS / "brokers" / "regular_session.json")
    minute_after_each_open = (real_set.sessions["session_start"] + ONE_MINUTE).cast(MOMENT)
    everything_in_it_each_day = pl.DataFrame({"moment": minute_after_each_open, "security": [FUND] * minute_after_each_open.len(), "share": [1.0] * minute_after_each_open.len()}, schema=DECISIONS)
    held = account_replayed(real_set, everything_in_it_each_day, dataclasses.replace(first_profile, ways={"units": "fractional", "event_cash": "as_the_day_starts"}), 10_000, filled_on="1day", valued_on="1day")
    index = Context([real_set], in_new_york(2027, 6, 1, 12, 0)).total_return_index("1day", subjects=[FUND])
    worth = held.at_each_close["worth"]
    assert worth.len() == 1316 and held.at_each_close["moment"].dt.convert_time_zone("America/New_York").dt.date().equals(index["day"], check_names=False)
    furthest_apart = ((worth / 10_000.0) / index["total_return_index"] - 1).abs().max()
    assert furthest_apart < 1e-12 and 18_947.9 < worth[-1] < 18_948.0
    first_purchase_and_one_for_each_of_the_21_dividends = held.fills.height == 22 and held.orders_that_traded_nothing.height == 0
    assert first_purchase_and_one_for_each_of_the_21_dividends and held.at_each_close["cash"].max() == 0.0
    assert held.fills.select(WHAT_A_FILL_WAS).row(0) == (in_new_york(2021, 1, 4, 16, 0), FUND, 10_000.0 / 368.79, 368.79, in_new_york(2021, 1, 4, 9, 31), in_new_york(2021, 1, 4, 9, 31))
    dividends = pl.read_parquet(REFINED_SET / "cash_dividends.parquet").filter(pl.col("security") == FUND).sort("ex_date")
    each_is_put_back_in_at_the_close_of_its_ex_date = held.fills["moment"].dt.convert_time_zone("America/New_York").dt.date().to_list()[1:] == dividends["ex_date"].to_list()
    assert each_is_put_back_in_at_the_close_of_its_ex_date
    in_whole_shares = account_replayed(real_set, everything_in_it_each_day, dataclasses.replace(first_profile, ways={"event_cash": "as_the_day_starts"}), 10_000, filled_on="1day", valued_on="1day")
    assert in_whole_shares.fills["units"].to_list()[0] == 27.0 and in_whole_shares.fills.filter(pl.col("units") != pl.col("units").floor()).height == 0
    cash_stays_idle_until_it_buys_a_share = in_whole_shares.at_each_close["cash"].min() > 0.0 and in_whole_shares.orders_that_traded_nothing.height > 1000
    assert cash_stays_idle_until_it_buys_a_share and in_whole_shares.at_each_close["worth"][-1] < worth[-1]
    the_checks_of_every_run_find_nothing = all(replayed.time_rule_broken.height == 0 and replayed.account_does_not_balance.height == 0 for replayed in (held, in_whole_shares))
    assert the_checks_of_every_run_find_nothing and held.changes_by_events.height == 21


def test_on_the_real_minute_bars_an_order_decided_as_a_minute_ends_fills_at_the_next_minute_s_open(real_set):
    minutes = pl.read_parquet(REFINED_SET / "bars_1min" / "month=2021-03.parquet", columns=["security", "start", "open", "close"]).filter(pl.col("security") == FUND)
    opens, closes = dict(minutes.select("start", "open").rows()), dict(minutes.select("start", "close").rows())
    official_close = pl.read_parquet(REFINED_SET / "bars_1day" / "year=2021.parquet").filter((pl.col("security") == FUND) & (pl.col("day") == date(2021, 3, 10)))["close"].item()
    any_fraction = BrokerProfile(name="any_fraction", fills_in={"regular": ["market"]}, ways={"units": "fractional"})
    before_the_session_too = BrokerProfile(name="early_too", fills_in={"pre-market": ["market"], "regular": ["market"]}, ways={"units": "fractional"})
    day_after = in_new_york(2021, 3, 12, 0, 0)
    ten, minute_past_ten = in_new_york(2021, 3, 10, 10, 0), in_new_york(2021, 3, 10, 10, 1)
    where_each_fills = {
        ten: (ten, opens[ten]),
        ten + timedelta(seconds=30): (minute_past_ten, closes[ten]),
        minute_past_ten: (minute_past_ten, opens[minute_past_ten]),
        in_new_york(2021, 3, 10, 8, 0): (in_new_york(2021, 3, 10, 9, 30), opens[in_new_york(2021, 3, 10, 9, 30)]),
        in_new_york(2021, 3, 10, 16, 0): (in_new_york(2021, 3, 11, 9, 30), opens[in_new_york(2021, 3, 11, 9, 30)]),
        in_new_york(2021, 3, 10, 15, 59, 30): (in_new_york(2021, 3, 10, 16, 0), closes[in_new_york(2021, 3, 10, 15, 59)]),
    }
    for decided_at, (moment, price) in where_each_fills.items():
        bought = account_replayed(real_set, decided((decided_at, FUND, 1.0)), any_fraction, 10_000, filled_on="1min", valued_on="1day", until=day_after)
        assert bought.fills.select(WHAT_A_FILL_WAS).rows() == [(moment, FUND, 10_000.0 / price, price, decided_at, decided_at)], decided_at
    at_eight = in_new_york(2021, 3, 10, 8, 0)
    early = account_replayed(real_set, decided((at_eight, FUND, 1.0)), before_the_session_too, 10_000, filled_on="1min", valued_on="1day", until=day_after)
    assert early.fills.select("moment", "price").rows() == [(at_eight, opens[at_eight])]
    bought_at_ten = account_replayed(real_set, decided((ten, FUND, 1.0)), any_fraction, 10_000, filled_on="1min", valued_on="1day", until=day_after)
    valued_at_the_official_close_not_the_last_minute_s = bought_at_ten.at_each_close.row(0) == (in_new_york(2021, 3, 10, 16, 0), 0.0, 10_000.0 / opens[ten] * official_close)
    assert valued_at_the_official_close_not_the_last_minute_s and closes[in_new_york(2021, 3, 10, 15, 59)] != official_close
    after_hours_too = BrokerProfile(name="late_too", fills_in={"regular": ["market"], "after-hours": ["market"]}, ways={"units": "fractional"})
    after_the_day_s_close, close_of_the_11th = in_new_york(2021, 3, 11, 16, 30), pl.read_parquet(REFINED_SET / "bars_1day" / "year=2021.parquet").filter((pl.col("security") == FUND) & (pl.col("day") == date(2021, 3, 11)))["close"].item()
    bought_after_the_last_close = account_replayed(real_set, decided((after_the_day_s_close, FUND, 1.0)), after_hours_too, 10_000, filled_on="1min", valued_on="1day", until=day_after)
    units = 10_000.0 / opens[after_the_day_s_close]
    fill_after_the_last_close_is_shown_in_a_last_row = bought_after_the_last_close.at_each_close.rows() == [(after_the_day_s_close, 0.0, units * close_of_the_11th)]
    assert fill_after_the_last_close_is_shown_in_a_last_row
    as_the_11th_closes = in_new_york(2021, 3, 11, 16, 0)
    bought_at_that_very_moment = account_replayed(real_set, decided((as_the_11th_closes, FUND, 1.0)), after_hours_too, 10_000, filled_on="1min", valued_on="1day", until=day_after)
    units = 10_000.0 / opens[as_the_11th_closes]
    valued_at_the_close_and_then_after_the_fill_at_the_open_of_the_same_moment = bought_at_that_very_moment.at_each_close.rows() == [
        (as_the_11th_closes, 10_000.0, 10_000.0), (as_the_11th_closes, 0.0, units * close_of_the_11th),
    ]
    assert valued_at_the_close_and_then_after_the_fill_at_the_open_of_the_same_moment
    only_march_is_copied = sorted(path.name for path in (real_set.working_copy.folder / real_set.declared_as / "refined" / "sp500" / "bars_1min").iterdir()) == ["month=2021-03.arrow"]
    assert only_march_is_copied


# The reference: the same account replayed in plain Python from the set's Parquet files, a day at a time. As a day
# starts each holding is paid its dividend and becomes the shares a split makes of it. On the first session of a
# month, at 09:31, half of the account's worth is wanted in each of two shares, each holding valued at the close of
# the session before; the orders fill at that day's close, sales first. The account is valued at each close.
def half_in_each_of_two_shares_replayed_in_plain_python(set_folder, first, second, starting_cash):
    bars = pl.read_parquet(sorted((set_folder / "bars_1day").glob("*.parquet")), columns=["security", "day", "close"])
    close_of_each_day = {security: dict(bars.filter(pl.col("security") == security).select("day", "close").rows()) for security in (first, second)}
    cash_of_each_ex_date = dict(pl.read_parquet(set_folder / "cash_dividends.parquet").select(pl.concat_list(pl.col("security"), pl.col("ex_date").cast(pl.String)).list.join(" "), "cash_per_share").rows())
    shares_for_one_on_each_ex_date = dict(pl.read_parquet(set_folder / "splits.parquet").select(pl.concat_list(pl.col("security"), pl.col("ex_date").cast(pl.String)).list.join(" "), "new_shares_per_old_share").rows())
    days = pl.read_parquet(set_folder / "sessions.parquet").sort("day")["day"].to_list()
    cash, held, fills, worth_at_each_close = starting_cash, {first: 0.0, second: 0.0}, [], []
    for number, day in enumerate(days):
        for security in (first, second):
            cash += held[security] * cash_of_each_ex_date.get(f"{security} {day}", 0.0)
            held[security] *= shares_for_one_on_each_ex_date.get(f"{security} {day}", 1.0)
        if number == 0 or day.month != days[number - 1].month:
            shares_for_one_this_morning = {security: shares_for_one_on_each_ex_date.get(f"{security} {day}", 1.0) for security in (first, second)}
            valued = {security: 0.0 if held[security] == 0.0 else held[security] * (close_of_each_day[security][days[number - 1]] / shares_for_one_this_morning[security]) for security in (first, second)}
            money = {first: 0.5 * (cash + valued[second]) - 0.5 * valued[first], second: 0.5 * (cash + valued[first]) - 0.5 * valued[second]}
            sales_first = sorted((first, second), key=money.get)
            for security in sales_first:
                close = close_of_each_day[security][day]
                if money[security] < 0:
                    sold = min(-money[security] / close, held[security])
                    cash, held[security] = cash + sold * close, held[security] - sold
                    fills.append((day, security, -sold, close))
                elif money[security] > 0:
                    spent = min(money[security], cash)
                    cash, held[security] = cash - spent, held[security] + spent / close
                    fills.append((day, security, spent / close, close))
        worth_at_each_close.append(cash + held[first] * close_of_each_day[first][day] + held[second] * close_of_each_day[second][day])
    return fills, worth_at_each_close


# A strategy that buys one share at each decision and notes the start of the last minute bar it sees then.
class LastMinuteSeen:
    def __init__(self):
        self.seen = []

    def __call__(self, context):
        last = context.bars("1min", values=("close",), subjects=[FUND], lookback=1)
        self.seen.append(last["start"][-1])
        return Decided(orders=(Order(security=FUND, units=1.0),))


def test_on_the_real_minute_bars_a_data_delay_shifts_what_a_decision_sees_and_not_when_its_order_fills(real_set):
    ten, day_after = in_new_york(2021, 3, 10, 10, 0), in_new_york(2021, 3, 12, 0, 0)
    opens = dict(pl.read_parquet(REFINED_SET / "bars_1min" / "month=2021-03.parquet", columns=["security", "start", "open"]).filter(pl.col("security") == FUND).select("start", "open").rows())
    seen_and_filled = []
    for ways in ({"units": "fractional"}, {"units": "fractional", "data_delay": {"fixed": {"seconds": 15 * 60}}}):
        strategy = LastMinuteSeen()
        profile = BrokerProfile(name="feed", fills_in={"regular": ["market"]}, ways=ways)
        replayed = account_replayed(real_set, DecidedInTheRun(decide=strategy, at=[ten], securities=(FUND,)), profile, 10_000, filled_on="1min", valued_on="1day", until=day_after)
        seen_and_filled.append((strategy.seen, replayed.fills.select("moment", "price").rows()))
    (seen_live, filled_live), (seen_late, filled_late) = seen_and_filled
    assert seen_live == [in_new_york(2021, 3, 10, 9, 59)] and seen_late == [in_new_york(2021, 3, 10, 9, 44)]
    assert filled_live == filled_late == [(ten, opens[ten])]


def test_on_the_real_set_an_account_kept_half_in_each_of_two_shares_through_their_splits_is_the_one_plain_python_replays(real_set):
    days = real_set.sessions.sort("day")
    first_session_of_each_month = days.filter(pl.col("day").dt.month() != pl.col("day").dt.month().shift(1).fill_null(0))
    minute_after_its_open = (first_session_of_each_month["session_start"] + ONE_MINUTE).cast(MOMENT).to_list()
    half_in_each = decided(*[(moment, security, 0.5) for moment in minute_after_its_open for security in (AMAZON, NVIDIA)])
    assert len(minute_after_its_open) == 63
    any_fraction = BrokerProfile(name="any_fraction", fills_in={"regular": ["market"]}, ways={"units": "fractional", "event_cash": "as_the_day_starts"})
    kept = account_replayed(real_set, half_in_each, any_fraction, 10_000, filled_on="1day", valued_on="1day")
    fills, worth_at_each_close = half_in_each_of_two_shares_replayed_in_plain_python(REFINED_SET, AMAZON, NVIDIA, 10_000.0)
    splits = pl.read_parquet(REFINED_SET / "splits.parquet").filter(pl.col("security").is_in([AMAZON, NVIDIA]))
    assert sorted(splits["new_shares_per_old_share"].to_list()) == [4.0, 10.0, 20.0]
    of_the_engine = kept.fills.select(pl.col("moment").dt.convert_time_zone("America/New_York").dt.date(), "security", "units", "price").rows()
    assert len(of_the_engine) == len(fills) and len(fills) > 100
    for (day, security, units, price), (its_day, its_security, its_units, its_price) in zip(of_the_engine, fills):
        assert (day, security, price) == (its_day, its_security, its_price) and abs(units / its_units - 1) < 1e-9, (day, security)
    furthest_apart = ((kept.at_each_close["worth"] / pl.Series(worth_at_each_close)) - 1).abs().max()
    assert kept.at_each_close.height == 1316 == len(worth_at_each_close) and furthest_apart < 1e-9
    assert kept.orders_that_traded_nothing.height == 0 and kept.at_each_close["worth"][-1] > 40_000
    twitter, as_october_2022_starts = "US:TWTR@2021-01-04", in_new_york(2022, 10, 3, 9, 31)
    held_to_its_exit = account_replayed(real_set, decided((as_october_2022_starts, twitter, 1.0)), any_fraction, 10_000, filled_on="1day", valued_on="1day")
    units = held_to_its_exit.fills["units"][0]
    given_up_for_54_20_each_as_its_exit_day_starts = held_to_its_exit.at_each_close.row(-1) == (in_new_york(2022, 10, 28, 4, 0), units * 54.2, units * 54.2)
    assert given_up_for_54_20_each_as_its_exit_day_starts and held_to_its_exit.at_each_close.row(-2)[0] == in_new_york(2022, 10, 27, 16, 0)
    held_until_its_last_close_and_gone_as_its_exit_day_starts = held_to_its_exit.units_held.select("moment", "units").tail(2).rows() == [
        (in_new_york(2022, 10, 27, 16, 0), units), (in_new_york(2022, 10, 28, 4, 0), 0.0),
    ]
    assert held_until_its_last_close_and_gone_as_its_exit_day_starts
    sold_on_its_last_day = decided((as_october_2022_starts, twitter, 1.0), (in_new_york(2022, 10, 27, 9, 31), twitter, 0.0))
    out_before_it_leaves_the_market = account_replayed(real_set, sold_on_its_last_day, any_fraction, 10_000, filled_on="1day", valued_on="1day")
    assert out_before_it_leaves_the_market.fills.select(pl.col("moment").dt.convert_time_zone("America/New_York").dt.date(), "price").rows()[1] == (date(2022, 10, 27), 53.7)


def close_of(security, day):
    return pl.read_parquet(REFINED_SET / "bars_1day" / f"year={day.year}.parquet").filter((pl.col("security") == security) & (pl.col("day") == day))["close"].item()


# A strategy that puts everything in the fund at its first decision and notes, at each, the cash and the receivable
# it sees.
class CashAndTheReceivableSeen:
    def __init__(self):
        self.seen = []

    def __call__(self, context):
        self.seen.append((context.portfolio.cash, context.portfolio.receivable))
        return {FUND: 1.0} if len(self.seen) == 1 else {}


def test_on_the_real_set_a_dividend_is_owed_from_its_ex_date_and_paid_on_its_pay_date_and_a_decision_sees_it_owed(real_set):
    dividend = pl.read_parquet(REFINED_SET / "cash_dividends.parquet").filter((pl.col("security") == FUND) & (pl.col("ex_date") == date(2021, 3, 19))).row(0, named=True)
    assert dividend["pay_date"] == date(2021, 4, 30)
    moments = [in_new_york(2021, 3, 1, 9, 31), in_new_york(2021, 3, 22, 9, 31), in_new_york(2021, 5, 3, 9, 31)]
    by_the_pay_date = BrokerProfile(name="as_brokers_pay", fills_in={"regular": ["market"]}, ways={"units": "fractional"})
    seen = CashAndTheReceivableSeen()
    held = account_replayed(real_set, DecidedInTheRun(decide=seen, at=moments, securities=(FUND,)), by_the_pay_date, 10_000, filled_on="1day", valued_on="1day", until=in_new_york(2021, 5, 4, 0, 0))
    units = held.fills["units"][0]
    owed = units * dividend["cash_per_share"]
    at_each_close = {moment.astimezone(ZoneInfo("America/New_York")).date(): (cash, worth) for moment, cash, worth in held.at_each_close.rows()}
    its_worth_counts_it_from_its_ex_date = at_each_close[date(2021, 3, 19)][0] == 0.0 and abs(at_each_close[date(2021, 3, 19)][1] - (units * close_of(FUND, date(2021, 3, 19)) + owed)) < 1e-6
    its_cash_comes_on_its_pay_date = at_each_close[date(2021, 4, 29)][0] == 0.0 and abs(at_each_close[date(2021, 4, 30)][0] - owed) < 1e-9
    assert its_worth_counts_it_from_its_ex_date and its_cash_comes_on_its_pay_date
    decision_sees_it_beside_its_cash_until_it_is_paid = seen.seen[1][0] == 0.0 and abs(seen.seen[1][1] - owed) < 1e-9 and abs(seen.seen[2][0] - owed) < 1e-9 and seen.seen[2][1] == 0.0
    assert decision_sees_it_beside_its_cash_until_it_is_paid and held.cash_paid_with_no_pay_date.height == 0
    as_an_index_counts_it = BrokerProfile(name="as_an_index", fills_in={"regular": ["market"]}, ways={"units": "fractional", "event_cash": "as_the_day_starts"})
    on_its_ex_date = account_replayed(real_set, DecidedInTheRun(decide=CashAndTheReceivableSeen(), at=moments, securities=(FUND,)), as_an_index_counts_it, 10_000, filled_on="1day", valued_on="1day", until=in_new_york(2021, 5, 4, 0, 0))
    paid_as_its_ex_date_starts = {moment.astimezone(ZoneInfo("America/New_York")).date(): cash for moment, cash, worth in on_its_ex_date.at_each_close.rows()}[date(2021, 3, 19)]
    assert abs(paid_as_its_ex_date_starts - owed) < 1e-9


def test_on_the_real_set_the_cash_of_a_dividend_with_no_pay_date_is_paid_as_its_day_starts_and_listed(real_set):
    freeport = "US:FCX@2021-01-04"
    no_pay_date = pl.read_parquet(REFINED_SET / "cash_dividends.parquet").filter((pl.col("security") == freeport) & (pl.col("ex_date") == date(2023, 1, 12))).row(0, named=True)
    assert no_pay_date["pay_date"] is None
    by_the_pay_date = BrokerProfile(name="as_brokers_pay", fills_in={"regular": ["market"]}, ways={"units": "fractional"})
    held = account_replayed(real_set, decided((in_new_york(2023, 1, 3, 9, 31), freeport, 1.0)), by_the_pay_date, 10_000, filled_on="1day", valued_on="1day", until=in_new_york(2023, 1, 20, 0, 0))
    listed = held.cash_paid_with_no_pay_date.with_columns(pl.col("moment").dt.convert_time_zone("America/New_York").dt.date()).rows()
    units = held.fills["units"][0]
    paid_as_its_ex_date_starts = {moment.astimezone(ZoneInfo("America/New_York")).date(): cash for moment, cash, worth in held.at_each_close.rows()}[date(2023, 1, 12)]
    assert listed == [(date(2023, 1, 12), freeport)] and abs(paid_as_its_ex_date_starts - units * no_pay_date["cash_per_share"]) < 1e-9


# Everything in one security from a moment on, its events' cash paid as their day starts once known, as an index counts it.
def held_from(real_set, security, decided_at, until):
    any_fraction = BrokerProfile(name="any_fraction", fills_in={"regular": ["market"]}, ways={"units": "fractional", "event_cash": "as_the_day_starts"})
    return account_replayed(real_set, decided((decided_at, security, 1.0)), any_fraction, 10_000, filled_on="1day", valued_on="1day", until=until)


def test_on_the_real_set_a_spin_off_is_held_where_it_is_a_security_of_the_set_and_paid_in_cash_at_its_price_where_it_is_not(real_set):
    ibm, kyndryl = "US:IBM@2021-01-04", "US:KD@2021-11-04"
    held = held_from(real_set, ibm, in_new_york(2021, 11, 1, 9, 31), in_new_york(2021, 11, 6, 0, 0))
    units = 10_000.0 / close_of(ibm, date(2021, 11, 1))
    assert held.fills.select("security", "units").rows() == [(ibm, units)]
    on_the_4th = held.units_held.filter(pl.col("moment") == in_new_york(2021, 11, 4, 16, 0)).select("security", "units").rows()
    fifth_of_a_kyndryl_share_for_each_ibm_share = dict(on_the_4th) == {ibm: units, kyndryl: 0.2 * units}
    assert fifth_of_a_kyndryl_share_for_each_ibm_share
    worth_on_the_4th = held.at_each_close.filter(pl.col("moment") == in_new_york(2021, 11, 4, 16, 0))["worth"].item()
    assert abs(worth_on_the_4th / (units * 120.85 + 0.2 * units * close_of(kyndryl, date(2021, 11, 4))) - 1) < 1e-12

    dell = "US:DELL@2021-01-04"
    held = held_from(real_set, dell, in_new_york(2021, 10, 29, 9, 31), in_new_york(2021, 11, 5, 0, 0))
    units = 10_000.0 / close_of(dell, date(2021, 10, 29))
    vmware_is_no_security_of_the_set_so_its_worth_is_owed = units * 0.440626 * 125.59
    on_the_2nd, on_the_3rd = held.at_each_close.filter(pl.col("moment") == in_new_york(2021, 11, 2, 16, 0)), held.at_each_close.filter(pl.col("moment") == in_new_york(2021, 11, 3, 16, 0))
    counted_in_the_worth_before_it_is_paid = on_the_2nd["cash"].item() == 0.0 and abs(on_the_2nd["worth"].item() / (units * close_of(dell, date(2021, 11, 2)) + vmware_is_no_security_of_the_set_so_its_worth_is_owed) - 1) < 1e-12
    paid_as_the_ex_date_s_hours_end_when_its_price_is_known = abs(on_the_3rd["cash"].item() / vmware_is_no_security_of_the_set_so_its_worth_is_owed - 1) < 1e-12
    assert counted_in_the_worth_before_it_is_paid and paid_as_the_ex_date_s_hours_end_when_its_price_is_known

    lennar, millrose = "US:LEN@2021-01-04", "US:MRP@2025-02-07"
    held = held_from(real_set, lennar, in_new_york(2025, 1, 16, 9, 31), in_new_york(2025, 2, 12, 0, 0))
    units = 10_000.0 / close_of(lennar, date(2025, 1, 16))
    on_its_ex_date = held.at_each_close.filter(pl.col("moment") == in_new_york(2025, 1, 21, 16, 0))["worth"].item()
    before_millrose_first_trades_its_holding_is_valued_at_the_price_stated = abs(on_its_ex_date / (units * close_of(lennar, date(2025, 1, 21)) + 0.5 * units * 23.49) - 1) < 1e-12
    assert before_millrose_first_trades_its_holding_is_valued_at_the_price_stated
    assert held.units_held.filter((pl.col("moment") == in_new_york(2025, 1, 21, 16, 0)) & (pl.col("security") == millrose))["units"].to_list() == [0.5 * units]


def test_on_the_real_set_an_exit_gives_up_the_share_for_what_it_paid_and_every_share_can_be_held_through_the_whole_set(real_set):
    walgreens = "US:WBA@2021-01-04"
    held = held_from(real_set, walgreens, in_new_york(2025, 8, 1, 9, 31), None)
    units = 10_000.0 / close_of(walgreens, date(2025, 8, 1))
    as_its_exit_day_starts = in_new_york(2025, 8, 29, 4, 0)
    paid_11_45_in_cash_and_a_right_that_has_no_price = held.at_each_close.row(-1) == (as_its_exit_day_starts, units * 11.45, units * 11.45) and held.handed_out_with_no_price.rows() == [(as_its_exit_day_starts, walgreens)]
    assert paid_11_45_in_cash_and_a_right_that_has_no_price

    every_share, any_fraction = real_set.name_of_each_code, BrokerProfile(name="any_fraction", fills_in={"regular": ["market"]}, ways={"units": "fractional"})
    as_the_first_session_opens = in_new_york(2021, 1, 4, 9, 31)
    equal_shares = pl.DataFrame({"moment": [as_the_first_session_opens] * len(every_share), "security": every_share, "share": [1.0 / len(every_share)] * len(every_share)}, schema={"moment": MOMENT, "security": pl.String, "share": pl.Float64})
    each_held = account_replayed(real_set, equal_shares, any_fraction, 1_000_000, filled_on="1day", valued_on="1day")
    exits = pl.read_parquet(REFINED_SET / "exits.parquet")
    held_at_the_end = each_held.units_held.filter(pl.col("moment") == each_held.units_held["moment"].max())["security"].to_list()
    no_share_that_left_the_market_is_still_held = not set(held_at_the_end) & set(exits["security"].to_list())
    assert no_share_that_left_the_market_is_still_held and each_held.at_each_close.height == 1316 and each_held.at_each_close["worth"].null_count() == 0
    assert each_held.handed_out_with_no_price["security"].to_list() == [walgreens] and each_held.at_each_close["cash"][-1] > 0.0
    every_split_dividend_spin_off_and_exit_balances = each_held.account_does_not_balance.height == 0 and each_held.changes_by_events.height == 9_347
    assert every_split_dividend_spin_off_and_exit_balances and each_held.time_rule_broken.height == 0


# The fund held while its last close known is above the mean of the last 200 known, and sold when it is not: a
# decision at 16:15 New York time on each session, read through the Context inside the run. It also reads the latest
# consumer prices, and counts its decisions in its state.
class TrendOnTheFund:
    def __init__(self):
        self.counted, self.consumer_prices_read = [], []

    def __call__(self, context):
        context.state["decisions"] = context.state.get("decisions", 0) + 1
        self.counted.append(context.state["decisions"])
        prices = context.series("observations", values=("value",), subjects=["CPIAUCSL"], lookback=1, dataset="macro")["value"].to_list()
        self.consumer_prices_read.append(prices[0] if prices else None)
        closes = context.bars("1day", values=("close",), subjects=[FUND], lookback=200, dataset="sp500")["close"]
        return {FUND: 1.0 if closes.len() > 0 and closes[-1] > closes.mean() else 0.0}


# The reference: the same strategy replayed in plain Python from the set's Parquet files. A close counts from its known
# time, or the end of its day's hours where it has none. Each order fills at the next session's open; a purchase spends
# the money decided, which is the cash there was, and a sale sells every share. The fund's dividends are all known
# before their ex-date starts, and are paid then. The account is valued at each close from the first decision on.
def trend_on_the_fund_replayed_in_plain_python(set_folder, decided_at, starting_cash):
    sessions = pl.read_parquet(set_folder / "sessions.parquet").sort("day")
    bars = pl.read_parquet(sorted((set_folder / "bars_1day").glob("*.parquet")), columns=["security", "day", "open", "close", "close_known_at"]).filter(pl.col("security") == FUND)
    bars = bars.join(sessions.select("day", "after_hours_end"), on="day").sort("day").with_columns(pl.coalesce("close_known_at", "after_hours_end").dt.epoch("ns").alias("known"))
    cash_of_each_ex_date = dict(pl.read_parquet(set_folder / "cash_dividends.parquet").filter(pl.col("security") == FUND).select("ex_date", "cash_per_share").rows())
    days, opens, closes, known = bars["day"].to_list(), bars["open"].to_list(), bars["close"].to_list(), bars["known"].to_list()
    cash, units, waiting, fills, worth = starting_cash, 0.0, None, [], []
    for number, day in enumerate(days):
        cash += units * cash_of_each_ex_date.get(day, 0.0)
        if waiting == "every share":
            cash, fills, units = cash + units * opens[number], fills + [(day, -units, opens[number])], 0.0
        elif waiting is not None:
            spent = min(waiting, cash)
            cash, units, fills = cash - spent, units + spent / opens[number], fills + [(day, spent / opens[number], opens[number])]
        waiting = None
        if number > 0:
            worth.append(cash + units * closes[number])
        moment = decided_at[number]
        known_by_then = [close for close, its_known in zip(closes, known) if its_known <= moment][-200:]
        above = len(known_by_then) > 0 and known_by_then[-1] > sum(known_by_then) / len(known_by_then)
        if above and cash > 0:
            waiting = cash
        elif not above and units > 0:
            waiting = "every share"
    return fills, worth


def test_on_the_real_sets_a_strategy_deciding_inside_the_run_is_the_one_plain_python_replays(real_set):
    macro_folder = DATA / "refined" / "macro"
    if not (macro_folder / "observations.parquet").exists():
        pytest.skip(f"the macro set is not on this machine: {macro_folder}")
    macro = ServedDataset(dataset_declared_in(CONFIGS / "datasets" / "macro.json"), macro_folder, real_set.working_copy)
    at_16_15 = [in_new_york(day.year, day.month, day.day, 16, 15) for day in real_set.days]
    any_fraction = BrokerProfile(name="any_fraction", fills_in={"regular": ["market"]}, ways={"units": "fractional", "event_cash": "as_the_day_starts"})
    strategy = TrendOnTheFund()
    inside = account_replayed(real_set, DecidedInTheRun(decide=strategy, at=at_16_15, securities=(FUND,), also_reads=(macro,)), any_fraction, 10_000, filled_on="1day", valued_on="1day")
    decided_at = [pl.Series([moment], dtype=MOMENT).dt.epoch("ns").item() for moment in at_16_15]
    fills, worth = trend_on_the_fund_replayed_in_plain_python(REFINED_SET, decided_at, 10_000.0)
    of_the_engine = inside.fills.select(pl.col("moment").dt.convert_time_zone("America/New_York").dt.date(), "units", "price").rows()
    assert len(of_the_engine) == len(fills) and len(fills) > 30
    for (day, units, price), (its_day, its_units, its_price) in zip(of_the_engine, fills):
        assert (day, price) == (its_day, its_price) and abs(units / its_units - 1) < 1e-9, day
    assert inside.at_each_close.height == len(worth) == 1315 and ((inside.at_each_close["worth"] / pl.Series(worth)) - 1).abs().max() < 1e-9
    its_state_is_kept_from_one_decision_to_the_next = strategy.counted == list(range(1, 1317))
    assert its_state_is_kept_from_one_decision_to_the_next
    december_2020_s_consumer_prices_as_the_first_decision_knew_them = strategy.consumer_prices_read[0] == 260.817
    assert december_2020_s_consumer_prices_as_the_first_decision_knew_them and strategy.consumer_prices_read[-1] is not None
    last_order_has_no_bar_left = inside.orders_that_traded_nothing.height <= 1
    assert last_order_has_no_bar_left


# A strategy that buys a share at its first moment, and keeps what each holding was worth at each later one.
class WhatEachHoldingWasWorth:
    def __init__(self, security):
        self.security, self.seen = security, []

    def __call__(self, context):
        if not self.seen and not context.portfolio.units:
            self.seen.append(None)
            return {self.security: 1.0}
        self.seen.append((dict(context.portfolio.worth_of_each_holding), context.portfolio.worth, context.portfolio.cash))
        return {}


def test_on_the_real_set_a_decision_counts_what_was_handed_out_as_worth_nothing_until_a_price_of_it_is_known_and_a_dividend_declared_before_its_day_is_paid_as_it_starts(real_set):
    lennar, millrose = "US:LEN@2021-01-04", "US:MRP@2025-02-07"
    any_fraction = BrokerProfile(name="any_fraction", fills_in={"regular": ["market"]}, ways={"units": "fractional", "event_cash": "as_the_day_starts"})
    strategy = WhatEachHoldingWasWorth(lennar)
    moments = [in_new_york(2025, 1, 16, 9, 31), in_new_york(2025, 1, 22, 9, 31), in_new_york(2025, 2, 10, 9, 31)]
    account_replayed(real_set, DecidedInTheRun(decide=strategy, at=moments, securities=(lennar,)), any_fraction, 10_000, filled_on="1day", valued_on="1day", until=in_new_york(2025, 2, 12, 0, 0))
    units = 10_000.0 / close_of(lennar, date(2025, 1, 16))
    day_after_its_ex_date, once_millrose_has_traded = strategy.seen[1], strategy.seen[2]
    assert day_after_its_ex_date == ({lennar: units * close_of(lennar, date(2025, 1, 21)), millrose: None}, units * close_of(lennar, date(2025, 1, 21)), 0.0)
    assert once_millrose_has_traded[0] == {lennar: units * close_of(lennar, date(2025, 2, 7)), millrose: 0.5 * units * close_of(millrose, date(2025, 2, 7))}

    colgate = "US:CL@2021-01-04"
    held = held_from(real_set, colgate, in_new_york(2024, 4, 1, 9, 31), in_new_york(2024, 6, 20, 0, 0))
    units = 10_000.0 / close_of(colgate, date(2024, 4, 1))
    dividend = pl.read_parquet(REFINED_SET / "cash_dividends.parquet").filter((pl.col("security") == colgate) & (pl.col("ex_date") == date(2024, 4, 19)))
    cash_per_share, known_at = dividend["cash_per_share"].item(), dividend["known_at"].item()
    day_before, on_its_ex_date = [held.at_each_close.filter(pl.col("moment") == in_new_york(2024, 4, day, 16, 0)).row(0) for day in (18, 19)]
    declared_five_weeks_before_its_ex_date = known_at == in_new_york(2024, 3, 15, 0, 0)
    paid_as_its_ex_date_starts = day_before[1] == 0.0 and on_its_ex_date[1] == units * cash_per_share
    assert declared_five_weeks_before_its_ex_date and paid_as_its_ex_date_starts and abs(on_its_ex_date[2] / (units * close_of(colgate, date(2024, 4, 19)) + units * cash_per_share) - 1) < 1e-12


# The rate of the latest day on or before a day, among days stated in order with their rates, a percent a year.
def rate_on_or_before(day, stated_days, stated_rates):
    return stated_rates[bisect.bisect_right(stated_days, day) - 1]


# Ten thousand in cash from the first session of 2023 through the year, earning the 3-month T-bill rate (the macro
# set's DTB3) as each day starts. Counted plainly from the series' file: each stretch from one session's pre-market
# start to the next earns the rate of the latest day stated on or before the first of them, over a year of 360 days,
# and is paid at its end, to the last session that starts before the last close.
def test_on_the_real_sets_cash_earns_the_t_bill_rate_of_each_day_as_the_next_starts(real_set):
    macro_folder = DATA / "refined" / "macro"
    if not (macro_folder / "observations.parquet").exists():
        pytest.skip(f"the macro set is not on this machine: {macro_folder}")
    macro = ServedDataset(dataset_declared_in(CONFIGS / "datasets" / "macro.json"), macro_folder, real_set.working_copy)
    first = in_new_york(2023, 1, 3, 9, 31)
    nothing_bought = pl.DataFrame({"moment": [first], "security": [FUND], "share": [0.0]}, schema=DECISIONS)
    profile = broker_profile_declared_in(CONFIGS / "brokers" / "regular_session.json")
    held = account_replayed(real_set, nothing_bought, profile, 10_000, filled_on="1day", valued_on="1day", until=in_new_york(2024, 1, 1, 0, 0), cash_rate=CashRate(macro, "DTB3"))
    observed = pl.read_parquet(macro_folder / "observations.parquet").filter(pl.col("series") == "DTB3").sort("period", "known_at")
    latest = observed.unique("period", keep="last", maintain_order=True).drop_nulls("value")
    stated_days, stated_rates = latest["period"].to_list(), latest["value"].to_list()
    sessions = real_set.sessions.sort("day")
    last_close = held.at_each_close["moment"].dt.epoch("ns").max()
    cash, since, since_day, payments = 10_000.0, pl.Series([first], dtype=MOMENT).dt.epoch("ns").item(), date(2023, 1, 3), 0
    for day, starts in zip(sessions["day"].to_list(), sessions["pre_market_start"].dt.epoch("ns").to_list()):
        if since < starts <= last_close:
            cash += cash * rate_on_or_before(since_day, stated_days, stated_rates) / 100.0 * (starts - since) / (360 * 86_400 * 10**9)
            since, since_day, payments = starts, day, payments + 1
    the_plain_count_gives_the_same_cash = abs(held.at_each_close["cash"][-1] - cash) < 1e-9 * cash and held.interest_paid.height == payments == 249
    assert the_plain_count_gives_the_same_cash and held.account_does_not_balance.height == 0 and held.fills.height == 0
    a_year_at_about_five_percent = 10_500.0 < cash < 10_540.0
    assert a_year_at_about_five_percent, cash
    paid_nothing_where_the_broker_pays_nothing = account_replayed(
        real_set, nothing_bought, dataclasses.replace(profile, ways={"cash_interest": "nothing"}), 10_000, filled_on="1day", valued_on="1day", until=in_new_york(2024, 1, 1, 0, 0),
        cash_rate=CashRate(macro, "DTB3"),
    ).at_each_close["cash"].to_list()
    assert set(paid_nothing_where_the_broker_pays_nothing) == {10_000.0}
    as_the_bill_itself = account_replayed(
        real_set, nothing_bought, profile, 10_000, filled_on="1day", valued_on="1day", until=in_new_york(2024, 1, 1, 0, 0), cash_rate=CashRate(macro, "DTB3", discount_on_a_bill_of_days=91),
    )
    cash, since, since_day = 10_000.0, pl.Series([first], dtype=MOMENT).dt.epoch("ns").item(), date(2023, 1, 3)
    for day, starts in zip(sessions["day"].to_list(), sessions["pre_market_start"].dt.epoch("ns").to_list()):
        if since < starts <= last_close:
            discount = rate_on_or_before(since_day, stated_days, stated_rates) / 100.0
            earned_by_a_bill_of_91_days = 360.0 * ((1.0 - discount * 91 / 360.0) ** (-1.0 / 91) - 1.0)
            cash += cash * earned_by_a_bill_of_91_days * (starts - since) / (360 * 86_400 * 10**9)
            since, since_day = starts, day
    stated_as_a_discount_it_earns_what_the_bill_does = abs(as_the_bill_itself.at_each_close["cash"][-1] - cash) < 1e-9 * cash
    assert stated_as_a_discount_it_earns_what_the_bill_does and 3.0 < cash - held.at_each_close["cash"][-1] < 4.0, cash


# A bill of 91 days quoted at a discount of 5.2% costs 98.6856 for each 100 of its face value. Cash paid the rate the
# bill earns each day, for 91 days, grows as the bill does, to its face value.
def test_cash_paid_the_rate_a_bill_at_a_discount_earns_grows_as_the_bill_does_to_its_face_value():
    price_for_100_of_face_value = 100.0 - 5.2 * 91 / 360
    earned = rate_a_bill_at_a_discount_earns(0.052, 91)
    assert abs(price_for_100_of_face_value * (1 + earned / 360) ** 91 - 100.0) < 1e-10 and round(price_for_100_of_face_value, 4) == 98.6856
    more_than_the_discount_and_less_than_the_bill_s_simple_yield = 0.052 < earned < 0.052 / (1 - 0.052 * 91 / 360)
    assert more_than_the_discount_and_less_than_the_bill_s_simple_yield and rate_a_bill_at_a_discount_earns(0.0, 91) == 0.0
    for no_number_of_days in (0, -91, 91.5):
        with pytest.raises(ValueError, match="a bill a discount is quoted on lasts a whole number of days, one or more"):
            CashRate(None, "DTB3", discount_on_a_bill_of_days=no_number_of_days)


# The oracle (§7.9): a strategy that would hold the fund on each day its close rises, could it read that close. At
# nine each morning of 2022 it asks for every daily bar of the fund up to 2027. The information layer serves none not
# yet known, so it never sees the close of the day it decides on, never learns whether it rises, and never trades.
class Oracle:
    def __init__(self):
        self.newest_day_seen_on_each_day = []

    def __call__(self, context):
        today = pl.Series([context.now], dtype=pl.Int64).cast(MOMENT).dt.convert_time_zone("America/New_York").dt.date().item()
        every_bar = context.bars("1day", values=("close",), subjects=[FUND], until=date(2027, 1, 1))
        closes = dict(zip(every_bar["day"].to_list(), every_bar["close"].to_list()))
        self.newest_day_seen_on_each_day.append((today, max(closes)))
        before = [day for day in closes if day < today]
        if today in closes and before and closes[today] > closes[max(before)]:
            return Decided(shares={FUND: 1.0})
        return None


def test_the_oracle_never_sees_the_close_it_would_trade_on_and_never_trades(real_set):
    days_of_2022 = [day for day in real_set.days if day.year == 2022]
    oracle = Oracle()
    at_nine = DecidedInTheRun(decide=oracle, at=[in_new_york(day.year, day.month, day.day, 9, 0) for day in days_of_2022], securities=(FUND,))
    held = account_replayed(real_set, at_nine, broker_profile_declared_in(CONFIGS / "brokers" / "regular_session.json"), 10_000, filled_on="1day", valued_on="1day")
    never_sees_the_day_it_decides_on = all(newest < today for today, newest in oracle.newest_day_seen_on_each_day)
    assert never_sees_the_day_it_decides_on and len(oracle.newest_day_seen_on_each_day) == len(days_of_2022) == 251 and held.fills.height == 0

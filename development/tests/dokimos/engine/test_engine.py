import bisect
import dataclasses
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from dokimos.broker.profiles import BrokerProfile, broker_profile_declared_in
from dokimos.core.sessions import ALWAYS_OPEN
from dokimos.data.declarations import END_OF_THE_DAY_S_HOURS, Dataset, EventsTable, KnownTime, SeriesTable, StaysTable, WhatAHolderGets, dataset_declared_in
from dokimos.data.universes import Universe
from dokimos.decision.execution.market_orders_for_weights import MarketOrdersForWeights
from dokimos.decision.runner import Decided, DecidedInTheRun, account_replayed
from dokimos.engine.run import CashRate, Order, RunOfADataset, rate_a_bill_at_a_discount_earns, refuse_a_rate_its_dataset_does_not_state_as_a_percentage
from dokimos.information.context import Context, ServedDataset, nanoseconds_since_1970
from dokimos.information.working_copy import WorkingCopy

DATA = Path(__file__).resolve().parents[4] / "archive" / "data"
REFINED_SET = DATA / "refined" / "sp500"
CONFIGS = Path(__file__).resolve().parents[3] / "configs"
MOMENT = pl.Datetime("ns", "UTC")
WHAT_A_FILL_WAS = ("moment", "security", "units", "price", "decided_at", "received_at")
SESSIONS = {"day": pl.Date, "pre_market_start": MOMENT, "session_start": MOMENT, "session_end": MOMENT, "after_hours_end": MOMENT}

MONDAY, TUESDAY, WEDNESDAY = [date(2021, 11, day) for day in (22, 23, 24)]
ONE_MINUTE, ONE_HOUR = timedelta(minutes=1), timedelta(hours=1)
DAYS = SeriesTable(
    name="days", subject="fund", time="date", start="opens_at", interval="1day", price_at_its_start="first", price_at_its_end="last", end="closes_at",
    known_times=(KnownTime(("first",), column="opens_at", step=ONE_MINUTE), KnownTime(("last",), column="published_at")), known_by=END_OF_THE_DAY_S_HOURS,
)
HOURS = SeriesTable(
    name="hours", subject="fund", time="at", start="at", interval="1hour", price_at_its_start="first", price_at_its_end="last", length=ONE_HOUR,
    known_times=(KnownTime(("first", "last"), column="at", step=ONE_HOUR),), known_by=timedelta(0),
)
PAYOUTS = EventsTable(name="payouts", subject="fund", takes_effect="paid_on", known_at="announced_at", values=("amount",), holder_gets=WhatAHolderGets(cash="amount"))
REGROUPINGS = EventsTable(name="regroupings", subject="fund", takes_effect="on", known_at="announced_at", values=("units_after",), holder_gets=WhatAHolderGets(units_for_each_held="units_after"))
HANDOUTS = EventsTable(
    name="handouts", subject="fund", takes_effect="handed_on", known_at="announced_at", values=("units",),
    known_later=(KnownTime(("price",), when_empty=END_OF_THE_DAY_S_HOURS, day="priced_on", served_from="price_served_from"),),
    holder_gets=WhatAHolderGets(units_of_another="units", price_of_one_of_them="price"),
)
CLOSURES = EventsTable(name="closures", subject="fund", takes_effect="closed_on", known_at="announced_at", values=("why",), holder_gets=WhatAHolderGets(unit_is_given_up=True))
FUNDS = Dataset(name="funds", subjects_table="funds", subjects_column="fund", currency_column="currency", sessions="calendar", series=(DAYS, HOURS), events=(PAYOUTS, REGROUPINGS, HANDOUTS, CLOSURES))
ANY_FRACTION_OF_A_UNIT = BrokerProfile(name="any_fraction", currency="USD", fills_in={"regular": ["market"]}, models={"units": "fractional"})


def at(day, hour, minute=0):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=timezone.utc)


# Orders decided beforehand, each (moment, order), handed over at their moment.
class OrdersOfEachMoment:
    def __init__(self, orders):
        self.orders_of_each_moment = {}
        for moment, order in orders:
            self.orders_of_each_moment.setdefault(nanoseconds_since_1970(moment), []).append(order)

    def __call__(self, context):
        return Decided(orders=tuple(self.orders_of_each_moment.get(context.now, ())))


# The moments in the order given.
def ordered(*orders):
    moments = list(dict.fromkeys(moment for moment, order in orders))
    securities = sorted({order.security for moment, order in orders if order.security is not None})
    return DecidedInTheRun(decide=OrdersOfEachMoment(orders), at=moments, securities=tuple(securities))


# Weights decided beforehand, each (moment, security, weight), turned into orders at their moment by `policy`.
class WeightsOfEachMoment:
    def __init__(self, weights, policy):
        self.weights_of_each_moment, self.policy = {}, policy
        for moment, security, weight in weights:
            self.weights_of_each_moment.setdefault(nanoseconds_since_1970(moment), {})[security] = weight

    def __call__(self, context):
        return Decided(orders=tuple(self.policy.orders_for(self.weights_of_each_moment[context.now], context.portfolio)))


# At each of its moments, all its cash into `security`, while it has any.
class AllItsCashIn:
    def __init__(self, security, fractions):
        self.security, self.fractions = security, fractions

    def __call__(self, context):
        cash = context.portfolio.cash
        return Decided(orders=(Order(security=self.security, money=cash, fractions=self.fractions),)) if cash > 0.0 else None


# The units a sum buys at a price, in thousandths of a unit: rounded down after a billionth of a unit is added.
def thousandths_bought(money, price):
    return math.floor((money / price + 1e-9) * 1_000) / 1_000


def funds_in(data_folder):
    folder = data_folder / "refined" / "funds"
    folder.mkdir(parents=True)
    pl.DataFrame({"fund": ["F1", "F2", "F3", "F4", "F5", "F6"], "currency": ["USD"] * 6}).write_parquet(folder / "funds.parquet")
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


# Each day's first value is known a minute after eight, and its last is published at 16:05: the account is valued then,
# as each becomes known. 1,000 bought at Monday's first price, 100, is 10 units, a fill that counts from 8:01; Tuesday's
# payout of 2 a unit is cash as the day starts; two units for one from Wednesday.
def test_an_account_is_replayed_over_a_dataset_s_bars_with_what_its_events_give_and_valued_at_each_official_close(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        held = account_replayed(funds, ordered((at(MONDAY, 8), Order(security="F1", money=1000.0))), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        assert held.fills.select(WHAT_A_FILL_WAS).rows() == [(at(MONDAY, 8, 1), "F1", 10.0, 100.0, at(MONDAY, 8), at(MONDAY, 8))]
        assert held.fills.schema == {
            "moment": MOMENT, "security": pl.String, "units": pl.Float64, "price": pl.Float64, "decided_at": MOMENT, "received_at": MOMENT,
            "kind": pl.String, "fee": pl.Float64, "price_shown": pl.Float64, "order": pl.UInt64, "in_its_bar": pl.String,
        }
        market_order_given_the_first_id = held.fills.select("kind", "fee", "price_shown", "order").rows() == [("market", 0.0, 100.0, 1)]
        assert market_order_given_the_first_id and held.cases_that_cannot_be_told.height == 0
        payout_and_two_units_for_one_whether_or_not_anybody_knew = [(at(MONDAY, 16, 5), 0.0, 1100.0), (at(TUESDAY, 16, 5), 20.0, 20.0 + 10.0 * 121.0), (at(WEDNESDAY, 16, 5), 20.0, 20.0 + 20.0 * 66.0)]
        assert held.at_each_close.rows() == payout_and_two_units_for_one_whether_or_not_anybody_knew
        assert held.at_each_close.schema == {"moment": MOMENT, "cash": pl.Float64, "worth": pl.Float64}
        assert held.units_held.rows() == [(at(MONDAY, 16, 5), "F1", 10.0), (at(TUESDAY, 16, 5), "F1", 10.0), (at(WEDNESDAY, 16, 5), "F1", 20.0)]
        assert held.units_held.schema == {"moment": MOMENT, "security": pl.String, "units": pl.Float64}
        assert held.endings.rows() == [(1, "F1", at(MONDAY, 8), "filled", True)]
        assert held.endings.schema == {"order": pl.UInt64, "security": pl.String, "decided_at": MOMENT, "ending": pl.String, "traded": pl.Boolean}

        # In thousandths of a unit: 1,000 at Monday's last price, 110, buys 9.090 units and leaves 0.10. Tuesday's payout,
        # 18.18, and the 0.10 buy 0.151 at 121 and leave 0.009, which pays no thousandth on Wednesday. Each fill counts
        # from 16:05, as its day's last value is published.
        everything_in_it_each_day = DecidedInTheRun(decide=AllItsCashIn("F1", fractions=True), at=[at(day, 8, 1) for day in (MONDAY, TUESDAY, WEDNESDAY)], securities=("F1",))
        put_back_in = account_replayed(funds, everything_in_it_each_day, ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        assert put_back_in.fills.select("moment", "units", "price").rows() == [(at(MONDAY, 16, 5), 9.09, 110.0), (at(TUESDAY, 16, 5), 0.151, 121.0)]
        cash_left = pytest.approx([0.1, 0.009, 0.009], abs=1e-9)
        worth = pytest.approx([0.1 + 9.09 * 110.0, 0.009 + 9.241 * 121.0, 0.009 + 18.482 * 66.0], abs=1e-9)
        assert (put_back_in.at_each_close["cash"].to_list(), put_back_in.at_each_close["worth"].to_list()) == (cash_left, worth)
        cash_that_pays_no_thousandth_stays_cash = put_back_in.endings.select("order", "ending").rows() == [(1, "filled"), (2, "filled"), (3, "traded nothing")]
        assert cash_that_pays_no_thousandth_stays_cash

        from_tuesday = account_replayed(funds, ordered((at(TUESDAY, 8), Order(security="F1", money=1000.0))), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        it_is_valued_from_its_first_decision_on = from_tuesday.at_each_close["moment"].to_list() == [at(TUESDAY, 16, 5), at(WEDNESDAY, 16, 5)]
        eight_whole_units_at_120_leave_40 = from_tuesday.at_each_close["cash"].to_list() == [40.0, 40.0]
        assert it_is_valued_from_its_first_decision_on and eight_whole_units_at_120_leave_40
        until_tuesday = account_replayed(funds, ordered((at(MONDAY, 8), Order(security="F1", money=1000.0)), (at(MONDAY, 16, 5), Order(lot=1, every_unit=True))), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day", until=at(TUESDAY, 8))
        no_bar_after_its_end_is_read = until_tuesday.endings.select("order", "ending").rows() == [(1, "filled"), (2, "still waiting as the data ends")]
        payout_whose_day_starts_before_the_end_is_paid_and_shown_in_a_last_row = until_tuesday.at_each_close.rows() == [(at(MONDAY, 16, 5), 0.0, 1100.0), (at(TUESDAY, 7), 20.0, 20.0 + 1100.0)]
        assert no_bar_after_its_end_is_read and payout_whose_day_starts_before_the_end_is_paid_and_shown_in_a_last_row


# Out of F2 and into F1 as Monday's last values are published: both orders reach the broker after Monday's bar, and
# meet Tuesday's first prices together. The sale of the 20 units of F2 at 40 comes first and brings in 800; the
# purchase, for a sum of 800, is paid by it: 6 whole units at 120, and 80 left. A purchase for the 1,000 F2 was worth at
# 50 asks for 8 units at 120, which the 800 does not pay: it is refused whole, and the 800 stays cash.
def test_at_one_instant_sales_fill_before_purchases_and_a_close_takes_units_of_its_lot_as_it_is_then(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        as_monday_s_last_values_are_published = at(MONDAY, 16, 5)
        out_of_one_and_into_the_other = ordered(
            (at(MONDAY, 8), Order(security="F2", money=1000.0)), (as_monday_s_last_values_are_published, Order(security="F1", money=800.0)),
            (as_monday_s_last_values_are_published, Order(lot=1, every_unit=True)),
        )
        switched = account_replayed(funds, out_of_one_and_into_the_other, ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        sale_pays_for_the_purchase_which_spends_what_it_brought = [
            (at(MONDAY, 8, 1), "F2", 20.0, 50.0, at(MONDAY, 8), at(MONDAY, 8)),
            (at(TUESDAY, 8, 1), "F2", -20.0, 40.0, as_monday_s_last_values_are_published, as_monday_s_last_values_are_published),
            (at(TUESDAY, 8, 1), "F1", 6.0, 120.0, as_monday_s_last_values_are_published, as_monday_s_last_values_are_published),
        ]
        assert switched.fills.select(WHAT_A_FILL_WAS).rows() == sale_pays_for_the_purchase_which_spends_what_it_brought
        assert switched.endings.select("order", "ending").rows() == [(1, "filled"), (3, "filled"), (2, "filled")]
        assert switched.at_each_close.rows() == [(at(MONDAY, 16, 5), 0.0, 1000.0), (at(TUESDAY, 16, 5), 80.0, 80.0 + 6.0 * 121.0), (at(WEDNESDAY, 16, 5), 80.0, 80.0 + 12.0 * 66.0)]
        not_held_as_it_hands_something_out_it_stops_nothing = switched.units_held.filter(pl.col("moment") == at(WEDNESDAY, 16, 5)).rows() == [(at(WEDNESDAY, 16, 5), "F1", 12.0)]
        assert not_held_as_it_hands_something_out_it_stops_nothing
        for_more_than_the_sale_brings = ordered(
            (at(MONDAY, 8), Order(security="F2", money=1000.0)), (as_monday_s_last_values_are_published, Order(security="F1", money=1000.0)),
            (as_monday_s_last_values_are_published, Order(lot=1, every_unit=True)),
        )
        refused = account_replayed(funds, for_more_than_the_sale_brings, ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        assert refused.fills.select(WHAT_A_FILL_WAS).rows() == sale_pays_for_the_purchase_which_spends_what_it_brought[:2]
        assert refused.endings.select("order", "ending", "traded").rows() == [(1, "filled", True), (3, "filled", True), (2, "refused: the cash does not pay for it", False)]
        assert refused.at_each_close.rows() == [(at(MONDAY, 16, 5), 0.0, 1000.0), (at(TUESDAY, 16, 5), 800.0, 800.0), (at(WEDNESDAY, 16, 5), 800.0, 800.0)]

        half_in_each = ordered((at(MONDAY, 8), Order(security="F3", money=500.0)), (at(MONDAY, 8), Order(security="F1", money=500.0)))
        two_held = account_replayed(funds, half_in_each, ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        assert two_held.fills.select("security", "units", "price").rows() == [("F3", 50.0, 10.0), ("F1", 5.0, 100.0)]
        day_with_no_bar_is_valued_at_the_last_official_price = two_held.at_each_close.rows() == [
            (at(MONDAY, 16, 5), 0.0, 5.0 * 110.0 + 50.0 * 10.0), (at(TUESDAY, 16, 5), 10.0, 10.0 + 5.0 * 121.0 + 50.0 * 10.0),
            (at(WEDNESDAY, 16, 5), 10.0, 10.0 + 10.0 * 66.0 + 50.0 * 12.0),
        ]
        assert day_with_no_bar_is_valued_at_the_last_official_price
        assert two_held.units_held.head(2).rows() == [(at(MONDAY, 16, 5), "F1", 5.0), (at(MONDAY, 16, 5), "F3", 50.0)]
        price_never_served_is_no_price = two_held.handed_out_with_no_price.rows() == [(at(WEDNESDAY, 7), "F3")]
        assert price_never_served_is_no_price

        # Two units for one from Wednesday: lot 1 holds 20. Nine of them, closed before Wednesday's first price, sell at it.
        before_wednesday_s_last_value = at(WEDNESDAY, 7, 30)
        nine_closed_after_two_units_for_one = account_replayed(funds, ordered((at(MONDAY, 8), Order(security="F1", money=1000.0)), (before_wednesday_s_last_value, Order(lot=1, units=-9.0))), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        assert nine_closed_after_two_units_for_one.fills.select("moment", "units", "price").rows()[1] == (at(WEDNESDAY, 8, 1), -9.0, 60.0)


def test_orders_fill_on_finer_bars_than_the_account_is_valued_on_and_only_in_the_session_types_the_profile_names(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        before_the_session = ordered((at(MONDAY, 7, 30), Order(security="F1", money=1000.0)))
        # The hours state nothing finer, so an hour's first value is known as the hour ends: bought at the first value of
        # the hour from eight, the fill counts from nine.
        by_the_hour = account_replayed(funds, before_the_session, ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1hour", valued_on="1day")
        assert by_the_hour.fills.select(WHAT_A_FILL_WAS).rows() == [(at(MONDAY, 9), "F1", 10.0, 100.0, at(MONDAY, 7, 30), at(MONDAY, 7, 30))]
        valued_at_the_day_s_last_value_not_at_an_hour_s = by_the_hour.at_each_close.rows() == [(at(MONDAY, 16, 5), 0.0, 1100.0), (at(TUESDAY, 16, 5), 20.0, 1230.0), (at(WEDNESDAY, 16, 5), 20.0, 1340.0)]
        assert valued_at_the_day_s_last_value_not_at_an_hour_s
        # Where the pre-market fills too: an order that comes before the hour from seven gets its first value, 98, known
        # at eight; one that comes at 7:30, inside it, gets nothing of it, and the first value of the hour from eight.
        early_too = BrokerProfile(name="early_too", currency="USD", fills_in={"pre-market": ["market"], "regular": ["market"]}, models={"units": "fractional"})
        before_the_day_s_hours = ordered((at(MONDAY, 6, 30), Order(security="F1", money=1000.0)))
        assert account_replayed(funds, before_the_day_s_hours, early_too, 1000, "USD", filled_on="1hour", valued_on="1day").fills.select("moment", "price").rows() == [(at(MONDAY, 8), 98.0)]
        assert account_replayed(funds, before_the_session, early_too, 1000, "USD", filled_on="1hour", valued_on="1day").fills.select("moment", "price").rows() == [(at(MONDAY, 9), 100.0)]
        # With 45 minutes of latency the broker has the order at 8:15, inside the hour from eight. The next hour there is
        # runs from 15:00: its first value, 109, known at 16:00, pays for 9 whole units.
        slow = dataclasses.replace(ANY_FRACTION_OF_A_UNIT, models={"units": "fractional", "latency": {"fixed": {"seconds": 45 * 60}}})
        broker_has_it_inside_the_first_hour = account_replayed(funds, before_the_session, slow, 1000, "USD", filled_on="1hour", valued_on="1day").fills.select(WHAT_A_FILL_WAS).rows()
        assert broker_has_it_inside_the_first_hour == [(at(MONDAY, 16), "F1", 9.0, 109.0, at(MONDAY, 7, 30), at(MONDAY, 8, 15))]
        # Valued on the hours, each hour's last value known as it ends. Half of the 10 units, closed at 8:30, inside the
        # hour from eight, sell at the first value of the hour from 15:00, 109. The last value of that hour, 110.50, ends
        # an hour and not the session, so it is no official close, and nothing fills at it.
        halved_inside_the_first_hour = ordered((at(MONDAY, 7, 30), Order(security="F1", money=1000.0)), (at(MONDAY, 8, 30), Order(lot=1, units=-5.0)))
        valued_by_the_hour = account_replayed(funds, halved_inside_the_first_hour, ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1hour", valued_on="1hour")
        closed_inside_the_hour_at_the_next_hour_s_first_value = valued_by_the_hour.fills.select("moment", "units", "price").rows()[1] == (at(MONDAY, 16), -5.0, 109.0)
        assert closed_inside_the_hour_at_the_next_hour_s_first_value
        bar_that_states_its_length_ends_that_long_after_its_start = valued_by_the_hour.at_each_close.rows() == [
            (at(MONDAY, 8), 1000.0, 1000.0), (at(MONDAY, 9), 0.0, 10.0 * 103.0), (at(MONDAY, 16), 545.0, 545.0 + 5.0 * 110.5),
            (at(MONDAY, 17), 545.0, 545.0 + 5.0 * 111.0), (at(TUESDAY, 9), 555.0, 555.0 + 5.0 * 122.0), (at(WEDNESDAY, 7), 555.0, 555.0 + 10.0 * (122.0 / 2.0)),
        ]
        assert bar_that_states_its_length_ends_that_long_after_its_start
        # Valued on the days: an order that comes at 15:30, inside the session's last hour, gets Monday's official
        # close, 110, known at 16:05. 1,000 pays for 9 whole units.
        inside_the_last_hour = ordered((at(MONDAY, 15, 30), Order(security="F1", money=1000.0)))
        at_the_official_close = account_replayed(funds, inside_the_last_hour, ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1hour", valued_on="1day")
        assert at_the_official_close.fills.select("moment", "units", "price", "in_its_bar").rows() == [(at(MONDAY, 16, 5), 9.0, 110.0, "official close")]
    # The same funds, always open: every hour is of that one type, so an order at 6:30 fills at the first hour after it,
    # where the profile names that type, and nowhere where it names the regular session alone. Stating no sessions, they
    # are no market, and no order fills on them.
    other = tmp_path / "always_open"
    folder = funds_in(other)
    with WorkingCopy(other) as working_copy:
        always_open = ServedDataset(Dataset(name="funds", subjects_table="funds", subjects_column="fund", currency_column="currency", sessions=ALWAYS_OPEN, series=(DAYS, HOURS)), folder, working_copy)
        at_any_hour = dataclasses.replace(ANY_FRACTION_OF_A_UNIT, name="at_any_hour", fills_in={ALWAYS_OPEN: ["market"]})
        every_bar_fills = account_replayed(always_open, ordered((at(MONDAY, 6, 30), Order(security="F1", money=1000.0))), at_any_hour, 1000, "USD", filled_on="1hour", valued_on="1day")
        ten_whole_units_at_98_leave_20 = every_bar_fills.at_each_close["cash"].to_list() == [20.0, 20.0, 20.0]
        assert every_bar_fills.fills.select("moment", "price").rows() == [(at(MONDAY, 8), 98.0)] and ten_whole_units_at_98_leave_20
        none_fills = account_replayed(always_open, ordered((at(MONDAY, 6, 30), Order(security="F1", money=1000.0))), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1hour", valued_on="1day")
        assert none_fills.fills.height == 0 and none_fills.endings["ending"].to_list() == ["still waiting as the data ends"]
        no_market = ServedDataset(Dataset(name="funds", subjects_table="funds", subjects_column="fund", currency_column="currency", series=(DAYS, HOURS)), folder, working_copy)
        with pytest.raises(ValueError, match="funds states no sessions, so no order fills on its bars"):
            account_replayed(no_market, ordered((at(MONDAY, 6, 30), Order(security="F1", money=1000.0))), at_any_hour, 1000, "USD", filled_on="1hour", valued_on="1day")


# F1 and F4 are in US dollars, F2 in euros, and F3 states no currency. F4 hands out half a unit of F2 for each held.
# An account in dollars holds F1: 1,000 buys 10 units at 100. It is refused F2 and F3, each named, and F4, which would
# bring it F2. An account in euros is refused at a broker that charges in dollars; at one that charges in euros it
# holds F2: 1,000 buys 20 units at 50.
def test_an_account_holds_only_what_is_in_its_own_currency_at_a_broker_that_charges_in_it(tmp_path):
    folder = funds_in(tmp_path)
    pl.DataFrame({"fund": ["F1", "F2", "F3", "F4", "F5", "F6"], "currency": ["USD", "EUR", None, "USD", "USD", "USD"]}).write_parquet(folder / "funds.parquet")
    gifts = {"fund": pl.String, "handed_on": pl.Date, "announced_at": MOMENT, "units": pl.Float64, "of": pl.String, "price": pl.Float64, "priced_on": pl.Date}
    pl.DataFrame([("F4", WEDNESDAY, None, 0.5, "F2", 8.0, WEDNESDAY)], schema=gifts, orient="row").write_parquet(folder / "gifts.parquet")
    handing_out_another_fund = EventsTable(
        name="gifts", subject="fund", takes_effect="handed_on", known_at="announced_at", values=("units", "of"),
        known_later=(KnownTime(("price",), when_empty=END_OF_THE_DAY_S_HOURS, day="priced_on", served_from="price_served_from"),),
        holder_gets=WhatAHolderGets(units_of_another="units", price_of_one_of_them="price", other="of"),
    )
    buying = {fund: ordered((at(MONDAY, 8), Order(security=fund, money=1000.0))) for fund in ("F1", "F2", "F3", "F4")}
    charging_in_euros = dataclasses.replace(ANY_FRACTION_OF_A_UNIT, name="in_euros", currency="EUR")
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(dataclasses.replace(FUNDS, events=(PAYOUTS, handing_out_another_fund)), folder, working_copy)
        in_dollars = account_replayed(funds, buying["F1"], ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        assert in_dollars.fills.select("security", "units", "price").rows() == [("F1", 10.0, 100.0)]
        with pytest.raises(ValueError, match="the account is in USD, and what it may come to hold is not: F2 is in EUR$"):
            account_replayed(funds, buying["F2"], ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        with pytest.raises(ValueError, match="the account is in USD, and what it may come to hold is not: F3 states no currency$"):
            account_replayed(funds, buying["F3"], ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        with pytest.raises(ValueError, match="the account is in USD, and what it may come to hold is not: F2 is in EUR$"):
            account_replayed(funds, buying["F4"], ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        three_of_them = ordered((at(MONDAY, 8), Order(security="F1", money=300.0)), (at(MONDAY, 8), Order(security="F3", money=300.0)), (at(MONDAY, 8), Order(security="F2", money=300.0)))
        with pytest.raises(ValueError, match="the account is in USD, and what it may come to hold is not: F2 is in EUR, F3 states no currency$"):
            account_replayed(funds, three_of_them, ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        with pytest.raises(ValueError, match="the account is in EUR, and any_fraction charges its fees in USD"):
            account_replayed(funds, buying["F2"], ANY_FRACTION_OF_A_UNIT, 1000, "EUR", filled_on="1day", valued_on="1day")
        in_euros = account_replayed(funds, buying["F2"], charging_in_euros, 1000, "EUR", filled_on="1day", valued_on="1day")
        assert in_euros.fills.select("security", "units", "price").rows() == [("F2", 20.0, 50.0)]
        with pytest.raises(ValueError, match="the account is in EUR, and what it may come to hold is not: F1 is in USD$"):
            account_replayed(funds, buying["F1"], charging_in_euros, 1000, "EUR", filled_on="1day", valued_on="1day")
        with pytest.raises(ValueError, match="an account is in a currency, stated by its code of three capital letters, as USD: not 'dollars'"):
            account_replayed(funds, buying["F1"], ANY_FRACTION_OF_A_UNIT, 1000, "dollars", filled_on="1day", valued_on="1day")
        stating_no_currency = ServedDataset(dataclasses.replace(FUNDS, currency_column=None), folder, working_copy)
        assert stating_no_currency.currency_of_each_subject == {} and funds.currency_of_each_subject == {"F1": "USD", "F2": "EUR", "F3": None, "F4": "USD", "F5": "USD", "F6": "USD"}
        with pytest.raises(ValueError, match="funds states no currency for what it holds, so no account in USD holds it"):
            account_replayed(stating_no_currency, buying["F1"], ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")


# F4, at 20 every day, pays a stock dividend of five units for each hundred held as Tuesday starts.
BONUSES = EventsTable(name="bonuses", subject="fund", takes_effect="on", known_at="announced_at", values=("added",), holder_gets=WhatAHolderGets(units_added_to_each_held="added"))


def test_a_stock_dividend_adds_its_part_of_the_units_held_as_its_day_starts(tmp_path):
    folder = funds_in(tmp_path)
    pl.DataFrame([("F4", TUESDAY, None, 0.05)], schema={"fund": pl.String, "on": pl.Date, "announced_at": MOMENT, "added": pl.Float64}, orient="row").write_parquet(folder / "bonuses.parquet")
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(Dataset(name="funds", subjects_table="funds", subjects_column="fund", currency_column="currency", sessions="calendar", series=(DAYS,), events=(BONUSES,)), folder, working_copy)
        held = account_replayed(funds, ordered((at(MONDAY, 8), Order(security="F4", money=1000.0))), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        fifty_bought_on_monday_are_fifty_two_and_a_half_from_tuesday = held.units_held.select("moment", "units").rows() == [(at(MONDAY, 16, 5), 50.0), (at(TUESDAY, 16, 5), 52.5), (at(WEDNESDAY, 16, 5), 52.5)]
        assert fifty_bought_on_monday_are_fifty_two_and_a_half_from_tuesday and held.at_each_close["worth"].to_list() == [1000.0, 1050.0, 1050.0]


def test_a_replay_stops_where_a_holding_is_given_what_the_account_cannot_take_and_refuses_what_it_cannot_replay(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        handed_out_and_paid_in_cash = account_replayed(funds, ordered((at(MONDAY, 8), Order(security="F2", money=1000.0))), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        half_a_unit_at_8_for_each_held_owed_from_wednesday_s_start_and_paid_as_its_hours_end = handed_out_and_paid_in_cash.at_each_close.rows() == [
            (at(MONDAY, 16, 5), 0.0, 1000.0), (at(TUESDAY, 16, 5), 0.0, 20.0 * 44.0), (at(WEDNESDAY, 16, 5), 0.0, 20.0 * 55.0 + 20.0 * 0.5 * 8.0), (at(WEDNESDAY, 17), 80.0, 80.0 + 20.0 * 55.0),
        ]
        assert half_a_unit_at_8_for_each_held_owed_from_wednesday_s_start_and_paid_as_its_hours_end and handed_out_and_paid_in_cash.handed_out_with_no_price.height == 0
        for fund in ("F4", "F6"):
            with pytest.raises(ValueError, match=fr"{fund} is given something at 2021-11-23 07:00:00\+00:00 the account cannot take: units or cash its dataset leaves empty"):
                account_replayed(funds, ordered((at(MONDAY, 8), Order(security=fund, money=1000.0))), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        bought_after_it = account_replayed(funds, ordered((at(TUESDAY, 8), Order(security="F4", money=1000.0))), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        assert bought_after_it.fills["units"].to_list() == [50.0]
        wound_up_for_nothing = account_replayed(funds, ordered((at(MONDAY, 8), Order(security="F5", money=1000.0))), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        unit_is_given_up_as_its_day_starts = wound_up_for_nothing.at_each_close.rows() == [(at(MONDAY, 16, 5), 0.0, 1000.0), (at(TUESDAY, 16, 5), 0.0, 800.0), (at(WEDNESDAY, 7), 0.0, 0.0)]
        held_until_it_is_wound_up = wound_up_for_nothing.units_held.select("moment", "units").rows() == [(at(MONDAY, 16, 5), 200.0), (at(TUESDAY, 16, 5), 200.0), (at(WEDNESDAY, 7), 0.0)]
        assert unit_is_given_up_as_its_day_starts and held_until_it_is_wound_up
        sold_before_it_is_wound_up = account_replayed(funds, ordered((at(MONDAY, 8), Order(security="F5", money=1000.0)), (at(MONDAY, 16, 5), Order(lot=1, every_unit=True))), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        assert sold_before_it_is_wound_up.fills["units"].to_list() == [200.0, -200.0] and sold_before_it_is_wound_up.at_each_close["cash"].to_list() == [0.0, 1000.0]
        one_decision = ordered((at(MONDAY, 8), Order(security="F1", money=1000.0)))
        with pytest.raises(ValueError, match="funds states no bars of 1week with their open, their close and when a bar ends, so no order fills on them"):
            account_replayed(funds, one_decision, ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1week", valued_on="1day")
        with pytest.raises(ValueError, match="funds states no bars of 1week with the price at their end and when a bar ends, so no account is valued on them"):
            account_replayed(funds, one_decision, ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1week")
        with pytest.raises(ValueError, match="a replay needs a decision, and none is given"):
            account_replayed(funds, ordered(), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        with pytest.raises(KeyError, match="funds lists no F8, F9"):
            account_replayed(funds, ordered(*[(at(MONDAY, 8), Order(security=fund, money=1000.0)) for fund in ("F9", "F8", "F1")]), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        with pytest.raises(ValueError, match="funds holds no bar of 1hour or of 1day for F3"):
            account_replayed(funds, ordered((at(MONDAY, 8), Order(security="F3", money=1000.0))), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1hour", valued_on="1day")
    for stating_less in ({"price_at_its_start": None}, {"price_at_its_end": None}, {"end": None}):
        lacking = tmp_path / f"without_{'_'.join(stating_less)}"
        folder = funds_in(lacking)
        with WorkingCopy(lacking) as working_copy:
            declared = Dataset(name="funds", subjects_table="funds", subjects_column="fund", currency_column="currency", sessions="calendar", series=(dataclasses.replace(DAYS, **stating_less), HOURS))
            with pytest.raises(ValueError, match="funds states no bars of 1day with"):
                account_replayed(ServedDataset(declared, folder, working_copy), ordered((at(MONDAY, 8), Order(security="F1", money=1000.0))), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
    published_backwards = tmp_path / "published_backwards"
    folder = funds_in(published_backwards)
    days = pl.read_parquet(folder / "days.parquet")
    tuesday_s_before_monday_s = pl.when((pl.col("fund") == "F1") & (pl.col("date") == TUESDAY)).then(pl.lit(at(MONDAY, 12)).cast(MOMENT)).otherwise(pl.col("published_at"))
    days.with_columns(tuesday_s_before_monday_s.alias("published_at")).write_parquet(folder / "days.parquet")
    with WorkingCopy(published_backwards) as working_copy:
        with pytest.raises(ValueError, match="days holds prices of one security known before the prices of earlier bars: an account is not valued on them yet"):
            account_replayed(ServedDataset(FUNDS, folder, working_copy), ordered((at(MONDAY, 8), Order(security="F1", money=1000.0))), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
    with_an_empty_first_value = tmp_path / "with_an_empty_first_value"
    folder = funds_in(with_an_empty_first_value)
    hours = pl.read_parquet(folder / "hours.parquet")
    hours.with_columns(pl.when(pl.col("at") == at(MONDAY, 15)).then(None).otherwise(pl.col("first")).alias("first")).write_parquet(folder / "hours.parquet")
    with WorkingCopy(with_an_empty_first_value) as working_copy:
        with pytest.raises(ValueError, match="the bars' open holds an empty value"):
            account_replayed(ServedDataset(FUNDS, folder, working_copy), ordered((at(MONDAY, 8), Order(security="F1", money=1000.0))), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1hour", valued_on="1day")


def test_a_dataset_may_give_its_columns_the_very_names_the_package_gives_the_columns_it_works_on(tmp_path):
    folder = tmp_path / "refined" / "awkward"
    folder.mkdir(parents=True)
    pl.DataFrame({"subject": ["a", "b"], "security": ["USD", "USD"]}).write_parquet(folder / "things.parquet")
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
        name="awkward", subjects_table="things", subjects_column="subject", currency_column="security", sessions="calendar",
        series=(SeriesTable(
            name="prices", subject="units", time="starts", start="starts", interval="1day", price_at_its_start="money", price_at_its_end="money", length=timedelta(hours=8),
            known_times=(KnownTime(("money",), column="growth"),), known_by=timedelta(0),
        ), SeriesTable(
            name="weeks", subject="len", time="starts", start="starts", interval="1week", price_at_its_start="money", price_at_its_end="money", length=timedelta(hours=8),
            known_times=(KnownTime(("money",), column="growth"),), known_by=timedelta(0),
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
        held = account_replayed(awkward, ordered((at(MONDAY, 8), Order(security="a", money=100.0))), ANY_FRACTION_OF_A_UNIT, 100, "USD", filled_on="1day", valued_on="1day")
        assert held.fills.select("units", "price").rows() == [(10.0, 10.0)] and held.at_each_close.rows() == [(at(MONDAY, 16), 0.0, 100.0), (at(TUESDAY, 16), 30.0, 30.0 + 10.0 * 12.0)]
        by_the_week = account_replayed(awkward, ordered((at(MONDAY, 8), Order(security="a", money=100.0))), ANY_FRACTION_OF_A_UNIT, 100, "USD", filled_on="1week", valued_on="1week", until=at(MONDAY, 20))
        assert by_the_week.fills.select("units", "price").rows() == [(10.0, 10.0)] and by_the_week.at_each_close.rows() == [(at(MONDAY, 16), 0.0, 100.0)]


class StrategyThatRemembers:
    def __init__(self, orders_at_each_moment):
        self.orders_at_each_moment, self.seen = orders_at_each_moment, []

    def __call__(self, context):
        context.state["decisions"] = context.state.get("decisions", 0) + 1
        account = context.portfolio
        last_values = context.bars("1day", values=("last",), subjects=["F1"], lookback=2)
        orders = [(order.security, order.money, order.every_unit) for order in account.orders_waiting]
        self.seen.append((context.now, account.cash, account.units, account.worth_of_each_holding, account.fills.height, orders, last_values["last"].to_list(), context.state["decisions"]))
        return Decided(orders=tuple(self.orders_at_each_moment.get(context.now, ())))


def half_in_each_of_the_universe(context):
    return Decided(orders=tuple(Order(security=subject, money=0.5 * context.portfolio.cash) for subject in context.universe()))


def wanting_nothing(context):
    return None


def wanting_what_the_run_may_not_hold(context):
    return Decided(orders=(Order(security="F9", money=1000.0),))


def answering_with_weights(context):
    return {"F1": 1.0}


def failing_to_decide(context):
    raise RuntimeError(f"no decision at {context.now}")


# Bought in thousandths of a unit: Tuesday's payout of 20 buys 0.166 units at 120, and leaves 0.08.
def test_decisions_made_inside_the_run_read_the_context_of_their_moment_with_the_account_in_it(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        nanoseconds = [pl.Series([moment], dtype=MOMENT).dt.epoch("ns").item() for moment in (at(MONDAY, 8), at(TUESDAY, 7, 30))]
        all_of_it, the_payout = Order(security="F1", money=1000.0, fractions=True), Order(security="F1", money=20.0, fractions=True)
        strategy = StrategyThatRemembers({nanoseconds[0]: [all_of_it], nanoseconds[1]: [the_payout]})
        moments = [at(MONDAY, 8), at(MONDAY, 16, 4), at(MONDAY, 16, 5), at(TUESDAY, 7, 30), at(TUESDAY, 9)]
        inside = account_replayed(funds, DecidedInTheRun(decide=strategy, at=moments, securities=("F1",)), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        bought, then_with_the_payout = (at(MONDAY, 8, 1), "F1", 10.0, 100.0, at(MONDAY, 8), at(MONDAY, 8)), (at(TUESDAY, 8, 1), "F1", 0.166, 120.0, at(TUESDAY, 7, 30), at(TUESDAY, 7, 30))
        assert inside.fills.select(WHAT_A_FILL_WAS).rows() == [bought, then_with_the_payout]
        given_in_another_order = account_replayed(funds, ordered((at(TUESDAY, 7, 30), the_payout), (at(MONDAY, 8), all_of_it)), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        decisions_made_beforehand_are_taken_in_the_order_of_their_moments = given_in_another_order.fills.equals(inside.fills)
        assert decisions_made_beforehand_are_taken_in_the_order_of_their_moments
        two_of_the_universe = DecidedInTheRun(decide=half_in_each_of_the_universe, at=[at(MONDAY, 8)], securities=("F1", "F3"), universe=Universe(name="two", dataset="funds", subjects=("F3", "F1")))
        assert account_replayed(funds, two_of_the_universe, ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day").fills.select("security", "units").rows() == [("F1", 5.0), ("F3", 50.0)]
        as_decided_beforehand = account_replayed(funds, ordered((at(MONDAY, 8), all_of_it), (at(TUESDAY, 7, 30), the_payout)), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        same_account_as_the_same_decisions_made_beforehand = inside.fills.equals(as_decided_beforehand.fills) and inside.at_each_close.equals(as_decided_beforehand.at_each_close)
        assert same_account_as_the_same_decisions_made_beforehand
        before_anything = (nanoseconds[0], 1000.0, {}, {}, 0, [], [], 1)
        minute_before_monday_s_last_value_is_published_it_is_valued_at_its_fill_and_no_last_value_is_shown = (
            pl.Series([at(MONDAY, 16, 4)], dtype=MOMENT).dt.epoch("ns").item(), 0.0, {"F1": 10.0}, {"F1": 10.0 * 100.0}, 1, [], [], 2,
        )
        once_published = (pl.Series([at(MONDAY, 16, 5)], dtype=MOMENT).dt.epoch("ns").item(), 0.0, {"F1": 10.0}, {"F1": 10.0 * 110.0}, 1, [], [110.0], 3)
        payout_is_cash_as_tuesday_starts = (nanoseconds[1], 20.0, {"F1": 10.0}, {"F1": 1100.0}, 1, [], [110.0], 4)
        its_order_has_filled_at_the_open = (pl.Series([at(TUESDAY, 9)], dtype=MOMENT).dt.epoch("ns").item(), pytest.approx(0.08, abs=1e-9), {"F1": 10.166}, {"F1": pytest.approx(10.166 * 110.0)}, 2, [], [110.0], 5)
        assert strategy.seen == [
            before_anything, minute_before_monday_s_last_value_is_published_it_is_valued_at_its_fill_and_no_last_value_is_shown, once_published,
            payout_is_cash_as_tuesday_starts, its_order_has_filled_at_the_open,
        ]
        bought_before_the_open = StrategyThatRemembers({pl.Series([at(MONDAY, 7, 30)], dtype=MOMENT).dt.epoch("ns").item(): [Order(security="F1", money=1000.0)]})
        account_replayed(funds, DecidedInTheRun(decide=bought_before_the_open, at=[at(MONDAY, 7, 30), at(MONDAY, 7, 45)], securities=("F1",)), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        order_made_and_not_yet_filled_is_in_the_account = bought_before_the_open.seen[1][5] == [("F1", 1000.0, False)]
        assert order_made_and_not_yet_filled_is_in_the_account
        two_funds = StrategyThatRemembers({nanoseconds[0]: [Order(security="F1", money=500.0), Order(security="F3", money=500.0)]})
        named_but_not_wanted_at_first = account_replayed(funds, DecidedInTheRun(decide=two_funds, at=[at(MONDAY, 8)], securities=("F3", "F1")), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        assert named_but_not_wanted_at_first.fills.select("security", "units").rows() == [("F1", 5.0), ("F3", 50.0)]
        with pytest.raises(ValueError, match=r"the decision of 2021-11-22 08:00:00\+00:00 names F9, which the run was not told it may hold"):
            account_replayed(funds, DecidedInTheRun(decide=wanting_what_the_run_may_not_hold, at=[at(MONDAY, 8)], securities=("F1",)), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        with pytest.raises(TypeError, match=r"the decision of 2021-11-22 08:00:00\+00:00 answers with a dict: a decision answers with a Decided, its orders and cancels, or nothing"):
            account_replayed(funds, DecidedInTheRun(decide=answering_with_weights, at=[at(MONDAY, 8)], securities=("F1",)), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        strategy_may_want_nothing = account_replayed(funds, DecidedInTheRun(decide=wanting_nothing, at=[at(MONDAY, 8)], securities=("F1",)), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        assert strategy_may_want_nothing.fills.height == 0 and strategy_may_want_nothing.at_each_close["worth"].to_list() == [1000.0, 1000.0, 1000.0]
        with pytest.raises(RuntimeError, match="no decision at"):
            account_replayed(funds, DecidedInTheRun(decide=failing_to_decide, at=[at(MONDAY, 8)], securities=("F1",)), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        with pytest.raises(ValueError, match="a replay needs a decision, and none is given"):
            account_replayed(funds, DecidedInTheRun(decide=failing_to_decide, at=[], securities=("F1",)), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        with pytest.raises(KeyError, match="funds lists no F9"):
            account_replayed(funds, DecidedInTheRun(decide=failing_to_decide, at=[at(MONDAY, 8)], securities=("F1", "F9")), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")


class CashAndUnitsSeen:
    def __init__(self, orders_at_each_moment):
        self.orders_at_each_moment, self.seen = orders_at_each_moment, []

    def __call__(self, context):
        self.seen.append((context.portfolio.cash, dict(context.portfolio.units), context.portfolio.fills.height))
        return Decided(orders=tuple(self.orders_at_each_moment.get(context.now, ())))


# F1's first value of Monday, 100, is the value of its first trade from eight, and its table states it as known a minute
# after eight. 1,000 of it ordered at eight is bought at that value. Asked thirty seconds after eight, the strategy is
# not yet shown the purchase: nobody can know that value yet. Asked at 8:01, it is. And a table that states no moment
# by which its bars are known cannot be filled on.
def test_a_fill_is_shown_from_the_moment_its_table_states_its_price_known_and_not_before(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        at_eight = nanoseconds_since_1970(at(MONDAY, 8))
        strategy = CashAndUnitsSeen({at_eight: [Order(security="F1", money=1000.0)]})
        thirty_seconds_after_eight = at(MONDAY, 8) + timedelta(seconds=30)
        asked_at = [at(MONDAY, 8), thirty_seconds_after_eight, at(MONDAY, 8, 1)]
        bought = account_replayed(funds, DecidedInTheRun(decide=strategy, at=asked_at, securities=("F1",)), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")
        assert strategy.seen == [(1000.0, {}, 0), (1000.0, {}, 0), (0.0, {"F1": 10.0}, 1)]
        assert bought.fills.select("moment", "price", "received_at").rows() == [(at(MONDAY, 8, 1), 100.0, at(MONDAY, 8))]
        assert bought.time_rule_broken.height == 0 and bought.late.height == 0
        stating_no_moment_its_bars_are_known_by = dataclasses.replace(FUNDS, series=(dataclasses.replace(DAYS, known_by=None), HOURS))
    other = tmp_path / "with_no_moment_its_bars_are_known_by"
    folder = funds_in(other)
    with WorkingCopy(other) as working_copy:
        undated = ServedDataset(stating_no_moment_its_bars_are_known_by, folder, working_copy)
        with pytest.raises(ValueError, match="funds states no moment by which its bars of 1day are known at the latest, so no order fills on them"):
            account_replayed(undated, ordered((at(MONDAY, 8), Order(security="F1", money=1000.0))), ANY_FRACTION_OF_A_UNIT, 1000, "USD", filled_on="1day", valued_on="1day")


# Asked on Monday at 7:30, before the open, with 1,000 of cash and nothing waiting. Once the run has its answer, 1,000
# of F1 at the market, the same account says that order waits. At 16:05 it says the 10 units bought at 100 are held,
# worth 1,100 at the last value just published, and that nothing waits.
def test_a_run_of_a_dataset_has_one_account_which_says_what_stands_whenever_it_is_asked(tmp_path):
    with WorkingCopy(tmp_path) as working_copy:
        funds = ServedDataset(FUNDS, funds_in(tmp_path), working_copy)
        before_the_open, once_published = [nanoseconds_since_1970(moment) for moment in (at(MONDAY, 7, 30), at(MONDAY, 16, 5))]
        run = RunOfADataset(funds, {"F1"}, [before_the_open, once_published], ANY_FRACTION_OF_A_UNIT, 1000, "USD", "1day", "1day")
        account = run.portfolio
        assert run.forward_to_the_next_decision() == before_the_open
        assert (account.cash, account.units, account.orders_waiting) == (1000.0, {}, ())
        assert run.decided((Order(security="F1", money=1000.0),), (), before_the_open) == [1]
        assert [(order.order, order.security, order.money) for order in account.orders_waiting] == [(1, "F1", 1000.0)]
        assert run.forward_to_the_next_decision() == once_published and run.portfolio is account
        assert (account.cash, account.units, account.worth_of_each_holding, account.orders_waiting) == (0.0, {"F1": 10.0}, {"F1": 1100.0}, ())


def in_new_york(*moment):
    return datetime(*moment, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)


FUND, NVIDIA, AMAZON = "US:SPY@2021-01-04", "US:NVDA@2021-01-04", "US:AMZN@2021-01-04"


@pytest.fixture(scope="module")
def real_set():
    if not (REFINED_SET / "sessions.parquet").exists():
        pytest.skip(f"the refined set is not on this machine: {REFINED_SET}")
    with WorkingCopy(DATA) as working_copy:
        yield ServedDataset(dataset_declared_in(CONFIGS / "datasets" / "sp500.json"), REFINED_SET, working_copy)


# Bought in thousandths of a unit, each day's purchase leaves idle less than a thousandth of a unit costs, at most
# 0.51: so the account stays within 0.51 / 10,000 of the index. That cash buys a thousandth once, on 2022-04-26 at
# 416.10; every other fill after the first is on a dividend's ex-date, and every other day's order trades nothing.
def test_on_the_real_set_everything_held_in_the_fund_with_each_dividend_put_back_in_is_its_total_return_index(real_set):
    first_profile = broker_profile_declared_in(CONFIGS / "brokers" / "regular_session.json")
    minute_after_each_open = (real_set.sessions["session_start"] + ONE_MINUTE).cast(MOMENT)
    in_thousandths = DecidedInTheRun(decide=AllItsCashIn(FUND, fractions=True), at=minute_after_each_open.to_list(), securities=(FUND,))
    fractional = dataclasses.replace(first_profile, models={"units": "fractional", "event_cash": "as_the_day_starts"})
    held = account_replayed(real_set, in_thousandths, fractional, 10_000, "USD", filled_on="1day", valued_on="1day")
    index = Context([real_set], in_new_york(2027, 6, 1, 12, 0)).total_return_index("1day", subjects=[FUND])
    worth = held.at_each_close["worth"]
    assert worth.len() == 1316 and held.at_each_close["moment"].dt.convert_time_zone("America/New_York").dt.date().equals(index["day"], check_names=False)
    furthest_apart = ((worth / 10_000.0) / index["total_return_index"] - 1).abs().max()
    assert held.at_each_close["cash"].max() < 0.52 and furthest_apart < 0.52 / 10_000.0 and 18_947.7 < worth[-1] < 18_947.8
    close_known_at_16_01 = in_new_york(2021, 1, 4, 16, 1)
    assert held.fills.select(WHAT_A_FILL_WAS).row(0) == (close_known_at_16_01, FUND, thousandths_bought(10_000.0, 368.79), 368.79, in_new_york(2021, 1, 4, 9, 31), in_new_york(2021, 1, 4, 9, 31))
    ex_dates = pl.read_parquet(REFINED_SET / "cash_dividends.parquet").filter(pl.col("security") == FUND)["ex_date"].to_list()
    after_the_first = held.fills.slice(1).select(pl.col("moment").dt.convert_time_zone("America/New_York").dt.date().alias("day"), "units", "price")
    each_is_put_back_in_at_the_close_of_its_ex_date = after_the_first.filter(pl.col("day").is_in(ex_dates)).height == len(ex_dates) == 21
    idle_cash_buys_one_thousandth_once = after_the_first.filter(~pl.col("day").is_in(ex_dates)).rows() == [(date(2022, 4, 26), 0.001, 416.1)]
    assert each_is_put_back_in_at_the_close_of_its_ex_date and idle_cash_buys_one_thousandth_once
    assert held.endings.filter(~pl.col("traded"))["ending"].unique().to_list() == ["traded nothing"] and held.endings.height == 1316
    in_whole_units = DecidedInTheRun(decide=AllItsCashIn(FUND, fractions=False), at=minute_after_each_open.to_list(), securities=(FUND,))
    in_whole_shares = account_replayed(real_set, in_whole_units, dataclasses.replace(first_profile, models={"event_cash": "as_the_day_starts"}), 10_000, "USD", filled_on="1day", valued_on="1day")
    assert in_whole_shares.fills["units"].to_list()[0] == 27.0 and in_whole_shares.fills.filter(pl.col("units") != pl.col("units").floor()).height == 0
    cash_stays_idle_until_it_buys_a_share = in_whole_shares.at_each_close["cash"].min() > 0.0 and in_whole_shares.endings.filter(~pl.col("traded")).height > 1000
    assert cash_stays_idle_until_it_buys_a_share and in_whole_shares.at_each_close["worth"][-1] < worth[-1]
    the_checks_of_every_run_find_nothing = all(replayed.time_rule_broken.height == 0 and replayed.account_does_not_balance.height == 0 for replayed in (held, in_whole_shares))
    assert the_checks_of_every_run_find_nothing and held.changes_by_events.height == 21


# Biogen's trading was halted through the whole regular session of 2023-06-09; its first trade came at 19:05, after it.
# The set states that day's close, 308.88, the day before's, with no moment it became known, as on each of its five days
# with no closing auction: it values the account from the end of the day's hours, and no order fills at it. An order at
# noon gets the first price of the next regular session's first minute, 319.40 at 9:30 on 2023-06-12, from 9:31. It reads
# June 2023, on a working copy of its own.
def test_on_the_real_set_no_order_fills_at_the_close_of_a_day_with_no_closing_auction(real_set):
    biogen = "US:BIIB@2021-01-04"
    noon, next_session = in_new_york(2023, 6, 9, 12, 0), in_new_york(2023, 6, 12, 9, 30)
    any_fraction = BrokerProfile(name="any_fraction", currency="USD", fills_in={"regular": ["market"]}, models={"units": "fractional"})
    with WorkingCopy(DATA) as working_copy:
        of_its_own = ServedDataset(dataset_declared_in(CONFIGS / "datasets" / "sp500.json"), REFINED_SET, working_copy)
        decided = ordered((noon, Order(security=biogen, money=10_000.0, fractions=True)))
        bought = account_replayed(of_its_own, decided, any_fraction, 10_000, "USD", filled_on="1min", valued_on="1day", until=in_new_york(2023, 6, 13, 0, 0))
    assert bought.fills.select("moment", "price", "in_its_bar").rows() == [(next_session + timedelta(minutes=1), 319.4, "open")]
    assert bought.time_rule_broken.height == 0 and bought.account_does_not_balance.height == 0


def test_on_the_real_minute_bars_an_order_decided_as_a_minute_ends_fills_at_the_next_minute_s_open(real_set):
    minutes = pl.read_parquet(REFINED_SET / "bars_1min" / "month=2021-03.parquet", columns=["security", "start", "open", "close"]).filter(pl.col("security") == FUND)
    opens, closes = dict(minutes.select("start", "open").rows()), dict(minutes.select("start", "close").rows())
    official_close = pl.read_parquet(REFINED_SET / "bars_1day" / "year=2021.parquet").filter((pl.col("security") == FUND) & (pl.col("day") == date(2021, 3, 10)))["close"].item()
    any_fraction = BrokerProfile(name="any_fraction", currency="USD", fills_in={"regular": ["market"]}, models={"units": "fractional"})
    before_the_session_too = BrokerProfile(name="early_too", currency="USD", fills_in={"pre-market": ["market"], "regular": ["market"]}, models={"units": "fractional"})
    day_after = in_new_york(2021, 3, 12, 0, 0)
    ten, minute_past_ten = in_new_york(2021, 3, 10, 10, 0), in_new_york(2021, 3, 10, 10, 1)
    # Each (moment its fill counts from, its price). Every price of a minute is known as the minute ends, so a fill at
    # a minute's first price counts from that minute's end. An order that comes half a minute into a minute gets nothing
    # of it: the next minute's first price, and in the session's last minute the day's official close, known at 16:01.
    where_each_fills = {
        ten: (minute_past_ten, opens[ten]),
        ten + timedelta(seconds=30): (in_new_york(2021, 3, 10, 10, 2), opens[minute_past_ten]),
        minute_past_ten: (in_new_york(2021, 3, 10, 10, 2), opens[minute_past_ten]),
        in_new_york(2021, 3, 10, 8, 0): (in_new_york(2021, 3, 10, 9, 31), opens[in_new_york(2021, 3, 10, 9, 30)]),
        in_new_york(2021, 3, 10, 16, 0): (in_new_york(2021, 3, 11, 9, 31), opens[in_new_york(2021, 3, 11, 9, 30)]),
        in_new_york(2021, 3, 10, 15, 59, 30): (in_new_york(2021, 3, 10, 16, 1), official_close),
    }
    all_of_it = Order(security=FUND, money=10_000.0, fractions=True)
    for decided_at, (moment, price) in where_each_fills.items():
        bought = account_replayed(real_set, ordered((decided_at, all_of_it)), any_fraction, 10_000, "USD", filled_on="1min", valued_on="1day", until=day_after)
        assert bought.fills.select(WHAT_A_FILL_WAS).rows() == [(moment, FUND, thousandths_bought(10_000.0, price), price, decided_at, decided_at)], decided_at
    at_eight = in_new_york(2021, 3, 10, 8, 0)
    early = account_replayed(real_set, ordered((at_eight, Order(security=FUND, money=10_000.0))), before_the_session_too, 10_000, "USD", filled_on="1min", valued_on="1day", until=day_after)
    assert early.fills.select("moment", "price").rows() == [(in_new_york(2021, 3, 10, 8, 1), opens[at_eight])]
    # Each day's official close is known at 16:01, and the account is valued then.
    bought_at_ten = account_replayed(real_set, ordered((ten, all_of_it)), any_fraction, 10_000, "USD", filled_on="1min", valued_on="1day", until=day_after)
    units = thousandths_bought(10_000.0, opens[ten])
    cash_left = 10_000.0 - units * opens[ten]
    valued_at_the_official_close_not_the_last_minute_s = bought_at_ten.at_each_close.row(0) == (in_new_york(2021, 3, 10, 16, 1), cash_left, cash_left + units * official_close)
    assert valued_at_the_official_close_not_the_last_minute_s and closes[in_new_york(2021, 3, 10, 15, 59)] != official_close
    after_hours_too = BrokerProfile(name="late_too", currency="USD", fills_in={"regular": ["market"], "after-hours": ["market"]}, models={"units": "fractional"})
    after_the_day_s_close, close_of_the_11th = in_new_york(2021, 3, 11, 16, 30), pl.read_parquet(REFINED_SET / "bars_1day" / "year=2021.parquet").filter((pl.col("security") == FUND) & (pl.col("day") == date(2021, 3, 11)))["close"].item()
    bought_after_the_last_close = account_replayed(real_set, ordered((after_the_day_s_close, all_of_it)), after_hours_too, 10_000, "USD", filled_on="1min", valued_on="1day", until=day_after)
    units = thousandths_bought(10_000.0, opens[after_the_day_s_close])
    cash_left = 10_000.0 - units * opens[after_the_day_s_close]
    fill_after_the_last_close_is_shown_in_a_last_row = bought_after_the_last_close.at_each_close.rows() == [(in_new_york(2021, 3, 11, 16, 31), cash_left, cash_left + units * close_of_the_11th)]
    assert fill_after_the_last_close_is_shown_in_a_last_row
    # Bought at the first price of the first after-hours minute, from 16:00, which is known at 16:01 as the day's close is:
    # the fill comes first at that instant, and the one valuing holds it.
    as_the_11th_closes = in_new_york(2021, 3, 11, 16, 0)
    bought_at_that_very_moment = account_replayed(real_set, ordered((as_the_11th_closes, all_of_it)), after_hours_too, 10_000, "USD", filled_on="1min", valued_on="1day", until=day_after)
    units = thousandths_bought(10_000.0, opens[as_the_11th_closes])
    cash_left = 10_000.0 - units * opens[as_the_11th_closes]
    filled_as_the_session_ends_and_valued_as_its_close_is_known = bought_at_that_very_moment.at_each_close.rows() == [(in_new_york(2021, 3, 11, 16, 1), cash_left, cash_left + units * close_of_the_11th)]
    assert filled_as_the_session_ends_and_valued_as_its_close_is_known
    # The same a day earlier, so that the valuing of 16:01 which the fill shares its instant with is not the run's last.
    held_over_a_day = account_replayed(real_set, ordered((in_new_york(2021, 3, 10, 16, 0), all_of_it)), after_hours_too, 10_000, "USD", filled_on="1min", valued_on="1day", until=day_after)
    a_fill_counts_before_the_valuing_of_its_instant = held_over_a_day.at_each_close.height == 2 and held_over_a_day.account_does_not_balance.height == 0
    assert a_fill_counts_before_the_valuing_of_its_instant and held_over_a_day.time_rule_broken.height == 0
    only_march_is_copied = sorted(path.name for path in (real_set.working_copy.folder / real_set.declared_as / "refined" / "sp500" / "bars_1min").iterdir()) == ["month=2021-03.arrow"]
    assert only_march_is_copied


# The most thousandths of a unit `cash` pays at `price`, as the broker counts it: a sum pays what costs no more than a
# billionth beyond it.
def thousandths_paid_by(cash, price):
    thousandths = math.floor((cash / price + 1e-9) * 1_000)
    while thousandths > 0 and thousandths / 1_000 * price > cash + abs(cash) * 1e-9:
        thousandths -= 1
    return thousandths


# The closest whole number of thousandths, the smaller where two are as close.
def closest_thousandths(thousandths):
    below = math.floor(thousandths)
    return below + 1 if thousandths - below > 0.5 else below


# Half in each, decided a minute after the first session of each month opens, in thousandths of a unit. Each share is
# sized at the last close known, in the units of now; no close is known on the set's first morning. Of half the
# account's worth less what is held, each order is the closest number of thousandths: a close from the oldest lots
# first, and a purchase, in the order the weights are given, no more than the cash left pays at that price, the cash
# counting what the closes bring in. Each fills at that day's close, sales before purchases, a purchase short of cash
# taking what the cash pays and dropping the rest, as the broker's model that trims it does. Each purchase is a lot; a
# split rounds each lot down to a thousandth.
def half_in_each_of_two_shares_replayed_in_plain_python(set_folder, first, second, starting_cash):
    bars = pl.read_parquet(sorted((set_folder / "bars_1day").glob("*.parquet")), columns=["security", "day", "close"])
    close_of_each_day = {security: dict(bars.filter(pl.col("security") == security).select("day", "close").rows()) for security in (first, second)}
    cash_of_each_ex_date = dict(pl.read_parquet(set_folder / "cash_dividends.parquet").select(pl.concat_list(pl.col("security"), pl.col("ex_date").cast(pl.String)).list.join(" "), "cash_per_share").rows())
    shares_for_one_on_each_ex_date = dict(pl.read_parquet(set_folder / "splits.parquet").select(pl.concat_list(pl.col("security"), pl.col("ex_date").cast(pl.String)).list.join(" "), "new_shares_per_old_share").rows())
    days = pl.read_parquet(set_folder / "sessions.parquet").sort("day")["day"].to_list()
    cash, lots, fills, worth_at_each_close = starting_cash, {first: [], second: []}, [], []
    for number, day in enumerate(days):
        for security in (first, second):
            held = sum(lots[security]) / 1_000
            cash += held * cash_of_each_ex_date.get(f"{security} {day}", 0.0)
            units_for_one = shares_for_one_on_each_ex_date.get(f"{security} {day}", 1.0)
            lots[security] = [math.floor((units / 1_000 * units_for_one + 1e-9) * 1_000) for units in lots[security]]
        if number > 0 and day.month != days[number - 1].month:
            price_shown = {security: close_of_each_day[security][days[number - 1]] / shares_for_one_on_each_ex_date.get(f"{security} {day}", 1.0) for security in (first, second)}
            worth = cash
            for security in (first, second):
                if lots[security]:
                    worth += sum(lots[security]) / 1_000 * price_shown[security]
            cash_left, sales, purchases = cash, [], []
            for security in (first, second):
                wanted = (0.5 * worth / price_shown[security] - sum(lots[security]) / 1_000) * 1_000
                closed = 0
                for place, units in enumerate(lots[security] if wanted < 0.0 else []):
                    amount = min(units, closest_thousandths(-wanted - closed))
                    if amount == 0:
                        break
                    sales.append((security, place, amount))
                    closed += amount
                    if amount < units or closed >= -wanted:
                        break
                cash_left += closed / 1_000 * price_shown[security]
                if wanted > 0.0:
                    purchases.append((security, wanted))
            bought = []
            for security, wanted in purchases:
                units = min(closest_thousandths(wanted), math.floor(cash_left * (1.0 + 1e-9) * 1_000 / price_shown[security]))
                if units > 0:
                    bought.append((security, units))
                    cash_left -= units / 1_000 * price_shown[security]
            for security, place, units in sales:
                close = close_of_each_day[security][day]
                cash += units / 1_000 * close
                lots[security][place] -= units
                fills.append((day, security, -units / 1_000, close))
            for security in (first, second):
                lots[security] = [units for units in lots[security] if units > 0]
            for security, units in bought:
                close = close_of_each_day[security][day]
                units = min(units, thousandths_paid_by(cash, close))
                if units > 0:
                    cash = max(cash - units / 1_000 * close, 0.0)
                    lots[security].append(units)
                    fills.append((day, security, units / 1_000, close))
        worth = cash
        for security in (first, second):
            held = sum(lots[security]) / 1_000
            if held != 0.0:
                worth += held * close_of_each_day[security][day]
        worth_at_each_close.append(worth)
    return fills, worth_at_each_close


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
    for models in ({"units": "fractional"}, {"units": "fractional", "data_delay": {"fixed": {"seconds": 15 * 60}}}):
        strategy = LastMinuteSeen()
        profile = BrokerProfile(name="feed", currency="USD", fills_in={"regular": ["market"]}, models=models)
        replayed = account_replayed(real_set, DecidedInTheRun(decide=strategy, at=[ten], securities=(FUND,)), profile, 10_000, "USD", filled_on="1min", valued_on="1day", until=day_after)
        seen_and_filled.append((strategy.seen, replayed.fills.select("moment", "price").rows()))
    (seen_live, filled_live), (seen_late, filled_late) = seen_and_filled
    assert seen_live == [in_new_york(2021, 3, 10, 9, 59)] and seen_late == [in_new_york(2021, 3, 10, 9, 44)]
    first_price_of_the_minute_from_ten_known_as_it_ends = [(in_new_york(2021, 3, 10, 10, 1), opens[ten])]
    assert filled_live == filled_late == first_price_of_the_minute_from_ten_known_as_it_ends


def test_on_the_real_set_an_account_kept_half_in_each_of_two_shares_through_their_splits_is_the_one_plain_python_replays(real_set):
    days = real_set.sessions.sort("day")
    first_session_of_each_month = days.filter(pl.col("day").dt.month() != pl.col("day").dt.month().shift(1).fill_null(0))
    minute_after_its_open = (first_session_of_each_month["session_start"] + ONE_MINUTE).cast(MOMENT).to_list()
    half_in_each = WeightsOfEachMoment([(moment, security, 0.5) for moment in minute_after_its_open for security in (AMAZON, NVIDIA)], MarketOrdersForWeights(fractions=True))
    assert len(minute_after_its_open) == 63
    any_fraction = BrokerProfile(name="any_fraction", currency="USD", fills_in={"regular": ["market"]}, models={"units": "fractional", "event_cash": "as_the_day_starts"})
    trimming_what_the_cash_does_not_pay = dataclasses.replace(any_fraction, models={**any_fraction.models, "not_enough_cash": "trimmed"})
    kept = account_replayed(
        real_set, DecidedInTheRun(decide=half_in_each, at=minute_after_its_open, securities=(AMAZON, NVIDIA)), trimming_what_the_cash_does_not_pay, 10_000, "USD", filled_on="1day", valued_on="1day",
    )
    fills, worth_at_each_close = half_in_each_of_two_shares_replayed_in_plain_python(REFINED_SET, AMAZON, NVIDIA, 10_000.0)
    splits = pl.read_parquet(REFINED_SET / "splits.parquet").filter(pl.col("security").is_in([AMAZON, NVIDIA]))
    assert sorted(splits["new_shares_per_old_share"].to_list()) == [4.0, 10.0, 20.0]
    of_the_engine = kept.fills.select(pl.col("moment").dt.convert_time_zone("America/New_York").dt.date(), "security", "units", "price").rows()
    assert of_the_engine == fills and len(fills) > 100
    furthest_apart = ((kept.at_each_close["worth"] / pl.Series(worth_at_each_close)) - 1).abs().max()
    assert kept.at_each_close.height == 1316 == len(worth_at_each_close) and furthest_apart < 1e-9
    assert kept.endings.filter(~pl.col("traded")).height == 0 and kept.at_each_close["worth"][-1] > 40_000
    twitter, as_october_2022_starts = "US:TWTR@2021-01-04", in_new_york(2022, 10, 3, 9, 31)
    all_of_it = Order(security=twitter, money=10_000.0, fractions=True)
    held_to_its_exit = account_replayed(real_set, ordered((as_october_2022_starts, all_of_it)), any_fraction, 10_000, "USD", filled_on="1day", valued_on="1day")
    units, price = held_to_its_exit.fills["units"][0], held_to_its_exit.fills["price"][0]
    cash_left = 10_000.0 - units * price
    given_up_for_54_20_each_as_its_exit_day_starts = held_to_its_exit.at_each_close.row(-1) == (in_new_york(2022, 10, 28, 4, 0), cash_left + units * 54.2, cash_left + units * 54.2)
    its_last_close_known_at_16_04 = in_new_york(2022, 10, 27, 16, 4)
    assert given_up_for_54_20_each_as_its_exit_day_starts and held_to_its_exit.at_each_close.row(-2)[0] == its_last_close_known_at_16_04
    held_until_its_last_close_and_gone_as_its_exit_day_starts = held_to_its_exit.units_held.select("moment", "units").tail(2).rows() == [
        (its_last_close_known_at_16_04, units), (in_new_york(2022, 10, 28, 4, 0), 0.0),
    ]
    assert held_until_its_last_close_and_gone_as_its_exit_day_starts
    sold_on_its_last_day = ordered((as_october_2022_starts, Order(security=twitter, money=10_000.0)), (in_new_york(2022, 10, 27, 9, 31), Order(lot=1, every_unit=True)))
    out_before_it_leaves_the_market = account_replayed(real_set, sold_on_its_last_day, any_fraction, 10_000, "USD", filled_on="1day", valued_on="1day")
    assert out_before_it_leaves_the_market.fills.select(pl.col("moment").dt.convert_time_zone("America/New_York").dt.date(), "price").rows()[1] == (date(2022, 10, 27), 53.7)


# The fund kept at `weight` times the account's worth, decided a minute after each session opens, in thousandths of a
# unit, at a broker that requires `part` of what is held to be the account's own money and charges nothing for a loan.
# Its units are sized at the last close known; no close is known on the set's first morning. Too many are closed from
# the oldest lots first. Too few are bought, no more than the room pays at that price: the account's own money that
# what it holds does not tie up, over the part required. Each order fills at that day's close, where a purchase takes
# the most thousandths the account's own money carries with what it holds valued at that close, and drops the rest, as
# the broker's model that trims it does. Each purchase is a lot. A dividend is paid as its day starts.
def the_fund_at_a_weight_replayed_in_plain_python(set_folder, weight, part, starting_cash):
    bars = pl.read_parquet(sorted((set_folder / "bars_1day").glob("*.parquet")), columns=["security", "day", "close"]).filter(pl.col("security") == FUND)
    close_of_each_day = dict(bars.select("day", "close").rows())
    cash_of_each_ex_date = dict(pl.read_parquet(set_folder / "cash_dividends.parquet").filter(pl.col("security") == FUND).select("ex_date", "cash_per_share").rows())
    days = pl.read_parquet(set_folder / "sessions.parquet").sort("day")["day"].to_list()
    cash, lots, fills, cash_at_each_close, worth_at_each_close = starting_cash, [], [], [], []
    for number, day in enumerate(days):
        cash += sum(lots) / 1_000 * cash_of_each_ex_date.get(day, 0.0)
        close = close_of_each_day[day]
        if number > 0:
            shown = close_of_each_day[days[number - 1]]
            held = sum(lots) / 1_000 * shown
            wanted = (weight * (cash + held) / shown - sum(lots) / 1_000) * 1_000
            room = max(cash + held * (1.0 - part), 0.0) / part
            sales, closed = [], 0
            for place, units in enumerate(lots if wanted < 0.0 else []):
                amount = min(units, closest_thousandths(-wanted - closed))
                if amount == 0:
                    break
                sales.append((place, amount))
                closed += amount
                if amount < units or closed >= -wanted:
                    break
            for place, units in sales:
                cash += units / 1_000 * close
                lots[place] -= units
                fills.append((day, FUND, -units / 1_000, close))
            lots = [units for units in lots if units > 0]
            if wanted > 0.0:
                units = min(closest_thousandths(wanted), math.floor(room * (1.0 + 1e-9) * 1_000 / shown))
                not_tied_up = cash + sum(lots) / 1_000 * close * (1.0 - part)
                units = min(units, thousandths_paid_by(not_tied_up / part, close))
                if units > 0:
                    cost = units / 1_000 * close
                    cash = max(cash - cost, 0.0) if cost <= cash + abs(cash) * 1e-9 else cash - cost
                    lots.append(units)
                    fills.append((day, FUND, units / 1_000, close))
        cash_at_each_close.append(cash)
        worth_at_each_close.append(cash + sum(lots) / 1_000 * close)
    return fills, cash_at_each_close, worth_at_each_close


def the_fund_kept_at(weight, models, real_set):
    minute_after_each_open = (real_set.sessions.sort("day")["session_start"] + ONE_MINUTE).cast(MOMENT).to_list()
    at_the_weight = WeightsOfEachMoment([(moment, FUND, weight) for moment in minute_after_each_open], MarketOrdersForWeights(fractions=True))
    profile = BrokerProfile(name="any_fraction", currency="USD", fills_in={"regular": ["market"]}, models={"units": "fractional", "event_cash": "as_the_day_starts", "not_enough_cash": "trimmed", **models})
    return account_replayed(real_set, DecidedInTheRun(decide=at_the_weight, at=minute_after_each_open, securities=(FUND,)), profile, 10_000, "USD", filled_on="1day", valued_on="1day")


# Stated again a minute after each of the 1,316 sessions opens, and first traded on 2021-01-05, at the close of 371.33.
# At a broker that lends nothing, the account's worth in the fund: 10,000 pays 26.930 units, and 32 small purchases
# follow, 21 on a dividend's day with what it paid and 11 the session after, of a thousandth or two with what was left.
# At one that lends half of what is held, and charges nothing for a loan, twice its worth: 10,000 of its own carries
# 20,000, so 53.860 units for 19,999.83, a loan of 9,999.83. It buys after a rise and sells after a fall, and its cash
# is a loan from then on. A purchase sized at the last close takes what the account carries at the close it fills at:
# 176 are cut, and 157 buy nothing.
def test_on_the_real_set_the_fund_kept_at_once_and_at_twice_the_account_s_worth_is_the_one_plain_python_replays(real_set):
    lends_half = {"margin": {"by_percentage": {"percentage_for_a_purchase": 50.0, "percentage_while_held": 25.0}}, "loan_interest": "nothing"}
    for weight, part, models, first_units, purchases, sales, cut, buying_nothing, least_cash, worth_at_the_end in (
        (1.0, 1.0, {}, 26.93, 33, 0, 3, 0, 0.01, 18_818.13),
        (2.0, 0.5, lends_half, 53.86, 564, 814, 176, 157, -35_007.60, 30_688.24),
    ):
        kept = the_fund_kept_at(weight, models, real_set)
        fills, cash_at_each_close, worth_at_each_close = the_fund_at_a_weight_replayed_in_plain_python(REFINED_SET, weight, part, 10_000.0)
        of_the_engine = kept.fills.select(pl.col("moment").dt.convert_time_zone("America/New_York").dt.date(), "security", "units", "price").rows()
        assert of_the_engine == fills and fills[0] == (date(2021, 1, 5), FUND, first_units, 371.33)
        assert (sum(units > 0 for day, security, units, price in fills), sum(units < 0 for day, security, units, price in fills)) == (purchases, sales)
        furthest_apart = ((kept.at_each_close["worth"] / pl.Series(worth_at_each_close)) - 1).abs().max()
        assert kept.at_each_close.height == 1316 == len(worth_at_each_close) and furthest_apart < 1e-9 and kept.account_does_not_balance.height == 0
        assert abs(kept.at_each_close["cash"][1] - (10_000.0 - first_units * 371.33)) < 1e-9
        assert least_cash < kept.at_each_close["cash"].min() < least_cash + 0.01 and worth_at_the_end < kept.at_each_close["worth"][-1] < worth_at_the_end + 0.01
        ended = dict(kept.endings.group_by("ending").len().rows())
        assert (ended.get("filled in part, the rest dropped", 0), ended.get("refused: its own money does not carry it", 0)) == (cut, buying_nothing)


# The fund kept sold short for the account's whole worth, decided a minute after each session opens, in thousandths of
# a unit, at a broker that requires the whole of what is short to be the account's own money and charges nothing for
# it. Its own money is its cash less what it is short of, and each lot sold short is kept as the thousandths it is
# short of. The units are sized at the last close known; no close is known on the set's first morning. Short of too
# many, the oldest lots are bought back first. Short of too few, more are sold short, for no more than its own money
# that what it is short of does not tie up at that price. Each order fills at that day's close, where a short sale takes
# the most thousandths its own money carries with what it is short of valued at that close, and drops the rest, as the
# broker's model that trims it does. Each short sale is a lot. The account pays the fund's dividend as its day starts.
def the_fund_sold_short_for_the_account_s_worth_replayed_in_plain_python(set_folder, starting_cash):
    bars = pl.read_parquet(sorted((set_folder / "bars_1day").glob("*.parquet")), columns=["security", "day", "close"]).filter(pl.col("security") == FUND)
    close_of_each_day = dict(bars.select("day", "close").rows())
    cash_of_each_ex_date = dict(pl.read_parquet(set_folder / "cash_dividends.parquet").filter(pl.col("security") == FUND).select("ex_date", "cash_per_share").rows())
    days = pl.read_parquet(set_folder / "sessions.parquet").sort("day")["day"].to_list()
    cash, lots, fills, cash_at_each_close, worth_at_each_close = starting_cash, [], [], [], []
    for number, day in enumerate(days):
        cash -= sum(lots) / 1_000 * cash_of_each_ex_date.get(day, 0.0)
        close = close_of_each_day[day]
        if number > 0:
            shown = close_of_each_day[days[number - 1]]
            short_of = sum(lots) / 1_000 * shown
            more_to_be_short_of = (1.0 * (cash - short_of) / shown - sum(lots) / 1_000) * 1_000
            bought_back, closed = [], 0
            for place, units in enumerate(lots if more_to_be_short_of < 0.0 else []):
                amount = min(units, closest_thousandths(-more_to_be_short_of - closed))
                if amount == 0:
                    break
                bought_back.append((place, amount))
                closed += amount
                if amount < units or closed >= -more_to_be_short_of:
                    break
            for place, units in bought_back:
                cash -= units / 1_000 * close
                lots[place] -= units
                fills.append((day, FUND, units / 1_000, close))
            lots = [units for units in lots if units > 0]
            if more_to_be_short_of > 0.0:
                not_tied_up_as_shown = max(cash - 2.0 * short_of, 0.0)
                units = min(closest_thousandths(more_to_be_short_of), math.floor(not_tied_up_as_shown * (1.0 + 1e-9) * 1_000 / shown))
                not_tied_up_at_the_close = cash - 2.0 * (sum(lots) / 1_000 * close)
                units = min(units, thousandths_paid_by(not_tied_up_at_the_close, close))
                if units > 0:
                    cash += units / 1_000 * close
                    lots.append(units)
                    fills.append((day, FUND, -units / 1_000, close))
        cash_at_each_close.append(cash)
        worth_at_each_close.append(cash - sum(lots) / 1_000 * close)
    return fills, cash_at_each_close, worth_at_each_close


# Stated again a minute after each of the 1,316 sessions opens, and first traded on 2021-01-05, at the close of 371.33:
# 10,000 of its own carries 26.930 units sold short, for 9,999.92, which leaves 19,999.92 of cash; 26.931 would be
# 10,000.29. The fund then rises to 373.55, where the account is worth 9,940.22, the price of 26.610 units: on 2021-01-07
# it buys 0.320 back, at that day's close of 379.10. It buys back after a rise and sells more short after a fall. A
# short sale sized at the last close takes what the account carries at the close it fills at: 131 are cut, and 189 sell
# nothing. It never holds a unit, and its cash never goes below nought.
def test_on_the_real_set_the_fund_kept_sold_short_for_the_account_s_worth_is_the_one_plain_python_replays(real_set):
    kept = the_fund_kept_at(-1.0, {"short_selling": "always", "loan_interest": "nothing"}, real_set)
    fills, cash_at_each_close, worth_at_each_close = the_fund_sold_short_for_the_account_s_worth_replayed_in_plain_python(REFINED_SET, 10_000.0)
    of_the_engine = kept.fills.select(pl.col("moment").dt.convert_time_zone("America/New_York").dt.date(), "security", "units", "price").rows()
    assert of_the_engine == fills and fills[:2] == [(date(2021, 1, 5), FUND, -26.93, 371.33), (date(2021, 1, 7), FUND, 0.32, 379.1)]
    bought_back_and_sold_short = (sum(units > 0 for day, security, units, price in fills), sum(units < 0 for day, security, units, price in fills))
    assert bought_back_and_sold_short == (904, 405)
    furthest_apart = ((kept.at_each_close["worth"] / pl.Series(worth_at_each_close)) - 1).abs().max()
    assert kept.at_each_close.height == 1316 == len(worth_at_each_close) and furthest_apart < 1e-9
    assert kept.account_does_not_balance.height == 0 and kept.time_rule_broken.height == 0
    assert abs(kept.at_each_close["cash"][1] - (10_000.0 + 26.93 * 371.33)) < 1e-9 and abs(kept.at_each_close["worth"][2] - (10_000.0 + 26.93 * 371.33 - 26.93 * 373.55)) < 1e-9
    assert 4_638.75 < kept.at_each_close["worth"][-1] < 4_638.76 and kept.at_each_close["cash"].min() > 0.0 and kept.units_held["units"].max() <= 0.0
    ended = dict(kept.endings.group_by("ending").len().rows())
    assert (ended.get("filled in part, the rest dropped", 0), ended.get("refused: its own money does not carry it", 0)) == (131, 189)


def close_of(security, day):
    return pl.read_parquet(REFINED_SET / "bars_1day" / f"year={day.year}.parquet").filter((pl.col("security") == security) & (pl.col("day") == day))["close"].item()


class CashAndTheReceivableSeen:
    def __init__(self):
        self.seen = []

    def __call__(self, context):
        self.seen.append((context.portfolio.cash, context.portfolio.receivable))
        return Decided(orders=(Order(security=FUND, money=10_000.0, fractions=True),)) if len(self.seen) == 1 else None


def test_on_the_real_set_a_dividend_is_owed_from_its_ex_date_and_paid_on_its_pay_date_and_a_decision_sees_it_owed(real_set):
    dividend = pl.read_parquet(REFINED_SET / "cash_dividends.parquet").filter((pl.col("security") == FUND) & (pl.col("ex_date") == date(2021, 3, 19))).row(0, named=True)
    assert dividend["pay_date"] == date(2021, 4, 30)
    moments = [in_new_york(2021, 3, 1, 9, 31), in_new_york(2021, 3, 22, 9, 31), in_new_york(2021, 5, 3, 9, 31)]
    by_the_pay_date = BrokerProfile(name="as_brokers_pay", currency="USD", fills_in={"regular": ["market"]}, models={"units": "fractional"})
    seen = CashAndTheReceivableSeen()
    held = account_replayed(real_set, DecidedInTheRun(decide=seen, at=moments, securities=(FUND,)), by_the_pay_date, 10_000, "USD", filled_on="1day", valued_on="1day", until=in_new_york(2021, 5, 4, 0, 0))
    units, price = held.fills["units"][0], held.fills["price"][0]
    owed, cash_left = units * dividend["cash_per_share"], 10_000.0 - units * price
    at_each_close = {moment.astimezone(ZoneInfo("America/New_York")).date(): (cash, worth) for moment, cash, worth in held.at_each_close.rows()}
    its_worth_counts_it_from_its_ex_date = at_each_close[date(2021, 3, 19)][0] == cash_left and abs(at_each_close[date(2021, 3, 19)][1] - (cash_left + units * close_of(FUND, date(2021, 3, 19)) + owed)) < 1e-6
    its_cash_comes_on_its_pay_date = at_each_close[date(2021, 4, 29)][0] == cash_left and abs(at_each_close[date(2021, 4, 30)][0] - (cash_left + owed)) < 1e-9
    assert its_worth_counts_it_from_its_ex_date and its_cash_comes_on_its_pay_date
    seen_owed, seen_paid = seen.seen[1], seen.seen[2]
    decision_sees_it_beside_its_cash_until_it_is_paid = seen_owed[0] == cash_left and abs(seen_owed[1] - owed) < 1e-9 and abs(seen_paid[0] - (cash_left + owed)) < 1e-9 and seen_paid[1] == 0.0
    assert decision_sees_it_beside_its_cash_until_it_is_paid and held.cash_paid_with_no_pay_date.height == 0
    as_an_index_counts_it = BrokerProfile(name="as_an_index", currency="USD", fills_in={"regular": ["market"]}, models={"units": "fractional", "event_cash": "as_the_day_starts"})
    on_its_ex_date = account_replayed(
        real_set, DecidedInTheRun(decide=CashAndTheReceivableSeen(), at=moments, securities=(FUND,)), as_an_index_counts_it, 10_000, "USD", filled_on="1day", valued_on="1day",
        until=in_new_york(2021, 5, 4, 0, 0),
    )
    paid_as_its_ex_date_starts = {moment.astimezone(ZoneInfo("America/New_York")).date(): cash for moment, cash, worth in on_its_ex_date.at_each_close.rows()}[date(2021, 3, 19)]
    assert abs(paid_as_its_ex_date_starts - (cash_left + owed)) < 1e-9


def test_on_the_real_set_the_cash_of_a_dividend_with_no_pay_date_is_paid_as_its_day_starts_and_listed(real_set):
    freeport = "US:FCX@2021-01-04"
    no_pay_date = pl.read_parquet(REFINED_SET / "cash_dividends.parquet").filter((pl.col("security") == freeport) & (pl.col("ex_date") == date(2023, 1, 12))).row(0, named=True)
    assert no_pay_date["pay_date"] is None
    by_the_pay_date = BrokerProfile(name="as_brokers_pay", currency="USD", fills_in={"regular": ["market"]}, models={"units": "fractional"})
    held = account_replayed(
        real_set, ordered((in_new_york(2023, 1, 3, 9, 31), Order(security=freeport, money=10_000.0, fractions=True))), by_the_pay_date, 10_000, "USD", filled_on="1day", valued_on="1day",
        until=in_new_york(2023, 1, 20, 0, 0),
    )
    listed = held.cash_paid_with_no_pay_date.with_columns(pl.col("moment").dt.convert_time_zone("America/New_York").dt.date()).rows()
    units, cash_left = held.fills["units"][0], 10_000.0 - held.fills["units"][0] * held.fills["price"][0]
    paid_as_its_ex_date_starts = {moment.astimezone(ZoneInfo("America/New_York")).date(): cash for moment, cash, worth in held.at_each_close.rows()}[date(2023, 1, 12)]
    assert listed == [(date(2023, 1, 12), freeport)] and abs(paid_as_its_ex_date_starts - (cash_left + units * no_pay_date["cash_per_share"])) < 1e-9


def held_from(real_set, security, decided_at, until):
    any_fraction = BrokerProfile(name="any_fraction", currency="USD", fills_in={"regular": ["market"]}, models={"units": "fractional", "event_cash": "as_the_day_starts"})
    return account_replayed(real_set, ordered((decided_at, Order(security=security, money=10_000.0, fractions=True))), any_fraction, 10_000, "USD", filled_on="1day", valued_on="1day", until=until)


# A day's valuing is written as its last price becomes known, which its dataset states for each day.
def on_the_day(table, day):
    return table.filter(pl.col("moment").dt.convert_time_zone("America/New_York").dt.date() == day)


# Each bought a minute after an open, at that day's close, in thousandths of a unit; what an event hands out is rounded
# down to a thousandth.
def test_on_the_real_set_a_spin_off_is_held_where_it_is_a_security_of_the_set_and_paid_in_cash_at_its_price_where_it_is_not(real_set):
    ibm, kyndryl = "US:IBM@2021-01-04", "US:KD@2021-11-04"
    held = held_from(real_set, ibm, in_new_york(2021, 11, 1, 9, 31), in_new_york(2021, 11, 6, 0, 0))
    units = thousandths_bought(10_000.0, close_of(ibm, date(2021, 11, 1)))
    cash_left = 10_000.0 - units * close_of(ibm, date(2021, 11, 1))
    assert held.fills.select("security", "units").rows() == [(ibm, units)]
    on_the_4th = on_the_day(held.units_held, date(2021, 11, 4)).select("security", "units").rows()
    a_fifth_of_a_kyndryl_share_for_each_ibm_share = thousandths_bought(0.2 * units, 1.0)
    assert dict(on_the_4th) == {ibm: units, kyndryl: a_fifth_of_a_kyndryl_share_for_each_ibm_share}
    worth_on_the_4th = on_the_day(held.at_each_close, date(2021, 11, 4))["worth"].item()
    assert abs(worth_on_the_4th / (cash_left + units * 120.85 + a_fifth_of_a_kyndryl_share_for_each_ibm_share * close_of(kyndryl, date(2021, 11, 4))) - 1) < 1e-12

    dell = "US:DELL@2021-01-04"
    held = held_from(real_set, dell, in_new_york(2021, 10, 29, 9, 31), in_new_york(2021, 11, 5, 0, 0))
    units = thousandths_bought(10_000.0, close_of(dell, date(2021, 10, 29)))
    cash_left = 10_000.0 - units * close_of(dell, date(2021, 10, 29))
    vmware_is_no_security_of_the_set_so_its_worth_is_owed = units * 0.440626 * 125.59
    on_the_2nd, on_the_3rd = on_the_day(held.at_each_close, date(2021, 11, 2)), on_the_day(held.at_each_close, date(2021, 11, 3))
    owed_and_held = cash_left + units * close_of(dell, date(2021, 11, 2)) + vmware_is_no_security_of_the_set_so_its_worth_is_owed
    counted_in_the_worth_before_it_is_paid = on_the_2nd["cash"].item() == cash_left and abs(on_the_2nd["worth"].item() / owed_and_held - 1) < 1e-12
    paid_as_the_ex_date_s_hours_end_when_its_price_is_known = abs(on_the_3rd["cash"].item() / (cash_left + vmware_is_no_security_of_the_set_so_its_worth_is_owed) - 1) < 1e-12
    assert counted_in_the_worth_before_it_is_paid and paid_as_the_ex_date_s_hours_end_when_its_price_is_known

    lennar, millrose = "US:LEN@2021-01-04", "US:MRP@2025-02-07"
    held = held_from(real_set, lennar, in_new_york(2025, 1, 16, 9, 31), in_new_york(2025, 2, 12, 0, 0))
    units = thousandths_bought(10_000.0, close_of(lennar, date(2025, 1, 16)))
    cash_left, half_a_millrose_share_for_each = 10_000.0 - units * close_of(lennar, date(2025, 1, 16)), thousandths_bought(0.5 * units, 1.0)
    on_its_ex_date = on_the_day(held.at_each_close, date(2025, 1, 21))["worth"].item()
    valued_at_the_price_stated = cash_left + units * close_of(lennar, date(2025, 1, 21)) + half_a_millrose_share_for_each * 23.49
    before_millrose_first_trades_its_holding_is_valued_at_the_price_stated = abs(on_its_ex_date / valued_at_the_price_stated - 1) < 1e-12
    assert before_millrose_first_trades_its_holding_is_valued_at_the_price_stated
    assert on_the_day(held.units_held, date(2025, 1, 21)).filter(pl.col("security") == millrose)["units"].to_list() == [half_a_millrose_share_for_each]


def test_on_the_real_set_an_exit_gives_up_the_share_for_what_it_paid_and_every_share_can_be_held_through_the_whole_set(real_set):
    walgreens = "US:WBA@2021-01-04"
    held = held_from(real_set, walgreens, in_new_york(2025, 8, 1, 9, 31), None)
    units = thousandths_bought(10_000.0, close_of(walgreens, date(2025, 8, 1)))
    cash = 10_000.0 - units * close_of(walgreens, date(2025, 8, 1)) + units * 11.45
    as_its_exit_day_starts = in_new_york(2025, 8, 29, 4, 0)
    paid_11_45_in_cash_and_a_right_that_has_no_price = held.at_each_close.row(-1) == (as_its_exit_day_starts, cash, cash) and held.handed_out_with_no_price.rows() == [(as_its_exit_day_starts, walgreens)]
    assert paid_11_45_in_cash_and_a_right_that_has_no_price

    every_share, any_fraction = real_set.name_of_each_code, BrokerProfile(name="any_fraction", currency="USD", fills_in={"regular": ["market"]}, models={"units": "fractional"})
    as_the_first_session_opens = in_new_york(2021, 1, 4, 9, 31)
    equal_sums = ordered(*[(as_the_first_session_opens, Order(security=security, money=1.0 / len(every_share) * 1_000_000.0, fractions=True)) for security in every_share])
    each_held = account_replayed(real_set, equal_sums, any_fraction, 1_000_000, "USD", filled_on="1day", valued_on="1day")
    exits = pl.read_parquet(REFINED_SET / "exits.parquet")
    held_at_the_end = each_held.units_held.filter(pl.col("moment") == each_held.units_held["moment"].max())["security"].to_list()
    no_share_that_left_the_market_is_still_held = not set(held_at_the_end) & set(exits["security"].to_list())
    days_valued = each_held.at_each_close["moment"].dt.convert_time_zone("America/New_York").dt.date().n_unique()
    assert no_share_that_left_the_market_is_still_held and days_valued == 1316 and each_held.at_each_close["worth"].null_count() == 0
    assert each_held.handed_out_with_no_price["security"].to_list() == [walgreens] and each_held.at_each_close["cash"][-1] > 0.0
    every_split_dividend_spin_off_and_exit_balances = each_held.account_does_not_balance.height == 0 and each_held.changes_by_events.height == 9_347
    assert every_split_dividend_spin_off_and_exit_balances and each_held.time_rule_broken.height == 0


class TrendOnTheFund:
    def __init__(self):
        self.counted, self.consumer_prices_read = [], []

    def __call__(self, context):
        context.state["decisions"] = context.state.get("decisions", 0) + 1
        self.counted.append(context.state["decisions"])
        prices = context.series("observations", values=("value",), subjects=["CPIAUCSL"], lookback=1, dataset="macro")["value"].to_list()
        self.consumer_prices_read.append(prices[0] if prices else None)
        closes = context.bars("1day", values=("close",), subjects=[FUND], lookback=200, dataset="sp500")["close"]
        if closes.len() > 0 and closes[-1] > closes.mean():
            cash = context.portfolio.cash
            return Decided(orders=(Order(security=FUND, money=cash, fractions=True),)) if cash > 0.0 else None
        return Decided(orders=tuple(Order(lot=lot.lot, every_unit=True) for lot in context.portfolio.lots))


# The fund's dividends are all known before their ex-date starts. Decided at 16:15 each day, so an order fills at the
# next day's open. Above its 200-day average, it buys with all its cash, in thousandths of a unit, each purchase a lot:
# a sum too small for a thousandth trades nothing. Below, it closes every lot whole.
def trend_on_the_fund_replayed_in_plain_python(set_folder, decided_at, starting_cash):
    sessions = pl.read_parquet(set_folder / "sessions.parquet").sort("day")
    bars = pl.read_parquet(sorted((set_folder / "bars_1day").glob("*.parquet")), columns=["security", "day", "open", "close", "close_known_at"]).filter(pl.col("security") == FUND)
    bars = bars.join(sessions.select("day", "after_hours_end"), on="day").sort("day").with_columns(pl.coalesce("close_known_at", "after_hours_end").dt.epoch("ns").alias("known"))
    cash_of_each_ex_date = dict(pl.read_parquet(set_folder / "cash_dividends.parquet").filter(pl.col("security") == FUND).select("ex_date", "cash_per_share").rows())
    days, opens, closes, known = bars["day"].to_list(), bars["open"].to_list(), bars["close"].to_list(), bars["known"].to_list()
    cash, lots, waiting, fills, worth, endings = starting_cash, [], [], [], [], []
    for number, day in enumerate(days):
        cash += sum(lots) / 1_000 * cash_of_each_ex_date.get(day, 0.0)
        for order in waiting:
            if order == "every unit":
                units = lots.pop(0)
                cash += units / 1_000 * opens[number]
                fills.append((day, -units / 1_000, opens[number]))
                endings.append("filled")
                continue
            wanted = thousandths_paid_by(order, opens[number])
            units = min(wanted, thousandths_paid_by(cash, opens[number]))
            if units == 0:
                endings.append("traded nothing")
                continue
            cash = max(cash - units / 1_000 * opens[number], 0.0)
            lots.append(units)
            fills.append((day, units / 1_000, opens[number]))
            endings.append("filled" if units == wanted else "filled in part, the rest dropped")
        waiting = []
        if number > 0:
            worth.append(cash + sum(lots) / 1_000 * closes[number] if lots else cash)
        moment = decided_at[number]
        known_by_then = [close for close, its_known in zip(closes, known) if its_known <= moment][-200:]
        above = len(known_by_then) > 0 and known_by_then[-1] > sum(known_by_then) / len(known_by_then)
        if above and cash > 0:
            waiting = [cash]
        elif not above:
            waiting = ["every unit"] * len(lots)
    endings.extend(["still waiting as the data ends"] * len(waiting))
    return fills, worth, endings


def test_on_the_real_sets_a_strategy_deciding_inside_the_run_is_the_one_plain_python_replays(real_set):
    macro_folder = DATA / "refined" / "macro"
    if not (macro_folder / "observations.parquet").exists():
        pytest.skip(f"the macro set is not on this machine: {macro_folder}")
    macro = ServedDataset(dataset_declared_in(CONFIGS / "datasets" / "macro.json"), macro_folder, real_set.working_copy)
    at_16_15 = [in_new_york(day.year, day.month, day.day, 16, 15) for day in real_set.days]
    any_fraction = BrokerProfile(name="any_fraction", currency="USD", fills_in={"regular": ["market"]}, models={"units": "fractional", "event_cash": "as_the_day_starts"})
    strategy = TrendOnTheFund()
    inside = account_replayed(
        real_set, DecidedInTheRun(decide=strategy, at=at_16_15, securities=(FUND,), also_reads=(macro,)), any_fraction, 10_000, "USD", filled_on="1day", valued_on="1day",
    )
    decided_at = [pl.Series([moment], dtype=MOMENT).dt.epoch("ns").item() for moment in at_16_15]
    fills, worth, endings = trend_on_the_fund_replayed_in_plain_python(REFINED_SET, decided_at, 10_000.0)
    of_the_engine = inside.fills.select(pl.col("moment").dt.convert_time_zone("America/New_York").dt.date(), "units", "price").rows()
    assert of_the_engine == fills and len(fills) > 30
    assert inside.at_each_close.height == len(worth) == 1315 and ((inside.at_each_close["worth"] / pl.Series(worth)) - 1).abs().max() < 1e-9
    assert inside.endings.sort("order")["ending"].to_list() == endings
    its_state_is_kept_from_one_decision_to_the_next = strategy.counted == list(range(1, 1317))
    assert its_state_is_kept_from_one_decision_to_the_next
    december_2020_s_consumer_prices_as_the_first_decision_knew_them = strategy.consumer_prices_read[0] == 260.817
    assert december_2020_s_consumer_prices_as_the_first_decision_knew_them and strategy.consumer_prices_read[-1] is not None


class WhatEachHoldingWasWorth:
    def __init__(self, security):
        self.security, self.seen = security, []

    def __call__(self, context):
        if not self.seen and not context.portfolio.units:
            self.seen.append(None)
            return Decided(orders=(Order(security=self.security, money=10_000.0, fractions=True),))
        self.seen.append((dict(context.portfolio.worth_of_each_holding), context.portfolio.worth, context.portfolio.cash))
        return None


def test_on_the_real_set_a_decision_counts_what_was_handed_out_as_worth_nothing_until_a_price_of_it_is_known_and_a_dividend_declared_before_its_day_is_paid_as_it_starts(real_set):
    lennar, millrose = "US:LEN@2021-01-04", "US:MRP@2025-02-07"
    any_fraction = BrokerProfile(name="any_fraction", currency="USD", fills_in={"regular": ["market"]}, models={"units": "fractional", "event_cash": "as_the_day_starts"})
    strategy = WhatEachHoldingWasWorth(lennar)
    moments = [in_new_york(2025, 1, 16, 9, 31), in_new_york(2025, 1, 22, 9, 31), in_new_york(2025, 2, 10, 9, 31)]
    account_replayed(
        real_set, DecidedInTheRun(decide=strategy, at=moments, securities=(lennar,)), any_fraction, 10_000, "USD", filled_on="1day", valued_on="1day", until=in_new_york(2025, 2, 12, 0, 0),
    )
    units = thousandths_bought(10_000.0, close_of(lennar, date(2025, 1, 16)))
    cash_left, half_a_millrose_share_for_each = 10_000.0 - units * close_of(lennar, date(2025, 1, 16)), thousandths_bought(0.5 * units, 1.0)
    day_after_its_ex_date, once_millrose_has_traded = strategy.seen[1], strategy.seen[2]
    assert day_after_its_ex_date == ({lennar: units * close_of(lennar, date(2025, 1, 21)), millrose: None}, cash_left + units * close_of(lennar, date(2025, 1, 21)), cash_left)
    assert once_millrose_has_traded[0] == {lennar: units * close_of(lennar, date(2025, 2, 7)), millrose: half_a_millrose_share_for_each * close_of(millrose, date(2025, 2, 7))}

    colgate = "US:CL@2021-01-04"
    held = held_from(real_set, colgate, in_new_york(2024, 4, 1, 9, 31), in_new_york(2024, 6, 20, 0, 0))
    units = thousandths_bought(10_000.0, close_of(colgate, date(2024, 4, 1)))
    cash_left = 10_000.0 - units * close_of(colgate, date(2024, 4, 1))
    dividend = pl.read_parquet(REFINED_SET / "cash_dividends.parquet").filter((pl.col("security") == colgate) & (pl.col("ex_date") == date(2024, 4, 19)))
    cash_per_share, known_at = dividend["cash_per_share"].item(), dividend["known_at"].item()
    day_before, on_its_ex_date = [on_the_day(held.at_each_close, date(2024, 4, day)).row(0) for day in (18, 19)]
    declared_five_weeks_before_its_ex_date = known_at == in_new_york(2024, 3, 15, 0, 0)
    paid_as_its_ex_date_starts = day_before[1] == cash_left and abs(on_its_ex_date[1] - (cash_left + units * cash_per_share)) < 1e-9
    worth_on_its_ex_date = cash_left + units * close_of(colgate, date(2024, 4, 19)) + units * cash_per_share
    assert declared_five_weeks_before_its_ex_date and paid_as_its_ex_date_starts and abs(on_its_ex_date[2] / worth_on_its_ex_date - 1) < 1e-12


def rate_on_or_before(day, stated_days, stated_rates):
    return stated_rates[bisect.bisect_right(stated_days, day) - 1]


def test_on_the_real_sets_cash_earns_the_t_bill_rate_of_each_day_as_the_next_starts(real_set):
    macro_folder = DATA / "refined" / "macro"
    if not (macro_folder / "observations.parquet").exists():
        pytest.skip(f"the macro set is not on this machine: {macro_folder}")
    macro = ServedDataset(dataset_declared_in(CONFIGS / "datasets" / "macro.json"), macro_folder, real_set.working_copy)
    first = in_new_york(2023, 1, 3, 9, 31)
    nothing_bought = DecidedInTheRun(decide=wanting_nothing, at=[first], securities=(FUND,))
    profile = broker_profile_declared_in(CONFIGS / "brokers" / "regular_session.json")
    held = account_replayed(real_set, nothing_bought, profile, 10_000, "USD", filled_on="1day", valued_on="1day", until=in_new_york(2024, 1, 1, 0, 0), cash_rate=CashRate(macro, "DTB3"))
    with pytest.raises(ValueError, match="a rate of cash is a percentage a year, stated as Percent: macro states GDP in Billions of Dollars"):
        account_replayed(real_set, nothing_bought, profile, 10_000, "USD", filled_on="1day", valued_on="1day", until=in_new_york(2024, 1, 1, 0, 0), cash_rate=CashRate(macro, "GDP"))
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
        real_set, nothing_bought, dataclasses.replace(profile, models={"cash_interest": "nothing"}), 10_000, "USD", filled_on="1day", valued_on="1day", until=in_new_york(2024, 1, 1, 0, 0),
        cash_rate=CashRate(macro, "DTB3"),
    ).at_each_close["cash"].to_list()
    assert set(paid_nothing_where_the_broker_pays_nothing) == {10_000.0}
    as_the_bill_itself = account_replayed(
        real_set, nothing_bought, profile, 10_000, "USD", filled_on="1day", valued_on="1day", until=in_new_york(2024, 1, 1, 0, 0), cash_rate=CashRate(macro, "DTB3", discount_on_a_bill_of_days=91),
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


# The macro set states the 3-month bill's rate in "Percent", and the output of the economy in "Billions of Dollars".
def test_a_rate_named_for_interest_is_refused_unless_its_dataset_states_it_as_a_percentage(tmp_path):
    macro_folder = DATA / "refined" / "macro"
    if not (macro_folder / "series.parquet").exists():
        pytest.skip(f"the macro set is not on this machine: {macro_folder}")
    with WorkingCopy(tmp_path) as working_copy:
        macro = ServedDataset(dataset_declared_in(CONFIGS / "datasets" / "macro.json"), macro_folder, working_copy)
        assert refuse_a_rate_its_dataset_does_not_state_as_a_percentage(CashRate(macro, "DTB3")) is None
        with pytest.raises(ValueError, match="a rate of cash is a percentage a year, stated as Percent: macro states GDP in Billions of Dollars"):
            refuse_a_rate_its_dataset_does_not_state_as_a_percentage(CashRate(macro, "GDP"))
        with pytest.raises(ValueError, match="a rate of cash is a percentage a year, stated as per cent: macro states DTB3 in Percent"):
            refuse_a_rate_its_dataset_does_not_state_as_a_percentage(CashRate(macro, "DTB3", percentage_stated_as="per cent"))
        with pytest.raises(ValueError, match="a rate of cash is a percentage a year, and macro has no table titles that states the units of DTB3"):
            refuse_a_rate_its_dataset_does_not_state_as_a_percentage(CashRate(macro, "DTB3", units_table="titles"))
        with pytest.raises(ValueError, match="a rate of cash is a percentage a year, and macro has no table series that states the unit of DTB3"):
            refuse_a_rate_its_dataset_does_not_state_as_a_percentage(CashRate(macro, "DTB3", units_column="unit"))


# Under the US rules, with 1.5% a year added to the rate by the broker. 150 Amazon shares, which pay no dividend, are
# bought at the close of 2023-01-03 with 10,000: the rest of their price is a loan, held through 2023. As each session's
# day starts the loan grows by the T-bill rate of the day before and the 1.5%, for the time since, of a year of 360 days.
def test_on_the_real_sets_a_loan_costs_the_t_bill_rate_of_each_day_and_what_the_broker_adds_as_the_next_starts(real_set):
    macro_folder = DATA / "refined" / "macro"
    if not (macro_folder / "observations.parquet").exists():
        pytest.skip(f"the macro set is not on this machine: {macro_folder}")
    macro = ServedDataset(dataset_declared_in(CONFIGS / "datasets" / "macro.json"), macro_folder, real_set.working_copy)
    first = in_new_york(2023, 1, 3, 9, 31)
    bought_once = ordered((first, Order(security=AMAZON, units=150.0)))
    us_rules = broker_profile_declared_in(CONFIGS / "brokers" / "us_rules.json")
    adding = dataclasses.replace(us_rules, models={**us_rules.models, "loan_interest": {"at_the_rate": {"added_percentage_a_year": 1.5}}})
    with pytest.raises(ValueError, match="the broker lends, and a loan costs the run's rate: the run names a rate, or its profile states what a loan costs without one"):
        account_replayed(real_set, bought_once, adding, 10_000, "USD", filled_on="1day", valued_on="1day", until=in_new_york(2024, 1, 1, 0, 0))
    held = account_replayed(real_set, bought_once, adding, 10_000, "USD", filled_on="1day", valued_on="1day", until=in_new_york(2024, 1, 1, 0, 0), cash_rate=CashRate(macro, "DTB3"))
    observed = pl.read_parquet(macro_folder / "observations.parquet").filter(pl.col("series") == "DTB3").sort("period", "known_at")
    latest = observed.unique("period", keep="last", maintain_order=True).drop_nulls("value")
    stated_days, stated_rates = latest["period"].to_list(), latest["value"].to_list()
    sessions = real_set.sessions.sort("day")
    last_close = held.at_each_close["moment"].dt.epoch("ns").max()
    loan_at_first = 150.0 * close_of(AMAZON, date(2023, 1, 3)) - 10_000.0
    loan, since, since_day, payments = loan_at_first, pl.Series([first], dtype=MOMENT).dt.epoch("ns").item(), date(2023, 1, 3), 0
    for day, starts in zip(sessions["day"].to_list(), sessions["pre_market_start"].dt.epoch("ns").to_list()):
        if since < starts <= last_close:
            loan += loan * (rate_on_or_before(since_day, stated_days, stated_rates) + 1.5) / 100.0 * (starts - since) / (360 * 86_400 * 10**9)
            since, since_day, payments = starts, day, payments + 1
    assert held.fills.select("units", "price").rows() == [(150.0, close_of(AMAZON, date(2023, 1, 3)))] and 2_800.0 < loan_at_first < 2_900.0
    the_plain_count_gives_the_same_loan = abs(held.at_each_close["cash"][-1] + loan) < 1e-9 * loan and held.interest_paid.height == payments == 249
    assert the_plain_count_gives_the_same_loan and held.account_does_not_balance.height == 0 and held.interest_paid["cash"].max() < 0.0
    a_year_at_about_six_and_a_half_percent = 1.064 < loan / loan_at_first < 1.070
    assert a_year_at_about_six_and_a_half_percent, loan / loan_at_first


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
            return Decided(orders=(Order(security=FUND, money=context.portfolio.cash),))
        return None


def test_the_oracle_never_sees_the_close_it_would_trade_on_and_never_trades(real_set):
    days_of_2022 = [day for day in real_set.days if day.year == 2022]
    oracle = Oracle()
    at_nine = DecidedInTheRun(decide=oracle, at=[in_new_york(day.year, day.month, day.day, 9, 0) for day in days_of_2022], securities=(FUND,))
    held = account_replayed(real_set, at_nine, broker_profile_declared_in(CONFIGS / "brokers" / "regular_session.json"), 10_000, "USD", filled_on="1day", valued_on="1day")
    never_sees_the_day_it_decides_on = all(newest < today for today, newest in oracle.newest_day_seen_on_each_day)
    assert never_sees_the_day_it_decides_on and len(oracle.newest_day_seen_on_each_day) == len(days_of_2022) == 251 and held.fills.height == 0

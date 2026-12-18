from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from pipeline.datasets.market_set import MarketSet, month_by_month, rows_left_out_as
from pipeline.datasets.sp500 import SP500
from pipeline.identify.market.ticker_lookups import rows_without_a_security_together
from pipeline.load.build_record import fingerprint_of_a_file, fingerprint_of_rows
from pipeline.reconcile.choice_among_sources import sources_of_the_same_vendor
from pipeline.shared.file_tables import FILE_IDENTIFIERS, LEGEND, RAW_FILES_READ
from pipeline.shared.market.bar_tables import CLOSE, DAILY_BARS, HIGH, LOW, MINUTE_BARS, OPEN, VOLUME
from pipeline.shared.market.corporate_action_tables import SPLITS
from pipeline.shared.market.security_tables import LAST_TICKER, TICKER_OF_THE_DAY, TICKER_OF_THE_DAY_FOR_RECORDS
from pipeline.shared.market.session_tables import SESSIONS
from pipeline.standardise.market.alpaca import (
    AlpacaCashDividends, AlpacaCashMergers, AlpacaDailyBars, AlpacaForwardSplits, AlpacaMinuteBars, AlpacaSpinOffs, AlpacaStockDividends, AlpacaStockMergers, AlpacaUnitSplitNewSecurities,
)
from pipeline.standardise.market.exchange_calendar import sessions_of_an_exchange
from pipeline.standardise.market.hugging_face import HuggingFaceMinuteBars
from pipeline.standardise.market.ibkr import IbkrDailyBarsSplitAdjusted, IbkrDailyBarsSplitAndDividendAdjusted, IbkrMinuteBarsOfTheSession, IbkrSampledMinuteBars
from pipeline.standardise.market.manual import ManualCashDividends, ManualExits, ManualShareClassConversions, ManualSpinOffs, ManualSplits, ManualStockDividends
from pipeline.standardise.market.massive import MassiveCashDividends, MassiveDailyBars
from pipeline.standardise.market.tiingo import TiingoCashDividends, TiingoDailyBars, TiingoDailyBarsSplitAndDividendAdjusted
from pipeline.standardise.market.tradingview import TradingViewDailyBars
from pipeline.standardise.raw_dataset import source_restates_prices_at_splits, vendor_of, vendors_of
from pipeline.shared.market.left_out_tables import SPLITS_LEFT_OUT
from pipeline.validate.market.known_cases import KnownCase
from pipeline.validate.market.session_checks import securities_and_shares_of_each_minute
from pipeline.validate.problems import count_problems
from test_validate import disney_s_closing_minutes_of_10_march_2021_and_two_other_days


class SmallSet(SP500):
    window_first_day = date(2024, 2, 1)
    window_last_day = date(2024, 2, 29)
    traded_days_first_day = date(2024, 1, 1)
    traded_days_last_day = date(2024, 3, 31)
    sessions_of_silence_that_separate = 5
    daily_sources = {"alpaca": (AlpacaDailyBars,)}
    sources_by_trust_of_each_daily_value = {OPEN: ("alpaca",), HIGH: ("alpaca",), LOW: ("alpaca",), CLOSE: ("alpaca",), VOLUME: ("alpaca",)}
    spin_off_sources_by_trust = {}
    split_sources_by_trust = {}
    hand_entered_splits = {}
    cash_dividend_sources_by_trust = {}
    daily_series_adjusted_for_dividends = {}
    hand_entered_cash_dividends = {}
    stock_dividend_sources_by_trust = {}
    hand_entered_stock_dividends = {}
    exit_sources_by_trust = {}
    received_price_sources_by_trust = {}
    known_cases = ()
    total_return_witnesses = {}
    minute_bar_witnesses = {}


class SmallSetWithExits(SmallSet):
    cash_dividend_sources_by_trust = {"alpaca": (AlpacaCashDividends,)}
    stock_dividend_sources_by_trust = {"alpaca": (AlpacaStockDividends,)}
    hand_entered_stock_dividends = {"manual": (ManualStockDividends,)}
    exit_sources_by_trust = {"alpaca": (AlpacaCashMergers, AlpacaStockMergers, AlpacaUnitSplitNewSecurities), "manual": (ManualShareClassConversions, ManualExits)}
    received_price_sources_by_trust = {"hugging_face": (HuggingFaceMinuteBars,)}


class SmallSetThatPricesWhatASpinOffHandsOut(SmallSet):
    spin_off_sources_by_trust = {"manual": (ManualSpinOffs,)}
    received_price_sources_by_trust = {"alpaca": (AlpacaDailyBars,), "same_again": (AlpacaDailyBars,), "massive": (MassiveDailyBars,)}


class AlpacaDailyBarsThatRestate(AlpacaDailyBars):
    restates_prices_at_splits = True


class SetThatPricesFromASourceFiledUnderTheLastTicker(SmallSet):
    received_price_sources_by_trust = {"alpaca": (AlpacaDailyBars,), "tiingo": (TiingoDailyBars,)}


class SetThatPricesFromASourceThatRestates(SmallSet):
    received_price_sources_by_trust = {"alpaca": (AlpacaDailyBarsThatRestate,)}


class SmallSetWithExitsAndTheChecksOff(SmallSetWithExits):
    checks = False


class SmallSetWithDividends(SmallSet):
    cash_dividend_sources_by_trust = {"tiingo": (TiingoCashDividends,), "massive": (MassiveCashDividends,), "alpaca": (AlpacaCashDividends,)}
    daily_series_adjusted_for_dividends = {"ibkr": (IbkrDailyBarsSplitAdjusted, IbkrDailyBarsSplitAndDividendAdjusted)}


class SmallSetWithAHandEnteredDividend(SmallSetWithDividends):
    hand_entered_cash_dividends = {"manual": (ManualCashDividends,)}


class SmallSetWithARestatingSource(SmallSet):
    minute_sources_by_trust = {"alpaca": (AlpacaMinuteBars,)}
    daily_sources = {"alpaca": (AlpacaDailyBars,), "ibkr": (IbkrDailyBarsSplitAdjusted,)}
    sources_by_trust_of_each_daily_value = {OPEN: ("alpaca", "ibkr"), HIGH: ("alpaca", "ibkr"), LOW: ("alpaca", "ibkr"), CLOSE: ("alpaca", "ibkr"), VOLUME: ("alpaca",)}
    spin_off_sources_by_trust = {"manual": (ManualSpinOffs,)}
    split_sources_by_trust = {"alpaca": (AlpacaForwardSplits,), "same_again": (AlpacaForwardSplits,)}


class SetWithAHandEnteredSplit(SmallSetWithARestatingSource):
    hand_entered_splits = {"manual": (ManualSplits,)}


class SetWithNoWitness(SmallSetWithARestatingSource):
    witnesses_of_the_daily_values = {}


class SetThatKeepsTheCusipOfASplit(SmallSetWithARestatingSource):
    tables = {**MarketSet.tables, "splits": replace(
        SPLITS, columns={**SPLITS.columns, "cusip": pl.String}, columns_allowed_empty=(*SPLITS.columns_allowed_empty, "cusip"),
        column_meanings={**SPLITS.column_meanings, "cusip": "The CUSIP the split was filed under."},
    )}


class SetWithItsOwnStepAndAPieceOfItsOwn(SmallSetWithARestatingSource):
    def spin_offs_of_the_set(self, spin_offs, daily_bars):
        return super().spin_offs_of_the_set(spin_offs, daily_bars).filter(pl.col("received_security").is_null())

    def pieces_in_order(self):
        yield from super().pieces_in_order()
        yield "table_of_its_own", None, pl.DataFrame({"security": ["US:KEEP@2024-02-01"]})


class SetThatForgetsItsWindow(MarketSet):
    country = "US"


class SmallSetWithTheChecksOff(SmallSet):
    checks = False


class SetWithAValueThatStatesNoMargin(SmallSet):
    sources_by_trust_of_each_daily_value = {**SmallSet.sources_by_trust_of_each_daily_value, "trades": ("alpaca",)}


KEEP_ON_5_FEBRUARY = {"security": "US:KEEP@2024-02-01", "day": date(2024, 2, 5)}


class SmallSetWithKnownCases(SmallSet):
    known_cases = (
        KnownCase("bars_1day", KEEP_ON_5_FEBRUARY, "close", 10.0, "as stated"),
        KnownCase("bars_1day", KEEP_ON_5_FEBRUARY, "volume", 1005, "within the margin of a volume"),
        KnownCase("bars_1day", KEEP_ON_5_FEBRUARY, "high", 11.0, "the high differs"),
        KnownCase("bars_1min", {"security": "US:KEEP@2024-02-01", "start": datetime(2024, 2, 5, 15, 0, tzinfo=timezone.utc)}, "source", "alpaca", "a minute"),
        KnownCase("bars_1min", {"security": "US:KEEP@2024-02-01", "start": datetime(2024, 3, 1, 15, 0, tzinfo=timezone.utc)}, "close", 10.0, "a minute after the window"),
        KnownCase("sp500_membership", {"security": "US:KEEP@2024-02-01", "first_day": None}, "last_day", None, "a stay with no end"),
        KnownCase("securities", {"security": "US:SPY@2024-02-01"}, "security_kind", "ETF", "a fund"),
    )
    total_return_witnesses = {"tiingo": (TiingoDailyBarsSplitAndDividendAdjusted,)}
    minute_bar_witnesses = {"ibkr": (IbkrMinuteBarsOfTheSession,)}


class SmallSetWithKnownCasesAndNoIndex(SmallSetWithKnownCases):
    index_membership = {}


class SetWithATableTheLegendCannotSay(SmallSet):
    tables = {**SmallSet.tables, "splits": replace(SPLITS, columns={**SPLITS.columns, "cusip": pl.String}, meaning="")}


class SetWithAKnownCaseOfNoTable(SmallSet):
    known_cases = (KnownCase("bars_2day", KEEP_ON_5_FEBRUARY, "close", 10.0, ""), KnownCase("bars_1day", {"security": "US:KEEP@2024-02-01", "dy": date(2024, 2, 5)}, "close", 10.0, ""))


class SmallSetWithAWitnessOfTheMinuteBars(SmallSet):
    minute_bar_witnesses = {"ibkr": (IbkrSampledMinuteBars,)}


class SmallSetWithAWitnessOfTheTotalReturn(SmallSet):
    total_return_witnesses = {"tiingo": (TiingoDailyBarsSplitAndDividendAdjusted,)}


class SetWithTwoSourcesOfTheVolume(SmallSet):
    daily_sources = {"alpaca": (AlpacaDailyBars,), "tradingview": (TradingViewDailyBars,), "ibkr": (IbkrDailyBarsSplitAdjusted,)}
    prices_by_trust = ("alpaca", "tradingview", "ibkr")
    sources_by_trust_of_each_daily_value = {OPEN: prices_by_trust, HIGH: prices_by_trust, LOW: prices_by_trust, CLOSE: prices_by_trust, VOLUME: ("tradingview", "alpaca")}


def test_sources_of_one_vendor_and_sources_that_restate_are_worked_out_from_the_declarations():
    minute_bars = vendor_of(SP500.minute_sources_by_trust["alpaca"])
    assert sources_of_the_same_vendor({**vendors_of(SP500.daily_sources), "minute_bars": minute_bars}) == [("alpaca", "minute_bars")]
    assert sources_of_the_same_vendor(vendors_of(SP500.minute_sources_by_trust)) == []
    assert [source for source, datasets in SP500.daily_sources.items() if source_restates_prices_at_splits(datasets)] == ["ibkr"]


def test_a_set_whose_table_does_not_say_what_its_rows_and_columns_are_stops_when_it_is_made(tmp_path):
    with pytest.raises(ValueError, match=r"tables lack what the legend says of them: \{'splits': \['what one row is', 'the meaning of the column cusip'\]\}"):
        SetWithATableTheLegendCannotSay(tmp_path)


def test_a_set_that_does_not_state_a_choice_stops_with_the_names_it_lacks(tmp_path):
    with pytest.raises(AttributeError, match="SetThatForgetsItsWindow does not state .'window_first_day', 'window_last_day', 'also_wanted', 'exchange'") as stopped:
        SetThatForgetsItsWindow(tmp_path)
    choice_stated_far_down_the_list_is_demanded_too = "'days_a_shift_at_a_spin_off_is_read_from'" in str(stopped.value)
    assert choice_stated_far_down_the_list_is_demanded_too
    for choice_of_the_exits_or_the_stock_dividends in ("'exit_sources_by_trust'", "'stock_dividend_sources_by_trust'", "'hand_entered_stock_dividends'", "'received_price_sources_by_trust'"):
        assert choice_of_the_exits_or_the_stock_dividends in str(stopped.value)
    for choice_of_the_checks in ("'least_percentage_of_the_session_minute_volume_in_a_daily_volume'", "'known_cases'", "'total_return_witnesses'", "'hand_entered_splits'", "'minute_bar_witnesses'"):
        assert choice_of_the_checks in str(stopped.value)


def test_what_was_received_is_priced_from_sources_filed_under_the_ticker_of_the_day_that_keep_prices_as_traded_or_the_build_stops(tmp_path):
    assert list(SP500.received_price_sources_by_trust) == ["massive", "alpaca", "hugging_face"]
    assert vendors_of(SP500.received_price_sources_by_trust) == {"massive": "massive", "alpaca": "alpaca", "hugging_face": "finnhub"}
    for datasets in SP500.received_price_sources_by_trust.values():
        assert [(dataset.ticker_meaning, dataset.restates_prices_at_splits) for dataset in datasets] == [(TICKER_OF_THE_DAY, False)]
    assert [dataset.table.name for datasets in SP500.received_price_sources_by_trust.values() for dataset in datasets] == ["source daily bars", "source daily bars", "source minute bars"]
    nothing_to_price, no_sessions = (), pl.DataFrame()
    with pytest.raises(ValueError, match="TiingoDailyBars cannot price what was received"):
        SetThatPricesFromASourceFiledUnderTheLastTicker(tmp_path).traded_days_of_what_is_no_security_of_the_set(nothing_to_price, None, no_sessions)
    with pytest.raises(ValueError, match="AlpacaDailyBarsThatRestate cannot price what was received"):
        SetThatPricesFromASourceThatRestates(tmp_path).traded_days_of_what_is_no_security_of_the_set(nothing_to_price, None, no_sessions)
    records_that_name_nothing_outside_the_set = pl.DataFrame([("KEEP", "US:KEEP@2024-02-01"), (None, None)], schema={"received_ticker": pl.String, "received_security": pl.String}, orient="row")
    no_file_is_opened_with_nothing_to_price = SmallSetThatPricesWhatASpinOffHandsOut(tmp_path).traded_days_of_what_is_no_security_of_the_set((records_that_name_nothing_outside_the_set,), None, no_sessions)
    assert no_file_is_opened_with_nothing_to_price == {}


def test_a_daily_price_takes_the_margin_between_prices_and_any_other_value_must_state_its_own(tmp_path):
    assert SmallSet(tmp_path).margin_of_each_daily_value() == {"open": 0.001, "high": 0.001, "low": 0.001, "close": 0.001, "volume": 0.01}
    with pytest.raises(KeyError, match="trades"):
        SetWithAValueThatStatesNoMargin(tmp_path).margin_of_each_daily_value()


def test_a_period_is_walked_month_by_month_from_its_first_day_to_its_last():
    assert month_by_month(date(2021, 1, 4), date(2021, 3, 15)) == [
        (date(2021, 1, 4), date(2021, 1, 31)),
        (date(2021, 2, 1), date(2021, 2, 28)),
        (date(2021, 3, 1), date(2021, 3, 15)),
    ]
    assert month_by_month(date(2024, 2, 10), date(2024, 2, 20)) == [(date(2024, 2, 10), date(2024, 2, 20))]


class SetFromJulyToTheDayAfterThanksgivingOf2021(SmallSet):
    window_first_day = date(2021, 7, 1)
    window_last_day = date(2021, 11, 26)


def at_new_york_time(month, day, hour, minute):
    return datetime(2021, month, day, hour, minute, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)


def test_the_set_s_sessions_are_the_calendar_s_days_each_with_the_moment_pre_market_starts_and_the_moment_after_hours_end(tmp_path, capsys):
    built_set = SetFromJulyToTheDayAfterThanksgivingOf2021(tmp_path)
    sessions = built_set.sessions_of_the_set()
    assert sessions.schema == SESSIONS.columns and sessions.columns == ["day", "pre_market_start", "session_start", "session_end", "after_hours_end"]
    assert sessions["day"].to_list() == sessions_of_an_exchange("XNYS", date(2021, 7, 1), date(2021, 11, 26))["day"].to_list()
    full_day_in_summer_time = (
        date(2021, 7, 1), datetime(2021, 7, 1, 8, 0, tzinfo=timezone.utc), datetime(2021, 7, 1, 13, 30, tzinfo=timezone.utc), datetime(2021, 7, 1, 20, 0, tzinfo=timezone.utc),
        datetime(2021, 7, 2, 0, 0, tzinfo=timezone.utc),
    )
    half_day_in_winter_time = (
        date(2021, 11, 26), datetime(2021, 11, 26, 9, 0, tzinfo=timezone.utc), datetime(2021, 11, 26, 14, 30, tzinfo=timezone.utc), datetime(2021, 11, 26, 18, 0, tzinfo=timezone.utc),
        datetime(2021, 11, 26, 22, 0, tzinfo=timezone.utc),
    )
    assert sessions.row(0) == full_day_in_summer_time and sessions.row(-1) == half_day_in_winter_time
    problems = count_problems(sessions.lazy(), SESSIONS)
    assert problems.pop("rows") == sessions.height and not any(problems.values())
    assert f"sessions: {sessions.height} rows, problems: none" in capsys.readouterr().out
    built_set.checks = False
    assert built_set.sessions_of_the_set().equals(sessions) and capsys.readouterr().out == ""


def test_a_minute_bar_is_in_the_set_s_hours_from_the_moment_pre_market_starts_to_just_before_after_hours_end_which_is_earlier_on_a_half_day(tmp_path):
    built_set = SetFromJulyToTheDayAfterThanksgivingOf2021(tmp_path)
    full_day, thanksgiving, half_day = date(2021, 11, 24), date(2021, 11, 25), date(2021, 11, 26)
    minutes = [
        (full_day, at_new_york_time(11, 24, 3, 59)), (full_day, at_new_york_time(11, 24, 4, 0)), (full_day, at_new_york_time(11, 24, 19, 59)), (full_day, at_new_york_time(11, 24, 20, 0)),
        (thanksgiving, at_new_york_time(11, 25, 10, 0)),
        (half_day, at_new_york_time(11, 26, 3, 59)), (half_day, at_new_york_time(11, 26, 4, 0)), (half_day, at_new_york_time(11, 26, 16, 59)), (half_day, at_new_york_time(11, 26, 17, 0)),
        (half_day, at_new_york_time(11, 26, 19, 59)),
    ]
    bars = pl.LazyFrame(minutes, schema={"day": pl.Date, "start": pl.Datetime("ns", "UTC")}, orient="row").reverse()
    in_the_hours = built_set.minute_bars_in_the_hours_of_the_set(bars, built_set.sessions_of_the_set()).sort("start").collect()
    assert in_the_hours.columns == ["day", "start"]
    assert in_the_hours["start"].to_list() == [at_new_york_time(11, 24, 4, 0), at_new_york_time(11, 24, 19, 59), at_new_york_time(11, 26, 4, 0), at_new_york_time(11, 26, 16, 59)]


def day_of_november_2021_with_its_moments(day, pre_market=(4, 0), opens=(9, 30), closes=(16, 0), ends=(20, 0)):
    return (date(2021, 11, day), *[at_new_york_time(11, day, *time_of_day) for time_of_day in (pre_market, opens, closes, ends)])


def test_a_finished_session_whose_moments_are_out_of_order_is_counted_and_a_span_of_no_length_is_not():
    with_no_pre_market_and_no_after_hours = day_of_november_2021_with_its_moments(23, pre_market=(9, 30), ends=(16, 0))
    with_no_moment_after_hours_end = (*day_of_november_2021_with_its_moments(30)[:4], None)
    sessions = pl.DataFrame([
        day_of_november_2021_with_its_moments(22),
        with_no_pre_market_and_no_after_hours,
        day_of_november_2021_with_its_moments(24, pre_market=(9, 31)),
        day_of_november_2021_with_its_moments(26, ends=(15, 59)),
        day_of_november_2021_with_its_moments(29, closes=(9, 30)),
        with_no_moment_after_hours_end,
    ], schema=SESSIONS.columns, orient="row")
    assert count_problems(sessions.lazy(), SESSIONS) == {
        "rows": 6, "same day twice": 0, "empty value": 1, "session does not end after it starts": 1, "session starts on another day": 0,
        "pre-market starts after the session starts": 1, "after hours end before the session ends": 1,
    }


def weekdays(first, last):
    every_day = [first + timedelta(days=number) for number in range((last - first).days + 1)]
    return [day for day in every_day if day.weekday() < 5]


def write_one_minute_bar_a_day(raw, ticker_days):
    for month in sorted({f"{day:%Y-%m}" for _, day in ticker_days}):
        folder = raw / "alpaca" / "bars_1min" / f"month={month}"
        folder.mkdir(parents=True)
        bars = [
            {"symbol": ticker, "t": f"{day:%Y-%m-%d}T15:00:00Z", "o": 10.0, "h": 10.0, "l": 10.0, "c": 10.0, "v": 100.0, "n": 1}
            for ticker, day in ticker_days if f"{day:%Y-%m}" == month
        ]
        pl.DataFrame(bars).write_parquet(folder / "part-0000.parquet")


def small_raw_folder_where_old_became_new_on_12_february_2024(raw):
    days = weekdays(date(2024, 1, 1), date(2024, 3, 29))
    renamed_on = date(2024, 2, 12)
    traded = [(ticker, day) for ticker in ("SPY", "KEEP") for day in days] + [("OLD" if day < renamed_on else "NEW", day) for day in days]
    write_one_minute_bar_a_day(raw, traded)
    (raw / "sp500_membership.csv").write_text(
        "ticker,start,end,source\n"
        "KEEP,2020-01-02,,fja05680\n"
        "OLD,2023-06-01,2024-02-12,fja05680\n"
        "NEW,2024-02-12,,fja05680\n", encoding="utf-8")
    records = raw / "alpaca" / "corporate_actions"
    records.mkdir(parents=True)
    pl.DataFrame([{"old_symbol": "OLD", "process_date": "2024-02-12", "new_symbol": "NEW", "old_cusip": "111111111", "new_cusip": "111111111", "id": "one record"}]).write_parquet(records / "name_changes.parquet")
    (raw / "manual").mkdir()
    (raw / "manual" / "security_links.csv").write_text("old_ticker,new_ticker,day,kind,new_per_old,evidence\n", encoding="utf-8")
    (raw / "manual" / "currencies.csv").write_text("ticker,day,currency,evidence\n", encoding="utf-8")
    lists = raw / "massive" / "reference"
    lists.mkdir(parents=True)
    made_on = "2024-06-03T07:00:00.5Z"
    pl.DataFrame([
        {"ticker": "KEEP", "name": "Keep Corp.", "primary_exchange": "XNYS", "type": "CS", "currency_name": "usd", "cik": "0000000001", "share_class_figi": "BBG000000001", "last_updated_utc": made_on},
        {"ticker": "NEW", "name": "New Name Inc.", "primary_exchange": "XNAS", "type": "CS", "currency_name": "usd", "cik": "0000000002", "share_class_figi": "BBG000000002", "last_updated_utc": made_on},
        {"ticker": "SPY", "name": "An Index Fund", "primary_exchange": "ARCX", "type": "ETF", "currency_name": "usd", "cik": "0000000003", "share_class_figi": None, "last_updated_utc": made_on},
    ]).write_parquet(lists / "tickers_stocks_active.parquet")
    pl.DataFrame([
        {"ticker": "OLD", "name": "Old Name Inc.", "primary_exchange": "XNAS", "type": "CS", "currency_name": "usd", "cik": "0000000002", "share_class_figi": "BBG000000002", "delisted_utc": "2024-02-12T05:00:00Z", "last_updated_utc": "2024-02-13T09:00:00.5Z"},
    ]).write_parquet(lists / "tickers_stocks_delisted.parquet")


def test_identify_runs_every_part_in_order_on_a_small_raw_folder(tmp_path):
    small_raw_folder_where_old_became_new_on_12_february_2024(tmp_path)
    identified = SmallSet(tmp_path).identify()
    assert identified.securities.rows() == [("US:KEEP@2024-02-01", "CS", "USD", []), ("US:OLD@2024-02-01", "CS", "USD", []), ("US:SPY@2024-02-01", "ETF", "USD", [])]
    assert identified.ticker_history.select("security", "ticker", "first_day", "last_day").rows() == [
        ("US:KEEP@2024-02-01", "KEEP", None, None),
        ("US:OLD@2024-02-01", "OLD", None, date(2024, 2, 9)),
        ("US:OLD@2024-02-01", "NEW", date(2024, 2, 12), None),
        ("US:SPY@2024-02-01", "SPY", None, None),
    ]
    lists_were_made = datetime(2024, 6, 3, 7, 0, 0, 500000, tzinfo=timezone.utc)
    assert identified.ticker_details.select("security", "ticker", "day", "name", "share_class_figi", "known_at").rows() == [
        ("US:KEEP@2024-02-01", "KEEP", date(2024, 6, 3), "Keep Corp.", "BBG000000001", lists_were_made),
        ("US:OLD@2024-02-01", "NEW", date(2024, 6, 3), "New Name Inc.", "BBG000000002", lists_were_made),
        ("US:OLD@2024-02-01", "OLD", date(2024, 2, 9), "Old Name Inc.", "BBG000000002", datetime(2024, 2, 13, 9, 0, 0, 500000, tzinfo=timezone.utc)),
        ("US:SPY@2024-02-01", "SPY", date(2024, 6, 3), "An Index Fund", None, lists_were_made),
    ]
    assert set(identified.lookups) == {TICKER_OF_THE_DAY, TICKER_OF_THE_DAY_FOR_RECORDS, LAST_TICKER}
    two_market_days_after_old_stopped = ("US:OLD@2024-02-01", "OLD", date(2024, 2, 10), date(2024, 2, 13))
    assert two_market_days_after_old_stopped in identified.lookups[TICKER_OF_THE_DAY_FOR_RECORDS].rows()
    assert identified.lookups[LAST_TICKER].filter(pl.col("ticker") == "NEW").rows() == [("US:OLD@2024-02-01", "NEW", None, None)]
    spy_keep_and_the_renamed_company_each_traded_every_weekday = 3 * len(weekdays(date(2024, 1, 1), date(2024, 3, 29)))
    assert identified.traded_days.height == spy_keep_and_the_renamed_company_each_traded_every_weekday

    listed = tmp_path / "massive" / "reference" / "tickers_stocks_active.parquet"
    pl.read_parquet(listed).filter(pl.col("ticker") != "SPY").write_parquet(listed)
    (tmp_path / "manual" / "currencies.csv").write_text(
        "ticker,day,currency,evidence\nSPY,2024-02-05,USD,made up: the fund has no row of its own\nKEEP,2024-02-05,EUR,made up: against its own row\nOLD,2024-02-20,USD,made up: nobody traded as OLD that day\n",
        encoding="utf-8")
    with_no_row_of_its_own = SmallSet(tmp_path)
    assert with_no_row_of_its_own.identify().securities.rows() == [
        ("US:KEEP@2024-02-01", "CS", None, ["currencies_differ"]), ("US:OLD@2024-02-01", "CS", "USD", []), ("US:SPY@2024-02-01", None, "USD", []),
    ]
    entered_for_no_security = rows_without_a_security_together(with_no_row_of_its_own.rows_without_a_security).filter(pl.col("dataset") == "ManualCurrencies")
    assert entered_for_no_security.select("ticker", "rows", "first_day").rows() == [("OLD", 1, date(2024, 2, 20))]


class SetWithNoIndex(SmallSet):
    index_membership = {}


def test_an_index_s_stays_are_one_row_for_each_stay_of_a_security_across_its_renames_and_a_set_with_no_index_has_no_membership(tmp_path, capsys):
    small_raw_folder_where_old_became_new_on_12_february_2024(tmp_path)
    (tmp_path / "sp500_membership.csv").write_text(
        "ticker,start,end,source\n"
        "KEEP,2020-01-02,2024-02-15,fja05680\n"
        "KEEP,2024-02-21,,S&P: added again before the open of 2024-02-21.\n"
        "OLD,2023-06-01,2024-02-12,fja05680\n"
        "NEW,2024-02-12,,fja05680\n"
        "GONE,2024-02-05,2024-02-07,a ticker that never traded\n", encoding="utf-8")
    built_set = SmallSet(tmp_path)
    stays = built_set.membership_of_an_index("sp500_membership", built_set.identify())
    stays_without_a_security = rows_without_a_security_together(built_set.rows_without_a_security).filter(pl.col("dataset") == "SP500Membership")
    assert stays_without_a_security.rows() == [("SP500Membership", "ticker", "GONE", 1, date(2024, 2, 5), date(2024, 2, 5))]
    assert stays.schema == SmallSet.tables["sp500_membership"].columns
    assert stays.select("security", "first_day", "last_day", "source", "doubts").rows() == [
        ("US:KEEP@2024-02-01", None, date(2024, 2, 14), "manual", ["one_source"]),
        ("US:KEEP@2024-02-01", date(2024, 2, 21), None, "manual", ["one_source"]),
        ("US:OLD@2024-02-01", None, None, "manual", ["one_source"]),
    ]
    printed = capsys.readouterr().out
    assert "sp500_membership, manual: 5 stays, 1 without a security, left out: [('GONE', datetime.date(2024, 2, 5), datetime.date(2024, 2, 6))]" in printed
    keep_in_10_then_7_market_days_and_the_renamed_share_in_all_20 = 10 + 7 + 20
    assert f"sp500_membership: {keep_in_10_then_7_market_days_and_the_renamed_share_in_all_20} member days in the window; days a source gives and the choice leaves out: []" in printed
    assert "index membership: 3 rows, problems: none" in printed
    with_no_index = SetWithNoIndex(tmp_path)
    assert with_no_index.identify().securities["security"].to_list() == ["US:SPY@2024-02-01"]
    assert with_no_index.datasets_of_every_index() == []


def test_the_set_is_built_piece_by_piece_in_its_order_and_its_minute_bars_lose_the_reports_and_the_bars_nothing_backs(tmp_path, capsys):
    small_raw_folder_where_old_became_new_on_12_february_2024(tmp_path)
    days = weekdays(date(2024, 1, 31), date(2024, 3, 1))
    (tmp_path / "alpaca" / "bars_1day").mkdir(parents=True)
    pl.DataFrame([{"symbol": "KEEP", "t": f"{day:%Y-%m-%d}T05:00:00Z", "o": 10.0, "h": 10.5, "l": 9.5, "c": 10.0, "v": 1000.0, "n": 10} for day in days]).write_parquet(tmp_path / "alpaca" / "bars_1day" / "bars.parquet")
    minute_of_the_close = {"symbol": "KEEP", "t": "2024-02-05T21:00:00Z", "o": 10.0, "h": 10.0, "l": 10.0, "c": 10.0, "v": 500.0, "n": 3}
    ticker_a_week_before_its_security_took_it = {"symbol": "NEW", "t": "2024-02-05T15:05:00Z", "o": 10.0, "h": 10.0, "l": 10.0, "c": 10.0, "v": 100.0, "n": 1}
    pl.DataFrame([minute_of_the_close, ticker_a_week_before_its_security_took_it]).write_parquet(tmp_path / "alpaca" / "bars_1min" / "month=2024-02" / "part-0001.parquet")
    hugging_face_bars = [
        ("KEEP", datetime(2024, 2, 5, 15, 0, tzinfo=timezone.utc), 10.0),
        ("KEEP", datetime(2024, 2, 5, 15, 1, tzinfo=timezone.utc), 10.2),
        ("KEEP", datetime(2024, 2, 5, 15, 2, tzinfo=timezone.utc), 50.0),
        ("KEEP", datetime(2024, 2, 5, 21, 10, tzinfo=timezone.utc), 10.0),
        ("KEEP", datetime(2024, 2, 6, 15, 0, tzinfo=timezone.utc), 10.5),
        ("KEEP", datetime(2024, 2, 5, 8, 30, tzinfo=timezone.utc), 10.0),
        ("KEEP", datetime(2024, 2, 19, 15, 1, tzinfo=timezone.utc), 10.0),
        ("ZZZZ", datetime(2024, 2, 5, 15, 0, tzinfo=timezone.utc), 10.0),
        ("NEW", datetime(2024, 2, 12, 15, 1, tzinfo=timezone.utc), 10.0),
        ("OLD", datetime(2024, 2, 20, 15, 1, tzinfo=timezone.utc), 10.0),
        ("KEEP", datetime(2024, 2, 7, 15, 3, tzinfo=timezone.utc), 10.1),
        ("OLD", datetime(2024, 2, 19, 15, 2, tzinfo=timezone.utc), 10.0),
        ("KEEP", datetime(2024, 2, 7, 15, 3, tzinfo=timezone.utc), 10.2),
    ]
    another_company_lists_old_today = {"ticker": "OLD", "name": "Another Old Corp.", "primary_exchange": "XNYS", "type": "CS", "currency_name": "usd", "cik": "0000000009", "share_class_figi": "BBG000000009", "last_updated_utc": "2024-06-03T07:00:00.5Z"}
    listed = tmp_path / "massive" / "reference" / "tickers_stocks_active.parquet"
    pl.concat([pl.read_parquet(listed), pl.DataFrame([another_company_lists_old_today])]).write_parquet(listed)
    (tmp_path / "finnhub_hf" / "bars_1min").mkdir(parents=True)
    pl.DataFrame([{"ticker": ticker, "timestamp": start, "open": price, "high": price, "low": price, "close": price, "volume": 200.0} for ticker, start, price in hugging_face_bars]).write_parquet(tmp_path / "finnhub_hf" / "bars_1min" / "month=2024-02.parquet")
    pieces = list(SmallSet(tmp_path).pieces_in_order())
    assert [(name, first_day) for name, first_day, rows in pieces] == [
        ("securities", None), ("ticker_history", None), ("ticker_details", None), ("sp500_membership", None), ("sessions", None), ("bars_1min", date(2024, 2, 1)),
        ("bars_1day", date(2024, 2, 1)),
        ("spin_offs", None), ("splits", None), ("cash_dividends", None), ("stock_dividends", None), ("exits", None),
        *((name, None) for name in ("rows_without_a_security", "bars_1min_left_out", "bars_1day_left_out", "splits_left_out", "cash_dividends_left_out", "stock_dividends_left_out", "exits_left_out")),
    ]
    rows_of_each_piece = {name: rows for name, first_day, rows in pieces}
    for name, rows in rows_of_each_piece.items():
        assert rows.schema == SmallSet.tables[name].columns, name
    set_with_no_source_of_a_kind_has_that_table_empty = [rows_of_each_piece[name].height for name in ("spin_offs", "splits", "cash_dividends", "stock_dividends", "exits")]
    assert set_with_no_source_of_a_kind_has_that_table_empty == [0, 0, 0, 0, 0]
    assert rows_of_each_piece["bars_1day"].height == len(weekdays(date(2024, 2, 1), date(2024, 2, 29))) - len(["Presidents' Day"])
    keep, on_presidents_day = "US:KEEP@2024-02-01", date(2024, 2, 19)
    assert rows_of_each_piece["bars_1min_left_out"].select("security", "start", "close", "source", "reason").rows() == [
        (keep, datetime(2024, 2, 5, 15, 2, tzinfo=timezone.utc), 50.0, "hugging_face", "backed_by_no_other_dataset"),
        (keep, datetime(2024, 2, 5, 21, 10, tzinfo=timezone.utc), 10.0, "hugging_face", "report_at_the_closing_price"),
        (keep, datetime(2024, 2, 7, 15, 3, tzinfo=timezone.utc), 10.1, "hugging_face", "part_of_a_minute_held_in_parts"),
        (keep, datetime(2024, 2, 7, 15, 3, tzinfo=timezone.utc), 10.2, "hugging_face", "part_of_a_minute_held_in_parts"),
        (keep, datetime(2024, 2, 19, 15, 0, tzinfo=timezone.utc), 10.0, "alpaca", "no_session_that_day"),
        (keep, datetime(2024, 2, 19, 15, 1, tzinfo=timezone.utc), 10.0, "hugging_face", "no_session_that_day"),
        ("US:OLD@2024-02-01", datetime(2024, 2, 19, 15, 0, tzinfo=timezone.utc), 10.0, "alpaca", "no_session_that_day"),
        ("US:SPY@2024-02-01", datetime(2024, 2, 19, 15, 0, tzinfo=timezone.utc), 10.0, "alpaca", "no_session_that_day"),
    ]
    assert rows_of_each_piece["bars_1day_left_out"].select("security", "day", "close", "close_source", "volume_source", "reason").rows() == [
        (keep, on_presidents_day, 10.0, "alpaca", "alpaca", "no_session_that_day"),
    ]
    ticker_a_week_before_its_security_took_it_and_one_after_its_security_left_it = [
        ("AlpacaMinuteBars", "ticker", "NEW", 1, date(2024, 2, 5), date(2024, 2, 5)), ("HuggingFaceMinuteBars", "ticker", "OLD", 2, date(2024, 2, 19), date(2024, 2, 20)),
        ("MassiveListedTickers", "ticker", "OLD", 1, date(2024, 2, 9), date(2024, 2, 9)),
    ]
    assert rows_of_each_piece["rows_without_a_security"].rows() == ticker_a_week_before_its_security_took_it_and_one_after_its_security_left_it
    assert "US:OLD@2024-02-01" not in rows_of_each_piece["ticker_details"].filter(pl.col("name") == "Another Old Corp.")["security"].to_list()
    second_build_of_the_same_recipe = {name: rows for name, first_day, rows in SmallSet(tmp_path).pieces_in_order()}
    recipe_built_twice = SmallSet(tmp_path)
    list(recipe_built_twice.pieces_in_order())
    built_again = {name: rows for name, first_day, rows in recipe_built_twice.pieces_in_order()}
    for name in ("rows_without_a_security", "bars_1min_left_out", "bars_1day_left_out"):
        assert built_again[name].equals(second_build_of_the_same_recipe[name]), name
    set_with_no_source_of_a_kind_leaves_none_of_it_out = [rows_of_each_piece[name].height for name in ("splits_left_out", "cash_dividends_left_out", "stock_dividends_left_out", "exits_left_out")]
    assert set_with_no_source_of_a_kind_leaves_none_of_it_out == [0, 0, 0, 0]
    bars = rows_of_each_piece["bars_1min"]
    one_bar_a_session_for_each_of_three_securities = 3 * 20
    assert bars.height == one_bar_a_session_for_each_of_three_securities + len(["the minute of the close", "KEEP from Hugging Face alone", "NEW from Hugging Face alone"])
    keep = "US:KEEP@2024-02-01"
    assert bars.filter((pl.col("security") == keep) & pl.col("start").dt.date().is_in([date(2024, 2, 5), date(2024, 2, 6)])).rows() == [
        (keep, datetime(2024, 2, 5, 15, 0, tzinfo=timezone.utc), 10.0, 10.0, 10.0, 10.0, 100.0, 1, "alpaca", []),
        (keep, datetime(2024, 2, 5, 15, 1, tzinfo=timezone.utc), 10.2, 10.2, 10.2, 10.2, 200.0, None, "hugging_face", ["from_a_less_trusted_source"]),
        (keep, datetime(2024, 2, 5, 21, 0, tzinfo=timezone.utc), 10.0, 10.0, 10.0, 10.0, 500.0, 3, "alpaca", []),
        (keep, datetime(2024, 2, 6, 15, 0, tzinfo=timezone.utc), 10.0, 10.0, 10.0, 10.0, 100.0, 1, "alpaca", ["sources_differ"]),
    ]
    assert bars.filter(pl.col("source") == "hugging_face").select("security", "start").rows() == [
        (keep, datetime(2024, 2, 5, 15, 1, tzinfo=timezone.utc)), ("US:OLD@2024-02-01", datetime(2024, 2, 12, 15, 1, tzinfo=timezone.utc)),
    ]
    assert bars.filter(pl.col("start").dt.date() == date(2024, 2, 19)).height == 0
    assert bars["security"].null_count() == 0
    printed_with_the_checks_on = capsys.readouterr().out
    with_the_checks_off = list(SmallSetWithTheChecksOff(tmp_path).pieces_in_order())
    assert [(name, first_day, rows.rows()) for name, first_day, rows in with_the_checks_off] == [(name, first_day, rows.rows()) for name, first_day, rows in pieces]
    assert "minute bars of 2024-02" in printed_with_the_checks_on and "problems" in printed_with_the_checks_on
    every_weekday_of_february_but_presidents_day = 20
    assert rows_of_each_piece["sessions"].height == every_weekday_of_february_but_presidents_day and "sessions: 20 rows, problems: none" in printed_with_the_checks_on
    printed_with_the_checks_off = capsys.readouterr().out
    assert "minute bars of" not in printed_with_the_checks_off and "problems" not in printed_with_the_checks_off and "trust" not in printed_with_the_checks_off
    assert "cash dividends" in printed_with_the_checks_on and "cash dividends" not in printed_with_the_checks_off
    assert "daily bars of" in printed_with_the_checks_on and "daily bars of" not in printed_with_the_checks_off
    for report_of_the_exits in ("records dated after a last trade", "securities that stop trading with no exit", "exits: what the holder received", "spin-offs: 0 name something received", "exits: 0 name something received"):
        assert report_of_the_exits in printed_with_the_checks_on and report_of_the_exits not in printed_with_the_checks_off
    old_stops_with_no_exit_because_it_goes_on_as_new = "securities that stop trading with no exit: []" in printed_with_the_checks_on
    assert old_stops_with_no_exit_because_it_goes_on_as_new
    renamed_share_has_no_daily_bar_in_this_raw_folder = "check 1, sp500_membership: member days with no daily bar, by reason: {'the security has no daily bar': 20}"
    assert renamed_share_has_no_daily_bar_in_this_raw_folder in printed_with_the_checks_on
    for check_of_the_whole_set in ("check 3, the largest moves", "check 3, the longest runs", "check 5, opens and closes", "check 10, each daily value", "check 18, sp500_membership", "check 18, bars_1min", "check 18, exits"):
        assert check_of_the_whole_set in printed_with_the_checks_on and check_of_the_whole_set not in printed_with_the_checks_off
    assert "rows out of the order of their key" not in printed_with_the_checks_on
    assert "check 18, bars_1day: doubts by year: [(2024, " in printed_with_the_checks_on
    two_bars_from_hugging_face_alone_and_one_where_the_sources_differ = "check 18, bars_1min: doubts by year: [(2024, 'from_a_less_trusted_source', 2), (2024, 'sources_differ', 1)]"
    assert two_bars_from_hugging_face_alone_and_one_where_the_sources_differ in printed_with_the_checks_on
    one_close_in_a_closing_minute_and_the_others_known_by_their_nearest_minute = "[('close', 'inside its minute', 1), ('close', 'no bar in its minute', 19), ('open', 'inside its minute', 20)]"
    assert f"check 6, each official price against the minute its known time names: {one_close_in_a_closing_minute_and_the_others_known_by_their_nearest_minute}" in printed_with_the_checks_on
    no_close_shows_up_late_here = "check 7, a trade toward the close decided at the session's close, by year: []"
    assert no_close_shows_up_late_here in printed_with_the_checks_on
    assert "check 9, the minute bars' volume as a part of the daily volume, by year: [(2024, 20, 0.1, 0.1, 0.1)]" in printed_with_the_checks_on
    assert "check 19, the sessions against the trading: 20 days stated, 20 with bars" in printed_with_the_checks_on
    assert "check 20, dividends in another currency than their security's: 0: []" in printed_with_the_checks_on
    only_on_5_february_is_there_a_bar_in_the_closing_minute = "  the minute that holds the most shares of the day starts at the stated close on 1 days; the others"
    one_bar_a_day_shows_no_open = "  the first minute in which most securities trade, a minute alone not counted, starts at the stated open on 0 days; the others"
    assert only_on_5_february_is_there_a_bar_in_the_closing_minute in printed_with_the_checks_on and one_bar_a_day_shows_no_open in printed_with_the_checks_on
    for check_of_the_months in ("check 6", "check 7", "check 9", "check 19"):
        assert check_of_the_months not in printed_with_the_checks_off


def test_each_dataset_is_counted_against_its_own_table_where_the_set_reads_it_and_rows_read_again_are_not_counted_twice(tmp_path, capsys):
    small_raw_folder_where_old_became_new_on_12_february_2024(tmp_path)
    days = weekdays(date(2024, 1, 31), date(2024, 3, 1))
    bars = [{"symbol": "KEEP", "t": f"{day:%Y-%m-%d}T05:00:00Z", "o": 10.0, "h": 10.5, "l": 9.5, "c": 10.0, "v": 1000.0, "n": 10} for day in days]
    high_below_the_low_and_so_below_the_open_and_the_close = {**bars[5], "h": 9.0}
    second_bar_of_the_next_day = {**bars[6], "c": 10.2}
    (tmp_path / "alpaca" / "bars_1day").mkdir(parents=True)
    pl.DataFrame([*bars[:5], high_below_the_low_and_so_below_the_open_and_the_close, *bars[6:], second_bar_of_the_next_day]).write_parquet(tmp_path / "alpaca" / "bars_1day" / "bars.parquet")
    minute_with_no_volume = {"ticker": "KEEP", "timestamp": datetime(2024, 2, 5, 15, 1, tzinfo=timezone.utc), "open": 10.0, "high": 10.0, "low": 10.0, "close": 10.0, "volume": None}
    (tmp_path / "finnhub_hf" / "bars_1min").mkdir(parents=True)
    pl.DataFrame([minute_with_no_volume], schema_overrides={"volume": pl.Float64}).write_parquet(tmp_path / "finnhub_hf" / "bars_1min" / "month=2024-02.parquet")
    list(SmallSet(tmp_path).pieces_in_order())
    printed = capsys.readouterr().out
    two_bars_of_one_day_and_three_prices_that_cannot_be = "{'same ticker and day twice': 2, 'high below low': 1, 'open outside low to high': 1, 'close outside low to high': 1}"
    assert f"AlpacaDailyBars, 2024-01-01 to 2024-03-31: {len(days) + 1} rows, problems: {two_bars_of_one_day_and_three_prices_that_cannot_be}" in printed
    assert "HuggingFaceMinuteBars, 2024-02-01 to 2024-02-29: 1 rows, problems: {'empty value': 1}" in printed
    one_bar_each_weekday_for_three_tickers = 3 * len(weekdays(date(2024, 2, 1), date(2024, 2, 29)))
    read_for_the_choice_and_again_for_the_ranges_that_back_a_bar = f"AlpacaMinuteBars, 2024-02-01 to 2024-02-29: {one_bar_each_weekday_for_three_tickers} rows, problems: none"
    read_by_identify_and_again_for_the_index_or_for_the_guard_of_the_records = (
        "SP500Membership, 2024-02-01 to 2024-02-29: 3 rows, problems: none", "AlpacaNameChanges, 2024-02-01 to 2024-02-29: 1 rows, problems: none",
        "ManualSecurityLinks, 2024-02-01 to 2024-02-29: 0 rows, problems: none",
    )
    read_once = ("MassiveListedTickers, 2024-02-01 to 2024-02-29: 3 rows, problems: none", "MassiveDelistedTickers, 2024-02-01 to 2024-02-29: 1 rows, problems: none")
    for each_count in (read_for_the_choice_and_again_for_the_ranges_that_back_a_bar, *read_by_identify_and_again_for_the_index_or_for_the_guard_of_the_records, *read_once):
        assert printed.count(each_count) == 1, each_count
    list(SmallSetWithTheChecksOff(tmp_path).pieces_in_order())
    assert "rows, problems" not in capsys.readouterr().out


def test_the_set_is_written_one_file_for_each_table_one_for_each_month_of_minute_bars_and_each_year_of_daily_bars_each_holding_its_piece(tmp_path, capsys):
    small_raw_folder_where_old_became_new_on_12_february_2024(tmp_path)
    (tmp_path / "alpaca" / "bars_1day").mkdir(parents=True)
    pl.DataFrame([
        {"symbol": "KEEP", "t": f"{day:%Y-%m-%d}T05:00:00Z", "o": 10.0, "h": 10.5, "l": 9.5, "c": 10.0, "v": 1000.0, "n": 10} for day in weekdays(date(2024, 1, 31), date(2024, 3, 1))
    ]).write_parquet(tmp_path / "alpaca" / "bars_1day" / "bars.parquet")
    (tmp_path / "finnhub_hf" / "bars_1min").mkdir(parents=True)
    pl.DataFrame([{"ticker": "KEEP", "timestamp": datetime(2024, 2, 5, 15, 1, tzinfo=timezone.utc), "open": 10.0, "high": 10.0, "low": 10.0, "close": 10.0, "volume": 200.0}]).write_parquet(
        tmp_path / "finnhub_hf" / "bars_1min" / "month=2024-02.parquet")
    refined = tmp_path / "refined" / "sp500"
    (refined / "bars_1min").mkdir(parents=True)
    (refined / "bars_1min" / "month=2019-01.parquet").write_bytes(b"left by another build")
    written = SmallSetWithTheChecksOff(tmp_path).write(refined)
    pieces = list(SmallSetWithTheChecksOff(tmp_path).pieces_in_order())
    whole_tables = (
        "securities", "ticker_history", "ticker_details", "sp500_membership", "sessions", "spin_offs", "splits", "cash_dividends", "stock_dividends", "exits", "rows_without_a_security",
        "bars_1min_left_out", "bars_1day_left_out", "splits_left_out", "cash_dividends_left_out", "stock_dividends_left_out", "exits_left_out",
    )
    file_of_each_piece = {**{name: f"{name}.parquet" for name in whole_tables}, "bars_1min": "bars_1min/month=2024-02.parquet", "bars_1day": "bars_1day/year=2024.parquet"}
    files_written = sorted([*file_of_each_piece.values(), "raw_files_read.parquet", "legend.parquet"])
    assert sorted(path.relative_to(refined).as_posix() for path, rows in written) == files_written
    for name, first_day, rows in pieces:
        assert pl.read_parquet(refined / file_of_each_piece[name]).equals(rows.sort(SmallSet.tables[name].key)), name
    printed = capsys.readouterr().out
    legend = pl.read_parquet(refined / "legend.parquet")
    assert f"written to {refined}: 21 files, {sum(rows.height for name, first_day, rows in pieces) + 11 + legend.height} rows, from 11 raw files" in printed
    tables_of_the_legend = {**SmallSet.tables, "raw_files_read": RAW_FILES_READ, "file_identifiers": FILE_IDENTIFIERS, "legend": LEGEND}
    assert sorted(legend.filter(pl.col("kind") == "table")["table"].to_list()) == sorted(tables_of_the_legend)
    for name, table in tables_of_the_legend.items():
        assert legend.filter((pl.col("table") == name) & (pl.col("kind") == "column"))["name"].sort().to_list() == sorted(table.columns), name
        assert legend.filter(pl.col("table") == name)["meaning"].str.len_chars().min() > 0, name
        assert legend.filter((pl.col("table") == name) & (pl.col("kind") == "reason"))["name"].sort().to_list() == sorted(table.reasons), name
    for name, first_day, rows in pieces:
        if "doubts" not in rows.columns:
            continue
        doubts_used = set(rows["doubts"].explode().drop_nulls().to_list())
        doubts_in_the_legend = set(legend.filter((pl.col("table") == name) & (pl.col("kind") == "doubt"))["name"].to_list())
        assert doubts_used <= doubts_in_the_legend and doubts_in_the_legend == set(SmallSet.tables[name].doubts), name
    open_and_its_known_time = ("bars_1day", "times", "open", "A moment: start, the session's open. Known: open_known_at.")
    assert open_and_its_known_time in legend.rows()
    moments_of_a_day_and_their_known_time = (
        "sessions", "times", "pre_market_start, session_start, session_end, after_hours_end",
        "A moment: each is the moment itself. Known: not stored: the calendar gives no day on which a day's hours were announced.",
    )
    assert moments_of_a_day_and_their_known_time in legend.rows()
    assert "removed: ['bars_1min/month=2019-01.parquet']" in printed
    assert not (refined / "bars_1min" / "month=2019-01.parquet").exists()

    every_raw_file_the_build_opened = [
        "alpaca/bars_1day/bars.parquet", "alpaca/bars_1min/month=2024-01/part-0000.parquet", "alpaca/bars_1min/month=2024-02/part-0000.parquet",
        "alpaca/bars_1min/month=2024-03/part-0000.parquet", "alpaca/corporate_actions/name_changes.parquet", "finnhub_hf/bars_1min/month=2024-02.parquet",
        "manual/currencies.csv", "manual/security_links.csv", "massive/reference/tickers_stocks_active.parquet", "massive/reference/tickers_stocks_delisted.parquet", "sp500_membership.csv",
    ]
    raw_files = pl.read_parquet(refined / "raw_files_read.parquet")
    assert raw_files["file"].to_list() == every_raw_file_the_build_opened
    assert raw_files.filter(pl.col("file") == "sp500_membership.csv")["sha256"].item() == fingerprint_of_a_file(tmp_path / "sp500_membership.csv")
    identifiers = pl.read_parquet(refined / "file_identifiers.parquet")
    assert identifiers["file"].to_list() == files_written and identifiers["dataset"].unique().to_list() == ["refined/sp500"]
    assert identifiers.select("file", "fingerprint_of_rows").rows() == [(file, fingerprint_of_rows(pl.read_parquet(refined / file))) for file in files_written]
    assert identifiers.filter(pl.col("file") == "bars_1min/month=2024-02.parquet").select("table", "rows").row(0) == ("bars_1min", pieces[5][2].height)

    bytes_of_each_file = {file: (refined / file).read_bytes() for file in files_written}
    SmallSetWithTheChecksOff(tmp_path).write(refined)
    assert "removed: []" in capsys.readouterr().out
    assert {file: (refined / file).read_bytes() for file in files_written} == bytes_of_each_file


def test_the_known_cases_and_the_total_return_are_checked_on_the_finished_tables_and_a_case_naming_what_a_table_lacks_stops_the_set(tmp_path, capsys):
    small_raw_folder_where_old_became_new_on_12_february_2024(tmp_path)
    days = weekdays(date(2024, 1, 31), date(2024, 3, 1))
    (tmp_path / "alpaca" / "bars_1day").mkdir(parents=True)
    pl.DataFrame([{"symbol": "KEEP", "t": f"{day:%Y-%m-%d}T05:00:00Z", "o": 10.0, "h": 10.5, "l": 9.5, "c": 10.0, "v": 1000.0, "n": 10} for day in days]).write_parquet(tmp_path / "alpaca" / "bars_1day" / "bars.parquet")
    (tmp_path / "tiingo" / "bars_1day").mkdir(parents=True)
    sessions = [day for day in days if day != date(2024, 2, 19)]
    tiingo_columns = ("close", "high", "low", "open", "adjClose", "adjHigh", "adjLow", "adjOpen")
    pl.DataFrame([
        {"date": f"{day:%Y-%m-%d}T00:00:00.000Z", **{column: 10.0 for column in tiingo_columns}, "volume": 100, "adjVolume": 100, "divCash": 0.0, "splitFactor": 1.0, "symbol": "KEEP"} for day in sessions
    ]).write_parquet(tmp_path / "tiingo" / "bars_1day" / "symbol=KEEP.parquet")
    (tmp_path / "finnhub_hf" / "bars_1min").mkdir(parents=True)
    hugging_face_bar = {"ticker": "KEEP", "timestamp": datetime(2024, 2, 5, 15, 1, tzinfo=timezone.utc), "open": 10.0, "high": 10.0, "low": 10.0, "close": 10.0, "volume": 200.0}
    pl.DataFrame([hugging_face_bar]).write_parquet(tmp_path / "finnhub_hf" / "bars_1min" / "month=2024-02.parquet")
    ibkr_minutes = tmp_path / "ibkr" / "bars_1min_rth" / "market=US" / "symbol=KEEP"
    ibkr_minutes.mkdir(parents=True)
    minutes_of_ibkr = [(datetime(2024, 2, 5, 15, 0), 10.0), (datetime(2024, 2, 6, 15, 0), 10.05), (datetime(2024, 2, 7, 15, 1), 10.0)]
    pl.DataFrame([
        {"date": start.replace(tzinfo=timezone.utc), "open": price, "high": price, "low": price, "close": price, "volume": 50.0, "average": price, "barCount": 1} for start, price in minutes_of_ibkr
    ]).write_parquet(ibkr_minutes / "month=2024-02.parquet")
    list(SmallSetWithKnownCases(tmp_path).pieces_in_order())
    printed = capsys.readouterr().out
    assert "check 16, the known cases: {'as stated': 4, 'differs': 1, 'no row': 1, 'within the margin': 1}" in printed
    keep = "security US:KEEP@2024-02-01"
    assert f"  2, differs: bars_1day, {keep}, day 2024-02-05, high: stated 11.0, found 10.5. the high differs" in printed
    assert f"  1, within the margin: bars_1day, {keep}, day 2024-02-05, volume: stated 1005, found 1000.0. within the margin of a volume" in printed
    assert f"  4, no row: bars_1min, {keep}, start 2024-03-01 15:00:00+00:00, close: stated 10.0, found None. a minute after the window" in printed
    assert f"  3, as stated: bars_1min, {keep}, start 2024-02-05 15:00:00+00:00, source: stated alpaca, found alpaca\n" in printed
    assert printed.index("  1, within the margin") < printed.index("  4, no row") < printed.index("  0, as stated") < printed.index("  3, as stated")
    every_session_of_february_but_the_first = 19
    assert f"check 13, total return against tiingo: {every_session_of_february_but_the_first} days; within 0.01%, 0.1%, 1%: (1.0, 1.0, 1.0)" in printed
    hugging_face_s_minute_and_alpaca_s_of_7_february_are_the_set_s_alone = 2
    assert f"check 14, the minute bars against ibkr: 3 security-days; minutes held by {{'both': 2, 'the set only': {hugging_face_s_minute_and_alpaca_s_of_7_february_are_the_set_s_alone}, 'the witness only': 1}}" in printed
    assert f"  each price (minutes, part the same, beyond the margin, largest gap): [('open', 2, 0.5, 1, {round(1 - 10.0 / 10.05, 5)}), ('high', 2, 0.5, 1, {round(1 - 10.0 / 10.05, 5)})," in printed
    assert "  the largest gaps: [('US:KEEP@2024-02-01', datetime.datetime(2024, 2, 6, 15, 0, tzinfo=zoneinfo.ZoneInfo(key='UTC')), 'close', 10.0, 10.05, 'alpaca'," in printed
    list(SmallSetWithKnownCasesAndNoIndex(tmp_path).pieces_in_order())
    assert f"  5, table not built: sp500_membership, {keep}, first_day None, last_day: stated None, found None. a stay with no end" in capsys.readouterr().out
    list(SmallSet(tmp_path).pieces_in_order())
    assert "check 16" not in capsys.readouterr().out
    with pytest.raises(ValueError, match=r"SetWithAKnownCaseOfNoTable: known cases name what their tables lack: \[\(0, 'table bars_2day'\), \(1, 'column dy of bars_1day'\)\]"):
        SetWithAKnownCaseOfNoTable(tmp_path)


def test_a_witness_of_the_minute_bars_is_read_to_the_end_of_its_file_and_put_back_on_the_scale_the_share_traded_at(tmp_path):
    small_raw_folder_where_old_became_new_on_12_february_2024(tmp_path)
    (tmp_path / "ibkr").mkdir()
    sampled = [("KEEP", datetime(2024, 2, 5, 15, 0), 5.0, 200.0), ("KEEP", datetime(2024, 3, 1, 15, 0), 7.0, 300.0), ("GONE", datetime(2024, 2, 5, 15, 0), 1.0, 1.0)]
    pl.DataFrame([
        {"ticker": ticker, "day": start.date(), "ts": start.replace(tzinfo=timezone.utc), "o": price, "h": price, "l": price, "c": price, "v": volume} for ticker, start, price, volume in sampled
    ]).write_parquet(tmp_path / "ibkr" / "spot_bars.parquet")
    keep = "US:KEEP@2024-02-01"
    splits = pl.DataFrame({"security": [keep, keep], "ex_date": [date(2024, 2, 20), date(2024, 3, 20)], "new_shares_per_old_share": [2.0, 3.0]})
    built_set = SmallSetWithAWitnessOfTheMinuteBars(tmp_path)
    witness = built_set.minute_bars_of_each_witness(built_set.identify(), splits)["ibkr"]
    split_before_the_file_was_made_undone_and_the_one_after_not = [(keep, datetime(2024, 2, 5, 15, 0, tzinfo=timezone.utc), 10.0, 100.0), (keep, datetime(2024, 3, 1, 15, 0, tzinfo=timezone.utc), 7.0, 300.0)]
    assert witness.sort("start").select("security", "start", "close", "volume").rows() == split_before_the_file_was_made_undone_and_the_one_after_not
    assert SmallSet(tmp_path).minute_bars_of_each_witness(built_set.identify(), splits) == {}


def test_the_set_s_total_return_is_set_against_each_witness_s_adjusted_series_and_a_day_with_an_unpriced_spin_off_is_listed(tmp_path, capsys):
    small_raw_folder_where_old_became_new_on_12_february_2024(tmp_path)
    (tmp_path / "tiingo" / "bars_1day").mkdir(parents=True)
    adjusted = ((5, 9.8), (6, 9.898), (7, 9.8), (8, 9.7), (9, 10.185))
    pl.DataFrame({
        "date": [f"2024-02-{day:02d}T00:00:00.000Z" for day, _ in adjusted], "close": [10.0] * 5, "high": [10.0] * 5, "low": [10.0] * 5, "open": [10.0] * 5, "volume": [100] * 5,
        "adjClose": [close for _, close in adjusted], "adjHigh": [10.0] * 5, "adjLow": [10.0] * 5, "adjOpen": [10.0] * 5, "adjVolume": [100] * 5, "divCash": [0.0] * 5, "splitFactor": [1.0] * 5,
        "symbol": ["KEEP"] * 5,
    }).write_parquet(tmp_path / "tiingo" / "bars_1day" / "symbol=KEEP.parquet")
    keep = "US:KEEP@2024-02-01"
    tables = {
        "bars_1day": pl.DataFrame({"security": [keep] * 5, "day": [date(2024, 2, day) for day in range(5, 10)], "close": [10.0, 10.1, 9.9, 10.0, 10.5]}),
        "cash_dividends": pl.DataFrame({"security": [keep], "ex_date": [date(2024, 2, 7)], "cash_per_share": [0.2]}),
        "splits": pl.DataFrame(schema={"security": pl.String, "ex_date": pl.Date, "new_shares_per_old_share": pl.Float64}),
        "stock_dividends": pl.DataFrame(schema={"security": pl.String, "ex_date": pl.Date, "shares_paid_per_share_held": pl.Float64}),
        "spin_offs": pl.DataFrame({"security": [keep], "ex_date": [date(2024, 2, 8)], "received_shares_per_share_held": [0.5], "received_price": [None]}, schema_overrides={"received_price": pl.Float64}),
    }
    built_set = SmallSetWithAWitnessOfTheTotalReturn(tmp_path)
    built_set.report_total_return_against_each_witness(built_set.identify(), tables)
    printed = capsys.readouterr().out
    assert "check 13, total return against tiingo: 3 days; within 0.01%, 0.1%, 1%: (0.66667, 0.66667, 1.0); by kind of day: [('no corporate action', 2, 1.0, 1.0, 1.0), ('cash dividend', 1, 0.0, 0.0, 1.0)]" in printed
    assert f"the largest gaps, in percent (security, day, kind, the set's, the witness's): [('{keep}', datetime.date(2024, 2, 7), 'cash dividend', 0.0, -0.99)," in printed
    assert f"days a spin-off's received share has no price, so no total return: [('{keep}', datetime.date(2024, 2, 8))]" in printed
    identified = built_set.identify()
    capsys.readouterr()
    SmallSet(tmp_path).report_total_return_against_each_witness(identified, tables)
    assert capsys.readouterr().out == ""


def test_a_piece_out_of_the_order_of_its_key_is_reported_and_handed_out_as_it_is(tmp_path, capsys):
    exits = pl.DataFrame({"security": ["US:B@2021-01-04", "US:A@2021-01-04", "US:C@2021-01-04"], "received_ticker": ["X", "X", "X"]})
    assert SmallSet(tmp_path).piece("exits", None, exits) == ("exits", None, exits)
    assert SmallSet(tmp_path).piece("bars_1day", date(2024, 2, 1), exits.rename({"received_ticker": "day"})) is not None
    printed = capsys.readouterr().out
    assert "exits: 2 rows out of the order of their key" in printed and "bars_1day of 2024-02-01: 2 rows out of the order of their key" in printed
    SmallSetWithTheChecksOff(tmp_path).piece("exits", None, exits)
    assert capsys.readouterr().out == ""


def utc(day, hour, minute):
    return datetime(2024, 2, day, hour, minute, tzinfo=timezone.utc)


def test_the_daily_bars_of_a_month_are_chosen_among_the_sources_with_the_minute_bars_as_a_witness_and_get_their_known_times_and_doubts(tmp_path):
    small_raw_folder_where_old_became_new_on_12_february_2024(tmp_path)
    alpaca_daily = [
        ("KEEP", date(2024, 2, 5), 10.0, 10.4, 9.9, 10.2, 9000.0),
        ("KEEP", date(2024, 2, 6), 10.0, 10.0, 10.0, 10.0, 100.0),
        ("KEEP", date(2024, 2, 7), 10.0, 10.0, 9.5, 10.0, 100.0),
        ("KEEP", date(2024, 2, 8), 10.0, 12.0, 10.0, 10.005, 100.0),
        ("KEEP", date(2024, 2, 19), 10.0, 10.0, 10.0, 10.0, 100.0),
        ("KEEP", date(2024, 2, 20), 10.0, 10.0, 10.0, 10.0, 100.0),
        ("NEW", date(2024, 2, 5), 10.0, 10.0, 10.0, 10.0, 100.0),
    ]
    (tmp_path / "alpaca" / "bars_1day").mkdir(parents=True)
    pl.DataFrame([{"symbol": ticker, "t": f"{day:%Y-%m-%d}T05:00:00Z", "o": o, "h": h, "l": l, "c": c, "v": v, "n": 10} for ticker, day, o, h, l, c, v in alpaca_daily]).write_parquet(tmp_path / "alpaca" / "bars_1day" / "bars.parquet")
    restated_for_the_2_for_1_splits_of_7_february_and_4_march = [
        (date(2024, 2, 5), 2.5, 2.525, 2.475, 2.55), (date(2024, 2, 6), 2.5, 2.5, 2.5, 2.5), (date(2024, 2, 7), 5.0, 5.25, 5.0, 5.0), (date(2024, 2, 8), 5.0, 6.0, 5.0, 5.0025),
        (date(2024, 4, 5), 10.0, 10.0, 10.0, 10.0),
    ]
    (tmp_path / "ibkr" / "bars_1day" / "market=US" / "symbol=KEEP").mkdir(parents=True)
    pl.DataFrame([{"date": day, "open": o, "high": h, "low": l, "close": c, "volume": 2.0, "barCount": 1} for day, o, h, l, c in restated_for_the_2_for_1_splits_of_7_february_and_4_march]).write_parquet(tmp_path / "ibkr" / "bars_1day" / "market=US" / "symbol=KEEP" / "trades.parquet")
    pl.DataFrame([
        {"symbol": "KEEP", "ex_date": date(2024, 2, 6), "new_rate": 1.25, "old_rate": 1.0, "cusip": "222222222", "id": "the factor of a spin-off, no split"},
        {"symbol": "KEEP", "ex_date": date(2024, 2, 7), "new_rate": 2.0, "old_rate": 1.0, "cusip": "222222222", "id": "in the window"},
        {"symbol": "KEEP", "ex_date": date(2024, 3, 4), "new_rate": 2.0, "old_rate": 1.0, "cusip": "222222222", "id": "after the window, in the restated bars"},
        {"symbol": "KEEP", "ex_date": date(2024, 4, 20), "new_rate": 3.0, "old_rate": 1.0, "cusip": "222222222", "id": "after their last day"},
        {"symbol": "OLD", "ex_date": date(2024, 3, 1), "new_rate": 5.0, "old_rate": 1.0, "cusip": "111111111", "id": "weeks after the ticker stopped trading: no security"},
    ]).write_parquet(tmp_path / "alpaca" / "corporate_actions" / "forward_splits.parquet")
    (tmp_path / "manual" / "spin_offs.csv").write_text("source_ticker,new_ticker,ex_date,new_per_old,evidence\nKEEP,NEW,2024-02-06,0.25,made up\nKEEP,SPUN,2024-03-11,0.5,made up\nOLD,SPUN,2024-03-01,0.5,made up\n", encoding="utf-8")
    pl.DataFrame([
        {"symbol": "KEEP", "t": "2024-02-05T14:30:00Z", "o": 10.0, "h": 10.1, "l": 9.9, "c": 10.0, "v": 1000.0, "n": 5},
        {"symbol": "KEEP", "t": "2024-02-05T21:00:00Z", "o": 10.2, "h": 10.2, "l": 10.2, "c": 10.2, "v": 5000.0, "n": 3},
        {"symbol": "KEEP", "t": "2024-02-06T21:00:00Z", "o": 10.0, "h": 10.0, "l": 10.0, "c": 10.0, "v": 0.5, "n": 1},
    ]).write_parquet(tmp_path / "alpaca" / "bars_1min" / "month=2024-02" / "part-0001.parquet")
    small_set = SmallSetWithARestatingSource(tmp_path)
    identified = small_set.identify()
    sessions = small_set.sessions_of_the_set()
    keep, renamed = "US:KEEP@2024-02-01", "US:OLD@2024-02-01"
    spin_offs = small_set.chosen_spin_offs(identified)
    no_price_yet = (None, None, None)
    assert spin_offs.rows() == [
        (keep, date(2024, 2, 6), "NEW", renamed, 0.25, *no_price_yet, None, None, "manual", ["one_source"]), (keep, date(2024, 3, 11), "SPUN", None, 0.5, *no_price_yet, None, None, "manual", ["one_source"]),
    ]
    splits = small_set.chosen_splits(identified, spin_offs)
    assert splits.select("ex_date", "new_shares_per_old_share", "doubts").rows() == [(date(2024, 2, 7), 2.0, ["one_source"]), (date(2024, 3, 4), 2.0, ["one_source"]), (date(2024, 4, 20), 3.0, ["one_source"])]
    bars_by_source = small_set.daily_bars_of_each_source(identified, splits, spin_offs)
    assert bars_by_source["ibkr"].sort("day").rows() == [
        (keep, date(2024, 2, 5), 10.0, 10.1, 9.9, 10.2, 0.5), (keep, date(2024, 2, 6), 10.0, 10.0, 10.0, 10.0, 0.5), (keep, date(2024, 2, 7), 10.0, 10.5, 10.0, 10.0, 1.0), (keep, date(2024, 2, 8), 10.0, 12.0, 10.0, 10.005, 1.0),
        (keep, date(2024, 4, 5), 10.0, 10.0, 10.0, 10.0, 2.0),
    ]
    assert bars_by_source["alpaca"].height == len(alpaca_daily) - len(["the row of a ticker a week before its security took it"])
    closes, ranges = small_set.closes_and_ranges_of_the_other_datasets(identified, sessions, bars_by_source)
    assert closes.height == bars_by_source["alpaca"].height
    minute_bars = small_set.minute_bars_of_a_month(identified, sessions, closes, ranges, date(2024, 2, 1), date(2024, 2, 29))
    bars = small_set.daily_bars_of_a_month(bars_by_source, minute_bars, sessions, date(2024, 2, 1), date(2024, 2, 19))
    alpaca = ["alpaca"] * 5
    # The closing minute holds 5,000 of the 9,000 shares of the 5th, and half a share of the 100 of the 6th: under the
    # 1% the set states, 1 share, so that close's minute is doubted.
    assert bars.rows() == [
        (keep, date(2024, 2, 5), utc(5, 14, 30), utc(5, 21, 0), 10.0, 10.1, 9.9, 10.2, 9000.0, utc(5, 14, 31), utc(5, 21, 1), "alpaca", "ibkr", "alpaca", "alpaca", "alpaca", ["volume_one_source"]),
        (keep, date(2024, 2, 6), utc(6, 14, 30), utc(6, 21, 0), 10.0, 10.0, 10.0, 10.0, 100.0, utc(6, 15, 1), utc(6, 21, 1), *alpaca, ["volume_one_source", "close_minute_uncertain"]),
        (keep, date(2024, 2, 7), utc(7, 14, 30), utc(7, 21, 0), 10.0, 10.0, 10.0, 10.0, 100.0, utc(7, 15, 1), utc(7, 21, 0), "alpaca", "alpaca", "ibkr", "alpaca", "alpaca", ["high_sources_differ", "volume_one_source", "close_minute_approximate"]),
        (keep, date(2024, 2, 8), utc(8, 14, 30), utc(8, 21, 0), 10.0, 12.0, 10.0, 10.005, 100.0, utc(8, 15, 1), utc(8, 21, 0), *alpaca, ["volume_one_source", "close_minute_approximate", "high_not_reached_in_minute_bars"]),
    ]
    assert small_set.spin_offs_of_the_set(spin_offs, bars).select("ex_date", "doubts").rows() == [(date(2024, 2, 6), ["one_source", "no_price_to_set_it_against"])]
    assert small_set.splits_of_the_set(splits, bars).select("ex_date", "doubts").rows() == [(date(2024, 2, 7), ["one_source", "not_seen_in_the_price"])]

    without_the_witness = SetWithNoWitness(tmp_path).daily_bars_of_a_month(bars_by_source, minute_bars, sessions, date(2024, 2, 5), date(2024, 2, 5))
    assert without_the_witness.select("high", "high_source", "doubts").rows() == [(10.4, "alpaca", ["high_sources_differ", "volume_one_source", "high_not_reached_in_minute_bars"])]

    with_the_cusip = SetThatKeepsTheCusipOfASplit(tmp_path).chosen_splits(identified, spin_offs)
    assert with_the_cusip.columns == ["security", "ex_date", "new_shares_per_old_share", "known_at", "source", "doubts", "cusip"]
    assert with_the_cusip.select("ex_date", "new_shares_per_old_share", "cusip").rows() == [(date(2024, 2, 7), 2.0, "222222222"), (date(2024, 3, 4), 2.0, "222222222"), (date(2024, 4, 20), 3.0, "222222222")]

    pieces_of_an_adapted_set = {name: rows for name, first_day, rows in SetWithItsOwnStepAndAPieceOfItsOwn(tmp_path).pieces_in_order()}
    assert list(pieces_of_an_adapted_set)[-13:] == ["spin_offs", "splits", "cash_dividends", "stock_dividends", "exits", "rows_without_a_security", "bars_1min_left_out", "bars_1day_left_out", "splits_left_out", "cash_dividends_left_out", "stock_dividends_left_out", "exits_left_out", "table_of_its_own"]
    assert pieces_of_an_adapted_set["spin_offs"].height == 0
    assert pieces_of_an_adapted_set["bars_1day"].rows()[:4] == bars.rows()
    assert pieces_of_an_adapted_set["splits"].select("ex_date", "doubts").rows() == [(date(2024, 2, 7), ["one_source", "not_seen_in_the_price"])]


def test_a_daily_volume_under_a_tenth_of_the_session_s_minute_volume_is_left_out_before_the_choice_and_the_day_says_so(tmp_path, capsys):
    keep = "US:KEEP@2024-02-01"
    minutes = [(utc(5, 13, 0), 9_000_000.0), (utc(5, 14, 30), 600_000.0), (utc(5, 15, 0), 400_000.0), (utc(5, 21, 0), 5_000_000.0), (utc(6, 14, 30), 1_000_000.0), (utc(8, 14, 30), 1_000_000.0)]
    minute_bars = pl.DataFrame([(keep, start, 10.0, 10.0, 10.0, 10.0, volume, 1, "alpaca", []) for start, volume in minutes], schema=MINUTE_BARS.columns, orient="row")
    columns = {"security": pl.String, "day": pl.Date, "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64, "volume": pl.Float64}
    volumes_of_each_source = {
        "tradingview": [(5, 99_999.0), (6, 100_000.0), (7, 1.0)],
        "alpaca": [(5, 1_200_000.0), (6, 1_300_000.0), (7, 1_000.0), (8, 50.0)],
        "ibkr": [(5, 1.0), (6, 1.0), (8, 1.0)],
    }
    bars_by_source = {source: pl.DataFrame([(keep, date(2024, 2, day), 10.0, 10.0, 10.0, 10.0, volume) for day, volume in volumes], schema=columns, orient="row") for source, volumes in volumes_of_each_source.items()}
    built_set = SetWithTwoSourcesOfTheVolume(tmp_path)
    bars = built_set.daily_bars_of_a_month(bars_by_source, minute_bars, built_set.sessions_of_the_set(), date(2024, 2, 1), date(2024, 2, 29))
    under_a_tenth_of_the_session_s_million = [(date(2024, 2, 5), 99_999.0, "tradingview", "volume_below_the_minute_bars"), (date(2024, 2, 8), 50.0, "alpaca", "volume_below_the_minute_bars")]
    assert built_set.rows_left_out("bars_1day_left_out").select("day", "volume", "volume_source", "reason").rows() == under_a_tenth_of_the_session_s_million
    volume_doubts = pl.col("doubts").list.eval(pl.element().filter(pl.element().str.starts_with("volume"))).alias("volume_doubts")
    assert bars.select("day", "volume", "volume_source", volume_doubts).rows() == [
        (date(2024, 2, 5), 1_200_000.0, "alpaca", ["volume_one_source", "volume_below_the_minute_bars_left_out"]),
        (date(2024, 2, 6), 100_000.0, "tradingview", ["volume_sources_differ"]),
        (date(2024, 2, 7), 1.0, "tradingview", ["volume_sources_differ"]),
        (date(2024, 2, 8), None, None, ["volume_below_the_minute_bars_left_out"]),
    ]
    assert bars.select("close", "close_source").unique().rows() == [(10.0, "alpaca")]
    problems = count_problems(bars.lazy(), DAILY_BARS)
    assert problems.pop("rows") == 4 and not any(problems.values())
    printed = capsys.readouterr().out
    assert f"  volumes of tradingview below the minute bars, left out (security, days, first, last): [('{keep}', 1, datetime.date(2024, 2, 5), datetime.date(2024, 2, 5))]" in printed
    assert f"  volumes of alpaca below the minute bars, left out (security, days, first, last): [('{keep}', 1, datetime.date(2024, 2, 8), datetime.date(2024, 2, 8))]" in printed
    assert "volumes of ibkr" not in printed


def test_a_hand_entered_split_takes_the_place_of_the_chosen_one_and_one_of_no_new_shares_takes_it_out(tmp_path, capsys):
    small_raw_folder_where_old_became_new_on_12_february_2024(tmp_path)
    pl.DataFrame([
        {"symbol": "KEEP", "ex_date": date(2024, 2, 6), "new_rate": 1.25, "old_rate": 1.0, "cusip": "222222222", "id": "a source's factor for the spin-off of that day"},
        {"symbol": "KEEP", "ex_date": date(2024, 2, 7), "new_rate": 2.0, "old_rate": 1.0, "cusip": "222222222", "id": "a dividend paid in shares, no split"},
        {"symbol": "KEEP", "ex_date": date(2024, 3, 4), "new_rate": 2.0, "old_rate": 1.0, "cusip": "222222222", "id": "a ratio a document corrects"},
        {"symbol": "KEEP", "ex_date": date(2024, 4, 20), "new_rate": 3.0, "old_rate": 1.0, "cusip": "222222222", "id": "kept"},
    ]).write_parquet(tmp_path / "alpaca" / "corporate_actions" / "forward_splits.parquet")
    (tmp_path / "manual" / "spin_offs.csv").write_text("source_ticker,new_ticker,ex_date,new_per_old,evidence\nKEEP,NEW,2024-02-06,0.25,made up\n", encoding="utf-8")
    (tmp_path / "manual" / "splits.csv").write_text(
        "ticker,ex_date,new_shares,old_shares,evidence\nKEEP,2024-02-07,0,1,no split\nKEEP,2024-03-04,5,2,another ratio\nOLD,2024-02-20,3,1,a ticker on a day it named no security\n", encoding="utf-8")
    built_set = SetWithAHandEnteredSplit(tmp_path)
    identified = built_set.identify()
    splits = built_set.chosen_splits(identified, built_set.chosen_spin_offs(identified))
    keep = "US:KEEP@2024-02-01"
    assert splits.select("security", "ex_date", "new_shares_per_old_share", "source", "doubts").rows() == [
        (keep, date(2024, 3, 4), 2.5, "manual", []), (keep, date(2024, 4, 20), 3.0, "alpaca", ["one_source"]),
    ]
    assert splits.schema == built_set.tables["splits"].columns
    overruled = f"splits a hand-entered record overrules: [('{keep}', datetime.date(2024, 2, 7), 2.0, 'alpaca', ['one_source']), ('{keep}', datetime.date(2024, 3, 4), 2.0, 'alpaca', ['one_source'])]"
    assert overruled in capsys.readouterr().out
    spin_off_s_factor_from_both_sources_and_the_two_values_a_document_overrules = [
        (keep, date(2024, 2, 6), 1.25, "alpaca", "on_the_ex_date_of_a_spin_off"), (keep, date(2024, 2, 6), 1.25, "same_again", "on_the_ex_date_of_a_spin_off"),
        (keep, date(2024, 2, 7), 2.0, "alpaca", "overruled_by_a_hand_entered_record"), (keep, date(2024, 3, 4), 2.0, "alpaca", "overruled_by_a_hand_entered_record"),
    ]
    assert built_set.rows_left_out("splits_left_out").rows() == spin_off_s_factor_from_both_sources_and_the_two_values_a_document_overrules
    without_the_hand_entered_splits = SmallSetWithARestatingSource(tmp_path).chosen_splits(identified, built_set.chosen_spin_offs(identified))
    assert without_the_hand_entered_splits["new_shares_per_old_share"].to_list() == [2.0, 2.0, 3.0]


def small_raw_folder_with_the_dividends_of_three_sources_and_a_series_adjusted_for_them(raw):
    small_raw_folder_where_old_became_new_on_12_february_2024(raw)
    of_alpaca = [
        ("2024-02-06", 0.25, "2024-02-20", "222222222", "a regular part"), ("2024-02-06", 0.75, "2024-02-20", "222222222", "a special part"),
        ("2024-02-08", 0.25, "2024-02-22", "222222222", "only the base of what was paid"),
        ("2024-02-09", 5.0, "2024-02-23", "222222222", "a dividend no other source has"),
        ("2024-02-13", 0.3, "2024-02-27", "222222222", "under the old cusip"), ("2024-02-13", 0.3, "2024-02-27", "333333333", "under the new cusip"),
    ]
    pl.DataFrame([
        {"symbol": "KEEP", "ex_date": ex_date, "rate": rate, "payable_date": paid, "cusip": cusip, "id": record, "foreign": False, "special": False, "record_date": ex_date, "process_date": paid}
        for ex_date, rate, paid, cusip, record in of_alpaca
    ]).write_parquet(raw / "alpaca" / "corporate_actions" / "cash_dividends.parquet")
    of_massive = [
        ("KEEP", "2024-02-06", 1.0, "2024-01-25", "2024-02-20"), ("KEEP", "2024-02-08", 0.25, "2024-01-30", "2024-02-22"), ("NEW", "2024-02-12", 0.1, None, None),
        ("KEEP", "2024-02-13", 0.3, "2024-02-01", "2024-02-27"), ("OLD", "2024-02-20", 0.2, None, None), ("KEEP", "2024-02-15", 0.4, "2024-02-05", "2024-02-29"),
        ("KEEP", "2024-03-05", 0.7, None, None),
    ]
    schema = {"ticker": pl.String, "ex_dividend_date": pl.String, "cash_amount": pl.Float64, "currency": pl.String, "declaration_date": pl.String, "pay_date": pl.String, "id": pl.String}
    pl.DataFrame([
        {"ticker": ticker, "ex_dividend_date": ex_date, "cash_amount": cash, "currency": "USD", "declaration_date": declared, "pay_date": paid, "id": f"{ticker} {ex_date}"}
        for ticker, ex_date, cash, declared, paid in of_massive
    ], schema=schema).write_parquet(raw / "massive" / "reference" / "dividends.parquet")
    days = weekdays(date(2024, 2, 2), date(2024, 2, 15))
    cash_at_tiingo = {date(2024, 2, 6): 1.0, date(2024, 2, 8): 0.5, date(2024, 2, 14): 12.5, date(2024, 2, 15): 0.402}
    (raw / "tiingo" / "bars_1day").mkdir(parents=True)
    pl.DataFrame({
        "date": [f"{day:%Y-%m-%d}T00:00:00.000Z" for day in days], "close": [100.0] * len(days), "divCash": [cash_at_tiingo.get(day, 0.0) for day in days], "splitFactor": [1.0] * len(days),
        "symbol": ["KEEP"] * len(days),
    }).write_parquet(raw / "tiingo" / "bars_1day" / "symbol=KEEP.parquet")
    at_half_the_traded_price = 50.0
    part_kept_before_the_dividend_of = {date(2024, 2, 6): 1 - 1.0 / 100.0, date(2024, 2, 8): 1 - 0.5 / 100.0}
    lowered_for_every_later_dividend = []
    for day in days:
        part_kept = 1.0
        for ex_date, kept in part_kept_before_the_dividend_of.items():
            if day < ex_date:
                part_kept *= kept
        lowered_for_every_later_dividend.append(at_half_the_traded_price * part_kept)
    (raw / "ibkr" / "bars_1day" / "market=US" / "symbol=KEEP").mkdir(parents=True)
    for file_name, closes in (("trades.parquet", [at_half_the_traded_price] * len(days)), ("adjusted_last.parquet", lowered_for_every_later_dividend)):
        pl.DataFrame([{"date": day, "open": close, "high": close, "low": close, "close": close, "volume": 2.0, "barCount": 1} for day, close in zip(days, closes)]).write_parquet(
            raw / "ibkr" / "bars_1day" / "market=US" / "symbol=KEEP" / file_name)
    (raw / "manual" / "cash_dividends.csv").write_text(
        "ticker,ex_date,cash_per_share,currency,declaration_date,pay_date,evidence\nKEEP,2024-02-08,0.55,USD,2024-01-30,2024-02-22,made up\nKEEP,2024-02-13,0,,,,nothing was paid\n", encoding="utf-8")


def test_the_cash_dividends_are_chosen_with_a_witness_and_a_lone_one_it_does_not_show_is_left_out_and_a_hand_entered_one_overrules(tmp_path, capsys):
    small_raw_folder_with_the_dividends_of_three_sources_and_a_series_adjusted_for_them(tmp_path)
    keep, renamed = "US:KEEP@2024-02-01", "US:OLD@2024-02-01"
    small_set = SmallSetWithDividends(tmp_path)
    identified = small_set.identify()
    days = weekdays(date(2024, 2, 1), date(2024, 2, 15))
    daily_bars = pl.DataFrame({"security": [keep] * len(days), "day": days, "close": [100.0] * len(days)})
    spin_off_on_the_day_tiingo_gives_cash = pl.DataFrame({"security": [keep], "ex_date": [date(2024, 2, 14)]})
    capsys.readouterr()
    dividends = small_set.cash_dividends_of_the_set(identified, spin_off_on_the_day_tiingo_gives_cash, daily_bars)
    assert small_set.rows_left_out("cash_dividends_left_out").rows() == [
        (keep, date(2024, 2, 9), 5.0, "alpaca", "alone_and_shown_by_no_witness"), (keep, date(2024, 2, 13), 0.3, "alpaca", "filed_again_under_another_cusip"),
        (keep, date(2024, 2, 14), 12.5, "tiingo", "on_the_ex_date_of_a_spin_off"),
    ]
    printed = capsys.readouterr().out
    assert dividends.schema == SmallSet.tables["cash_dividends"].columns
    known_at_the_end_of_25_january_in_new_york = datetime(2024, 1, 26, 5, 0, tzinfo=timezone.utc)
    known_at_the_end_of_1_february_in_new_york = datetime(2024, 2, 2, 5, 0, tzinfo=timezone.utc)
    half_a_percent_apart_is_within_the_margin_between_dividends = (keep, date(2024, 2, 15), 0.402, "USD", date(2024, 2, 29), datetime(2024, 2, 6, 5, 0, tzinfo=timezone.utc), "tiingo", [])
    assert dividends.rows() == [
        (keep, date(2024, 2, 6), 1.0, "USD", date(2024, 2, 20), known_at_the_end_of_25_january_in_new_york, "tiingo", []),
        (keep, date(2024, 2, 8), 0.5, None, None, None, "tiingo", ["sources_split"]),
        (keep, date(2024, 2, 13), 0.3, "USD", date(2024, 2, 27), known_at_the_end_of_1_february_in_new_york, "massive", []),
        half_a_percent_apart_is_within_the_margin_between_dividends,
        (renamed, date(2024, 2, 12), 0.1, "USD", None, None, "massive", ["one_source"]),
    ]
    assert "cash dividends of alpaca: 6 records, 0 without a security, 0 on a spin-off's ex-date left out, 1 filed again under another cusip, 4 days" in printed
    assert "cash dividends of tiingo: 4 records, 0 without a security, 1 on a spin-off's ex-date left out, 0 filed again under another cusip, 3 days" in printed
    assert "no witness shows, left out: [('alpaca', 'US:KEEP@2024-02-01', datetime.date(2024, 2, 9), 5.0)]" in printed
    under_a_ticker_its_company_had_left_seven_sessions_before = "cash dividends of massive: 6 records, 1 without a security"
    dividend_of_5_march_is_after_the_window = dividends.filter(pl.col("ex_date") > date(2024, 2, 29)).height == 0
    assert dividend_of_5_march_is_after_the_window
    assert under_a_ticker_its_company_had_left_seven_sessions_before in printed
    each_series_of_the_witness = ("IbkrDailyBarsSplitAdjusted, 2024-02-01 to 2024-02-29: 10 rows, problems: none", "IbkrDailyBarsSplitAndDividendAdjusted, 2024-02-01 to 2024-02-29: 10 rows, problems: none")
    assert [printed.count(series) for series in each_series_of_the_witness] == [1, 1]

    with_a_hand_entered_dividend = SmallSetWithAHandEnteredDividend(tmp_path)
    with_the_hand_entered_one = with_a_hand_entered_dividend.cash_dividends_of_the_set(identified, spin_off_on_the_day_tiingo_gives_cash, daily_bars)
    overruled_by_the_two_hand_entered_records = [(keep, date(2024, 2, 8), 0.5, "tiingo"), (keep, date(2024, 2, 13), 0.3, "massive")]
    left_out = with_a_hand_entered_dividend.rows_left_out("cash_dividends_left_out").filter(pl.col("reason") == "overruled_by_a_hand_entered_record")
    assert left_out.select("security", "ex_date", "cash_per_share", "source").rows() == overruled_by_the_two_hand_entered_records
    known_at_the_end_of_30_january_in_new_york = datetime(2024, 1, 31, 5, 0, tzinfo=timezone.utc)
    assert with_the_hand_entered_one.rows()[1] == (keep, date(2024, 2, 8), 0.55, "USD", date(2024, 2, 22), known_at_the_end_of_30_january_in_new_york, "manual", [])
    day_a_hand_entered_record_says_nothing_was_paid = date(2024, 2, 13)
    every_other_day = [row for row in dividends.rows() if row[1] not in (date(2024, 2, 8), day_a_hand_entered_record_says_nothing_was_paid)]
    assert [row for row in with_the_hand_entered_one.rows() if row[1] != date(2024, 2, 8)] == every_other_day
    overruled = "[('US:KEEP@2024-02-01', datetime.date(2024, 2, 8), 0.5, 'tiingo'), ('US:KEEP@2024-02-01', datetime.date(2024, 2, 13), 0.3, 'massive')]"
    assert f"a hand-entered record overrules: {overruled}" in capsys.readouterr().out

    bars_that_stop_before_the_lone_dividend = daily_bars.filter(pl.col("day") < date(2024, 2, 9))
    where_no_witness_holds_the_day = small_set.cash_dividends_of_the_set(identified, spin_off_on_the_day_tiingo_gives_cash, bars_that_stop_before_the_lone_dividend)
    lone_one_stays_with_the_doubt_of_one_source = [(keep, date(2024, 2, 9), 5.0, "alpaca", ["one_source"])]
    assert where_no_witness_holds_the_day.filter(pl.col("ex_date") == date(2024, 2, 9)).select("security", "ex_date", "cash_per_share", "source", "doubts").rows() == lone_one_stays_with_the_doubt_of_one_source

    capsys.readouterr()
    small_set.report_dividends_against_each_witness(identified, daily_bars, dividends)
    printed = capsys.readouterr().out
    five_days_with_bars_on_both_sides_and_no_dividend = "check 12, ibkr: days it shows cash and the set has no dividend: 5; over 1%, 0.1%, 0.01% of the price: [0, 0, 0]"
    assert five_days_with_bars_on_both_sides_and_no_dividend in printed
    assert "dividends it shows nothing for: [('US:KEEP@2024-02-01', datetime.date(2024, 2, 13), 0.3, 0.0), ('US:KEEP@2024-02-01', datetime.date(2024, 2, 15), 0.402, 0.0)]" in printed
    read_again_and_counted_where_the_dividends_were_chosen = [series.split(",")[0] not in printed for series in each_series_of_the_witness]
    assert read_again_and_counted_where_the_dividends_were_chosen == [True, True]


def test_a_source_s_own_shift_at_a_spin_off_is_undone_before_the_daily_bars_are_chosen(tmp_path, capsys):
    small_raw_folder_where_old_became_new_on_12_february_2024(tmp_path)
    days, ex_date = weekdays(date(2024, 2, 1), date(2024, 2, 23)), date(2024, 2, 12)
    as_traded = {day: 80.0 if day < ex_date else 64.0 for day in days}
    (tmp_path / "alpaca" / "bars_1day").mkdir(parents=True)
    with_a_bad_price_on_the_last_day_before = {**as_traded, date(2024, 2, 9): 100.0}
    at_alpaca = [{"symbol": "KEEP", "t": f"{day:%Y-%m-%d}T05:00:00Z", "o": price, "h": price, "l": price, "c": price, "v": 1000.0, "n": 10} for day, price in with_a_bad_price_on_the_last_day_before.items()]
    pl.DataFrame(at_alpaca).write_parquet(tmp_path / "alpaca" / "bars_1day" / "bars.parquet")
    (tmp_path / "ibkr" / "bars_1day" / "market=US" / "symbol=KEEP").mkdir(parents=True)
    with_every_earlier_price_lowered_by_a_fifth = [{"date": day, "open": 64.0, "high": 64.0, "low": 64.0, "close": 64.0, "volume": 2.0, "barCount": 1} for day in days]
    pl.DataFrame(with_every_earlier_price_lowered_by_a_fifth).write_parquet(tmp_path / "ibkr" / "bars_1day" / "market=US" / "symbol=KEEP" / "trades.parquet")
    pl.DataFrame([{"symbol": "OLD", "ex_date": date(2024, 3, 1), "new_rate": 5.0, "old_rate": 1.0, "cusip": "111111111", "id": "weeks after the ticker stopped trading: no security"}]).write_parquet(
        tmp_path / "alpaca" / "corporate_actions" / "forward_splits.parquet")
    (tmp_path / "manual" / "spin_offs.csv").write_text("source_ticker,new_ticker,ex_date,new_per_old,evidence\nKEEP,SPUN,2024-02-12,0.25,made up\n", encoding="utf-8")
    small_set = SmallSetWithARestatingSource(tmp_path)
    identified = small_set.identify()
    spin_offs = small_set.chosen_spin_offs(identified)
    splits = small_set.chosen_splits(identified, spin_offs)
    capsys.readouterr()
    bars_by_source = small_set.daily_bars_of_each_source(identified, splits, spin_offs)
    printed = capsys.readouterr().out
    keep = "US:KEEP@2024-02-01"
    put_back_as_traded = [(keep, day, as_traded[day], as_traded[day], as_traded[day], as_traded[day], 2.0) for day in days]
    assert bars_by_source["ibkr"].sort("day").rows() == put_back_as_traded
    assert bars_by_source["alpaca"].sort("day").select("day", "close").rows() == list(with_a_bad_price_on_the_last_day_before.items())
    assert "daily bars of ibkr: its own shift undone at 1 spin-offs: [('US:KEEP@2024-02-01', datetime.date(2024, 2, 12), 1.25)]" in printed
    assert "daily bars of alpaca: its own shift undone at 0 spin-offs: []" in printed


def test_a_received_ticker_is_read_on_the_later_of_the_ex_date_and_the_pay_date(tmp_path):
    (tmp_path / "alpaca" / "corporate_actions").mkdir(parents=True)
    ex_date, first_trade = date(2025, 1, 21), date(2025, 2, 7)
    record = {"source_symbol": "LEN", "ex_date": ex_date, "new_rate": 0.5, "source_rate": 1.0, "source_cusip": "526057104", "new_cusip": "601137102"}
    pl.DataFrame([
        {**record, "new_symbol": "MRP", "payable_date": first_trade, "id": "paid on the day it first trades"},
        {**record, "new_symbol": "NODATE", "payable_date": None, "id": "no pay date"},
        {**record, "new_symbol": "EARLY", "payable_date": date(2025, 1, 17), "id": "paid before the ex-date"},
    ]).write_parquet(tmp_path / "alpaca" / "corporate_actions" / "spin_offs.parquet")
    lookup = pl.DataFrame(
        [("US:LEN@2021-01-04", "LEN", None, None), ("US:MRP@2025-02-07", "MRP", first_trade, None), ("US:NODATE@2025-02-07", "NODATE", first_trade, None), ("US:EARLY@2025-01-21", "EARLY", ex_date, None)],
        schema={"security": pl.String, "ticker": pl.String, "from_day": pl.Date, "to_day": pl.Date}, orient="row",
    )
    spin_offs = SmallSet(tmp_path).records_with_the_securities_they_name((AlpacaSpinOffs,), {TICKER_OF_THE_DAY_FOR_RECORDS: lookup}, date(2021, 1, 4), date.max)
    assert spin_offs.select("security", "received_ticker", "received_security").sort("received_ticker").collect().rows() == [
        ("US:LEN@2021-01-04", "EARLY", "US:EARLY@2025-01-21"), ("US:LEN@2021-01-04", "MRP", "US:MRP@2025-02-07"), ("US:LEN@2021-01-04", "NODATE", None),
    ]


def test_what_a_spin_off_hands_out_is_priced_by_its_ticker_from_a_source_and_the_spin_off_is_then_set_against_the_price(tmp_path, capsys):
    small_raw_folder_where_old_became_new_on_12_february_2024(tmp_path)
    monday, tuesday, day_it_is_handed_out, two_sessions_later = date(2024, 2, 5), date(2024, 2, 6), date(2024, 2, 20), date(2024, 2, 22)
    (tmp_path / "manual" / "spin_offs.csv").write_text(
        "source_ticker,new_ticker,ex_date,new_per_old,evidence\nKEEP,GIFT,2024-02-06,0.25,made up\nKEEP,RIGHT,2024-02-13,1,made up\nKEEP,WAIT,2024-02-20,1,made up\n", encoding="utf-8")
    alpaca_daily = [
        ("KEEP", monday, 12.0, 1000.0), ("KEEP", tuesday, 10.0, 1000.0),
        ("GIFT", monday, 7.0, 100.0), ("GIFT", tuesday, 8.0, 100.0), ("GIFT", date(2024, 2, 7), 9.0, 100.0),
        ("WAIT", day_it_is_handed_out, 3.0, 0.0), ("WAIT", two_sessions_later, 2.5, 100.0),
    ]
    (tmp_path / "alpaca" / "bars_1day").mkdir(parents=True)
    pl.DataFrame([
        {"symbol": ticker, "t": f"{day:%Y-%m-%d}T05:00:00Z", "o": price, "h": price, "l": price, "c": price, "v": volume, "n": 10} for ticker, day, price, volume in alpaca_daily
    ]).write_parquet(tmp_path / "alpaca" / "bars_1day" / "bars.parquet")
    (tmp_path / "finnhub_hf" / "bars_1min").mkdir(parents=True)
    pl.DataFrame([
        {"ticker": "ZZZZ", "timestamp": datetime(2024, 2, 5, 15, 0, tzinfo=timezone.utc), "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1.0},
    ]).write_parquet(tmp_path / "finnhub_hf" / "bars_1min" / "month=2024-02.parquet")
    within_the_margin_of_the_other_vendor_s_open = 8.004
    (tmp_path / "massive" / "bars_1day").mkdir(parents=True)
    pl.DataFrame([
        {"ticker": "GIFT", "day": tuesday, "o": within_the_margin_of_the_other_vendor_s_open, "h": 8.1, "l": 7.9, "c": 8.0, "v": 50.0, "n": 3},
    ]).write_parquet(tmp_path / "massive" / "bars_1day" / "day=2024-02-06.parquet")
    small_set = SmallSetThatPricesWhatASpinOffHandsOut(tmp_path)
    pieces = {name: rows for name, first_day, rows in small_set.pieces_in_order()}
    printed = capsys.readouterr().out
    two_vendors_agree_on_the_gift, one_vendor_gives_the_wait_twice = ["one_source"], ["one_source", "received_price_one_source", "no_price_to_set_it_against"]
    assert pieces["spin_offs"].select("received_ticker", "received_price", "received_price_day", "received_price_source", "doubts").rows() == [
        ("GIFT", 8.0, tuesday, "alpaca", two_vendors_agree_on_the_gift),
        ("RIGHT", None, None, None, ["one_source", "no_price_to_set_it_against"]),
        ("WAIT", 2.5, two_sessions_later, "alpaca", one_vendor_gives_the_wait_twice),
    ]
    assert "received prices, alpaca: 5 days of 2 of 3 tickers, 0 of a security of the set left out, 1 with no trade" in printed
    assert "received prices, massive: 1 days of 1 of 3 tickers, 0 of a security of the set left out, 0 with no trade" in printed
    read_only_to_price_what_was_received = "MassiveDailyBars, 2024-02-01 to 2024-02-29: 1 rows, problems: none"
    assert read_only_to_price_what_was_received in printed
    assert "ManualSpinOffs, 2024-02-01 to the end of its files: 3 rows, problems: none" in printed
    assert "spin-offs: 3 name something received: 1 priced on the day of their own price, 1 on a later day, 1 not priced; by source: {'alpaca': 2}" in printed
    keep = "US:KEEP@2024-02-01"
    assert f"priced on a later day: [('{keep}', datetime.date(2024, 2, 20), 'WAIT', 2.5, datetime.date(2024, 2, 22), 'alpaca')]" in printed
    assert f"not priced: [('{keep}', datetime.date(2024, 2, 13), 'RIGHT')]" in printed

    identified, sessions = small_set.identify(), small_set.sessions_of_the_set()
    spin_offs = small_set.chosen_spin_offs(identified)
    traded_days_by_source = small_set.traded_days_of_what_is_no_security_of_the_set((spin_offs,), identified, sessions)
    priced = small_set.priced_spin_offs(spin_offs, pieces["bars_1day"], traded_days_by_source, sessions)
    assert small_set.spin_offs_of_the_set(priced, pieces["bars_1day"]).rows() == pieces["spin_offs"].rows()
    with_nothing_priced = small_set.spin_offs_of_the_set(spin_offs, pieces["bars_1day"])
    assert with_nothing_priced.select("received_ticker", "doubts").rows() == [(ticker, ["one_source", "no_price_to_set_it_against"]) for ticker in ("GIFT", "RIGHT", "WAIT")]


def small_raw_folder_with_shares_that_stop_trading_in_february_2024(raw):
    days = weekdays(date(2024, 1, 1), date(2024, 3, 29))
    last_day_of = {
        "SPY": days[-1], "KEEP": days[-1], "MOVE": days[-1], "DIVS": days[-1], "GONE": date(2024, 2, 14), "SWAP": date(2024, 2, 20), "BANK": date(2024, 2, 22), "CLSB": date(2024, 2, 9),
        "STOP": date(2024, 2, 26), "UNIT": date(2024, 2, 27), "OLDN": date(2024, 2, 9), "ENDS": date(2024, 2, 28),
    }
    renamed_on = date(2024, 2, 12)
    traded = [(ticker, day) for ticker, last_day in last_day_of.items() for day in days if day <= last_day] + [("NEWN", day) for day in days if day >= renamed_on]
    write_one_minute_bar_a_day(raw, traded)
    members = [ticker for ticker in last_day_of if ticker not in ("SPY", "OLDN")]
    stays = "".join(f"{ticker},2020-01-02,,fja05680\n" for ticker in members) + "OLDN,2020-01-02,2024-02-12,fja05680\nNEWN,2024-02-12,,fja05680\n"
    (raw / "sp500_membership.csv").write_text("ticker,start,end,source\n" + stays, encoding="utf-8")
    records = raw / "alpaca" / "corporate_actions"
    records.mkdir(parents=True)
    pl.DataFrame([{"old_symbol": "OLDN", "process_date": "2024-02-12", "new_symbol": "NEWN", "old_cusip": "7", "new_cusip": "7", "id": "a new name"}]).write_parquet(records / "name_changes.parquet")
    pl.DataFrame([
        {"acquiree_cusip": "1", "acquiree_symbol": "GONE", "acquirer_cusip": "2", "acquirer_symbol": "KEEP", "effective_date": "2024-02-15", "id": "bought for cash", "process_date": "2024-02-15", "rate": 30.0, "payable_date": None},
        {"acquiree_cusip": "1", "acquiree_symbol": "GONE", "acquirer_cusip": "", "acquirer_symbol": "", "effective_date": "2024-02-16", "id": "filed again a day later", "process_date": "2024-02-16", "rate": 30.0, "payable_date": "2024-02-20"},
        {"acquiree_cusip": "1", "acquiree_symbol": "GONE", "acquirer_cusip": "", "acquirer_symbol": "", "effective_date": "2024-02-26", "id": "dated eight sessions after its last trade: no security", "process_date": "2024-02-26", "rate": 30.0, "payable_date": None},
        {"acquiree_cusip": "3", "acquiree_symbol": "MOVE", "acquirer_cusip": "", "acquirer_symbol": "", "effective_date": "2024-02-08", "id": "cash for a share that goes on trading", "process_date": "2024-02-08", "rate": 2.0, "payable_date": None},
        {"acquiree_cusip": "9", "acquiree_symbol": "OTHR", "acquirer_cusip": "", "acquirer_symbol": "", "effective_date": "2024-02-08", "id": "of a ticker the set does not hold", "process_date": "2024-02-08", "rate": 1.0, "payable_date": None},
        {"acquiree_cusip": "2", "acquiree_symbol": "KEEP", "acquirer_cusip": "", "acquirer_symbol": "", "effective_date": "2024-03-15", "id": "dated after the window", "process_date": "2024-03-15", "rate": 21.0, "payable_date": None},
        {"acquiree_cusip": "10", "acquiree_symbol": "ENDS", "acquirer_cusip": "", "acquirer_symbol": "", "effective_date": "2024-03-01", "id": "the day after the window, of a share that last traded inside it", "process_date": "2024-03-01", "rate": 12.0, "payable_date": None},
    ]).write_parquet(records / "cash_mergers.parquet")
    pl.DataFrame([{
        "alternate_cusip": "8W", "alternate_rate": 1, "alternate_symbol": "UNITW", "effective_date": "2024-02-28", "id": "a unit given up for a share", "new_cusip": "2", "new_rate": 1.0, "new_symbol": "KEEP",
        "old_cusip": "8", "old_rate": 1, "old_symbol": "UNIT", "payable_date": "2024-02-29", "process_date": "2024-02-28",
    }]).write_parquet(records / "unit_splits.parquet")
    pl.DataFrame([
        {"acquiree_cusip": "4", "acquiree_rate": 1, "acquiree_symbol": "SWAP", "acquirer_cusip": "2", "acquirer_rate": 0.5, "acquirer_symbol": "KEEP", "effective_date": "2024-02-21", "id": "bought for shares", "payable_date": None, "process_date": "2024-02-21"},
        {"acquiree_cusip": "5", "acquiree_rate": 1, "acquiree_symbol": "STOP", "acquirer_cusip": "2", "acquirer_rate": 1.0, "acquirer_symbol": "KEEP", "effective_date": "2024-02-12", "id": "a merger two weeks before the share stopped", "payable_date": None, "process_date": "2024-02-12"},
    ]).write_parquet(records / "stock_mergers.parquet")
    dividend = {"rate": 0.25, "payable_date": "2024-03-15", "cusip": "1", "foreign": False, "special": False, "record_date": "2024-02-28", "process_date": "2024-03-15"}
    pl.DataFrame([
        {**dividend, "symbol": "GONE", "ex_date": "2024-02-15", "id": "the day after its last trade, the day of its merger"},
        {**dividend, "symbol": "STOP", "ex_date": "2024-02-27", "id": "the day after its last trade, with no merger and no name change"},
        {**dividend, "symbol": "BANK", "ex_date": "2024-02-26", "id": "two market days after its last trade, and its exit is dated on that last day"},
        {**dividend, "symbol": "OLDN", "ex_date": "2024-02-12", "id": "on the day of its new name, filed under the old one"},
        {**dividend, "symbol": "ENDS", "ex_date": "2024-02-29", "id": "the day after its last trade, with its exit the day after the window"},
    ]).write_parquet(records / "cash_dividends.parquet")
    stock_dividend = {"cusip": "6", "symbol": "DIVS", "payable_date": "2024-02-06", "process_date": "2024-02-06", "record_date": "2024-02-07"}
    pl.DataFrame([
        {**stock_dividend, "ex_date": "2024-02-06", "id": "one share for each held", "rate": 1.0},
        {**stock_dividend, "ex_date": "2024-02-13", "id": "one that was never paid", "rate": 1.3},
        {**stock_dividend, "symbol": "GONE", "ex_date": "2024-02-26", "id": "dated eight sessions after the share's last trade: no security", "rate": 0.1},
    ]).write_parquet(records / "stock_dividends.parquet")
    (raw / "manual").mkdir()
    (raw / "manual" / "currencies.csv").write_text("ticker,day,currency,evidence\n", encoding="utf-8")
    (raw / "manual" / "security_links.csv").write_text(
        "old_ticker,new_ticker,day,kind,new_per_old,evidence\nCLSB,KEEP,2024-02-12,share_class_conversion,1,one KEEP share for each class B share\n", encoding="utf-8")
    (raw / "manual" / "exits.csv").write_text(
        "ticker,effective_date,cash_per_share,received_ticker,received_shares_per_share_held,pay_date,buyer_ticker,evidence\n"
        "BANK,2024-02-22,,BANK,1,2024-03-05,,it left its exchange and trades on off the exchanges under the same ticker\n", encoding="utf-8")
    (raw / "manual" / "stock_dividends.csv").write_text("ticker,ex_date,shares_paid_per_share_held,evidence\nDIVS,2024-02-13,0,its own page lists no stock dividend that day\nDIVS,2024-02-20,0.5,made up: a stock dividend the price does not show\n", encoding="utf-8")
    lists = raw / "massive" / "reference"
    lists.mkdir(parents=True)
    listed = {"ticker": "KEEP", "name": "Keep Corp.", "primary_exchange": "XNYS", "type": "CS", "currency_name": "usd", "cik": "0000000001", "share_class_figi": "BBG000000001", "last_updated_utc": "2024-06-03T07:00:00.5Z"}
    pl.DataFrame([listed]).write_parquet(lists / "tickers_stocks_active.parquet")
    pl.DataFrame([{**listed, "ticker": "GONE", "name": "Gone Inc.", "delisted_utc": "2024-02-15T05:00:00Z"}]).write_parquet(lists / "tickers_stocks_delisted.parquet")


def test_the_exits_are_the_records_at_the_end_of_a_share_s_life_and_the_rest_is_listed_with_the_stock_dividends_and_the_guard(tmp_path, capsys):
    small_raw_folder_with_shares_that_stop_trading_in_february_2024(tmp_path)
    small_set = SmallSetWithExits(tmp_path)
    identified = small_set.identify()
    keep, gone, swap_, bank, class_b, stop, divs, unit, ends = [f"US:{name}@2024-02-01" for name in ("KEEP", "GONE", "SWAP", "BANK", "CLSB", "STOP", "DIVS", "UNIT", "ENDS")]
    capsys.readouterr()
    exits = small_set.chosen_exits(identified)
    merged, trades_on = "merged_with_another_record_of_the_exit", "of_a_security_that_trades_on"
    assert small_set.rows_left_out("exits_left_out").select("security", "effective_date", "cash_per_share", "received_ticker", "reason").rows() == [
        (gone, date(2024, 2, 15), 30.0, None, merged), (gone, date(2024, 2, 16), 30.0, None, merged), (keep, date(2024, 3, 15), 21.0, None, trades_on),
        ("US:MOVE@2024-02-01", date(2024, 2, 8), 2.0, None, trades_on), (stop, date(2024, 2, 12), 0.0, "KEEP", trades_on),
    ]
    printed = capsys.readouterr().out
    assert exits.schema == SmallSet.tables["exits"].columns
    no_price_yet = (None, None, None)
    given_up_the_day_after_the_window = (ends, date(2024, 3, 1), 12.0, None, None, 0.0, *no_price_yet, None, None, None, None, "alpaca", ["one_source"])
    assert exits.rows() == [
        (bank, date(2024, 2, 22), 0.0, "BANK", None, 1.0, *no_price_yet, date(2024, 3, 5), None, None, None, "manual", ["one_source"]),
        (class_b, date(2024, 2, 12), 0.0, "KEEP", keep, 1.0, *no_price_yet, None, None, None, None, "manual", ["one_source"]),
        given_up_the_day_after_the_window,
        (gone, date(2024, 2, 15), 30.0, None, None, 0.0, *no_price_yet, date(2024, 2, 20), "KEEP", keep, None, "alpaca", ["one_source"]),
        (swap_, date(2024, 2, 21), 0.0, "KEEP", keep, 0.5, *no_price_yet, None, "KEEP", keep, None, "alpaca", ["one_source"]),
        (unit, date(2024, 2, 28), 0.0, "KEEP", keep, 1.0, *no_price_yet, date(2024, 2, 29), None, None, None, "alpaca", ["one_source"]),
    ]
    assert "exits of alpaca: 9 records, 1 without a security, 3 of a security that trades on left out, 1 filed again, 4 exits" in printed
    assert "exits of manual: 2 records, 0 without a security, 0 of a security that trades on left out, 0 filed again, 2 exits" in printed
    cash_for_a_share_that_goes_on_a_merger_before_the_share_stopped_and_one_after_the_window_of_a_share_that_trades_to_its_end = (
        f"records of a security that trades on: [('US:MOVE@2024-02-01', datetime.date(2024, 2, 8), 2.0, None, None), ('{stop}', datetime.date(2024, 2, 12), None, 'KEEP', 1.0), "
        f"('{keep}', datetime.date(2024, 3, 15), 21.0, None, None)]"
    )
    assert cash_for_a_share_that_goes_on_a_merger_before_the_share_stopped_and_one_after_the_window_of_a_share_that_trades_to_its_end in printed

    closes = {gone: 29.9, swap_: 10.1, bank: 5.0, class_b: 20.0, stop: 7.0, unit: 20.0, ends: 11.9}
    last_day_of = {gone: date(2024, 2, 14), swap_: date(2024, 2, 20), bank: date(2024, 2, 22), class_b: date(2024, 2, 9), stop: date(2024, 2, 26), unit: date(2024, 2, 27), ends: date(2024, 2, 28)}
    days = weekdays(date(2024, 2, 1), date(2024, 2, 29))
    bars = [(security, last_day, close, close) for security, close in closes.items() for last_day in [last_day_of[security]]]
    bars += [(keep, day, 20.0, 20.0) for day in days]
    bars += [(divs, day, 40.0, 40.0) if day < date(2024, 2, 6) else (divs, day, 20.0, 20.0) for day in days]
    daily_bars = pl.DataFrame(bars, schema={"security": pl.String, "day": pl.Date, "open": pl.Float64, "close": pl.Float64}, orient="row").with_columns(
        pl.lit(100.0).alias("volume"), pl.lit("alpaca").alias("open_source"), pl.lit("massive").alias("close_source"), pl.lit([], dtype=pl.List(pl.String)).alias("doubts"),
    )
    listed_share_on_its_last_day, share_off_the_exchanges_three_sessions_later = ("BANK", datetime(2024, 2, 22, 15, 0, tzinfo=timezone.utc), 5.0), ("BANK", datetime(2024, 2, 27, 15, 0, tzinfo=timezone.utc), 0.4)
    before_the_session_of_the_day_before = ("BANK", datetime(2024, 2, 26, 10, 0, tzinfo=timezone.utc), 0.9)
    (tmp_path / "finnhub_hf" / "bars_1min").mkdir(parents=True)
    pl.DataFrame([
        {"ticker": ticker, "timestamp": start, "open": price, "high": price, "low": price, "close": price, "volume": 200.0}
        for ticker, start, price in (listed_share_on_its_last_day, before_the_session_of_the_day_before, share_off_the_exchanges_three_sessions_later)
    ]).write_parquet(tmp_path / "finnhub_hf" / "bars_1min" / "month=2024-02.parquet")
    sessions = small_set.sessions_of_the_set()
    traded_days_by_source = small_set.traded_days_of_what_is_no_security_of_the_set((exits,), identified, sessions)
    assert traded_days_by_source["hugging_face"].rows() == [("BANK", date(2024, 2, 27), 0.4, 0.4, 200.0)]
    priced = small_set.priced_exits(exits, daily_bars, traded_days_by_source, sessions)
    printed = capsys.readouterr().out
    assert priced.select("security", "received_price", "received_price_day", "received_price_source", "doubts").rows() == [
        (bank, 0.4, date(2024, 2, 27), "hugging_face", ["one_source", "received_price_one_source"]),
        (class_b, 20.0, date(2024, 2, 9), "massive", ["one_source"]),
        (ends, None, None, None, ["one_source"]),
        (gone, None, None, None, ["one_source"]),
        (swap_, 20.0, date(2024, 2, 20), "massive", ["one_source"]),
        (unit, 20.0, date(2024, 2, 27), "massive", ["one_source"]),
    ]
    assert "received prices, hugging_face: 2 days of 1 of 1 tickers, 1 of a security of the set left out, 0 with no trade" in printed
    assert "exits: 4 name something received: 3 priced on the day of their own price, 1 on a later day, 0 not priced; by source: {'hugging_face': 1, 'massive': 3}" in printed
    assert f"priced on a later day: [('{bank}', datetime.date(2024, 2, 22), 'BANK', 0.4, datetime.date(2024, 2, 27), 'hugging_face')]" in printed and "not priced: []" in printed
    tested = small_set.exits_of_the_set(priced, identified, daily_bars)
    printed = capsys.readouterr().out
    assert tested.select("security", "doubts").rows() == [
        (bank, ["one_source", "received_price_one_source", "no_price_to_set_it_against"]), (class_b, ["one_source"]), (ends, ["one_source"]), (gone, ["one_source"]), (swap_, ["one_source"]),
        (unit, ["one_source"]),
    ]
    assert tested.drop("doubts").rows() == priced.drop("doubts").rows()
    assert f"securities that stop trading with no exit: [('{stop}', datetime.date(2024, 2, 26))]" in printed
    furthest_first = f"the furthest first: [('{swap_}', datetime.date(2024, 2, 20), 10.1, 10.0, "
    assert furthest_first in printed and printed.index(gone, printed.index(furthest_first)) < printed.index(class_b, printed.index(furthest_first)) < printed.index(bank, printed.index(furthest_first))
    assert "exits: doubts: {'no_price_to_set_it_against': 1, 'one_source': 6, 'received_price_one_source': 1}, with none: 0" in printed and "exits: 6 rows, problems: none" in printed

    stock_dividends = small_set.stock_dividends_of_the_set(identified, daily_bars)
    assert small_set.rows_left_out("stock_dividends_left_out").rows() == [(divs, date(2024, 2, 13), 1.3, "alpaca", "overruled_by_a_hand_entered_record")]
    printed = capsys.readouterr().out
    assert stock_dividends.schema == SmallSet.tables["stock_dividends"].columns
    hand_entered_one_is_set_against_the_price_too = (divs, date(2024, 2, 20), 0.5, None, "manual", ["not_seen_in_the_price"])
    assert stock_dividends.rows() == [(divs, date(2024, 2, 6), 1.0, None, "alpaca", ["one_source"]), hand_entered_one_is_set_against_the_price_too]
    assert "stock dividends of alpaca: 3 records, 1 without a security" in printed
    one_never_paid = f"a hand-entered record overrules: [('{divs}', datetime.date(2024, 2, 13), 1.3, 'alpaca', ['one_source'])]"
    assert one_never_paid in printed

    small_set.report_records_placed_after_a_last_trade(identified)
    printed = capsys.readouterr().out
    two_dividends_with_no_exit_and_no_name_change_in_those_days = "{'AlpacaCashDividends': [('BANK', datetime.date(2024, 2, 26)), ('STOP', datetime.date(2024, 2, 27))]}"
    assert f"records dated after a last trade with no name change or exit in those days: {two_dividends_with_no_exit_and_no_name_change_in_those_days}" in printed

    with_the_checks_off = SmallSetWithExitsAndTheChecksOff(tmp_path)
    chosen_with_the_checks_off = with_the_checks_off.chosen_exits(identified)
    priced_with_the_checks_off = with_the_checks_off.priced_exits(
        chosen_with_the_checks_off, daily_bars, with_the_checks_off.traded_days_of_what_is_no_security_of_the_set((chosen_with_the_checks_off,), identified, sessions), sessions,
    )
    assert with_the_checks_off.exits_of_the_set(priced_with_the_checks_off, identified, daily_bars).rows() == tested.rows()
    assert with_the_checks_off.stock_dividends_of_the_set(identified, daily_bars).rows() == stock_dividends.rows()
    assert capsys.readouterr().out == ""

    ticker_of = {keep: "KEEP", gone: "GONE", swap_: "SWAP", bank: "BANK", class_b: "CLSB", stop: "STOP", divs: "DIVS", unit: "UNIT", ends: "ENDS"}
    (tmp_path / "alpaca" / "bars_1day").mkdir(parents=True)
    pl.DataFrame([
        {"symbol": ticker_of[security], "t": f"{day:%Y-%m-%d}T05:00:00Z", "o": open_, "h": max(open_, close), "l": min(open_, close), "c": close, "v": 1000.0, "n": 10} for security, day, open_, close in bars
    ]).write_parquet(tmp_path / "alpaca" / "bars_1day" / "bars.parquet")
    whole_build = {name: rows for name, first_day, rows in with_the_checks_off.pieces_in_order()}
    exits_of_the_build_are_priced = whole_build["exits"].select("security", "received_price", "received_price_day").rows()
    assert exits_of_the_build_are_priced == priced.select("security", "received_price", "received_price_day").rows()


def test_the_leak_test_of_a_month_runs_on_the_days_the_close_shows_up_after_the_session_s_closing_minute(tmp_path):
    minute_bars, daily_bars = disney_s_closing_minutes_of_10_march_2021_and_two_other_days()
    checks = SmallSet(tmp_path).checks_of_a_month(minute_bars.collect(), daily_bars.collect(), {})
    nothing_to_trade_toward = ("US:DIS@2021-01-04", date(2021, 3, 10), 195.06, 195.20, 0.0)
    sold_at_16_00_and_bought_back_at_16_06 = ("US:DIS@2021-01-04", date(2021, 3, 10), 195.25, 195.12, -(195.12 / 195.25 - 1))
    exxon_s_close_shows_up_in_the_closing_minute_and_coca_cola_s_nowhere = [nothing_to_trade_toward]
    assert checks["decided when the close is known"].rows() == exxon_s_close_shows_up_in_the_closing_minute_and_coca_cola_s_nowhere
    assert checks["decided at the session's close"].rows() == [sold_at_16_00_and_bought_back_at_16_06]
    assert checks["prices"].height == 8 and checks["volumes"].height == 4


def test_the_stated_close_is_set_against_the_busiest_minute_and_the_stated_open_against_the_first_minute_most_securities_trade(tmp_path, capsys):
    built_set = SmallSet(tmp_path)
    # Three securities trade on the 5th. At 14:25 all three do, and one in the minute after, a third as many: under the
    # 50% the set states, so no open. At 14:29 two of the three do, 67%: under the 80% it states. At 14:30 all three,
    # and two in the minute after: the open.
    on_the_fifth = [(5, 14, 25, 3, 100.0), (5, 14, 26, 1, 100.0), (5, 14, 29, 2, 100.0), (5, 14, 30, 3, 100.0), (5, 14, 31, 2, 100.0), (5, 21, 0, 1, 900.0)]
    on_the_sixth = [(6, 15, 0, 3, 100.0), (6, 15, 1, 3, 50.0)]
    bars = pl.LazyFrame(
        [(f"US:S{number}@2024-02-01", utc(day, hour, minute), shares_of_each) for day, hour, minute, securities, shares_of_each in (*on_the_fifth, *on_the_sixth) for number in range(securities)],
        schema={"security": pl.String, "start": pl.Datetime("ns", "UTC"), "volume": pl.Float64}, orient="row",
    )
    sessions = built_set.sessions_of_the_set().filter(pl.col("day").is_in([date(2024, 2, 5), date(2024, 2, 6)]))
    capsys.readouterr()
    built_set.report_the_sessions_against_the_trading(sessions, securities_and_shares_of_each_minute(bars).collect())
    printed = capsys.readouterr().out
    assert "check 19, the sessions against the trading: 2 days stated, 2 with bars" in printed
    sixth, at_15_00 = "datetime.date(2024, 2, 6)", "datetime.datetime(2024, 2, 6, 15, 0, tzinfo=zoneinfo.ZoneInfo(key='UTC'))"
    its_stated_open, its_stated_close = [f"datetime.datetime(2024, 2, 6, {hour}, {minute}, tzinfo=zoneinfo.ZoneInfo(key='UTC'))" for hour, minute in ((14, 30), (21, 0))]
    assert f"starts at the stated close on 1 days; the others (day, stated, shown): [({sixth}, {its_stated_close}, {at_15_00})]" in printed
    assert f"starts at the stated open on 1 days; the others (day, stated, shown): [({sixth}, {its_stated_open}, {at_15_00})]" in printed


def test_a_witness_s_rows_are_no_rows_without_a_security_of_the_set_and_a_source_s_are(tmp_path):
    small_raw_folder_where_old_became_new_on_12_february_2024(tmp_path)
    (tmp_path / "alpaca" / "bars_1day").mkdir(parents=True)
    week_before_the_security_took_the_ticker = {"symbol": "NEW", "t": "2024-02-05T05:00:00Z", "o": 1.0, "h": 1.0, "l": 1.0, "c": 1.0, "v": 1.0, "n": 1}
    pl.DataFrame([week_before_the_security_took_the_ticker]).write_parquet(tmp_path / "alpaca" / "bars_1day" / "bars.parquet")
    built_set = SmallSet(tmp_path)
    identified = built_set.identify()
    february = (date(2024, 2, 1), date(2024, 2, 29))
    built_set.rows_with_their_securities((AlpacaDailyBars,), identified.lookups, *february, of_a_witness=True).collect()
    built_set.rows_with_their_securities((AlpacaDailyBars,), identified.lookups, *february, counted_elsewhere=True).collect()
    assert rows_without_a_security_together(built_set.rows_without_a_security).filter(pl.col("dataset") == "AlpacaDailyBars").height == 0
    built_set.rows_with_their_securities((AlpacaDailyBars,), identified.lookups, *february).collect()
    assert rows_without_a_security_together(built_set.rows_without_a_security).filter(pl.col("dataset") == "AlpacaDailyBars").rows() == [
        ("AlpacaDailyBars", "ticker", "NEW", 1, date(2024, 2, 5), date(2024, 2, 5)),
    ]


def test_a_row_left_out_takes_the_source_given_over_its_own_and_an_empty_value_for_a_column_it_lacks():
    with_a_source = pl.DataFrame({"security": ["US:KEEP@2024-02-01"], "ex_date": [date(2024, 2, 6)], "source": ["massive"], "doubts": [["one_source"]]})
    assert rows_left_out_as(SPLITS_LEFT_OUT, with_a_source, "on_the_ex_date_of_a_spin_off", "alpaca").rows() == [("US:KEEP@2024-02-01", date(2024, 2, 6), None, "alpaca", "on_the_ex_date_of_a_spin_off")]
    assert rows_left_out_as(SPLITS_LEFT_OUT, with_a_source, "overruled_by_a_hand_entered_record").rows() == [("US:KEEP@2024-02-01", date(2024, 2, 6), None, "massive", "overruled_by_a_hand_entered_record")]
    assert rows_left_out_as(SPLITS_LEFT_OUT, with_a_source, "overruled_by_a_hand_entered_record").schema == SPLITS_LEFT_OUT.columns

import sys
from datetime import date, datetime, timezone

import polars as pl
import pytest

from pipeline.shared.market.bar_tables import SOURCE_DAILY_BARS, SOURCE_MINUTE_BARS
from pipeline.shared.market.corporate_action_tables import (
    HAND_ENTERED_CASH_DIVIDENDS, HAND_ENTERED_SPLITS, HAND_ENTERED_STOCK_DIVIDENDS, SOURCE_CASH_DIVIDENDS, SOURCE_MERGERS, SOURCE_SECURITY_LINKS, SOURCE_SPIN_OFFS, SOURCE_SPLITS, SOURCE_STOCK_DIVIDENDS, SOURCE_UNIT_SPLITS,
)
from pipeline.shared.market.membership_tables import SOURCE_INDEX_MEMBERSHIP
from pipeline.shared.market.security_tables import HAND_ENTERED_CURRENCIES, LAST_TICKER, SOURCE_TICKER_DETAILS, TICKER_OF_THE_DAY, TICKER_OF_THE_DAY_FOR_RECORDS
from pipeline.shared.market.session_tables import SOURCE_SESSIONS
from pipeline.standardise.market import alpaca, hugging_face, ibkr, manual, massive, tiingo, tradingview
from pipeline.standardise.market.alpaca import AlpacaCashDividends, AlpacaCashMergers, AlpacaDailyBars, AlpacaForwardSplits, AlpacaMinuteBars, AlpacaNameChanges, AlpacaReverseSplits, AlpacaSpinOffs, AlpacaStockAndCashMergers, AlpacaStockDividends, AlpacaStockMergers, AlpacaUnitSplitAlternateSecurities, AlpacaUnitSplitNewSecurities
from pipeline.standardise.market.exchange_calendar import sessions_of_an_exchange
from pipeline.standardise.market.hugging_face import HuggingFaceMinuteBars
from pipeline.standardise.market.ibkr import IbkrDailyBarsSplitAdjusted, IbkrDailyBarsSplitAndDividendAdjusted, IbkrMinuteBarsOfTheSession, IbkrSampledMinuteBars
from pipeline.standardise.market.manual import (
    ManualCashDividends, ManualCurrencies, ManualExits, ManualSecurityLinks, ManualShareClassConversions, ManualSpinOffs, ManualSplits, ManualStockDividends, SP500Membership,
)
from pipeline.standardise.market.massive import MassiveCashDividends, MassiveDailyBars, MassiveDelistedTickers, MassiveListedTickers, MassiveSplits
from pipeline.standardise.market.tiingo import TiingoCashDividends, TiingoDailyBars, TiingoDailyBarsSplitAndDividendAdjusted, TiingoSplits
from pipeline.standardise.market.tradingview import TradingViewDailyBars
from pipeline.standardise.raw_dataset import RawDataset, read_columns, vendor_of
from pipeline.validate.problems import count_problems


def alpaca_row(symbol, t, price=10.0, volume=100):
    return {"c": price, "h": price, "l": price, "n": 1, "o": price, "t": t, "v": volume, "vw": price, "symbol": symbol}


def write_alpaca_month(raw, month, rows, part="part-0000"):
    folder = raw / "alpaca" / "bars_1min" / f"month={month}"
    folder.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(rows).write_parquet(folder / f"{part}.parquet")


@pytest.fixture
def raw(tmp_path):
    write_alpaca_month(tmp_path, "2021-11", [
        alpaca_row("ZVZZT", "2021-11-30T15:00:00Z"),
        alpaca_row("MSFT", "2021-11-30T14:30:00Z"),
        alpaca_row("AAPL", "2021-11-30T23:59:00Z"),
        alpaca_row("AAPL", "2021-11-29T14:30:00Z"),
        alpaca_row("AAPL", "2021-12-01T00:00:00Z"),
    ])
    write_alpaca_month(tmp_path, "2021-12", [
        alpaca_row("AAPL", "2021-12-01T14:30:00Z"),
        alpaca_row("AAPL", "2021-12-01T00:30:00Z"),
        alpaca_row("AAPL", "2021-12-01T00:00:00Z"),
    ])
    return tmp_path


def test_read_columns_takes_only_the_named_columns_in_their_stated_types_from_every_file_and_a_column_added_later_changes_nothing(tmp_path):
    pl.DataFrame({"a": [1, 2], "b": ["x", "y"]}).write_parquet(tmp_path / "one.parquet")
    pl.DataFrame({"a": [3], "b": ["z"], "added_later": [0.5]}).write_parquet(tmp_path / "two.parquet")
    table = read_columns([tmp_path / "one.parquet", tmp_path / "two.parquet"], {"b": pl.String, "a": pl.Float64}).collect()
    assert table.schema == {"b": pl.String, "a": pl.Float64}
    assert table.rows() == [("x", 1.0), ("y", 2.0), ("z", 3.0)]


def test_read_columns_names_the_file_and_the_missing_column(tmp_path):
    pl.DataFrame({"a": [1]}).write_parquet(tmp_path / "one.parquet")
    with pytest.raises(KeyError) as error:
        read_columns([tmp_path / "one.parquet"], {"a": pl.Int64, "gone": pl.Int64})
    assert "one.parquet" in str(error.value) and "gone" in str(error.value)


def test_read_columns_reads_plain_date_text_as_a_date_and_stops_on_any_other_text(tmp_path):
    pl.DataFrame({"ex_date": ["2021-01-04", None]}).write_parquet(tmp_path / "plain.parquet")
    pl.DataFrame({"ex_date": ["2021-01-04T00:00:00.000Z"]}).write_parquet(tmp_path / "other.parquet")
    assert read_columns([tmp_path / "plain.parquet"], {"ex_date": pl.Date}).collect()["ex_date"].to_list() == [date(2021, 1, 4), None]
    with pytest.raises(pl.exceptions.InvalidOperationError):
        read_columns([tmp_path / "other.parquet"], {"ex_date": pl.Date}).collect()


def minute(number, second=0):
    return datetime(2021, 1, 4, 14, 30 + number, second, tzinfo=timezone.utc)


def test_count_problems_counts_each_planted_fault():
    bars = pl.LazyFrame({
        "ticker": ["A", "A", "B", "B", "C"],
        "start": [minute(1), minute(1), minute(1), minute(2, second=30), minute(1)],
        "day": [date(2021, 1, 4)] * 5,
        "open": [10.0, 10.0, 5.0, None, 0.0],
        "high": [11.0, 12.0, 4.0, 1.0, 1.0],
        "low": [9.0, 9.0, 6.0, 1.0, 0.0],
        "close": [10.5, 13.0, 5.0, 1.0, 1.0],
        "volume": [100.0, 100.0, -1.0, 5.0, 0.0],
        "trades": [None, 1, 1, -1, 0],
    })
    assert count_problems(bars, SOURCE_MINUTE_BARS) == {
        "rows": 5,
        "same ticker and start twice": 2,
        "empty value": 1,
        "high below low": 1,
        "open outside low to high": 1,
        "close outside low to high": 2,
        "price not above zero": 1,
        "volume below zero": 1,
        "trade count below zero": 1,
        "start not on a whole minute": 1,
    }


def test_count_problems_uses_the_bar_rules_on_daily_bars_too():
    bars = pl.LazyFrame({
        "ticker": ["A", "A", "B"],
        "day": [date(2021, 1, 4), date(2021, 1, 5), date(2021, 1, 4)],
        "open": [10.0, None, 5.0],
        "high": [11.0, 11.0, 4.0],
        "low": [9.0, 9.0, 6.0],
        "close": [10.5, 10.5, 5.0],
        "volume": [0.0, 100.0, 100.0],
        "trades": [0, None, 7],
    })
    assert count_problems(bars, SOURCE_DAILY_BARS) == {
        "rows": 3,
        "same ticker and day twice": 0,
        "empty value": 1,
        "high below low": 1,
        "open outside low to high": 1,
        "close outside low to high": 1,
        "price not above zero": 0,
        "volume below zero": 0,
        "trade count below zero": 0,
    }


@pytest.mark.parametrize("first_day, last_day, months", [
    (date(2021, 11, 30), date(2021, 11, 30), ["2021-11", "2021-12"]),
    (date(2021, 1, 4), date(2021, 4, 15), ["2021-01", "2021-02", "2021-03", "2021-04"]),
    (date(2021, 12, 31), date(2021, 12, 31), ["2021-12", "2022-01"]),
    (date(2024, 2, 28), date(2024, 2, 28), ["2024-02"]),
    (date(2024, 2, 29), date(2024, 2, 29), ["2024-02", "2024-03"]),
])
def test_alpaca_months_to_open(first_day, last_day, months):
    assert AlpacaMinuteBars("raw").months_to_open(first_day, last_day) == months


def test_alpaca_evening_bars_of_a_months_last_day_come_from_the_next_folder_and_a_bar_stored_in_both_comes_once(raw):
    bars = AlpacaMinuteBars(raw).read(date(2021, 11, 30), date(2021, 11, 30), subjects=["AAPL"]).collect()
    assert bars["start"].to_list() == [
        datetime(2021, 11, 30, 23, 59, tzinfo=timezone.utc),
        datetime(2021, 12, 1, 0, 0, tzinfo=timezone.utc),
        datetime(2021, 12, 1, 0, 30, tzinfo=timezone.utc),
    ]
    assert set(bars["day"]) == {date(2021, 11, 30)}


def test_alpaca_two_different_bars_for_one_minute_are_both_kept(raw):
    write_alpaca_month(raw, "2021-11", [alpaca_row("MSFT", "2021-11-30T14:30:00Z", price=99.0)], part="part-0001")
    bars = AlpacaMinuteBars(raw).read(date(2021, 11, 30), date(2021, 11, 30), subjects=["MSFT"]).collect()
    assert sorted(bars["close"]) == [10.0, 99.0]


def test_alpaca_missing_month_is_reported_and_the_rest_is_read(raw, capsys):
    bars = AlpacaMinuteBars(raw).read(date(2021, 10, 29), date(2021, 11, 29)).collect()
    assert "no files for 2021-10" in capsys.readouterr().out
    assert bars.select("ticker", "day").rows() == [("AAPL", date(2021, 11, 29))]


def test_hugging_face_minute_bars_come_out_in_the_same_form(tmp_path):
    folder = tmp_path / "finnhub_hf" / "bars_1min"
    folder.mkdir(parents=True)
    pl.DataFrame({
        "timestamp": [datetime(2021, 12, 1, 0, 30, tzinfo=timezone.utc), datetime(2021, 11, 30, 14, 30, tzinfo=timezone.utc)],
        "open": [10.0, 10.0], "high": [10.0, 10.0], "low": [10.0, 10.0], "close": [10.0, 10.0],
        "volume": [300.0, 2.5], "ticker": ["AAPL", "AAPL"],
    }).with_columns(pl.col("timestamp").dt.cast_time_unit("ns")).write_parquet(folder / "month=2021-11.parquet")
    bars = HuggingFaceMinuteBars(tmp_path).read(date(2021, 11, 30), date(2021, 11, 30)).collect()
    assert bars.schema == SOURCE_MINUTE_BARS.columns
    assert bars["day"].to_list() == [date(2021, 11, 30), date(2021, 11, 30)]
    assert bars["trades"].to_list() == [None, None]
    assert bars["volume"].to_list() == [2.5, 300.0]


def test_alpaca_daily_bar_gets_its_new_york_day_in_winter_and_summer(tmp_path):
    folder = tmp_path / "alpaca" / "bars_1day"
    folder.mkdir(parents=True)
    pl.DataFrame([alpaca_row("AAPL", "2021-01-04T05:00:00Z"), alpaca_row("AAPL", "2021-07-01T04:00:00Z")]).write_parquet(folder / "part-0000.parquet")
    bars = AlpacaDailyBars(tmp_path).read(date(2021, 1, 1), date(2021, 12, 31)).collect()
    assert bars.schema == SOURCE_DAILY_BARS.columns
    assert bars["day"].to_list() == [date(2021, 1, 4), date(2021, 7, 1)]


def test_tiingo_day_is_read_as_written_not_moved_to_the_evening_before_and_its_adjusted_series_from_its_adjusted_columns(tmp_path):
    folder = tmp_path / "tiingo" / "bars_1day"
    folder.mkdir(parents=True)
    pl.DataFrame({
        "date": ["2021-01-04T00:00:00.000Z"], "close": [10.0], "high": [11.0], "low": [9.0], "open": [9.5], "volume": [100], "adjClose": [5.0], "adjHigh": [5.5], "adjLow": [4.5],
        "adjOpen": [4.75], "adjVolume": [200], "divCash": [0.0], "splitFactor": [1.0], "symbol": ["A"],
    }).write_parquet(folder / "symbol=A.parquet")
    shown = ("ticker", "day", "open", "high", "low", "close", "volume", "trades")
    bars = TiingoDailyBars(tmp_path).read(date(2021, 1, 1), date(2021, 1, 31)).collect()
    adjusted = TiingoDailyBarsSplitAndDividendAdjusted(tmp_path).read(date(2021, 1, 1), date(2021, 1, 31)).collect()
    assert bars.schema == adjusted.schema == SOURCE_DAILY_BARS.columns
    assert bars.select(shown).rows() == [("A", date(2021, 1, 4), 9.5, 11.0, 9.0, 10.0, 100.0, None)]
    assert adjusted.select(shown).rows() == [("A", date(2021, 1, 4), 4.75, 5.5, 4.5, 5.0, 200.0, None)]


def test_massive_daily_bars_keep_a_volume_that_is_not_whole_and_round_a_trade_count(tmp_path):
    folder = tmp_path / "massive" / "bars_1day"
    folder.mkdir(parents=True)
    one_day = {"ticker": ["GEHC"], "o": [83.0], "c": [83.86], "h": [84.0], "l": [82.0]}
    pl.DataFrame({**one_day, "v": [2926478.304641], "n": [41000.0], "day": [date(2026, 2, 23)]}).write_parquet(folder / "day=2026-02-23.parquet")
    pl.DataFrame({**one_day, "v": [3000000.0], "n": [40000], "day": [date(2026, 2, 20)]}).write_parquet(folder / "day=2026-02-20.parquet")
    pl.DataFrame({**one_day, "v": [3100000.0], "n": [12.5], "day": [date(2026, 2, 24)]}).write_parquet(folder / "day=2026-02-24.parquet")
    bars = MassiveDailyBars(tmp_path).read(date(2026, 2, 1), date(2026, 2, 28)).collect()
    assert bars.schema == SOURCE_DAILY_BARS.columns
    assert bars["volume"].to_list() == [3000000.0, 2926478.304641, 3100000.0]
    assert bars["trades"].to_list() == [40000, 41000, 13]


def write_tradingview_series(raw, folder_name, ticker, feed_and_symbol, close):
    folder = raw / "tradingview" / folder_name
    folder.mkdir(parents=True, exist_ok=True)
    pl.DataFrame({
        "t": [1609770600.0], "open": [close], "high": [close], "low": [close], "close": [close], "volume": [1000.5],
        "close_split_adjusted": [None], "ticker": [ticker], "tv_symbol": [feed_and_symbol], "day": [date(2021, 1, 4)],
    }, schema_overrides={"close_split_adjusted": pl.Float64}).write_parquet(folder / f"batch={ticker}.parquet")


def test_tradingview_keeps_only_us_share_series_and_reads_the_fix_folder(tmp_path):
    write_tradingview_series(tmp_path, "bars_1day", "AAPL", "Cboe One:AAPL", 129.41)
    write_tradingview_series(tmp_path, "bars_1day", "DOW", "IG:DOW", 30223.9)
    write_tradingview_series(tmp_path, "bars_1day", "SBNY", "OTC:SBNY", 135.5)
    write_tradingview_series(tmp_path, "bars_1day_fix", "DOW", "Cboe One:DOW", 54.07)
    bars = TradingViewDailyBars(tmp_path).read(date(2021, 1, 4), date(2021, 1, 4)).collect()
    assert bars.schema == SOURCE_DAILY_BARS.columns
    assert bars.select("ticker", "close", "volume").rows() == [("AAPL", 129.41, 1000.5), ("DOW", 54.07, 1000.5), ("SBNY", 135.5, 1000.5)]


def test_ibkr_minute_bars_of_the_session_take_the_ticker_from_the_folder_and_the_sampled_ones_from_their_column(tmp_path):
    folder = tmp_path / "ibkr" / "bars_1min_rth" / "market=US" / "symbol=SPY"
    folder.mkdir(parents=True)
    one_minute = {"open": [415.47], "high": [415.78], "low": [415.38], "close": [415.66], "volume": [402213.0], "average": [415.555], "barCount": [1475]}
    pl.DataFrame({"date": [datetime(2023, 5, 1, 13, 30, tzinfo=timezone.utc)], **one_minute}).write_parquet(folder / "month=2023-05.parquet")
    pl.DataFrame({"date": [datetime(2023, 6, 1, 13, 30, tzinfo=timezone.utc)], **one_minute}).write_parquet(folder / "month=2023-06.parquet")
    session = IbkrMinuteBarsOfTheSession(tmp_path).read(date(2023, 5, 1), date(2023, 5, 31)).collect()
    assert session.schema == SOURCE_MINUTE_BARS.columns
    assert session.rows() == [("SPY", datetime(2023, 5, 1, 13, 30, tzinfo=timezone.utc), date(2023, 5, 1), 415.47, 415.78, 415.38, 415.66, 402213.0, 1475)]
    pl.DataFrame({
        "ticker": ["NFLX", "NFLX"], "day": [date(2023, 9, 5)] * 2, "ts": [datetime(2023, 9, 5, 13, 30, tzinfo=timezone.utc), datetime(2023, 9, 6, 0, 30, tzinfo=timezone.utc)],
        "o": [44.0, 44.1], "h": [44.2, 44.1], "l": [43.9, 44.1], "c": [44.1, 44.1], "v": [5000.0, 10.0],
    }).write_parquet(tmp_path / "ibkr" / "spot_bars.parquet")
    sampled = IbkrSampledMinuteBars(tmp_path).read(date(2023, 9, 1), date(2023, 9, 30)).collect()
    assert sampled.schema == SOURCE_MINUTE_BARS.columns
    new_york_day_of_each_minute = [date(2023, 9, 5), date(2023, 9, 5)]
    assert sampled["day"].to_list() == new_york_day_of_each_minute and sampled["ticker"].to_list() == ["NFLX", "NFLX"] and sampled["trades"].to_list() == [None, None]


def write_ibkr_daily_series(raw, ticker, file_name, close, with_symbol_column):
    folder = raw / "ibkr" / "bars_1day" / "market=US" / f"symbol={ticker}"
    folder.mkdir(parents=True, exist_ok=True)
    bars = {"date": [date(2021, 1, 4)], "open": [close], "high": [close], "low": [close], "close": [close], "volume": [1500.0], "average": [close], "barCount": [12]}
    if with_symbol_column:
        bars["symbol"] = [ticker]
    pl.DataFrame(bars).write_parquet(folder / file_name)


def test_ibkr_ticker_comes_from_the_folder_name_and_each_series_from_its_own_file(tmp_path):
    write_ibkr_daily_series(tmp_path, "BRK.B", "trades.parquet", 228.45, with_symbol_column=True)
    write_ibkr_daily_series(tmp_path, "BRK.B", "adjusted_last.parquet", 228.45, with_symbol_column=True)
    write_ibkr_daily_series(tmp_path, "SPY", "trades.parquet", 368.79, with_symbol_column=False)
    write_ibkr_daily_series(tmp_path, "SPY", "adjusted_last.parquet", 345.11, with_symbol_column=False)
    bars = IbkrDailyBarsSplitAdjusted(tmp_path).read(date(2021, 1, 4), date(2021, 1, 4)).collect()
    assert bars.schema == SOURCE_DAILY_BARS.columns
    assert bars.select("ticker", "close", "trades").rows() == [("BRK.B", 228.45, 12), ("SPY", 368.79, 12)]
    with_dividends = IbkrDailyBarsSplitAndDividendAdjusted(tmp_path).read(date(2021, 1, 4), date(2021, 1, 4), subjects=["SPY"]).collect()
    assert with_dividends.select("ticker", "close").rows() == [("SPY", 345.11)]


def test_alpaca_two_dividends_that_differ_only_by_record_id_are_both_kept(tmp_path):
    folder = tmp_path / "alpaca" / "corporate_actions"
    folder.mkdir(parents=True)
    one_dividend = {
        "cusip": "345370860", "ex_date": "2025-02-18", "foreign": False, "payable_date": "2025-03-03", "process_date": "2025-03-03",
        "rate": 0.15, "record_date": "2025-02-18", "special": False, "symbol": "F",
    }
    pl.DataFrame([{**one_dividend, "id": "regular"}, {**one_dividend, "id": "supplemental"}]).write_parquet(folder / "cash_dividends.parquet")
    dividends = AlpacaCashDividends(tmp_path).read(date(2025, 1, 1), date(2025, 12, 31)).collect()
    assert dividends.schema == SOURCE_CASH_DIVIDENDS.columns
    assert dividends.select("ticker", "ex_date", "cash_per_share", "pay_date", "source_record_id").rows() == [
        ("F", date(2025, 2, 18), 0.15, date(2025, 3, 3), "regular"),
        ("F", date(2025, 2, 18), 0.15, date(2025, 3, 3), "supplemental"),
    ]
    assert dividends["currency"].to_list() == [None, None]


def test_tiingo_dividends_and_splits_are_only_the_days_with_cash_or_a_factor_and_the_factor_is_new_shares_for_one_old_share(tmp_path):
    folder = tmp_path / "tiingo" / "bars_1day"
    folder.mkdir(parents=True)
    pl.DataFrame({
        "date": ["2021-07-30T00:00:00.000Z", "2021-08-02T00:00:00.000Z", "2021-08-03T00:00:00.000Z"],
        "close": [12.95, 100.6, 103.3], "divCash": [0.0, 0.0, 0.08], "splitFactor": [1.0, 0.125, 1.0], "symbol": ["GE"] * 3,
    }).write_parquet(folder / "symbol=GE.parquet")
    dividends = TiingoCashDividends(tmp_path).read(date(2021, 1, 1), date(2021, 12, 31)).collect()
    splits = TiingoSplits(tmp_path).read(date(2021, 1, 1), date(2021, 12, 31)).collect()
    assert dividends.schema == SOURCE_CASH_DIVIDENDS.columns
    assert splits.schema == SOURCE_SPLITS.columns
    assert dividends.select("ticker", "ex_date", "cash_per_share", "source_record_id").rows() == [("GE", date(2021, 8, 3), 0.08, None)]
    assert splits.rows() == [("GE", date(2021, 8, 2), 0.125, 1.0, 0.125, None, None, None)]


def test_alpaca_split_ratio_is_new_shares_for_one_old_share_forward_and_reverse(tmp_path):
    folder = tmp_path / "alpaca" / "corporate_actions"
    folder.mkdir(parents=True)
    dates = {"payable_date": "2024-06-07", "process_date": "2024-06-10", "record_date": "2024-06-06"}
    pl.DataFrame([
        {"cusip": "67066G104", "due_bill_redemption_date": "2024-06-10", "ex_date": "2024-06-10", "id": "ten for one", "new_rate": 10, "old_rate": 1, "symbol": "NVDA", **dates},
    ]).write_parquet(folder / "forward_splits.parquet")
    pl.DataFrame([
        {"ex_date": "2021-08-02", "id": "one for eight", "new_cusip": "369604301", "new_rate": 1, "old_cusip": "369604103", "old_rate": 8.0, "symbol": "GE", **dates},
    ]).write_parquet(folder / "reverse_splits.parquet")
    forward = AlpacaForwardSplits(tmp_path).read(date(2021, 1, 1), date(2024, 12, 31)).collect()
    reverse = AlpacaReverseSplits(tmp_path).read(date(2021, 1, 1), date(2024, 12, 31)).collect()
    assert forward.schema == SOURCE_SPLITS.columns
    assert reverse.schema == SOURCE_SPLITS.columns
    assert forward.rows() == [("NVDA", date(2024, 6, 10), 10.0, 1.0, 10.0, "67066G104", None, "ten for one")]
    assert reverse.rows() == [("GE", date(2021, 8, 2), 1.0, 8.0, 0.125, "369604103", "369604301", "one for eight")]


def test_massive_split_ratio_is_split_to_over_split_from_and_two_splits_on_one_day_are_both_kept(tmp_path):
    folder = tmp_path / "massive" / "reference"
    folder.mkdir(parents=True)
    pl.DataFrame([
        {"execution_date": "2024-06-10", "id": "ten for one", "split_from": 1.0, "split_to": 10.0, "ticker": "NVDA"},
        {"execution_date": "2024-07-29", "id": "a", "split_from": 10000.0, "split_to": 1.0, "ticker": "AINC"},
        {"execution_date": "2024-07-29", "id": "b", "split_from": 1.0, "split_to": 10000.0, "ticker": "AINC"},
    ]).write_parquet(folder / "splits.parquet")
    splits = MassiveSplits(tmp_path).read(date(2024, 1, 1), date(2024, 12, 31)).collect()
    assert splits.schema == SOURCE_SPLITS.columns
    assert splits.select("ticker", "ex_date", "new_shares", "old_shares", "new_shares_per_old_share", "source_record_id").rows() == [
        ("AINC", date(2024, 7, 29), 1.0, 10000.0, 0.0001, "a"),
        ("AINC", date(2024, 7, 29), 10000.0, 1.0, 10000.0, "b"),
        ("NVDA", date(2024, 6, 10), 10.0, 1.0, 10.0, "ten for one"),
    ]


def test_alpaca_spin_off_gives_received_shares_per_share_held_and_one_spin_off_filed_twice_stays_two_rows(tmp_path):
    folder = tmp_path / "alpaca" / "corporate_actions"
    folder.mkdir(parents=True)
    warrants = {"ex_date": "2026-02-09", "new_cusip": "98421M114", "new_rate": 0.5, "new_symbol": "XRXDW", "source_cusip": "98421M106", "source_rate": 1, "source_symbol": "XRX", "due_bill_redemption_date": None}
    pl.DataFrame([
        {**warrants, "id": "first filing", "payable_date": None, "process_date": "2026-02-09", "record_date": None},
        {**warrants, "id": "second filing", "payable_date": "2026-02-12", "process_date": "2026-02-12", "record_date": "2026-02-09"},
        {"ex_date": "2023-01-04", "new_cusip": "36266G107", "new_rate": 1.0, "new_symbol": "GEHC", "source_cusip": "369604301", "source_rate": 3, "source_symbol": "GE",
         "due_bill_redemption_date": "2023-01-05", "id": "one for three", "payable_date": "2023-01-03", "process_date": "2023-01-04", "record_date": "2022-12-16"},
    ]).write_parquet(folder / "spin_offs.parquet")
    spin_offs = AlpacaSpinOffs(tmp_path).read(date(2021, 1, 1), date(2026, 12, 31))
    assert spin_offs.collect_schema() == SOURCE_SPIN_OFFS.columns
    assert spin_offs.select("ticker", "ex_date", "received_ticker", "received_shares", "shares_held", "received_shares_per_share_held", "pay_date", "source_record_id").sort("ticker", "source_record_id").collect().rows() == [
        ("GE", date(2023, 1, 4), "GEHC", 1.0, 3.0, 1 / 3, date(2023, 1, 3), "one for three"),
        ("XRX", date(2026, 2, 9), "XRXDW", 0.5, 1.0, 0.5, None, "first filing"),
        ("XRX", date(2026, 2, 9), "XRXDW", 0.5, 1.0, 0.5, date(2026, 2, 12), "second filing"),
    ]
    assert count_problems(spin_offs, SOURCE_SPIN_OFFS)["same ticker and ex_date and received_ticker twice"] == 2


def test_read_columns_reads_a_csv_file_as_text_and_then_into_the_stated_types(tmp_path):
    (tmp_path / "good.csv").write_text('ticker,ex_date,ratio,evidence\nMRK,2021-06-03,0.1,"one for ten, from 2021-06-03"\nLB,,,\n', encoding="utf-8")
    (tmp_path / "bad.csv").write_text("ticker,ratio\nMRK,one tenth\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("ticker\nMRK\n", encoding="utf-8")
    table = read_columns([tmp_path / "good.csv"], {"ticker": pl.String, "ex_date": pl.Date, "ratio": pl.Float64, "evidence": pl.String}).collect()
    assert table.rows() == [("MRK", date(2021, 6, 3), 0.1, "one for ten, from 2021-06-03"), ("LB", None, None, None)]
    with pytest.raises(pl.exceptions.InvalidOperationError):
        read_columns([tmp_path / "bad.csv"], {"ticker": pl.String, "ratio": pl.Float64}).collect()
    with pytest.raises(ValueError) as error:
        read_columns([tmp_path / "notes.txt"], {"ticker": pl.String})
    assert "notes.txt" in str(error.value)


def test_manual_spin_off_states_one_number_which_is_the_received_shares_for_one_share_held(tmp_path):
    folder = tmp_path / "manual"
    folder.mkdir()
    (folder / "spin_offs.csv").write_text('source_ticker,new_ticker,ex_date,new_per_old,evidence\nIBM,KD,2021-11-04,0.2,"one Kyndryl share for every five IBM shares, from 2021-11-04"\n', encoding="utf-8")
    spin_offs = ManualSpinOffs(tmp_path).read(date(2021, 1, 1), date(2021, 12, 31)).collect()
    assert spin_offs.schema == SOURCE_SPIN_OFFS.columns
    assert spin_offs.rows() == [("IBM", date(2021, 11, 4), "KD", 0.2, 1.0, 0.2, None, None, None, None)]


def test_a_hand_entered_dividend_is_read_with_its_dates_and_its_evidence_stays_in_the_file(tmp_path):
    folder = tmp_path / "manual"
    folder.mkdir()
    (folder / "cash_dividends.csv").write_text(
        "ticker,ex_date,cash_per_share,currency,declaration_date,pay_date,evidence\n"
        'FCX,2022-01-13,0.15,USD,2021-12-22,2022-02-01,"the release of 2021-12-22: $0.15 per share, a base of $0.075 and a variable part of $0.075"\n'
        "TEL,2024-11-22,0.65,USD,,2024-12-06,with no declaration date\n"
        "CRH,2022-03-10,0,,,,its documents show no dividend on this day\n", encoding="utf-8")
    dividends = ManualCashDividends(tmp_path).read(date(2021, 1, 1), date(2024, 12, 31)).collect().sort("ticker")
    assert dividends.schema == SOURCE_CASH_DIVIDENDS.columns
    day_on_which_nothing_was_paid = ("CRH", date(2022, 3, 10), 0.0, None, None, None, None, None)
    problems_by_the_table_the_file_is_read_with = count_problems(dividends.lazy(), ManualCashDividends.table)
    assert problems_by_the_table_the_file_is_read_with.pop("rows") == 3 and not any(problems_by_the_table_the_file_is_read_with.values())
    with_cash_below_zero = dividends.with_columns(pl.lit(-0.5).alias("cash_per_share")).lazy()
    assert count_problems(with_cash_below_zero, HAND_ENTERED_CASH_DIVIDENDS)["cash per share below zero"] == 3
    assert count_problems(dividends.lazy(), SOURCE_CASH_DIVIDENDS)["cash per share not above zero"] == 1
    assert dividends.rows() == [
        day_on_which_nothing_was_paid,
        ("FCX", date(2022, 1, 13), 0.15, "USD", date(2021, 12, 22), date(2022, 2, 1), None, None),
        ("TEL", date(2024, 11, 22), 0.65, "USD", None, date(2024, 12, 6), None, None),
    ]
    assert ManualCashDividends(tmp_path).read(date(2022, 1, 1), date(2022, 12, 31), ["FCX", "TEL"]).collect().height == 1


def test_alpaca_mergers_from_three_files_come_out_in_one_form(tmp_path):
    folder = tmp_path / "alpaca" / "corporate_actions"
    folder.mkdir(parents=True)
    pl.DataFrame([
        {"acquiree_cusip": "92556H206", "acquiree_symbol": "PARA", "acquirer_cusip": "69932A204", "acquirer_symbol": "PSKY", "effective_date": "2025-08-07", "id": "cash part", "process_date": "2025-08-07", "rate": 15.0, "payable_date": None},
    ]).write_parquet(folder / "cash_mergers.parquet")
    pl.DataFrame([
        {"acquiree_cusip": "92556H206", "acquiree_rate": 1, "acquiree_symbol": "PARA", "acquirer_cusip": "69932A204", "acquirer_rate": 1.0, "acquirer_symbol": "PSKY", "effective_date": "2025-08-07", "id": "share part", "payable_date": "2025-08-07", "process_date": "2025-08-07"},
        {"acquiree_cusip": "03768E105", "acquiree_rate": 2, "acquiree_symbol": "APO", "acquirer_cusip": "03769M106", "acquirer_rate": 1.0, "acquirer_symbol": "", "effective_date": "2022-01-01", "id": "no ticker", "payable_date": None, "process_date": "2022-01-01"},
    ]).write_parquet(folder / "stock_mergers.parquet")
    pl.DataFrame([
        {"acquiree_cusip": "278265103", "acquiree_rate": 1, "acquiree_symbol": "EV", "acquirer_cusip": "617446448", "acquirer_rate": 0.5833, "acquirer_symbol": "MS", "cash_rate": 28.25, "effective_date": "2021-03-01", "id": "both", "process_date": "2021-03-01", "payable_date": None},
    ]).write_parquet(folder / "stock_and_cash_mergers.parquet")
    window = (date(2021, 1, 1), date(2025, 12, 31))
    shown = ("ticker", "effective_date", "buyer_ticker", "cash_per_share", "received_ticker", "received_shares", "shares_held", "received_shares_per_share_held", "buyer_cusip", "received_cusip", "source_record_id")
    cash, stock, both = (source(tmp_path).read(*window).collect() for source in (AlpacaCashMergers, AlpacaStockMergers, AlpacaStockAndCashMergers))
    assert cash.schema == stock.schema == both.schema == SOURCE_MERGERS.columns
    assert cash.select(shown).rows() == [("PARA", date(2025, 8, 7), "PSKY", 15.0, None, None, None, None, "69932A204", None, "cash part")]
    assert stock.select(shown).rows() == [
        ("APO", date(2022, 1, 1), None, None, None, 1.0, 2.0, 0.5, "03769M106", "03769M106", "no ticker"),
        ("PARA", date(2025, 8, 7), "PSKY", None, "PSKY", 1.0, 1.0, 1.0, "69932A204", "69932A204", "share part"),
    ]
    assert both.select(shown).rows() == [("EV", date(2021, 3, 1), "MS", 28.25, "MS", 0.5833, 1.0, 0.5833, "617446448", "617446448", "both")]
    counts = count_problems(pl.concat([cash, stock, both]).lazy(), SOURCE_MERGERS)
    assert counts.pop("rows") == 4
    assert set(counts.values()) == {0}


def test_alpaca_names_no_buyer_where_the_symbol_is_the_code_of_a_right_and_the_right_keeps_its_code(tmp_path):
    folder = tmp_path / "alpaca" / "corporate_actions"
    folder.mkdir(parents=True)
    pl.DataFrame([
        {"acquiree_cusip": "436440101", "acquiree_symbol": "HOLX", "acquirer_cusip": "436CVR021", "acquirer_symbol": "436CVR021", "effective_date": "2026-04-07", "id": "a code", "process_date": "2026-04-07", "rate": 76.0, "payable_date": None},
        {"acquiree_cusip": "48203R104", "acquiree_symbol": "JNPR", "acquirer_cusip": "42824C109", "acquirer_symbol": "HPE", "effective_date": "2025-07-02", "id": "a ticker", "process_date": "2025-07-02", "rate": 40.0, "payable_date": None},
    ]).write_parquet(folder / "cash_mergers.parquet")
    pl.DataFrame([
        {"acquiree_cusip": "M2682V108", "acquiree_rate": 1, "acquiree_symbol": "CYBR", "acquirer_cusip": "M26CNT069", "acquirer_rate": 1.0, "acquirer_symbol": "M26CNT069", "effective_date": "2026-02-11", "id": "a code", "payable_date": None, "process_date": "2026-02-11"},
    ]).write_parquet(folder / "stock_mergers.parquet")
    pl.DataFrame([
        {"acquiree_cusip": "931427108", "acquiree_rate": 1, "acquiree_symbol": "WBA", "acquirer_cusip": "931CVR013", "acquirer_rate": 1.0, "acquirer_symbol": "931CVR013", "cash_rate": 11.45, "effective_date": "2025-08-29", "id": "cash and a right", "process_date": "2025-08-29", "payable_date": "2025-08-29"},
        {"acquiree_cusip": "278265103", "acquiree_rate": 1, "acquiree_symbol": "EV", "acquirer_cusip": "617446448", "acquirer_rate": 0.5833, "acquirer_symbol": "MS", "cash_rate": 28.25, "effective_date": "2021-03-01", "id": "cash and the buyer's shares", "process_date": "2021-03-01", "payable_date": None},
    ]).write_parquet(folder / "stock_and_cash_mergers.parquet")
    window = (date(2021, 1, 1), date(2026, 12, 31))
    shown = ("ticker", "buyer_ticker", "buyer_cusip", "received_ticker", "received_cusip")
    cash, stock, both = (source(tmp_path).read(*window).collect().select(shown).rows() for source in (AlpacaCashMergers, AlpacaStockMergers, AlpacaStockAndCashMergers))
    assert cash == [("HOLX", None, None, None, None), ("JNPR", "HPE", "42824C109", None, None)]
    assert stock == [("CYBR", None, None, "M26CNT069", "M26CNT069")]
    assert both == [("EV", "MS", "617446448", "MS", "617446448"), ("WBA", None, None, "931CVR013", "931CVR013")]


def test_alpaca_unit_split_record_becomes_one_row_for_each_security_received(tmp_path):
    folder = tmp_path / "alpaca" / "corporate_actions"
    folder.mkdir(parents=True)
    pl.DataFrame([{
        "alternate_cusip": "M26CNT069", "alternate_rate": 1, "alternate_symbol": "M26CNT069", "effective_date": "2026-02-11", "id": "one record",
        "new_cusip": "697435105", "new_rate": 2.2005, "new_symbol": "PANW", "old_cusip": "M2682V108", "old_rate": 2, "old_symbol": "CYBR",
        "payable_date": "2026-02-12", "process_date": "2026-02-12",
    }]).write_parquet(folder / "unit_splits.parquet")
    new, alternate = (source(tmp_path).read(date(2026, 1, 1), date(2026, 12, 31)).collect() for source in (AlpacaUnitSplitNewSecurities, AlpacaUnitSplitAlternateSecurities))
    assert new.schema == alternate.schema == SOURCE_UNIT_SPLITS.columns
    assert new.rows() == [("CYBR", date(2026, 2, 11), "PANW", 2.2005, 2.0, 1.10025, date(2026, 2, 12), "M2682V108", "697435105", "one record")]
    assert alternate.rows() == [("CYBR", date(2026, 2, 11), "M26CNT069", 1.0, 2.0, 0.5, date(2026, 2, 12), "M2682V108", "M26CNT069", "one record")]
    counts = count_problems(pl.concat([new, alternate]).lazy(), SOURCE_UNIT_SPLITS)
    assert counts.pop("rows") == 2
    assert set(counts.values()) == {0}


def test_alpaca_name_changes_are_renames_not_filtered_by_the_tickers_asked_for_and_one_from_a_when_issued_symbol_gets_its_own_kind(tmp_path):
    folder = tmp_path / "alpaca" / "corporate_actions"
    folder.mkdir(parents=True)
    pl.DataFrame([
        {"id": "new ticker", "new_cusip": "852234103", "new_symbol": "XYZ", "old_cusip": "852234103", "old_symbol": "SQ", "process_date": "2025-01-21"},
        {"id": "new number", "new_cusip": "H11356104", "new_symbol": "BG", "old_cusip": "G16962105", "old_symbol": "BG", "process_date": "2023-11-01"},
        {"id": "nyse when-issued", "new_cusip": "68622V106", "new_symbol": "OGN", "old_cusip": "68622V106", "old_symbol": "OGN.WI", "process_date": "2021-06-03"},
        {"id": "nasdaq when-issued", "new_cusip": "36266G107", "new_symbol": "GEHC", "old_cusip": "36266G107", "old_symbol": "GEHCV", "process_date": "2023-01-04"},
        {"id": "four letters ending in v", "new_cusip": "337738108", "new_symbol": "FI", "old_cusip": "337738108", "old_symbol": "FISV", "process_date": "2023-06-07"},
        {"id": "five letters ending in p", "new_cusip": "19247G206", "new_symbol": "IIVI", "old_cusip": "19247G206", "old_symbol": "IIVIP", "process_date": "2023-02-23"},
    ]).write_parquet(folder / "name_changes.parquet")
    links = AlpacaNameChanges(tmp_path).read(date(2021, 1, 1), date(2025, 12, 31), subjects=["XYZ"]).collect()
    assert links.schema == SOURCE_SECURITY_LINKS.columns
    assert links.filter(pl.col("ticker").is_in(["BG", "SQ"])).rows() == [
        ("BG", date(2023, 11, 1), "BG", "rename", None, "G16962105", "H11356104", "new number"),
        ("SQ", date(2025, 1, 21), "XYZ", "rename", None, "852234103", "852234103", "new ticker"),
    ]
    assert links.select("ticker", "kind").rows() == [
        ("BG", "rename"),
        ("FISV", "rename"),
        ("GEHCV", "when_issued_to_regular"),
        ("IIVIP", "rename"),
        ("OGN.WI", "when_issued_to_regular"),
        ("SQ", "rename"),
    ]
    assert count_problems(links.lazy(), SOURCE_SECURITY_LINKS)["kind not one of the known kinds"] == 0


def test_manual_security_links_keep_the_kind_of_the_file_and_a_kind_we_do_not_know_is_counted(tmp_path):
    folder = tmp_path / "manual"
    folder.mkdir()
    (folder / "security_links.csv").write_text(
        'old_ticker,new_ticker,day,kind,new_per_old,evidence\n'
        'DISCA,WBD,2022-04-11,rename,1,"one for one, WBD from 2022-04-11"\n'
        'DISCK,WBD,2022-04-11,share_class_conversion,1,"converted one for one"\n'
        'LB,BBWI,2021-08-03,renmae,1,"a slip of the hand"\n', encoding="utf-8")
    links = ManualSecurityLinks(tmp_path).read(date(2021, 1, 1), date(2022, 12, 31))
    assert links.collect_schema() == SOURCE_SECURITY_LINKS.columns
    assert links.select("ticker", "effective_date", "new_ticker", "kind", "new_shares_per_old_share").collect().rows() == [
        ("DISCA", date(2022, 4, 11), "WBD", "rename", 1.0),
        ("DISCK", date(2022, 4, 11), "WBD", "share_class_conversion", 1.0),
        ("LB", date(2021, 8, 3), "BBWI", "renmae", 1.0),
    ]
    assert count_problems(links, SOURCE_SECURITY_LINKS)["kind not one of the known kinds"] == 1


def test_a_share_class_conversion_among_the_hand_kept_links_is_read_as_what_a_holder_received_and_a_rename_is_not(tmp_path):
    folder = tmp_path / "manual"
    folder.mkdir()
    (folder / "security_links.csv").write_text(
        'old_ticker,new_ticker,day,kind,new_per_old,evidence\n'
        'DISCA,WBD,2022-04-11,rename,1,"one for one, WBD from 2022-04-11"\n'
        'DISCK,WBD,2022-04-11,share_class_conversion,1,"converted one for one"\n'
        'OLDB,NEWA,2022-06-01,share_class_conversion,0.5,"one A share for two B shares"\n', encoding="utf-8")
    conversions = ManualShareClassConversions(tmp_path).read(date(2021, 1, 1), date(2022, 12, 31)).collect()
    assert conversions.schema == SOURCE_MERGERS.columns
    shown = ("ticker", "effective_date", "buyer_ticker", "cash_per_share", "received_ticker", "received_shares", "shares_held", "received_shares_per_share_held")
    assert conversions.select(shown).rows() == [
        ("DISCK", date(2022, 4, 11), None, None, "WBD", 1.0, 1.0, 1.0),
        ("OLDB", date(2022, 6, 1), None, None, "NEWA", 0.5, 1.0, 0.5),
    ]
    problems = count_problems(conversions.lazy(), SOURCE_MERGERS)
    assert problems.pop("rows") == 2 and not any(problems.values())
    read_by_the_share_given_up = ManualShareClassConversions(tmp_path).read(date(2021, 1, 1), date(2022, 12, 31), ["DISCK", "WBD"]).collect()
    assert read_by_the_share_given_up["ticker"].to_list() == ["DISCK"]


def test_a_hand_entered_exit_is_read_with_its_cash_its_buyer_and_the_shares_received_for_one_share_held(tmp_path):
    folder = tmp_path / "manual"
    folder.mkdir()
    (folder / "exits.csv").write_text(
        "ticker,effective_date,cash_per_share,received_ticker,received_shares_per_share_held,pay_date,buyer_ticker,evidence\n"
        'ABMD,2022-12-22,380.00,,,,JNJ,"its report of 2022-12-22: 380.00 in cash, and a right that cannot be traded"\n'
        "SIVB,2023-03-10,,SIVBQ,1,2023-03-28,,the share went on off the exchanges\n"
        "BOTH,2024-05-06,10.5,BUYR,0.25,2024-05-08,BUYR,cash and a quarter of a share\n", encoding="utf-8")
    exits = ManualExits(tmp_path).read(date(2021, 1, 1), date(2025, 12, 31)).collect()
    assert exits.schema == SOURCE_MERGERS.columns
    shown = ("ticker", "effective_date", "buyer_ticker", "cash_per_share", "received_ticker", "received_shares", "shares_held", "received_shares_per_share_held", "pay_date")
    assert exits.select(shown).rows() == [
        ("ABMD", date(2022, 12, 22), "JNJ", 380.0, None, None, 1.0, None, None),
        ("BOTH", date(2024, 5, 6), "BUYR", 10.5, "BUYR", 0.25, 1.0, 0.25, date(2024, 5, 8)),
        ("SIVB", date(2023, 3, 10), None, None, "SIVBQ", 1.0, 1.0, 1.0, date(2023, 3, 28)),
    ]
    problems = count_problems(exits.lazy(), SOURCE_MERGERS)
    assert problems.pop("rows") == 3 and not any(problems.values())


def test_a_hand_entered_stock_dividend_of_no_shares_is_read_and_is_no_problem_in_the_table_its_file_is_read_with(tmp_path):
    folder = tmp_path / "manual"
    folder.mkdir()
    (folder / "stock_dividends.csv").write_text(
        "ticker,ex_date,shares_paid_per_share_held,evidence\n"
        'RJF,2023-04-13,0,"its own split history lists nothing after 2021"\n'
        "FIVE,2023-05-01,0.05,one share for every twenty held\n", encoding="utf-8")
    stock_dividends = ManualStockDividends(tmp_path).read(date(2023, 1, 1), date(2023, 12, 31)).collect()
    assert stock_dividends.schema == SOURCE_STOCK_DIVIDENDS.columns
    assert stock_dividends.rows() == [("FIVE", date(2023, 5, 1), 0.05, None, None), ("RJF", date(2023, 4, 13), 0.0, None, None)]
    problems_by_the_table_the_file_is_read_with = count_problems(stock_dividends.lazy(), ManualStockDividends.table)
    assert problems_by_the_table_the_file_is_read_with.pop("rows") == 2 and not any(problems_by_the_table_the_file_is_read_with.values())
    assert count_problems(stock_dividends.lazy(), SOURCE_STOCK_DIVIDENDS)["shares paid per share held not above zero"] == 1
    with_shares_below_zero = stock_dividends.with_columns(pl.lit(-0.5).alias("shares_paid_per_share_held")).lazy()
    assert count_problems(with_shares_below_zero, HAND_ENTERED_STOCK_DIVIDENDS)["shares paid per share held below zero"] == 2


def test_a_hand_entered_split_of_no_new_shares_is_read_and_is_no_problem_in_the_table_its_file_is_read_with(tmp_path):
    folder = tmp_path / "manual"
    folder.mkdir()
    (folder / "splits.csv").write_text(
        "ticker,ex_date,new_shares,old_shares,evidence\n"
        'SLG,2021-12-14,0,1,"no split, a dividend paid in shares"\n'
        "FIVE,2021-05-01,5,2,five new shares for two\n", encoding="utf-8")
    splits = ManualSplits(tmp_path).read(date(2021, 1, 1), date(2021, 12, 31)).collect()
    assert splits.schema == SOURCE_SPLITS.columns
    assert splits.rows() == [("FIVE", date(2021, 5, 1), 5.0, 2.0, 2.5, None, None, None), ("SLG", date(2021, 12, 14), 0.0, 1.0, 0.0, None, None, None)]
    problems_by_the_table_the_file_is_read_with = count_problems(splits.lazy(), ManualSplits.table)
    assert problems_by_the_table_the_file_is_read_with.pop("rows") == 2 and not any(problems_by_the_table_the_file_is_read_with.values())
    assert count_problems(splits.lazy(), SOURCE_SPLITS)["new shares not above zero"] == 1
    below_zero = splits.with_columns(pl.lit(-1.0).alias("new_shares"), pl.lit(0.0).alias("old_shares")).lazy()
    problems_below_zero = count_problems(below_zero, HAND_ENTERED_SPLITS)
    assert problems_below_zero["new shares below zero"] == 2 and problems_below_zero["old shares not above zero"] == 2


def every_raw_dataset_class():
    modules = (alpaca, hugging_face, ibkr, manual, massive, tiingo, tradingview)
    return [value for module in modules for value in vars(module).values() if isinstance(value, type) and issubclass(value, RawDataset) and value is not RawDataset]


def test_every_raw_dataset_class_states_its_vendor_and_a_ticker_meaning_and_only_ibkr_s_series_and_tiingo_s_adjusted_one_restate_their_prices():
    vendor_of_each_module = {alpaca: "alpaca", hugging_face: "finnhub", ibkr: "ibkr", manual: "manual", massive: "massive", tiingo: "tiingo", tradingview: "tradingview"}
    restating = (IbkrDailyBarsSplitAdjusted, IbkrDailyBarsSplitAndDividendAdjusted, IbkrMinuteBarsOfTheSession, IbkrSampledMinuteBars, TiingoDailyBarsSplitAndDividendAdjusted)
    for source in every_raw_dataset_class():
        assert source.vendor == vendor_of_each_module[sys.modules[source.__module__]], source.__name__
        assert source.ticker_meaning in (TICKER_OF_THE_DAY, TICKER_OF_THE_DAY_FOR_RECORDS, LAST_TICKER), source.__name__
        assert source.restates_prices_at_splits == (source in restating), source.__name__
    assert vendor_of((AlpacaForwardSplits, AlpacaReverseSplits)) == "alpaca"
    with pytest.raises(ValueError, match="one vendor"):
        vendor_of((AlpacaMinuteBars, HuggingFaceMinuteBars))


def test_alpaca_stock_dividend_is_read_as_shares_paid_per_share_held(tmp_path):
    folder = tmp_path / "alpaca" / "corporate_actions"
    folder.mkdir(parents=True)
    pl.DataFrame([{
        "cusip": "754730109", "ex_date": "2023-04-13", "id": "one record", "payable_date": "2023-04-17", "process_date": "2023-04-17",
        "rate": 1.3, "record_date": "2023-04-03", "symbol": "RJF",
    }]).write_parquet(folder / "stock_dividends.parquet")
    stock_dividends = AlpacaStockDividends(tmp_path).read(date(2023, 1, 1), date(2023, 12, 31)).collect()
    assert stock_dividends.schema == SOURCE_STOCK_DIVIDENDS.columns
    assert stock_dividends.rows() == [("RJF", date(2023, 4, 13), 1.3, "754730109", "one record")]


def test_a_row_with_no_date_is_kept_in_every_read_and_counted_not_lost(tmp_path):
    folder = tmp_path / "manual"
    folder.mkdir()
    (folder / "security_links.csv").write_text(
        'old_ticker,new_ticker,day,kind,new_per_old,evidence\n'
        'DISCA,WBD,2022-04-11,rename,1,"in the window"\n'
        'LB,BBWI,2021-08-03,rename,1,"before the window"\n'
        'PARA,PSKY,,rename,1,"the day was not typed"\n', encoding="utf-8")
    links = ManualSecurityLinks(tmp_path).read(date(2022, 1, 1), date(2022, 12, 31))
    assert links.select("ticker", "effective_date").collect().rows() == [("DISCA", date(2022, 4, 11)), ("PARA", None)]
    assert count_problems(links, SOURCE_SECURITY_LINKS)["empty value"] == 1


def test_the_membership_file_is_read_as_the_stays_that_touch_the_period_and_a_stay_s_last_day_is_the_day_before_its_first_day_out(tmp_path):
    (tmp_path / "sp500_membership.csv").write_text(
        "ticker,start,end,source\n"
        "GONE,1996-01-02,2020-12-31,fja05680\n"
        "OUT,2010-01-04,2021-01-04,fja05680\n"
        "EDGE,2010-01-04,2021-01-05,fja05680\n"
        "FB,2013-12-23,2022-06-09,fja05680\n"
        "META,2022-06-09,,fja05680\n"
        "VSCO,2021-08-03,2021-08-04,\"S&P's spin-off rule: spun off from LB, in the index on its first trading day\"\n"
        "LATE,2026-04-01,,fja05680\n", encoding="utf-8")
    stays = SP500Membership(tmp_path).read(date(2021, 1, 4), date(2026, 3, 31)).collect()
    assert stays.schema == SOURCE_INDEX_MEMBERSHIP.columns
    assert stays.rows() == [
        ("EDGE", date(2010, 1, 4), date(2021, 1, 4), "fja05680"),
        ("FB", date(2013, 12, 23), date(2022, 6, 8), "fja05680"),
        ("META", date(2022, 6, 9), None, "fja05680"),
        ("VSCO", date(2021, 8, 3), date(2021, 8, 3), "S&P's spin-off rule: spun off from LB, in the index on its first trading day"),
    ]


def test_massive_s_ticker_lists_give_the_listed_day_or_the_delisting_day_as_the_date_written(tmp_path):
    folder = tmp_path / "massive" / "reference"
    folder.mkdir(parents=True)
    pl.DataFrame([
        {"ticker": "SATS", "name": "Strive, Inc. 15% Series A Perpetual SATS Preferred Stock", "primary_exchange": "XNAS", "type": "PFD", "currency_name": "usd", "cik": "0001920406", "share_class_figi": None, "last_updated_utc": "2026-11-04T07:08:56.81122353Z"},
        {"ticker": "COR", "name": "Cencora, Inc.", "primary_exchange": "XNYS", "type": "CS", "currency_name": "usd", "cik": "0001140859", "share_class_figi": "BBG001S8X7P0", "last_updated_utc": "2026-11-04T07:08:56.810104838Z"},
    ]).write_parquet(folder / "tickers_stocks_active.parquet")
    pl.DataFrame([
        {"ticker": "TWTR", "name": "Twitter, Inc.", "primary_exchange": "XNYS", "type": "CS", "currency_name": "usd", "cik": "0001418091", "share_class_figi": "BBG001T35PT7", "delisted_utc": "2022-10-31T04:00:00Z", "last_updated_utc": "2024-12-03T22:29:45.588279Z"},
        {"ticker": "FI", "name": "Fiserv, Inc.", "primary_exchange": "XNYS", "type": "CS", "currency_name": "usd", "cik": "0000798354", "share_class_figi": "BBG001S5R6Q4", "delisted_utc": "2025-11-11T00:00:00Z", "last_updated_utc": "2025-11-12T07:06:07.385757239Z"},
        {"ticker": "ABC", "name": "AmerisourceBergen Corp.", "primary_exchange": "XNYS", "type": "CS", "currency_name": "usd", "cik": "0001140859", "share_class_figi": "BBG001S8X7P0", "delisted_utc": None, "last_updated_utc": "2025-08-13T14:08:43.072004Z"},
    ]).write_parquet(folder / "tickers_stocks_delisted.parquet")
    listed = MassiveListedTickers(tmp_path).read(date(2021, 1, 4), date(2026, 3, 31)).collect()
    delisted = MassiveDelistedTickers(tmp_path).read(date(2021, 1, 4), date(2026, 3, 31)).collect()
    assert listed.schema == SOURCE_TICKER_DETAILS.columns
    assert delisted.schema == SOURCE_TICKER_DETAILS.columns
    assert listed.rows() == [
        ("COR", "Cencora, Inc.", "XNYS", "CS", "USD", "0001140859", "BBG001S8X7P0", date(2026, 11, 4), None, datetime(2026, 11, 4, 7, 8, 56, 810104, tzinfo=timezone.utc)),
        ("SATS", "Strive, Inc. 15% Series A Perpetual SATS Preferred Stock", "XNAS", "PFD", "USD", "0001920406", None, date(2026, 11, 4), None, datetime(2026, 11, 4, 7, 8, 56, 811223, tzinfo=timezone.utc)),
    ]
    assert delisted.rows() == [
        ("ABC", "AmerisourceBergen Corp.", "XNYS", "CS", "USD", "0001140859", "BBG001S8X7P0", None, None, datetime(2025, 8, 13, 14, 8, 43, 72004, tzinfo=timezone.utc)),
        ("FI", "Fiserv, Inc.", "XNYS", "CS", "USD", "0000798354", "BBG001S5R6Q4", None, date(2025, 11, 11), datetime(2025, 11, 12, 7, 6, 7, 385757, tzinfo=timezone.utc)),
        ("TWTR", "Twitter, Inc.", "XNYS", "CS", "USD", "0001418091", "BBG001T35PT7", None, date(2022, 10, 31), datetime(2024, 12, 3, 22, 29, 45, 588279, tzinfo=timezone.utc)),
    ]
    row_with_no_figi_and_rows_with_no_listed_or_delisted_day_are_no_problem = count_problems(pl.concat([listed, delisted]).lazy(), SOURCE_TICKER_DETAILS)
    assert row_with_no_figi_and_rows_with_no_listed_or_delisted_day_are_no_problem.pop("rows") == 5
    assert set(row_with_no_figi_and_rows_with_no_listed_or_delisted_day_are_no_problem.values()) == {0}


def massive_dividend(ticker, ex_date, amount):
    return {"ticker": ticker, "ex_dividend_date": ex_date, "cash_amount": amount, "currency": "USD", "declaration_date": None, "pay_date": None, "id": f"{ticker} {ex_date}"}


def test_a_dataset_that_spells_a_share_class_its_own_way_comes_back_in_our_spelling_for_the_tickers_asked(tmp_path, capsys):
    folder = tmp_path / "massive" / "reference"
    folder.mkdir(parents=True)
    schema = {"ticker": pl.String, "ex_dividend_date": pl.String, "cash_amount": pl.Float64, "currency": pl.String, "declaration_date": pl.String, "pay_date": pl.String, "id": pl.String}
    pl.DataFrame([
        massive_dividend("BFB", "2021-03-05", 0.1795), massive_dividend("BFB", "2021-06-07", 0.1795), massive_dividend("AAPL", "2021-02-05", 0.205),
    ], schema=schema).write_parquet(folder / "dividends.parquet")
    dividends = MassiveCashDividends(tmp_path)
    asked_in_our_spelling = dividends.read(date(2021, 1, 4), date(2021, 12, 31), ["BF.B", "AAPL"]).select("ticker", "ex_date").collect()
    assert asked_in_our_spelling.rows() == [("AAPL", date(2021, 2, 5)), ("BF.B", date(2021, 3, 5)), ("BF.B", date(2021, 6, 7))]
    assert capsys.readouterr().out == ""
    read_with_no_tickers = dividends.read(date(2021, 1, 4), date(2021, 12, 31)).select("ticker").unique().collect()
    assert sorted(read_with_no_tickers["ticker"]) == ["AAPL", "BFB"]
    both_asked = dividends.read(date(2021, 1, 4), date(2021, 12, 31), ["BF.B", "BFB"]).select("ticker").unique().collect()
    assert both_asked["ticker"].to_list() == ["BFB"]
    assert "massive/reference: BFB could be BF.B or another subject asked for; its rows are left as written" in capsys.readouterr().out


def test_a_read_asked_for_some_columns_gives_only_those_each_row_once_and_sorted(raw):
    days = AlpacaMinuteBars(raw).read(date(2021, 11, 29), date(2021, 12, 1), only_columns=("ticker", "day")).collect()
    assert days.rows() == [
        ("AAPL", date(2021, 11, 29)), ("AAPL", date(2021, 11, 30)), ("AAPL", date(2021, 12, 1)), ("MSFT", date(2021, 11, 30)), ("ZVZZT", date(2021, 11, 30)),
    ]


def utc(year, month, day, hour, minute):
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


def test_a_session_runs_from_half_past_nine_to_four_in_new_york_in_winter_and_summer_a_half_day_ends_at_one_and_a_weekend_a_holiday_and_a_closure_are_none():
    sessions = sessions_of_an_exchange("XNYS", date(2021, 1, 4), date(2021, 7, 1))
    assert sessions.schema == {"day": pl.Date, "session_start": pl.Datetime("ns", "UTC"), "session_end": pl.Datetime("ns", "UTC")}
    assert sessions.rows()[0] == (date(2021, 1, 4), utc(2021, 1, 4, 14, 30), utc(2021, 1, 4, 21, 0))
    assert sessions.rows()[-1] == (date(2021, 7, 1), utc(2021, 7, 1, 13, 30), utc(2021, 7, 1, 20, 0))
    week_of_thanksgiving = sessions_of_an_exchange("XNYS", date(2021, 11, 20), date(2021, 11, 28))
    assert week_of_thanksgiving["day"].to_list() == [date(2021, 11, 22), date(2021, 11, 23), date(2021, 11, 24), date(2021, 11, 26)]
    assert week_of_thanksgiving.rows()[-1] == (date(2021, 11, 26), utc(2021, 11, 26, 14, 30), utc(2021, 11, 26, 18, 0))
    around_the_day_of_mourning_for_president_carter = sessions_of_an_exchange("XNYS", date(2025, 1, 8), date(2025, 1, 10))
    assert around_the_day_of_mourning_for_president_carter["day"].to_list() == [date(2025, 1, 8), date(2025, 1, 10)]


def test_the_sessions_of_the_set_s_period_are_as_many_as_the_days_spy_traded_in_alpaca_s_minute_bars_with_ten_half_days():
    sessions = sessions_of_an_exchange("XNYS", date(2021, 1, 4), date(2026, 3, 31))
    counts = count_problems(sessions.lazy(), SOURCE_SESSIONS)
    assert counts.pop("rows") == 1316
    assert set(counts.values()) == {0}
    minutes = (pl.col("session_end") - pl.col("session_start")).dt.total_minutes()
    assert sessions.group_by(minutes.alias("minutes")).len().sort("minutes").rows() == [(210, 10), (390, 1306)]


def test_a_period_the_calendar_does_not_know_and_an_exchange_with_a_midday_break_stop_with_a_message():
    with pytest.raises(ValueError, match="knows the days"):
        sessions_of_an_exchange("XNYS", date(1990, 1, 2), date(1990, 1, 31))
    with pytest.raises(ValueError, match="knows the days"):
        sessions_of_an_exchange("XNYS", date(2026, 1, 2), date(2100, 1, 1))
    with pytest.raises(ValueError, match="middle of a session"):
        sessions_of_an_exchange("XTKS", date(2024, 1, 4), date(2024, 1, 31))


def test_a_session_that_ends_before_it_starts_or_starts_on_another_new_york_day_is_counted():
    sessions = pl.DataFrame({
        "day": [date(2021, 1, 4), date(2021, 1, 5), date(2021, 1, 6)],
        "session_start": [utc(2021, 1, 4, 14, 30), utc(2021, 1, 5, 14, 30), utc(2021, 1, 6, 1, 0)],
        "session_end": [utc(2021, 1, 4, 21, 0), utc(2021, 1, 5, 14, 0), utc(2021, 1, 6, 21, 0)],
    }, schema=SOURCE_SESSIONS.columns)
    assert count_problems(sessions.lazy(), SOURCE_SESSIONS) == {
        "rows": 3, "same day twice": 0, "empty value": 0, "session does not end after it starts": 1, "session starts on another day": 1,
    }


def test_a_hand_entered_currency_is_read_for_a_ticker_on_a_day_and_one_that_is_no_code_of_three_capital_letters_is_counted(tmp_path):
    (tmp_path / "manual").mkdir()
    (tmp_path / "manual" / "currencies.csv").write_text(
        'ticker,day,currency,evidence\nSATS,2021-01-04,USD,"its annual report: listed on Nasdaq, which trades in US dollars"\nINFO,2021-01-04,USD,made up\nODD,2021-01-04,usd,made up\n', encoding="utf-8")
    entered = ManualCurrencies(tmp_path).read(date(2021, 1, 4), date(2026, 3, 31)).collect()
    assert entered.schema == HAND_ENTERED_CURRENCIES.columns
    assert entered.rows() == [("INFO", date(2021, 1, 4), "USD"), ("ODD", date(2021, 1, 4), "usd"), ("SATS", date(2021, 1, 4), "USD")]
    assert count_problems(entered.lazy(), HAND_ENTERED_CURRENCIES) == {"rows": 3, "same ticker and day twice": 0, "empty value": 0, "currency not three capital letters": 1}
    assert ManualCurrencies(tmp_path).read(date(2021, 1, 5), date(2026, 3, 31)).collect().height == 0

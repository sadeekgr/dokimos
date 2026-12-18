from datetime import date, time, timedelta
from pathlib import Path

from pipeline.datasets.market_set import MINUTE_BARS_OF_THE_SESSION, MarketSet
from pipeline.datasets.sp500_known_cases import KNOWN_CASES
from pipeline.shared.market.bar_tables import CLOSE, HIGH, LOW, OPEN, VOLUME
from pipeline.shared.market.membership_tables import INDEX_MEMBERSHIP
from pipeline.standardise.market.alpaca import (
    AlpacaCashDividends, AlpacaCashMergers, AlpacaDailyBars, AlpacaForwardSplits, AlpacaMinuteBars, AlpacaNameChanges, AlpacaReverseSplits, AlpacaSpinOffs, AlpacaStockAndCashMergers,
    AlpacaStockDividends, AlpacaStockMergers, AlpacaUnitSplitAlternateSecurities, AlpacaUnitSplitNewSecurities,
)
from pipeline.standardise.market.hugging_face import HuggingFaceMinuteBars
from pipeline.standardise.market.ibkr import IbkrDailyBarsSplitAdjusted, IbkrDailyBarsSplitAndDividendAdjusted, IbkrMinuteBarsOfTheSession, IbkrSampledMinuteBars
from pipeline.standardise.market.manual import (
    ManualCashDividends, ManualCurrencies, ManualExits, ManualSecurityLinks, ManualShareClassConversions, ManualSpinOffs, ManualSplits, ManualStockDividends, SP500Membership,
)
from pipeline.standardise.market.massive import MassiveCashDividends, MassiveDailyBars, MassiveDelistedTickers, MassiveListedTickers, MassiveSplits
from pipeline.standardise.market.tiingo import TiingoCashDividends, TiingoDailyBars, TiingoDailyBarsSplitAndDividendAdjusted, TiingoSplits
from pipeline.standardise.market.tradingview import TradingViewDailyBars


class SP500(MarketSet):
    tables = {**MarketSet.tables, "sp500_membership": INDEX_MEMBERSHIP}
    # The years two full minute sources cover, with enough left to test on.
    window_first_day = date(2021, 1, 4)
    window_last_day = date(2026, 3, 31)
    # Identify needs one ticker that trades every market day: SPY does.
    also_wanted = ("SPY",)
    country = "US"
    exchange = "XNYS"
    index_membership = {"sp500_membership": {"manual": (SP500Membership,)}}
    security_links = (AlpacaNameChanges, ManualSecurityLinks)
    ticker_lists = (MassiveListedTickers, MassiveDelistedTickers)
    # For the securities with no row of their own in the lists, since another company has taken their ticker.
    hand_entered_currencies = (ManualCurrencies,)
    # Alpaca's minute bars hold every day each ticker traded, whatever company used it.
    traded_days_datasets = (AlpacaMinuteBars,)
    # About 90 calendar days: the exchanges' own waiting time before a ticker goes to another company.
    sessions_of_silence_that_separate = 63
    # In the files a merger, or a record on a rename day, comes at most 2 market days after the share's last trade.
    sessions_a_record_may_follow = 2
    # A first or a last day near the window's edge is known only with a long silence of trading days beyond it.
    traded_days_first_day = date(2020, 9, 1)
    traded_days_last_day = date(2026, 7, 31)
    # The exchange's hours: 04:00 in New York to four hours after the close (nyse.com/markets/hours-calendars).
    first_minute_of_a_day = time(4, 0)
    length_of_after_hours = timedelta(hours=4)
    # Every judge that can be asked sides with Alpaca's bars. Hugging Face's are thinner and fill the minutes Alpaca lacks.
    minute_sources_by_trust = {"alpaca": (AlpacaMinuteBars,), "hugging_face": (HuggingFaceMinuteBars,)}
    daily_sources = {
        "massive": (MassiveDailyBars,), "tiingo": (TiingoDailyBars,), "alpaca": (AlpacaDailyBars,), "tradingview": (TradingViewDailyBars,), "ibkr": (IbkrDailyBarsSplitAdjusted,),
    }
    # By how seldom a source stands apart from what two other vendors agree on, but TradingView comes after Alpaca:
    # its faults fill whole series.
    prices_by_trust = ("massive", "tiingo", "alpaca", "tradingview", "ibkr")
    # For the volume Alpaca comes last: it counted the auctions twice in 2021 and 2022. IBKR's volume is another
    # quantity and is not given.
    sources_by_trust_of_each_daily_value = {OPEN: prices_by_trust, HIGH: prices_by_trust, LOW: prices_by_trust, CLOSE: prices_by_trust, VOLUME: ("massive", "tiingo", "tradingview", "alpaca")}
    # The set's own minute bars do not back Alpaca's daily bar: a day Alpaca lost is lost in both.
    witnesses_of_the_daily_values = {HIGH: (MINUTE_BARS_OF_THE_SESSION,), LOW: (MINUTE_BARS_OF_THE_SESSION,)}
    # Hand-entered records come last: they are for what the downloads lack.
    spin_off_sources_by_trust = {"alpaca": (AlpacaSpinOffs,), "manual": (ManualSpinOffs,)}
    # Alpaca's split records are all at Massive with the same ratio; Tiingo holds fewer.
    split_sources_by_trust = {"alpaca": (AlpacaForwardSplits, AlpacaReverseSplits), "massive": (MassiveSplits,), "tiingo": (TiingoSplits,)}
    hand_entered_splits = {"manual": (ManualSplits,)}
    # Where the order decides and a company's own document tells who is right, it has been Tiingo: it gives all the
    # cash of a day as paid. Alpaca comes last: it gives some foreign companies' dividends after tax.
    cash_dividend_sources_by_trust = {"tiingo": (TiingoCashDividends,), "massive": (MassiveCashDividends,), "alpaca": (AlpacaCashDividends,)}
    daily_series_adjusted_for_dividends = {"ibkr": (IbkrDailyBarsSplitAdjusted, IbkrDailyBarsSplitAndDividendAdjusted)}
    hand_entered_cash_dividends = {"manual": (ManualCashDividends,)}
    # Only one vendor files stock dividends, so a record can only be set against the price.
    stock_dividend_sources_by_trust = {"alpaca": (AlpacaStockDividends,)}
    hand_entered_stock_dividends = {"manual": (ManualStockDividends,)}
    # Hand-entered records come last: they are for what the downloads lack.
    exit_sources_by_trust = {
        "alpaca": (AlpacaCashMergers, AlpacaStockMergers, AlpacaStockAndCashMergers, AlpacaUnitSplitNewSecurities, AlpacaUnitSplitAlternateSecurities),
        "manual": (ManualShareClassConversions, ManualExits),
    }
    # Hugging Face's minute bars come last: they alone hold what trades off the exchanges before 2024-11.
    received_price_sources_by_trust = {"massive": (MassiveDailyBars,), "alpaca": (AlpacaDailyBars,), "hugging_face": (HuggingFaceMinuteBars,)}
    # A part of the price, never an amount, and small enough that it cannot change a result.
    margin_between_prices = 0.001
    # Wider than for prices: sources that count a day's trades a little differently still agree within it.
    margin_of_each_other_daily_value = {VOLUME: 0.01}
    # A source can round a ratio to three decimals. The cash and the shares of an exit are compared within it too:
    # no two sources of exits exist to measure another margin on.
    margin_between_ratios = 0.001
    # Wider than between ratios: cash worked out from prices still agrees within it. Sources give the same cash or far other.
    margin_between_dividends = 0.01
    # A week of trading on each side of the ex-date.
    days_a_shift_at_a_spin_off_is_read_from = 5
    # The closing price can show up many minutes after the session's close.
    minutes_after_the_close_to_look_for_it = 30
    # A minute with less of the day's volume than this is hardly the closing auction, and is doubted.
    least_percentage_of_the_volume_in_the_closing_minute = 1
    # The minute bars miss trades and can count each one twice (Alpaca, May and June 2021), so a right day holds at
    # least about half their session volume; another security's rows filed under Paramount held under 1%. A tenth is
    # far from both.
    least_percentage_of_the_session_minute_volume_in_a_daily_volume = 10
    # In the opening minute at least 89% of the day's securities trade. Before the open, no minute that trading follows
    # holds over 71% of them. Four in five lies between.
    least_percentage_of_the_securities_trading_at_the_open = 80
    # A basket of trades reported late fills one minute before the open with as many securities as the open has
    # (2021-06-02 09:23: 516 of 579), and a tenth as many trade in the minute after it. After the open at least 69%
    # as many do. Half lies between.
    least_percentage_of_them_trading_in_the_minute_after = 50
    known_cases = KNOWN_CASES
    total_return_witnesses = {"tiingo": (TiingoDailyBarsSplitAndDividendAdjusted,)}
    minute_bar_witnesses = {"ibkr": (IbkrMinuteBarsOfTheSession, IbkrSampledMinuteBars)}


# Run from development/: python -m pipeline.datasets.sp500
if __name__ == "__main__":
    DATA = Path(__file__).resolve().parents[3] / "archive" / "data"
    SP500(DATA / "raw").write(DATA / "refined" / "sp500")

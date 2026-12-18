from datetime import date, datetime, timezone

from pipeline.validate.market.known_cases import KnownCase

AMTM, CNP, DIS, FB, MRK = "US:AMTM@2024-09-30", "US:CNP@2021-01-04", "US:DIS@2021-01-04", "US:FB@2021-01-04", "US:MRK@2021-01-04"


def daily(security, day, column, value, why):
    return KnownCase("bars_1day", {"security": security, "day": day}, column, value, why)


def minute(security, start, column, value, why):
    return KnownCase("bars_1min", {"security": security, "start": start}, column, value, why)


def stay(security, first_day, column, value, why):
    return KnownCase("sp500_membership", {"security": security, "first_day": first_day}, column, value, why)


def utc(year, month, day, hour, minute_of_the_hour):
    return datetime(year, month, day, hour, minute_of_the_hour, tzinfo=timezone.utc)


# Each value is the sources' or a document's, never the set's own. A time is in UTC; the reason gives New York's.
KNOWN_CASES = (
    daily(DIS, date(2021, 3, 10), "open", 197.31, "Every daily source; the opening auction."),
    daily(DIS, date(2021, 3, 10), "close", 195.06, "Every daily source; the closing auction."),
    daily(DIS, date(2021, 3, 10), "open_known_at", utc(2021, 3, 10, 14, 31), "The open is in the session's first minute: known at 09:31 New York time."),
    daily(DIS, date(2021, 3, 10), "close_known_at", utc(2021, 3, 10, 21, 5), "1,931,072 shares at 195.06 in the 16:04 minute: known at 16:05 New York time."),
    daily(DIS, date(2021, 3, 10), "volume", 13_662_052, "Tiingo and TradingView to the share; Alpaca's 14,079,418 counts the auctions twice."),
    minute(DIS, utc(2021, 3, 10, 20, 59), "close", 195.05, "Alpaca's 15:59 minute."),
    minute(DIS, utc(2021, 3, 10, 20, 59), "volume", 74_225, "Alpaca's 15:59 minute."),
    daily("US:SPY@2021-01-04", date(2021, 1, 4), "close", 368.79, "TradingView and IBKR, and SPY's lowest close of 2021 in a price history; Alpaca's 368.97 is not the auction's."),
    daily("US:NVDA@2021-01-04", date(2024, 6, 10), "high", 123.10, "TradingView, IBKR, Yahoo and the minute bars; Alpaca's 195.95 is wrong."),
    daily(MRK, date(2021, 6, 11), "low", 75.60, "TradingView and IBKR, Yahoo 75.61; Alpaca's 15.32 is wrong."),
    daily("US:TSLA@2021-01-04", date(2021, 3, 1), "high", 719.0, "IBKR and Yahoo, 239.6667 before the 3-for-1 split of 2022; Alpaca's 872.00 is wrong."),
    daily("US:CMI@2021-01-04", date(2021, 6, 1), "low", 260.055, "Tiingo and TradingView, IBKR and Yahoo 260.05; Alpaca's 252.15 is wrong."),
    daily("US:VZ@2021-01-04", date(2026, 1, 8), "low", 40.0645, "TradingView, IBKR and Yahoo 40.06; Alpaca's and Massive's 10.5999 are wrong."),
    daily("US:JNJ@2021-01-04", date(2022, 2, 24), "close", 158.14, "TradingView, IBKR and the closing auction in the minute bars; Alpaca's 158.235 is a last trade."),
    daily(CNP, date(2021, 4, 19), "volume", 5_962_185, "A day Alpaca lost: it holds the first minute only, 20,681 shares. Tiingo and TradingView to the share."),
    daily(CNP, date(2021, 4, 19), "doubts", "volume_below_the_minute_bars_left_out", "Alpaca's 20,681 shares are left out."),
    minute(CNP, utc(2021, 4, 19, 15, 0), "source", "hugging_face", "A day Alpaca lost: Hugging Face holds the session."),
    daily("US:TDG@2021-01-04", date(2021, 10, 25), "high", 649.68, "A day Alpaca lost: it holds 124 of 390 minutes, high 645.38. TradingView and IBKR."),
    daily("US:AON@2021-01-04", date(2022, 1, 24), "high", 275.5, "A day Alpaca lost: it holds the first 74 minutes, high 273.65. Tiingo, TradingView and IBKR."),
    daily(CNP, date(2022, 3, 8), "volume", 4_404_790, "A day Alpaca lost: one minute, 500,512 shares in its daily bar. Tiingo and TradingView to the share."),
    daily("US:MA@2021-01-04", date(2023, 1, 24), "high", 390.0, "The NYSE's fault of that morning: Alpaca's 423.99 is a cancelled price. TradingView and IBKR."),
    daily("US:LUMN@2021-01-04", date(2023, 1, 24), "high", 5.88, "The same morning: TradingView, IBKR and the minute bars; Tiingo's and Alpaca's 6.19 are wrong."),
    daily(AMTM, date(2024, 9, 30), "close", 32.25, "Its first regular day: every daily source agrees on a real auction move."),
    stay(AMTM, date(2024, 9, 30), "last_day", date(2024, 12, 20), "In the index from its first day; the membership file ends the stay on 2024-12-23, the day it left."),
    daily(FB, date(2021, 8, 2), "close", 351.95, "Facebook, filed as FB by Alpaca and as META by TradingView and IBKR; the fund that traded as META closed at 14.64."),
    KnownCase("ticker_history", {"security": FB, "first_day": None}, "last_day", date(2022, 6, 8), "FB until the rename."),
    KnownCase("ticker_history", {"security": FB, "first_day": date(2022, 6, 9)}, "ticker", "META", "META from 2022-06-09; the fund that traded as META in 2021 is no security of the set."),
    stay(FB, None, "last_day", None, "One stay across the rename, open at the end of the set."),
    daily("US:LB@2021-01-04", date(2021, 2, 16), "close", 49.21, "On the traded scale, Alpaca's LB and Tiingo's BBWI; TradingView's 39.77 is lowered for the spin-off of August 2021."),
    daily("US:SCHW@2021-01-04", date(2021, 11, 26), "end", utc(2021, 11, 26, 18, 0), "A half day: the session ends at 13:00 New York time."),
    daily("US:SCHW@2021-01-04", date(2021, 11, 26), "close_known_at", utc(2021, 11, 26, 18, 1), "A half day: known at 13:01 New York time."),
    daily("US:COST@2021-01-04", date(2025, 3, 31), "high", 995.0, "Every daily source and Yahoo; no minute bar goes above 948.56."),
    daily("US:COST@2021-01-04", date(2025, 3, 31), "doubts", "high_not_reached_in_minute_bars", "No minute bar goes above 948.56."),
    daily("US:J@2021-01-04", date(2021, 8, 3), "doubts", "minute_bars_beyond_high", "A minute at 135.95 in both minute sources and at IBKR, above the official high of 133.19."),
    daily("US:LUV@2021-01-04", date(2025, 3, 7), "close_known_at", utc(2025, 3, 7, 21, 24), "13.5 million shares at 29.20 in Alpaca's 16:23 minute: known at 16:24 New York time."),
    daily("US:TPL@2021-01-04", date(2025, 9, 5), "close_known_at", utc(2025, 9, 5, 20, 1), "Only Hugging Face holds the 16:00 minute: 20,433 shares at the close, 889.19."),
    daily("US:VIAC@2021-01-04", date(2022, 12, 16), "volume", 32_783_642, "Alpaca's; TradingView's 1 share is another instrument's."),
    daily("US:INFO@2021-01-04", date(2021, 4, 19), "volume", None, "Only Alpaca gives it, 6,686 shares, under a tenth of the session's minute volume."),
    stay("US:MRP@2025-02-07", date(2025, 1, 21), "last_day", date(2025, 2, 7), "Added after the close before Lennar's ex-date, by S&P's rule for a spun-off company."),
    KnownCase("securities", {"security": "US:SPY@2021-01-04"}, "security_kind", "ETF", "A fund, as Massive's ticker list states."),
    KnownCase("spin_offs", {"security": MRK, "ex_date": date(2021, 6, 3), "received_ticker": "OGN"}, "received_shares_per_share_held", 0.1, "The hand-kept file, from Merck's documents."),
    KnownCase("spin_offs", {"security": MRK, "ex_date": date(2021, 6, 3), "received_ticker": "OGN"}, "received_security", "US:OGN@2021-06-03", "Organon's first regular day."),
    KnownCase("spin_offs", {"security": "US:LB@2021-01-04", "ex_date": date(2021, 8, 3), "received_ticker": "VSCO"}, "received_shares_per_share_held", 0.333333, "The hand-kept file, from L Brands' documents."),
    KnownCase("spin_offs", {"security": "US:IBM@2021-01-04", "ex_date": date(2021, 11, 4), "received_ticker": "KD"}, "received_shares_per_share_held", 0.2, "The hand-kept file, from IBM's documents."),
    KnownCase("spin_offs", {"security": "US:DELL@2021-01-04", "ex_date": date(2021, 11, 2), "received_ticker": "VMW"}, "received_shares_per_share_held", 0.440626, "The hand-kept file, from Dell's 8-K."),
)

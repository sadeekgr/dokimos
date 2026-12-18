from datetime import date, datetime, timedelta, timezone

import polars as pl

import pipeline.identify.market.securities as securities_module

from pipeline.identify.market.securities import (
    FIRST_DAY_SEEN, LAST_DAY_SEEN, RENAME_DAY, SECURITY_NUMBER, SILENT_SESSIONS_BEFORE, names_given_to_more_than_one_security, renames_dated_from_the_bars,
    securities_and_ticker_history, ticker_stretches, tickers_reached_through_renames,
)
from pipeline.identify.market.ticker_lookups import (
    FROM_DAY, TO_DAY, lookup_by_last_ticker,
    lookup_by_ticker_of_the_day, lookup_for_each_ticker_meaning, periods_with_securities, records_after_trading_stopped_with_no_name_change_or_merger,
    rows_with_securities, rows_without_a_security_of_a_dataset, rows_without_a_security_together,
)
from pipeline.identify.market.ticker_details import securities_with_their_kinds_and_currencies, ticker_details_table, ticker_details_with_securities
from pipeline.shared.market.bar_tables import CLOSE, DAY, TICKER
from pipeline.shared.market.corporate_action_tables import (
    BUYER_SECURITY, BUYER_TICKER, CASH_PER_SHARE, EFFECTIVE_DATE, EX_DATE, KIND, NEW_TICKER, RECEIVED_SECURITY, RECEIVED_TICKER, RENAME, SHARE_CLASS_CONVERSION,
    SOURCE_SECURITY_LINKS, WHEN_ISSUED_TO_REGULAR,
)
from pipeline.shared.market.security_tables import (
    FIRST_DAY, FIRST_DAY_RESTS_ON_SILENCE, LAST_DAY, LAST_DAY_RESTS_ON_SILENCE, LAST_TICKER, RENAME_DAY_DIFFERS_FROM_RECORD, SECURITIES, SECURITY,
    CURRENCIES_DIFFER, CURRENCY, SECURITY_KIND, SECURITY_KINDS_DIFFER,
    SOURCE_TICKER_DETAILS, TICKER_DETAILS, TICKER_HISTORY, TICKER_OF_THE_DAY, TICKER_OF_THE_DAY_FOR_RECORDS,
)
from pipeline.shared.table import DOUBTS
from pipeline.validate.problems import count_problems

DAYS = [date(2024, 1, number) for number in range(1, 31)]
TICKER_THAT_TRADES_EVERY_DAY = [("MKT", day) for day in DAYS]


def traded(ticker, day_numbers):
    return [(ticker, DAYS[number]) for number in day_numbers]


def traded_days(*tickers):
    rows = TICKER_THAT_TRADES_EVERY_DAY + [row for ticker in tickers for row in ticker]
    newest_first = pl.DataFrame(rows, schema=[TICKER, DAY], orient="row").sort(DAY, descending=True)
    return newest_first.lazy()


def link(old_ticker, new_ticker, day_number, kind=RENAME):
    return {TICKER: old_ticker, EFFECTIVE_DATE: DAYS[day_number], NEW_TICKER: new_ticker, KIND: kind}


def links(*rows):
    return pl.DataFrame(list(rows), schema=SOURCE_SECURITY_LINKS.columns).lazy()


def wanted(*rows):
    return pl.DataFrame(list(rows), schema={TICKER: pl.String, FIRST_DAY: pl.Date, LAST_DAY: pl.Date}, orient="row").lazy()


def stretches_of(ticker, days, links, long_silence):
    stretches = ticker_stretches(days, renames_dated_from_the_bars(days, links), long_silence).filter(pl.col(TICKER) == ticker)
    columns = [FIRST_DAY_SEEN, LAST_DAY_SEEN, FIRST_DAY, LAST_DAY, SILENT_SESSIONS_BEFORE, FIRST_DAY_RESTS_ON_SILENCE, LAST_DAY_RESTS_ON_SILENCE]
    return stretches.select(columns).collect().rows()


def ticker_history(days, links, wanted, long_silence, first_day=DAYS[0], last_day=DAYS[29]):
    _, history = securities_and_ticker_history(days, links, wanted, first_day, last_day, "US", long_silence)
    return history.select(SECURITY, TICKER, FIRST_DAY, LAST_DAY, DOUBTS).collect().rows()


def test_short_gaps_do_not_separate_and_a_long_silence_makes_two_securities_each_named_by_its_first_day():
    days = traded_days(traded("THIN", [0, 3, 6, 9, 12, 29]))
    assert stretches_of("THIN", days, links(), long_silence=5) == [
        (DAYS[0], DAYS[12], None, DAYS[12], 0, False, True),
        (DAYS[29], DAYS[29], DAYS[29], None, 16, True, False),
    ]
    securities, history = securities_and_ticker_history(days, links(), wanted(("THIN", DAYS[1], None)), DAYS[0], DAYS[29], "US", 5)
    assert securities.collect().rows() == [("US:THIN@2024-01-01", None, None, []), ("US:THIN@2024-01-30", None, None, [])]
    assert count_problems(securities, SECURITIES) == {"rows": 2, "same security twice": 0, "empty value": 0, "name not in the form COUNTRY:TICKER@YYYY-MM-DD": 0, "currency not three capital letters": 0, "doubt with no meaning stated": 0}
    assert count_problems(history, TICKER_HISTORY) == {"rows": 2, "same security and first_day twice": 0, "empty value": 0, "last day before first day": 0, "doubt with no meaning stated": 0}


def test_a_rename_dated_late_is_placed_on_the_day_the_bars_show_and_both_rows_say_so():
    days = traded_days(traded("OLD", range(0, 10)), traded("NEW", range(10, 30)))
    dated_ten_days_late = links(link("OLD", "NEW", 20))
    renames = renames_dated_from_the_bars(days, dated_ten_days_late).collect()
    assert renames.select(TICKER, NEW_TICKER, EFFECTIVE_DATE, RENAME_DAY).rows() == [("OLD", "NEW", DAYS[20], DAYS[10])]
    assert ticker_history(days, dated_ten_days_late, wanted(("NEW", DAYS[25], None)), long_silence=5) == [
        ("US:OLD@2024-01-01", "OLD", None, DAYS[9], [RENAME_DAY_DIFFERS_FROM_RECORD]),
        ("US:OLD@2024-01-01", "NEW", DAYS[10], None, [RENAME_DAY_DIFFERS_FROM_RECORD]),
    ]


def test_a_rename_whose_new_ticker_never_trades_is_kept_and_reported(capsys):
    days = traded_days(traded("GONE", range(0, 5)))
    into_nothing = links(link("GONE", "NEVER", 5))
    renames = renames_dated_from_the_bars(days, into_nothing).collect()
    assert renames.select(TICKER, NEW_TICKER, EFFECTIVE_DATE, RENAME_DAY).rows() == [("GONE", "NEVER", DAYS[5], None)]
    ticker_history(days, into_nothing, wanted(("GONE", DAYS[0], None)), long_silence=5)
    assert "the rename of GONE to NEVER dated 2024-01-06 ties nothing: the new ticker does not trade after it" in capsys.readouterr().out


def test_a_ticker_taken_over_one_session_later_by_a_renamed_security_is_two_securities():
    days = traded_days(traded("BACK", range(0, 14)), traded("BACK", range(15, 30)), traded("PRE", range(0, 15)))
    renamed_into_back = links(link("PRE", "BACK", 15))
    assert ticker_history(days, renamed_into_back, wanted(("BACK", DAYS[25], None)), long_silence=5) == [
        ("US:PRE@2024-01-01", "PRE", None, DAYS[14], []),
        ("US:PRE@2024-01-01", "BACK", DAYS[15], None, []),
    ]
    assert ticker_history(days, renamed_into_back, wanted(("BACK", DAYS[3], DAYS[5])), long_silence=5) == [
        ("US:BACK@2024-01-01", "BACK", None, DAYS[13], []),
    ]


def test_a_security_renamed_away_from_a_ticker_that_goes_on_trading_leaves_another_security_behind():
    renamed_away = links(link("STAY", "GONE", 12))
    days = traded_days(traded("STAY", range(0, 30)), traded("GONE", range(12, 30)))
    assert ticker_history(days, renamed_away, wanted(("STAY", DAYS[2], DAYS[5])), long_silence=5) == [
        ("US:STAY@2024-01-01", "STAY", None, DAYS[11], []),
        ("US:STAY@2024-01-01", "GONE", DAYS[12], None, []),
    ]
    assert ticker_history(days, renamed_away, wanted(("STAY", DAYS[20], None)), long_silence=5) == [
        ("US:STAY@2024-01-13", "STAY", DAYS[12], None, []),
    ]
    after_a_short_pause = traded_days(traded("STAY", range(0, 12)), traded("STAY", range(15, 30)), traded("GONE", range(12, 30)))
    assert ticker_history(after_a_short_pause, renamed_away, wanted(("STAY", DAYS[20], None)), long_silence=5) == [
        ("US:STAY@2024-01-16", "STAY", DAYS[15], None, []),
    ]
    after_a_long_silence = traded_days(traded("STAY", range(0, 12)), traded("STAY", range(20, 30)), traded("GONE", range(12, 30)))
    assert ticker_history(after_a_long_silence, renamed_away, wanted(("STAY", DAYS[25], None)), long_silence=5) == [
        ("US:STAY@2024-01-21", "STAY", DAYS[20], None, []),
    ]
    one_day_left = traded_days(traded("STAY", range(0, 13)), traded("GONE", range(12, 30)))
    assert ticker_history(one_day_left, renamed_away, wanted(("GONE", DAYS[20], None)), long_silence=5) == [
        ("US:STAY@2024-01-01", "STAY", None, DAYS[11], []),
        ("US:STAY@2024-01-01", "GONE", DAYS[12], None, []),
    ]


def test_a_record_to_itself_a_when_issued_line_and_a_share_class_conversion_neither_separate_nor_join():
    same = traded_days(traded("SAME", range(0, 30)))
    assert stretches_of("SAME", same, links(link("SAME", "SAME", 12)), long_silence=5) == [(DAYS[0], DAYS[29], None, None, 0, False, False)]
    days = traded_days(traded("W.WI", range(5, 9)), traded("W", range(9, 30)), traded("CLASS_C", range(0, 9)))
    not_renames = links(link("W.WI", "W", 9, WHEN_ISSUED_TO_REGULAR), link("CLASS_C", "W", 9, SHARE_CLASS_CONVERSION))
    assert tickers_reached_through_renames(["W"], not_renames) == ["W"]
    assert tickers_reached_through_renames(["W"], links(link("BEFORE", "W", 9))) == ["BEFORE", "W"]
    assert ticker_history(days, not_renames, wanted(("W", DAYS[20], None)), long_silence=5) == [
        ("US:W@2024-01-10", "W", DAYS[9], None, [FIRST_DAY_RESTS_ON_SILENCE]),
    ]


def test_a_day_outside_what_the_bars_show_stays_empty_and_the_name_holds_the_first_day_in_the_window():
    days = traded_days(traded("ALWAYS", range(0, 30)), traded("EARLY", range(2, 30)), traded("ENDS", range(0, 21)), traded("AFTER", range(0, 28)))
    all_four = wanted(("ALWAYS", DAYS[10], None), ("EARLY", DAYS[10], None), ("ENDS", DAYS[10], None), ("AFTER", DAYS[10], None))
    assert ticker_history(days, links(), all_four, long_silence=2, first_day=DAYS[5], last_day=DAYS[24]) == [
        ("US:AFTER@2024-01-06", "AFTER", None, None, []),
        ("US:ALWAYS@2024-01-06", "ALWAYS", None, None, []),
        ("US:EARLY@2024-01-06", "EARLY", DAYS[2], None, [FIRST_DAY_RESTS_ON_SILENCE]),
        ("US:ENDS@2024-01-06", "ENDS", None, DAYS[20], [LAST_DAY_RESTS_ON_SILENCE]),
    ]


def test_two_renames_into_one_stretch_are_both_refused_and_reported(capsys):
    days = traded_days(traded("A", range(0, 10)), traded("B", range(0, 10)), traded("C", range(10, 30)))
    both_into_c = links(link("A", "C", 10), link("B", "C", 10))
    assert ticker_history(days, both_into_c, wanted(("C", DAYS[20], None)), long_silence=5) == [
        ("US:C@2024-01-11", "C", DAYS[10], None, []),
    ]
    notices = capsys.readouterr().out
    assert "the rename of A to C dated 2024-01-11 ties nothing: another rename claims the same stretch" in notices
    assert "the rename of B to C dated 2024-01-11 ties nothing: another rename claims the same stretch" in notices


def test_a_wanted_period_that_fits_two_securities_keeps_both_and_one_that_fits_none_is_reported(capsys):
    days = traded_days(traded("CB", range(0, 30)), traded("ACE", range(0, 20)))
    ace_takes_cb = links(link("ACE", "CB", 20))
    assert ticker_history(days, ace_takes_cb, wanted(("CB", DAYS[0], None), ("ZZZ", DAYS[3], DAYS[9])), long_silence=5) == [
        ("US:ACE@2024-01-01", "ACE", None, DAYS[19], []),
        ("US:ACE@2024-01-01", "CB", DAYS[20], None, []),
        ("US:CB@2024-01-01", "CB", None, DAYS[19], []),
    ]
    notices = capsys.readouterr().out
    assert "identify: CB, wanted from 2024-01-01 to None, fits 2 securities; all of them are kept" in notices
    assert "identify: no security found for ZZZ, wanted from 2024-01-04 to 2024-01-10" in notices


def test_a_name_with_a_clock_time_and_a_doubt_with_no_meaning_are_counted_and_an_empty_day_is_not():
    names = pl.DataFrame([("US:FB@2021-01-04", "CS", "USD", []), ("US:ABMD@1992-08-31 00:00:00", None, None, [])], schema=SECURITIES.columns, orient="row").lazy()
    assert count_problems(names, SECURITIES)["name not in the form COUNTRY:TICKER@YYYY-MM-DD"] == 1
    fiserv = pl.DataFrame([
        ("US:FISV@2021-01-04", "FISV", None, date(2023, 6, 6), None, None, []),
        ("US:FISV@2021-01-04", "FI", date(2023, 6, 7), date(2025, 11, 10), None, None, ["doubt_nobody_explained"]),
        ("US:FISV@2021-01-04", "FISV", date(2025, 11, 11), None, None, None, [FIRST_DAY_RESTS_ON_SILENCE]),
    ], schema=TICKER_HISTORY.columns, orient="row").lazy()
    assert count_problems(fiserv, TICKER_HISTORY) == {"rows": 3, "same security and first_day twice": 0, "empty value": 0, "last day before first day": 0, "doubt with no meaning stated": 1}


def lookup_by_hand(*rows):
    return pl.DataFrame(list(rows), schema={SECURITY: pl.String, TICKER: pl.String, FROM_DAY: pl.Date, TO_DAY: pl.Date}, orient="row").lazy()


def daily_closes(*rows):
    return pl.DataFrame(list(rows), schema={TICKER: pl.String, DAY: pl.Date, CLOSE: pl.Float64}, orient="row").lazy()


def test_a_row_finds_the_one_security_its_ticker_meant_that_day_and_none_before_ours_where_two_fit_or_with_no_day():
    cencora = lookup_by_hand(("US:ABC@2021-01-04", "ABC", None, date(2023, 8, 29)), ("US:ABC@2021-01-04", "COR", date(2023, 8, 30), None))
    alpaca = daily_closes(("COR", date(2023, 8, 30), 178.90), ("ABC", date(2021, 3, 10), 111.83), ("COR", date(2021, 3, 10), 114.08))
    assert rows_with_securities(alpaca, cencora, TICKER, DAY, SECURITY).collect().rows() == [
        ("COR", date(2023, 8, 30), 178.90, "US:ABC@2021-01-04"),
        ("ABC", date(2021, 3, 10), 111.83, "US:ABC@2021-01-04"),
        ("COR", date(2021, 3, 10), 114.08, None),
    ]
    overlapping = lookup_by_hand(("US:A@2021-01-04", "X", None, date(2021, 6, 30)), ("US:B@2021-01-04", "X", date(2021, 6, 1), None))
    rows = daily_closes(("X", date(2021, 6, 15), 10.0), ("X", date(2021, 7, 1), 11.0))
    assert rows_with_securities(rows, overlapping, TICKER, DAY, SECURITY).collect().rows() == [
        ("X", date(2021, 6, 15), 10.0, None),
        ("X", date(2021, 7, 1), 11.0, "US:B@2021-01-04"),
    ]
    apple = lookup_by_hand(("US:AAPL@2021-01-04", "AAPL", None, None))
    dividends = cash_dividends(("AAPL", date(2021, 2, 5), 0.205), ("AAPL", None, 0.22))
    assert rows_with_securities(dividends, apple, TICKER, EX_DATE, SECURITY).select(EX_DATE, SECURITY).collect().rows() == [
        (date(2021, 2, 5), "US:AAPL@2021-01-04"),
        (None, None),
    ]


def stays_by_hand(*rows):
    return pl.DataFrame(list(rows), schema={TICKER: pl.String, FIRST_DAY: pl.Date, LAST_DAY: pl.Date}, orient="row").lazy()


def test_a_period_gets_the_one_security_whose_days_under_its_ticker_it_meets_also_where_it_runs_past_them():
    facebook, twitter, millrose, fiserv, a, b = [f"US:{name}@2021-01-04" for name in ("FB", "TWTR", "MRP", "FISV", "A", "B")]
    lookup = lookup_by_hand(
        (facebook, "FB", None, date(2022, 6, 8)), (facebook, "META", date(2022, 6, 9), None), (twitter, "TWTR", None, date(2022, 10, 27)),
        (millrose, "MRP", date(2025, 2, 7), None), (fiserv, "FISV", None, date(2023, 6, 6)), (fiserv, "FI", date(2023, 6, 7), date(2025, 11, 10)),
        (fiserv, "FISV", date(2025, 11, 11), None), (a, "X", None, date(2021, 6, 30)), (b, "X", date(2021, 7, 1), None),
    )
    stays = stays_by_hand(
        ("META", date(2022, 6, 9), None),
        ("FB", date(2013, 12, 23), date(2022, 6, 8)),
        ("TWTR", date(2018, 6, 7), date(2022, 10, 31)),
        ("TWTR", None, date(2022, 10, 31)),
        ("TWTR", date(2022, 10, 27), date(2022, 10, 31)),
        ("META", date(2021, 1, 4), date(2022, 6, 9)),
        ("MRP", date(2025, 1, 21), date(2025, 2, 9)),
        ("FISV", None, None),
        ("FISV", date(2025, 11, 11), None),
        ("X", date(2021, 1, 4), date(2021, 12, 31)),
        ("X", date(2021, 8, 2), None),
        ("META", date(2021, 1, 4), date(2021, 12, 31)),
        ("ZZZ", date(2021, 1, 4), None),
    )
    assert periods_with_securities(stays, lookup, TICKER, FIRST_DAY, LAST_DAY, SECURITY).collect().rows() == [
        ("META", date(2022, 6, 9), None, facebook),
        ("FB", date(2013, 12, 23), date(2022, 6, 8), facebook),
        ("TWTR", date(2018, 6, 7), date(2022, 10, 31), twitter),
        ("TWTR", None, date(2022, 10, 31), twitter),
        ("TWTR", date(2022, 10, 27), date(2022, 10, 31), twitter),
        ("META", date(2021, 1, 4), date(2022, 6, 9), facebook),
        ("MRP", date(2025, 1, 21), date(2025, 2, 9), millrose),
        ("FISV", None, None, fiserv),
        ("FISV", date(2025, 11, 11), None, fiserv),
        ("X", date(2021, 1, 4), date(2021, 12, 31), None),
        ("X", date(2021, 8, 2), None, b),
        ("META", date(2021, 1, 4), date(2021, 12, 31), None),
        ("ZZZ", date(2021, 1, 4), None, None),
    ]


def ticker_history_by_hand(*rows):
    return pl.DataFrame(list(rows), schema={SECURITY: pl.String, TICKER: pl.String, FIRST_DAY: pl.Date, LAST_DAY: pl.Date}, orient="row").lazy()


def test_a_source_that_files_a_whole_life_under_the_last_ticker_finds_that_life_and_nothing_else_and_a_ticker_last_of_two_goes_to_the_later():
    history = ticker_history_by_hand(
        ("US:ABC@2021-01-04", "ABC", None, date(2023, 8, 29)),
        ("US:ABC@2021-01-04", "COR", date(2023, 8, 30), None),
        ("US:FB@2021-01-04", "FB", None, date(2022, 6, 8)),
        ("US:FB@2021-01-04", "META", date(2022, 6, 9), None),
        ("US:SIVB@2021-01-04", "SIVB", None, date(2023, 3, 10)),
    )
    tiingo = daily_closes(
        ("COR", date(2021, 3, 10), 111.83),
        ("COR", date(2025, 3, 10), 261.56),
        ("FB", date(2025, 9, 24), 41.2801),
        ("SIVB", date(2023, 3, 9), 106.04),
        ("SIVB", date(2023, 3, 28), 0.40),
    )
    assert rows_with_securities(tiingo, lookup_by_last_ticker(history), TICKER, DAY, SECURITY).collect().rows() == [
        ("COR", date(2021, 3, 10), 111.83, "US:ABC@2021-01-04"),
        ("COR", date(2025, 3, 10), 261.56, "US:ABC@2021-01-04"),
        ("FB", date(2025, 9, 24), 41.2801, None),
        ("SIVB", date(2023, 3, 9), 106.04, "US:SIVB@2021-01-04"),
        ("SIVB", date(2023, 3, 28), 0.40, None),
    ]
    healthpeak_took_doc = ticker_history_by_hand(
        ("US:DOC@2021-01-04", "DOC", None, date(2024, 2, 29)),
        ("US:PEAK@2021-01-04", "PEAK", None, date(2024, 3, 1)),
        ("US:PEAK@2021-01-04", "DOC", date(2024, 3, 4), None),
    )
    assert lookup_by_last_ticker(healthpeak_took_doc).collect().rows() == [("US:PEAK@2021-01-04", "DOC", None, None)]


def weekdays(first, last):
    every_day = [first + timedelta(days=number) for number in range((last - first).days + 1)]
    return [day for day in every_day if day.weekday() < 5]


def merger_records(*rows):
    return pl.DataFrame(list(rows), schema={TICKER: pl.String, EFFECTIVE_DATE: pl.Date, CASH_PER_SHARE: pl.Float64}, orient="row").lazy()


def test_a_record_up_to_two_market_days_after_the_last_trade_finds_the_company_and_one_three_days_after_does_not():
    twitter = ticker_history_by_hand(("US:TWTR@2021-01-04", "TWTR", None, date(2022, 10, 27)))
    sessions = weekdays(date(2022, 10, 24), date(2022, 11, 4))
    days = pl.DataFrame([("SPY", day) for day in sessions] + [("TWTR", day) for day in sessions[:4]], schema=[TICKER, DAY], orient="row").lazy()
    records = merger_records(("TWTR", date(2022, 10, 27), 54.20), ("TWTR", date(2022, 10, 28), 54.20), ("TWTR", date(2022, 10, 31), 54.20), ("TWTR", date(2022, 11, 1), 54.20))
    lookup = lookup_for_each_ticker_meaning(twitter, days, 2)[TICKER_OF_THE_DAY_FOR_RECORDS]
    assert rows_with_securities(records, lookup, TICKER, EFFECTIVE_DATE, SECURITY).select(EFFECTIVE_DATE, SECURITY).collect().rows() == [
        (date(2022, 10, 27), "US:TWTR@2021-01-04"),
        (date(2022, 10, 28), "US:TWTR@2021-01-04"),
        (date(2022, 10, 31), "US:TWTR@2021-01-04"),
        (date(2022, 11, 1), None),
    ]


def test_the_days_after_the_last_trade_stop_when_another_company_trades_under_the_ticker_even_one_that_is_not_ours():
    physicians_as_if_ours = ticker_history_by_hand(("US:DOC@2021-01-04", "DOC", None, date(2024, 2, 29)))
    sessions = weekdays(date(2024, 2, 26), date(2024, 3, 8))
    healthpeak_from_march_4 = [("DOC", day) for day in sessions if day >= date(2024, 3, 4)]
    days = pl.DataFrame([("SPY", day) for day in sessions] + [("DOC", day) for day in sessions[:4]] + healthpeak_from_march_4, schema=[TICKER, DAY], orient="row").lazy()
    records = merger_records(("DOC", date(2024, 3, 1), None), ("DOC", date(2024, 3, 4), None))
    lookup = lookup_for_each_ticker_meaning(physicians_as_if_ours, days, 2)[TICKER_OF_THE_DAY_FOR_RECORDS]
    assert rows_with_securities(records, lookup, TICKER, EFFECTIVE_DATE, SECURITY).select(EFFECTIVE_DATE, SECURITY).collect().rows() == [
        (date(2024, 3, 1), "US:DOC@2021-01-04"),
        (date(2024, 3, 4), None),
    ]


def cash_dividends(*rows):
    return pl.DataFrame(list(rows), schema={TICKER: pl.String, EX_DATE: pl.Date, CASH_PER_SHARE: pl.Float64}, orient="row").lazy()


def test_a_dividend_filed_under_the_ticker_the_company_took_later_finds_the_company():
    anthem = ticker_history_by_hand(("US:ANTM@2021-01-04", "ANTM", None, date(2022, 6, 27)), ("US:ANTM@2021-01-04", "ELV", date(2022, 6, 28), None))
    sessions = weekdays(date(2021, 3, 1), date(2022, 7, 8))
    anthem_s_trades = [("ANTM" if day <= date(2022, 6, 27) else "ELV", day) for day in sessions]
    days = pl.DataFrame([("SPY", day) for day in sessions] + anthem_s_trades, schema=[TICKER, DAY], orient="row").lazy()
    as_alpaca_and_massive_file_it = cash_dividends(("ANTM", date(2021, 3, 9), 1.13), ("ELV", date(2021, 3, 9), 1.13))
    lookup = lookup_for_each_ticker_meaning(anthem, days, 2)[TICKER_OF_THE_DAY_FOR_RECORDS]
    assert rows_with_securities(as_alpaca_and_massive_file_it, lookup, TICKER, EX_DATE, SECURITY).select(TICKER, SECURITY).collect().rows() == [
        ("ANTM", "US:ANTM@2021-01-04"),
        ("ELV", "US:ANTM@2021-01-04"),
    ]


def test_the_two_market_days_after_another_company_stops_stay_its_own_and_only_later_days_go_to_the_next_company():
    cencora = ticker_history_by_hand(("US:ABC@2021-01-04", "ABC", None, date(2023, 8, 29)), ("US:ABC@2021-01-04", "COR", date(2023, 8, 30), None))
    sessions = weekdays(date(2021, 12, 20), date(2022, 2, 18)) + weekdays(date(2023, 8, 28), date(2023, 9, 1))
    coresite = [("COR", day) for day in sessions if day <= date(2021, 12, 28)]
    cencora_s_trades = [("ABC" if day <= date(2023, 8, 29) else "COR", day) for day in sessions]
    days = pl.DataFrame([("SPY", day) for day in sessions] + coresite + cencora_s_trades, schema=[TICKER, DAY], orient="row").lazy()
    records = merger_records(
        ("COR", date(2021, 12, 28), 170.00), ("COR", date(2021, 12, 29), None), ("COR", date(2021, 12, 30), None),
        ("COR", date(2021, 12, 31), None), ("COR", date(2022, 2, 11), 0.46), ("COR", date(2023, 8, 30), None),
    )
    lookup = lookup_for_each_ticker_meaning(cencora, days, 2)[TICKER_OF_THE_DAY_FOR_RECORDS]
    assert rows_with_securities(records, lookup, TICKER, EFFECTIVE_DATE, SECURITY).select(EFFECTIVE_DATE, SECURITY).collect().rows() == [
        (date(2021, 12, 28), None),
        (date(2021, 12, 29), None),
        (date(2021, 12, 30), None),
        (date(2021, 12, 31), "US:ABC@2021-01-04"),
        (date(2022, 2, 11), "US:ABC@2021-01-04"),
        (date(2023, 8, 30), "US:ABC@2021-01-04"),
    ]


TICKER_COLUMNS_OF_A_MERGER = ((TICKER, SECURITY), (RECEIVED_TICKER, RECEIVED_SECURITY), (BUYER_TICKER, BUYER_SECURITY))


def test_each_ticker_column_of_a_merger_finds_its_own_security():
    history = ticker_history_by_hand(
        ("US:XLNX@2021-01-04", "XLNX", None, date(2022, 2, 11)), ("US:AMD@2021-01-04", "AMD", None, None), ("US:CSCO@2021-01-04", "CSCO", None, None),
    )
    sessions = weekdays(date(2021, 2, 22), date(2021, 3, 5)) + weekdays(date(2022, 2, 7), date(2022, 2, 18))
    trades = [(ticker, day) for ticker in ("SPY", "AMD", "CSCO") for day in sessions] + [("XLNX", day) for day in sessions if day <= date(2022, 2, 11)]
    lookups = lookup_for_each_ticker_meaning(history, pl.DataFrame(trades, schema=[TICKER, DAY], orient="row").lazy(), 2)
    assert set(lookups) == {TICKER_OF_THE_DAY, TICKER_OF_THE_DAY_FOR_RECORDS, LAST_TICKER}
    acacia_for_cash_and_xilinx_for_amd_shares = pl.DataFrame(
        [("ACIA", date(2021, 3, 1), "CSCO", None), ("XLNX", date(2022, 2, 14), "AMD", "AMD")],
        schema={TICKER: pl.String, EFFECTIVE_DATE: pl.Date, BUYER_TICKER: pl.String, RECEIVED_TICKER: pl.String}, orient="row",
    ).lazy()
    mergers = acacia_for_cash_and_xilinx_for_amd_shares
    for ticker_column, security_column in TICKER_COLUMNS_OF_A_MERGER:
        mergers = rows_with_securities(mergers, lookups[TICKER_OF_THE_DAY_FOR_RECORDS], ticker_column, EFFECTIVE_DATE, security_column)
    assert mergers.select(SECURITY, RECEIVED_SECURITY, BUYER_SECURITY).collect().rows() == [
        (None, None, "US:CSCO@2021-01-04"),
        ("US:XLNX@2021-01-04", "US:AMD@2021-01-04", "US:AMD@2021-01-04"),
    ]
    prices = rows_with_securities(daily_closes(("AMD", date(2022, 2, 14), 114.27)), lookups[TICKER_OF_THE_DAY], TICKER, DAY, SECURITY)
    assert prices.collect().rows() == [("AMD", date(2022, 2, 14), 114.27, "US:AMD@2021-01-04")]


def test_a_record_dated_before_a_newly_listed_company_first_traded_finds_no_company():
    coinbase = ticker_history_by_hand(("US:COIN@2021-04-14", "COIN", date(2021, 4, 14), None))
    sessions = weekdays(date(2021, 4, 5), date(2021, 4, 23))
    days = pl.DataFrame([("SPY", day) for day in sessions] + [("COIN", day) for day in sessions if day >= date(2021, 4, 14)], schema=[TICKER, DAY], orient="row").lazy()
    records = cash_dividends(("COIN", date(2021, 4, 9), 1.00), ("COIN", date(2021, 4, 14), 1.00))
    lookup = lookup_for_each_ticker_meaning(coinbase, days, 2)[TICKER_OF_THE_DAY_FOR_RECORDS]
    assert rows_with_securities(records, lookup, TICKER, EX_DATE, SECURITY).select(EX_DATE, SECURITY).collect().rows() == [
        (date(2021, 4, 9), None),
        (date(2021, 4, 14), "US:COIN@2021-04-14"),
    ]


def test_rows_without_a_security_are_counted_by_ticker_for_each_ticker_column_and_a_row_with_no_ticker_is_not():
    analog_devices = lookup_by_hand(("US:ADI@2021-01-04", "ADI", None, None))
    alexion_maxim_and_twitter = pl.DataFrame(
        [("ALXN", date(2021, 7, 21), "AZN", "AZN"), ("MXIM", date(2021, 8, 26), "ADI", "ADI"), ("TWTR", date(2022, 10, 28), None, None)],
        schema={TICKER: pl.String, EFFECTIVE_DATE: pl.Date, BUYER_TICKER: pl.String, RECEIVED_TICKER: pl.String}, orient="row",
    ).lazy()
    mergers, counted = alexion_maxim_and_twitter, []
    for ticker_column, security_column in TICKER_COLUMNS_OF_A_MERGER:
        mergers = rows_with_securities(mergers, analog_devices, ticker_column, EFFECTIVE_DATE, security_column)
    for ticker_column, security_column in TICKER_COLUMNS_OF_A_MERGER:
        counted.append(rows_without_a_security_of_a_dataset(mergers, "mergers", ticker_column, EFFECTIVE_DATE, security_column).collect())
    assert rows_without_a_security_together(counted).rows() == [
        ("mergers", BUYER_TICKER, "AZN", 1, date(2021, 7, 21), date(2021, 7, 21)),
        ("mergers", RECEIVED_TICKER, "AZN", 1, date(2021, 7, 21), date(2021, 7, 21)),
        ("mergers", TICKER, "ALXN", 1, date(2021, 7, 21), date(2021, 7, 21)),
        ("mergers", TICKER, "MXIM", 1, date(2021, 8, 26), date(2021, 8, 26)),
        ("mergers", TICKER, "TWTR", 1, date(2022, 10, 28), date(2022, 10, 28)),
    ]


def test_a_record_placed_after_trading_stopped_is_listed_only_if_no_name_change_or_merger_falls_in_those_days():
    days_after_trading_stops = lookup_by_hand(
        ("US:LB@2021-01-04", "LB", date(2021, 8, 3), date(2021, 8, 4)),
        ("US:TWTR@2021-01-04", "TWTR", date(2022, 10, 28), date(2022, 10, 31)),
        ("US:ABMD@2021-01-04", "ABMD", date(2022, 12, 22), date(2022, 12, 23)),
    )
    lb_became_bbwi = links({TICKER: "LB", EFFECTIVE_DATE: date(2021, 8, 3), NEW_TICKER: "BBWI", KIND: RENAME})
    twitter_bought_and_abiomed_dated_weeks_late = merger_records(("TWTR", date(2022, 10, 28), 54.20), ("ABMD", date(2023, 1, 10), 380.00))
    records = cash_dividends(("LB", date(2021, 8, 3), 1.00), ("TWTR", date(2022, 10, 28), 1.00), ("ABMD", date(2022, 12, 20), 1.00), ("ABMD", date(2022, 12, 22), 1.00))
    listed = records_after_trading_stopped_with_no_name_change_or_merger(
        records, TICKER, EX_DATE, days_after_trading_stops, lb_became_bbwi, twitter_bought_and_abiomed_dated_weeks_late,
    )
    assert listed.collect().rows() == [("ABMD", date(2022, 12, 22), 1.00)]


LAST_DAY_OF_THE_DATA = date(2026, 7, 31)
LIST_S_DAY = date(2026, 11, 4)
WHEN_THE_LIST_WAS_MADE = datetime(2026, 11, 4, 7, 8, 56, tzinfo=timezone.utc)
WHEN_THE_ABC_ROW_WAS_LAST_UPDATED = datetime(2025, 8, 13, 14, 8, 43, tzinfo=timezone.utc)


def seven_real_list_rows_with_their_securities():
    history = ticker_history_by_hand(
        ("US:ABC@2021-01-04", "ABC", None, date(2023, 8, 29)), ("US:ABC@2021-01-04", "COR", date(2023, 8, 30), None),
        ("US:FB@2021-01-04", "FB", None, date(2022, 6, 8)), ("US:FB@2021-01-04", "META", date(2022, 6, 9), None),
        ("US:IIVI@2021-01-04", "IIVI", None, date(2022, 9, 7)),
        ("US:VIAC@2021-01-04", "PARA", date(2022, 2, 17), date(2025, 8, 6)),
        ("US:SATS@2021-01-04", "SATS", None, None),
    )
    traded = [
        ("SPY", LAST_DAY_OF_THE_DATA), ("ABC", date(2023, 8, 29)), ("COR", date(2023, 8, 30)), ("COR", LAST_DAY_OF_THE_DATA),
        ("FB", date(2022, 6, 8)), ("FB", date(2025, 6, 26)), ("FB", LAST_DAY_OF_THE_DATA), ("META", date(2022, 6, 9)), ("META", LAST_DAY_OF_THE_DATA),
        ("IIVI", date(2022, 9, 7)), ("IIVI", date(2023, 2, 23)), ("IIVI", date(2023, 6, 30)), ("PARA", date(2025, 8, 6)), ("SATS", date(2026, 6, 23)),
    ]
    days = pl.DataFrame(traded, schema=[TICKER, DAY], orient="row").lazy()
    details = pl.DataFrame([
        ("SATS", "Strive, Inc. 15% Series A Perpetual SATS Preferred Stock", "XNAS", "PFD", "USD", "0001920406", None, LIST_S_DAY, None, WHEN_THE_LIST_WAS_MADE),
        ("PARA", "Parabolic Technologies, Inc. Class A Common Stock", "XNAS", "CS", "USD", "0001826011", "BBG00YG9XMG6", LIST_S_DAY, None, WHEN_THE_LIST_WAS_MADE),
        ("META", "Meta Platforms, Inc. Class A Common Stock", "XNAS", "CS", "USD", "0001326801", "BBG001SQCQC5", LIST_S_DAY, None, WHEN_THE_LIST_WAS_MADE),
        ("IIVI", "Coherent Corp. 6.00% Series A Mandatory Convertible Preferred Stock", "XNYS", "SP", "USD", "0000820318", None, None, date(2023, 7, 3), datetime(2024, 12, 3, 20, 5, 29, tzinfo=timezone.utc)),
        ("FB", "ProShares S&P 500 Dynamic Buffer ETF", "BATS", "ETF", "USD", "0001174610", "BBG01VRMNGC8", LIST_S_DAY, None, WHEN_THE_LIST_WAS_MADE),
        ("COR", "Cencora, Inc.", "XNYS", "CS", "USD", "0001140859", "BBG001S8X7P0", LIST_S_DAY, None, WHEN_THE_LIST_WAS_MADE),
        ("ABC", "AmerisourceBergen Corp.", "XNYS", "CS", "USD", "0001140859", "BBG001S8X7P0", None, None, WHEN_THE_ABC_ROW_WAS_LAST_UPDATED),
    ], schema=SOURCE_TICKER_DETAILS.columns, orient="row").lazy()
    return ticker_details_with_securities(details, lookup_by_ticker_of_the_day(history), days)


def test_a_ticker_list_row_finds_the_last_company_that_traded_under_the_ticker_and_only_ours_are_kept_each_for_its_day():
    placed = seven_real_list_rows_with_their_securities()
    assert placed.select(TICKER, "last_traded_day", SECURITY).collect().rows() == [
        ("ABC", date(2023, 8, 29), "US:ABC@2021-01-04"),
        ("COR", LAST_DAY_OF_THE_DATA, "US:ABC@2021-01-04"),
        ("FB", LAST_DAY_OF_THE_DATA, None),
        ("IIVI", date(2023, 6, 30), None),
        ("META", LAST_DAY_OF_THE_DATA, "US:FB@2021-01-04"),
        ("PARA", date(2025, 8, 6), None),
        ("SATS", date(2026, 6, 23), None),
    ]
    details = ticker_details_table(placed).collect()
    assert details.schema == TICKER_DETAILS.columns
    assert details.rows() == [
        ("US:ABC@2021-01-04", "ABC", date(2023, 8, 29), "AmerisourceBergen Corp.", "XNYS", "0001140859", "BBG001S8X7P0", WHEN_THE_ABC_ROW_WAS_LAST_UPDATED, []),
        ("US:ABC@2021-01-04", "COR", LIST_S_DAY, "Cencora, Inc.", "XNYS", "0001140859", "BBG001S8X7P0", WHEN_THE_LIST_WAS_MADE, []),
        ("US:FB@2021-01-04", "META", LIST_S_DAY, "Meta Platforms, Inc. Class A Common Stock", "XNAS", "0001326801", "BBG001SQCQC5", WHEN_THE_LIST_WAS_MADE, []),
    ]
    assert count_problems(details.lazy(), TICKER_DETAILS) == {"rows": 3, "same security and ticker and day twice": 0, "empty value": 0, "doubt with no meaning stated": 0}


def securities_with_no_kind_yet(*names):
    return pl.DataFrame([(name, None, None, []) for name in names], schema=SECURITIES.columns, orient="row").lazy()


def currencies_entered_by_hand(*rows):
    return pl.DataFrame(list(rows), schema={SECURITY: pl.String, CURRENCY: pl.String}, orient="row").lazy()


# AmerisourceBergen has two rows of its own, ABC and COR, and Meta one: both common shares, in US dollars. EchoStar has
# none, since another company is listed as SATS today: no kind, and the currency entered by hand, or none.
def test_a_security_gets_the_one_kind_and_the_one_currency_its_own_rows_state_and_a_currency_entered_by_hand_where_it_has_none():
    securities = securities_with_no_kind_yet("US:ABC@2021-01-04", "US:FB@2021-01-04", "US:SATS@2021-01-04")
    nothing_entered = securities_with_their_kinds_and_currencies(securities, seven_real_list_rows_with_their_securities(), currencies_entered_by_hand()).collect()
    assert nothing_entered.schema == SECURITIES.columns
    assert nothing_entered.rows() == [
        ("US:ABC@2021-01-04", "CS", "USD", []),
        ("US:FB@2021-01-04", "CS", "USD", []),
        ("US:SATS@2021-01-04", None, None, []),
    ]
    echostar_s_entered = securities_with_their_kinds_and_currencies(securities, seven_real_list_rows_with_their_securities(), currencies_entered_by_hand(("US:SATS@2021-01-04", "USD"), (None, "EUR")))
    assert echostar_s_entered.collect().rows()[2] == ("US:SATS@2021-01-04", None, "USD", [])


# OLD is listed as a common share and as a preferred one, in US and in Canadian dollars: neither is stated. ONE is
# stated once as a fund in US dollars, and its other row says nothing. TWO is listed in US dollars, and a row entered
# by hand says euros: none is stated. SAME is listed and entered in US dollars.
def test_a_security_whose_rows_state_two_kinds_or_two_currencies_gets_none_and_says_so():
    listed = pl.DataFrame(
        [
            ("US:OLD@2021-01-04", "OLD", "CS", "USD"), ("US:OLD@2021-01-04", "NEW", "PFD", "CAD"), ("US:ONE@2021-01-04", "ONE", "ETF", "USD"), ("US:ONE@2021-01-04", "UNO", None, None),
            ("US:TWO@2021-01-04", "TWO", "CS", "USD"), ("US:SAME@2021-01-04", "SAME", "CS", "USD"), ("US:SAME@2021-01-04", "ALSO", "CS", "USD"),
        ],
        schema={SECURITY: pl.String, TICKER: pl.String, SECURITY_KIND: pl.String, CURRENCY: pl.String}, orient="row",
    ).lazy()
    securities = securities_with_no_kind_yet("US:OLD@2021-01-04", "US:ONE@2021-01-04", "US:TWO@2021-01-04", "US:SAME@2021-01-04")
    stated = securities_with_their_kinds_and_currencies(securities, listed, currencies_entered_by_hand(("US:TWO@2021-01-04", "EUR"), ("US:SAME@2021-01-04", "USD")))
    assert stated.collect().rows() == [
        ("US:OLD@2021-01-04", None, None, [SECURITY_KINDS_DIFFER, CURRENCIES_DIFFER]),
        ("US:ONE@2021-01-04", "ETF", "USD", []),
        ("US:SAME@2021-01-04", "CS", "USD", []),
        ("US:TWO@2021-01-04", "CS", None, [CURRENCIES_DIFFER]),
    ]
    assert count_problems(stated, SECURITIES)["doubt with no meaning stated"] == 0
    assert count_problems(stated.with_columns(pl.lit("usd").alias(CURRENCY)), SECURITIES)["currency not three capital letters"] == 4


def names_by_the_ticker_alone(stretches, first_day, country):
    return stretches.with_columns(pl.concat_str(pl.lit(f"{country}:"), pl.col("ticker"), pl.lit("@2024-01-01")).alias("security"))


def test_a_name_given_to_two_securities_is_found_and_reported_as_a_fault_and_one_security_s_many_stretches_are_not(monkeypatch, capsys):
    stretches = pl.LazyFrame({
        "security": ["US:A@2021-01-04", "US:B@2021-01-04", "US:A@2021-01-04", "US:C@2021-01-04", "US:C@2021-01-04", "US:D@2022-03-01", "US:D@2022-03-01", "US:D@2022-03-01"],
        SECURITY_NUMBER: [1, 3, 2, 4, 4, 5, 6, 7],
    })
    assert names_given_to_more_than_one_security(stretches).collect().rows() == [("US:A@2021-01-04", 2), ("US:D@2022-03-01", 3)]
    days = traded_days(traded("OLD", range(0, 10)), traded("NEW", range(10, 30)), traded("THIN", [0, 3, 6, 9, 12, 29]))
    two_wanted = wanted(("NEW", DAYS[25], None), ("THIN", DAYS[1], None))
    monkeypatch.setattr(securities_module, "stretches_with_security_names", names_by_the_ticker_alone)
    securities_and_ticker_history(days, links(link("OLD", "NEW", 10)), two_wanted, DAYS[0], DAYS[29], "US", 5)
    two_securities_of_thin_get_one_name = "identify: the name US:THIN@2024-01-01 is given to 2 securities, which is a fault; they share one row of securities"
    assert two_securities_of_thin_get_one_name in capsys.readouterr().out


def test_the_rows_without_a_security_of_a_dataset_read_month_by_month_are_counted_once_over_all_its_reads():
    schema = {"dataset": pl.String, "ticker_column": pl.String, "ticker": pl.String, "rows": pl.Int64, "first_day": pl.Date, "last_day": pl.Date}
    january = pl.DataFrame([("AlpacaMinuteBars", "ticker", "NEW", 3, date(2024, 1, 29), date(2024, 1, 31)), ("AlpacaMinuteBars", "ticker", "ZZZ", 1, date(2024, 1, 5), date(2024, 1, 5))], schema=schema, orient="row")
    february = pl.DataFrame([("AlpacaMinuteBars", "ticker", "NEW", 2, date(2024, 2, 1), date(2024, 2, 9)), ("HuggingFaceMinuteBars", "ticker", "NEW", 7, date(2024, 2, 2), date(2024, 2, 2))], schema=schema, orient="row")
    assert rows_without_a_security_together([february, january]).rows() == [
        ("AlpacaMinuteBars", "ticker", "NEW", 5, date(2024, 1, 29), date(2024, 2, 9)), ("AlpacaMinuteBars", "ticker", "ZZZ", 1, date(2024, 1, 5), date(2024, 1, 5)),
        ("HuggingFaceMinuteBars", "ticker", "NEW", 7, date(2024, 2, 2), date(2024, 2, 2)),
    ]
    assert rows_without_a_security_together([]).schema == schema

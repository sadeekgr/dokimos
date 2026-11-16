from datetime import date

import polars as pl

from pipeline.identify.market.securities import (
    FIRST_DAY_SEEN, LAST_DAY_SEEN, RENAME_DAY, SILENT_SESSIONS_BEFORE, renames_dated_from_the_bars, securities_and_ticker_history,
    ticker_stretches, tickers_reached_through_renames,
)
from pipeline.shared.market.bar_tables import DAY, TICKER
from pipeline.shared.market.corporate_action_tables import EFFECTIVE_DATE, KIND, NEW_TICKER, RENAME, SHARE_CLASS_CONVERSION, SOURCE_SECURITY_LINKS, WHEN_ISSUED_TO_REGULAR
from pipeline.shared.market.security_tables import (
    FIRST_DAY, FIRST_DAY_RESTS_ON_SILENCE, LAST_DAY, LAST_DAY_RESTS_ON_SILENCE, RENAME_DAY_DIFFERS_FROM_RECORD, SECURITIES, SECURITY, TICKER_HISTORY,
)
from pipeline.shared.table import DOUBTS
from pipeline.validate.problems import count_problems

DAYS = [date(2024, 1, number) for number in range(1, 31)]
A_TICKER_THAT_TRADES_EVERY_DAY = [("MKT", day) for day in DAYS]


def traded(ticker, day_numbers):
    return [(ticker, DAYS[number]) for number in day_numbers]


def traded_days(*tickers):
    rows = A_TICKER_THAT_TRADES_EVERY_DAY + [row for ticker in tickers for row in ticker]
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


def test_short_gaps_do_not_separate_and_a_long_silence_does():
    days = traded_days(traded("THIN", [0, 3, 6, 9, 12, 29]))
    assert stretches_of("THIN", days, links(), long_silence=5) == [
        (DAYS[0], DAYS[12], None, DAYS[12], 0, False, True),
        (DAYS[29], DAYS[29], DAYS[29], None, 16, True, False),
    ]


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


def test_a_record_from_a_ticker_to_itself_separates_nothing():
    days = traded_days(traded("SAME", range(0, 30)))
    assert stretches_of("SAME", days, links(link("SAME", "SAME", 12)), long_silence=5) == [(DAYS[0], DAYS[29], None, None, 0, False, False)]


def test_a_when_issued_line_and_a_share_class_conversion_are_neither_followed_nor_joined():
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


def test_the_two_tables_come_out_in_their_described_form_with_no_problem():
    days = traded_days(traded("OLD", range(0, 10)), traded("NEW", range(10, 30)), traded("THIN", [0, 3, 6, 9, 12, 29]))
    two_wanted = wanted(("NEW", DAYS[25], None), ("THIN", DAYS[1], None))
    securities, history = securities_and_ticker_history(days, links(link("OLD", "NEW", 10)), two_wanted, DAYS[0], DAYS[29], "US", 5)
    assert securities.collect().schema == SECURITIES.columns
    assert history.collect().schema == TICKER_HISTORY.columns
    assert securities.collect().rows() == [("US:OLD@2024-01-01", []), ("US:THIN@2024-01-01", []), ("US:THIN@2024-01-30", [])]
    assert count_problems(securities, SECURITIES) == {"rows": 3, "same security twice": 0, "empty value": 0, "name not in the form COUNTRY:TICKER@YYYY-MM-DD": 0, "doubt with no meaning stated": 0}
    assert count_problems(history, TICKER_HISTORY) == {"rows": 4, "same security and first_day twice": 0, "empty value": 0, "last day before first day": 0, "doubt with no meaning stated": 0}


def test_a_name_with_a_clock_time_and_a_doubt_with_no_meaning_are_counted_and_an_empty_day_is_not():
    names = pl.DataFrame([("US:FB@2021-01-04", []), ("US:ABMD@1992-08-31 00:00:00", [])], schema=SECURITIES.columns, orient="row").lazy()
    assert count_problems(names, SECURITIES)["name not in the form COUNTRY:TICKER@YYYY-MM-DD"] == 1
    fiserv = pl.DataFrame([
        ("US:FISV@2021-01-04", "FISV", None, date(2023, 6, 6), None, None, []),
        ("US:FISV@2021-01-04", "FI", date(2023, 6, 7), date(2025, 11, 10), None, None, ["a_doubt_nobody_explained"]),
        ("US:FISV@2021-01-04", "FISV", date(2025, 11, 11), None, None, None, [FIRST_DAY_RESTS_ON_SILENCE]),
    ], schema=TICKER_HISTORY.columns, orient="row").lazy()
    assert count_problems(fiserv, TICKER_HISTORY) == {"rows": 3, "same security and first_day twice": 0, "empty value": 0, "last day before first day": 0, "doubt with no meaning stated": 1}

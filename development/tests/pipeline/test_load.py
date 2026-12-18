import hashlib
import math
import random
import re
import struct
from datetime import date, datetime, timedelta, timezone

import polars as pl
import pyarrow.parquet as pq
import pytest

from pipeline.load.build_record import file_identifiers, fingerprint_of_a_file, fingerprint_of_rows, raw_files_read, remove_the_files_not_written
from pipeline.load.legend import legend_of_the_tables, what_a_table_lacks_for_the_legend
from pipeline.load.table_files import write_a_file, write_the_pieces
from pipeline.shared.file_tables import FILE_IDENTIFIERS, LEGEND, RAW_FILES_READ
from pipeline.shared.market.bar_tables import DAILY_BARS, MINUTE_BARS
from pipeline.shared.market.left_out_tables import BARS_1MIN_LEFT_OUT, SPLITS_LEFT_OUT
from pipeline.shared.market.security_tables import SECURITIES
from pipeline.shared.table import MOMENT, RANGE, Table, TimesOfValues
from pipeline.validate.problems import count_problems

TABLES = {"securities": SECURITIES, "bars_1min": MINUTE_BARS, "bars_1day": DAILY_BARS}
PERIOD_OF_EACH_FILE = {"bars_1min": "month", "bars_1day": "year"}


def minute_bars(security_and_start):
    rows = [(security, start, 10.0, 10.5, 9.5, 10.0, 100.0, 1, "alpaca", ["sources_differ"]) for security, start in security_and_start]
    return pl.DataFrame(rows, schema=MINUTE_BARS.columns, orient="row")


def write_that_stops_halfway(table, where, **options):
    where.write_bytes(b"half a file")
    raise OSError("the disk is full")


def daily_bars(security_and_day):
    rows = []
    for security, day in security_and_day:
        opens = datetime(day.year, day.month, day.day, 14, 30, tzinfo=timezone.utc)
        closes = opens + timedelta(hours=6, minutes=30)
        rows.append({
            "security": security, "day": day, "start": opens, "end": closes, "open": 10.0, "high": 10.5, "low": 9.5, "close": 10.0, "volume": 1000.0,
            "open_known_at": opens + timedelta(minutes=1), "close_known_at": closes + timedelta(minutes=5),
            **{f"{value}_source": "massive" for value in ("open", "high", "low", "close", "volume")}, "doubts": [],
        })
    return pl.DataFrame(rows, schema=DAILY_BARS.columns)


def test_a_file_holds_its_rows_sorted_by_the_key_and_takes_the_old_file_s_place_whole(tmp_path, monkeypatch):
    first_minute = datetime(2024, 2, 5, 14, 30, tzinfo=timezone.utc)
    in_no_order = [(f"US:S{share}@2021-01-04", first_minute + timedelta(minutes=minute)) for share in range(3) for minute in range(100)]
    random.Random(1).shuffle(in_no_order)
    rows = minute_bars(in_no_order)
    path = tmp_path / "bars_1min" / "month=2024-02.parquet"
    assert write_a_file(rows, MINUTE_BARS, path) == (path, 300)
    assert pl.read_parquet(path).equals(rows.sort("security", "start"))

    fewer = minute_bars(in_no_order[:10])
    write_a_file(fewer, MINUTE_BARS, path)
    assert pl.read_parquet(path).equals(fewer.sort("security", "start"))
    assert [file.name for file in path.parent.iterdir()] == ["month=2024-02.parquet"]
    with pytest.raises(ValueError, match="the rows are not the table minute bars"):
        write_a_file(fewer.drop("doubts"), MINUTE_BARS, path)
    with pytest.raises(ValueError, match="the rows are not the table minute bars"):
        write_a_file(fewer.with_columns(pl.col("trades").cast(pl.Float64)), MINUTE_BARS, path)
    monkeypatch.setattr(pq, "write_table", write_that_stops_halfway)
    with pytest.raises(OSError, match="the disk is full"):
        write_a_file(rows, MINUTE_BARS, path)
    monkeypatch.undo()
    assert pl.read_parquet(path).equals(fewer.sort("security", "start"))


def pieces_that_note_the_files_already_written(folder, pieces, files_before_each_piece):
    for name, first_day, rows in pieces:
        files_before_each_piece.append((name, first_day, sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*.parquet"))))
        yield name, first_day, rows


def test_a_table_s_pieces_go_to_a_file_of_their_month_or_their_year_and_any_other_table_to_one_file(tmp_path):
    december, january, february = date(2023, 12, 1), date(2024, 1, 1), date(2024, 2, 1)
    first, second = "US:A@2021-01-04", "US:B@2021-01-04"
    pieces = [("securities", None, pl.DataFrame({"security": [second, first], "security_kind": ["CS", "CS"], "currency": ["USD", "USD"], "doubts": [[], []]}, schema=SECURITIES.columns))]
    for month in (december, january, february):
        minute = datetime(month.year, month.month, 4, 15, 0, tzinfo=timezone.utc)
        pieces.append(("bars_1min", month, minute_bars([(second, minute), (first, minute)])))
        pieces.append(("bars_1day", month, daily_bars([(first, month + timedelta(days=3)), (second, month + timedelta(days=3))])))
    files_before_each_piece = []
    written = write_the_pieces(pieces_that_note_the_files_already_written(tmp_path, pieces, files_before_each_piece), tmp_path, TABLES, PERIOD_OF_EACH_FILE)
    assert [(path.relative_to(tmp_path).as_posix(), rows) for path, rows in written] == [
        ("securities.parquet", 2), ("bars_1min/month=2023-12.parquet", 2), ("bars_1min/month=2024-01.parquet", 2), ("bars_1day/year=2023.parquet", 2),
        ("bars_1min/month=2024-02.parquet", 2), ("bars_1day/year=2024.parquet", 4),
    ]
    files_when_february_is_asked_for = files_before_each_piece[5][2]
    month_is_written_before_the_next_piece_and_a_year_once_the_next_year_begins = [
        "bars_1day/year=2023.parquet", "bars_1min/month=2023-12.parquet", "bars_1min/month=2024-01.parquet", "securities.parquet",
    ]
    assert files_before_each_piece[5][:2] == ("bars_1min", february) and files_when_february_is_asked_for == month_is_written_before_the_next_piece_and_a_year_once_the_next_year_begins
    months_of_a_year_sorted_together = [(first, date(2024, 1, 4)), (first, date(2024, 2, 4)), (second, date(2024, 1, 4)), (second, date(2024, 2, 4))]
    assert pl.read_parquet(tmp_path / "bars_1day" / "year=2024.parquet").select("security", "day").rows() == months_of_a_year_sorted_together
    assert pl.read_parquet(tmp_path / "securities.parquet")["security"].to_list() == [first, second]


def test_the_files_a_build_did_not_write_are_removed_and_the_raw_files_read_are_named_from_the_raw_folder(tmp_path):
    folder = tmp_path / "refined" / "sp500"
    (folder / "bars_1min").mkdir(parents=True)
    (folder / "old_table").mkdir()
    for name in ("securities.parquet", "file_identifiers.parquet", "bars_1min/month=2024-02.parquet", "bars_1min/month=2019-01.parquet", "old_table/year=2020.parquet"):
        (folder / name).write_bytes(name.encode())
    written = [(folder / "securities.parquet", 3), (folder / "bars_1min" / "month=2024-02.parquet", 10)]
    removed = remove_the_files_not_written(folder, written, leaving_out={"file_identifiers.parquet"})
    assert removed == ["bars_1min/month=2019-01.parquet", "old_table/year=2020.parquet"]
    assert sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*")) == ["bars_1min", "bars_1min/month=2024-02.parquet", "file_identifiers.parquet", "securities.parquet"]

    fingerprints = {"securities.parquet": "f1", "bars_1min/month=2024-02.parquet": "f2"}
    built_at = datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc)
    identifiers = file_identifiers(folder, written, fingerprints, "refined/sp500", built_at)
    assert identifiers.schema == FILE_IDENTIFIERS.columns
    assert identifiers.select("dataset", "file", "table", "rows", "size", "fingerprint_of_rows").rows() == [
        ("refined/sp500", "securities.parquet", "securities", 3, len(b"securities.parquet"), "f1"),
        ("refined/sp500", "bars_1min/month=2024-02.parquet", "bars_1min", 10, len(b"bars_1min/month=2024-02.parquet"), "f2"),
    ]

    raw = tmp_path / "raw"
    (raw / "alpaca" / "bars_1min" / "month=2024-02").mkdir(parents=True)
    (raw / "alpaca" / "bars_1min" / "month=2024-02" / "part-0000.parquet").write_bytes(b"minutes")
    (raw / "sp500_membership.csv").write_bytes(b"stays")
    read = raw_files_read(raw, {raw / "sp500_membership.csv", raw / "alpaca" / "bars_1min" / "month=2024-02" / "part-0000.parquet"})
    assert read.schema == RAW_FILES_READ.columns
    assert read.rows() == [("alpaca/bars_1min/month=2024-02/part-0000.parquet", 7, hashlib.sha256(b"minutes").hexdigest()), ("sp500_membership.csv", 5, hashlib.sha256(b"stays").hexdigest())]


TABLE_OF_TRADES = Table(
    name="trades", columns={"security": pl.String, "at": pl.Datetime("ns", "UTC"), "price": pl.Float64, "doubts": pl.List(pl.String)}, key=("security", "at"),
    doubts={"late_report": "Reported after the minute it happened in."},
    meaning="One trade.", column_meanings={"security": "The security.", "at": "When it traded.", "price": "Its price.", "doubts": "Its doubts."},
    times=(TimesOfValues(("price",), MOMENT, "at", "at the end of the minute of at, by rule"),),
)


def test_the_legend_says_what_each_table_s_rows_columns_doubts_and_times_are_and_a_table_that_cannot_say_it_is_named():
    legend = legend_of_the_tables({"trades": TABLE_OF_TRADES, "legend": LEGEND})
    assert legend.schema == LEGEND.columns
    assert legend.filter(pl.col("table") == "trades").rows() == [
        ("trades", "table", "trades", "One trade."),
        ("trades", "column", "security", "The security."), ("trades", "column", "at", "When it traded."), ("trades", "column", "price", "Its price."),
        ("trades", "column", "doubts", "Its doubts."),
        ("trades", "doubt", "late_report", "Reported after the minute it happened in."),
        ("trades", "times", "price", "A moment: at. Known: at the end of the minute of at, by rule."),
    ]
    assert legend.filter(pl.col("table") == "legend").height == 1 + len(LEGEND.columns)
    assert what_a_table_lacks_for_the_legend(TABLE_OF_TRADES) == []
    saying_nothing = Table(name="bars", columns={"close": pl.Float64, "volume": pl.Float64}, key=("close",), doubts={"odd": ""}, column_meanings={"close": "The close.", "vwap": "An average."},
                           times=(TimesOfValues(("close", "open"), RANGE, "the day", "at its end"),))
    assert what_a_table_lacks_for_the_legend(saying_nothing) == [
        "what one row is", "the meaning of the column volume", "a meaning of vwap, which is no column", "the meaning of the doubt odd", "a time of open, which is no column",
    ]


def test_a_row_left_out_must_give_a_reason_its_table_explains_and_the_same_record_from_two_sources_is_no_problem():
    row = ("US:KEEP@2024-02-01", datetime(2024, 2, 5, 15, 2, tzinfo=timezone.utc), 50.0, 50.0, 50.0, 50.0, 200.0, None, "hugging_face")
    rows = pl.DataFrame([(*row, "backed_by_no_other_dataset"), (*row, "no_session_that_day"), (*row, "it_looked_odd")], schema=BARS_1MIN_LEFT_OUT.columns, orient="row")
    assert count_problems(rows.lazy(), BARS_1MIN_LEFT_OUT)["reason with no meaning stated"] == 1
    rows = pl.DataFrame([("US:KEEP@2024-02-01", date(2024, 2, 6), 1.25, source, "on_the_ex_date_of_a_spin_off") for source in ("alpaca", "tiingo")], schema=SPLITS_LEFT_OUT.columns, orient="row")
    assert {problem: count for problem, count in count_problems(rows.lazy(), SPLITS_LEFT_OUT).items() if problem != "rows"} == {
        "same security and ex_date and new_shares_per_old_share and source and reason twice": 0, "empty value": 0, "reason with no meaning stated": 0,
    }


def in_4_bytes(*numbers):
    return b"".join(number.to_bytes(4, "little") for number in numbers)


# Two daily bars. The first: security A, close 10.5, doubts x and yz. The second states no security and no close, and
# has no doubt: its security and its close are empty values, its doubts a list of none. Each piece below is first one
# byte a value, 1 where it is empty. 10.5 is 1.3125 times 8, which a number of 64 bits holds as 0x4025000000000000,
# written from its last byte to its first.
def test_the_fingerprint_of_rows_is_the_sha_256_of_the_columns_names_and_kinds_the_number_of_rows_and_each_column_s_values():
    table = pl.DataFrame({"security": ["A", None], "close": [10.5, None], "doubts": [["x", "yz"], []]}, schema={"security": pl.String, "close": pl.Float64, "doubts": pl.List(pl.String)})
    three_columns, two_rows = (3).to_bytes(8, "little"), (2).to_bytes(8, "little")
    none_of_three_empty, none_of_two_empty, the_second_empty = bytes([0, 0, 0]), bytes([0, 0]), bytes([0, 1])
    names = none_of_three_empty + in_4_bytes(8, 5, 6) + b"securityclosedoubts"
    kinds = none_of_three_empty + in_4_bytes(4, 15, 12) + b"textnumber, 64 bitslist of text"
    security = the_second_empty + in_4_bytes(1, 0) + b"A"
    close = the_second_empty + bytes.fromhex("0000000000002540") + bytes(8)
    both_doubts_of_the_first_bar = none_of_two_empty + in_4_bytes(1, 2) + b"xyz"
    doubts = none_of_two_empty + in_4_bytes(2, 0) + both_doubts_of_the_first_bar
    by_hand = hashlib.sha256(three_columns + names + kinds + two_rows + security + close + doubts).hexdigest()
    assert fingerprint_of_rows(table) == by_hand


# 3 January 1970 is day 2, in 4 bytes. One second after 1970 began is 1,000,000,000 nanoseconds, and five millionths of
# a second 5 microseconds, each in 8 bytes. True is 1, in one byte. The second row is empty throughout: nought.
def test_a_day_a_moment_a_length_of_time_a_whole_number_and_true_or_false_go_in_as_their_own_numbers():
    table = pl.DataFrame(
        {"day": [date(1970, 1, 3), None], "at": [datetime(1970, 1, 1, 0, 0, 1, tzinfo=timezone.utc), None], "for": [timedelta(microseconds=5), None], "trades": [-2, None], "open": [True, None]},
        schema={"day": pl.Date, "at": pl.Datetime("ns", "UTC"), "for": pl.Duration("us"), "trades": pl.Int64, "open": pl.Boolean},
    )
    none_of_five_empty, the_second_empty = bytes(5), bytes([0, 1])
    names = none_of_five_empty + in_4_bytes(3, 2, 3, 6, 4) + b"dayatfortradesopen"
    kinds = none_of_five_empty + in_4_bytes(3, 15, 18, 21, 13) + b"daymoment, ns, UTClength of time, uswhole number, 64 bitstrue or false"
    day = the_second_empty + (2).to_bytes(4, "little") + bytes(4)
    at = the_second_empty + (1_000_000_000).to_bytes(8, "little") + bytes(8)
    for_how_long = the_second_empty + (5).to_bytes(8, "little") + bytes(8)
    trades = the_second_empty + (-2).to_bytes(8, "little", signed=True) + bytes(8)
    whether_open = the_second_empty + bytes([1, 0])
    by_hand = hashlib.sha256((5).to_bytes(8, "little") + names + kinds + (2).to_bytes(8, "little") + day + at + for_how_long + trades + whether_open).hexdigest()
    assert fingerprint_of_rows(table) == by_hand
    in_no_zone = table.with_columns(pl.col("at").dt.replace_time_zone(None))
    kinds_in_no_zone = none_of_five_empty + in_4_bytes(3, 19, 18, 21, 13) + b"daymoment, ns, no zonelength of time, uswhole number, 64 bitstrue or false"
    assert fingerprint_of_rows(in_no_zone) == hashlib.sha256((5).to_bytes(8, "little") + names + kinds_in_no_zone + (2).to_bytes(8, "little") + day + at + for_how_long + trades + whether_open).hexdigest()


# The doubts of three bars: x and a doubt left empty; no list at all, an empty value; a list of none. Only the first
# gives elements: two, the second of them empty.
def test_a_list_goes_in_as_its_count_of_elements_then_the_elements_and_neither_an_empty_list_nor_a_list_of_none_gives_one():
    table = pl.DataFrame({"doubts": [["x", None], None, []]}, schema={"doubts": pl.List(pl.String)})
    one_column, three_rows, not_empty = (1).to_bytes(8, "little"), (3).to_bytes(8, "little"), bytes(1)
    name, kind = not_empty + in_4_bytes(6) + b"doubts", not_empty + in_4_bytes(12) + b"list of text"
    two_elements_the_second_empty = bytes([0, 1]) + in_4_bytes(1, 0) + b"x"
    doubts = bytes([0, 1, 0]) + in_4_bytes(2, 0, 0) + two_elements_the_second_empty
    assert fingerprint_of_rows(table) == hashlib.sha256(one_column + name + kind + three_rows + doubts).hexdigest()


# "né" is two letters and three bytes: n, then é as the two bytes c3 a9.
def test_a_text_s_length_is_counted_in_bytes():
    table = pl.DataFrame({"name": ["né"]})
    one, not_empty = (1).to_bytes(8, "little"), bytes(1)
    name, kind = not_empty + in_4_bytes(4) + b"name", not_empty + in_4_bytes(4) + b"text"
    assert fingerprint_of_rows(table) == hashlib.sha256(one + name + kind + one + not_empty + in_4_bytes(3) + bytes.fromhex("6ec3a9")).hexdigest()


NUMBERS_OF_EVERY_SIZE = (
    (pl.Int8, "<b", -3, "whole number, 8 bits"), (pl.Int16, "<h", -300, "whole number, 16 bits"), (pl.Int32, "<i", -70_000, "whole number, 32 bits"),
    (pl.Int64, "<q", -5_000_000_000, "whole number, 64 bits"), (pl.UInt8, "<B", 200, "whole number of nought or more, 8 bits"),
    (pl.UInt16, "<H", 60_000, "whole number of nought or more, 16 bits"), (pl.UInt32, "<I", 4_000_000_000, "whole number of nought or more, 32 bits"),
    (pl.UInt64, "<Q", 10_000_000_000_000_000_000, "whole number of nought or more, 64 bits"), (pl.Float32, "<f", 0.5, "number, 32 bits"), (pl.Float64, "<d", 0.1, "number, 64 bits"),
)


def test_a_number_of_any_size_goes_in_as_its_own_bytes_from_the_last_to_the_first():
    for kind, layout, number, word in NUMBERS_OF_EVERY_SIZE:
        table = pl.DataFrame({"n": [number]}, schema={"n": kind})
        one, not_empty = (1).to_bytes(8, "little"), bytes(1)
        name, its_kind = not_empty + in_4_bytes(1) + b"n", not_empty + in_4_bytes(len(word)) + word.encode()
        assert fingerprint_of_rows(table) == hashlib.sha256(one + name + its_kind + one + not_empty + struct.pack(layout, number)).hexdigest(), word


NINE, TEN = datetime(2024, 2, 5, 9, 0, tzinfo=timezone.utc), datetime(2024, 2, 5, 10, 0, tzinfo=timezone.utc)
THREE_TRADES = (("AB", NINE, 10.0, ["late_report", "odd"]), ("C", TEN, 10.5, []), ("D", NINE, None, None))


def trades_of(rows):
    return pl.DataFrame(list(rows), schema=TABLE_OF_TRADES.columns, orient="row")


def test_the_same_rows_written_four_ways_give_four_fingerprints_of_the_file_and_one_fingerprint_of_rows(tmp_path):
    trades = trades_of(THREE_TRADES)
    as_the_set_writes_it, again_by_polars, packed_another_way, by_another_library = [tmp_path / f"{name}.parquet" for name in ("set", "polars", "snappy", "pyarrow")]
    write_a_file(trades.reverse(), TABLE_OF_TRADES, as_the_set_writes_it)
    trades.write_parquet(again_by_polars)
    trades.write_parquet(packed_another_way, compression="snappy")
    pq.write_table(trades.to_arrow(), by_another_library)
    four_ways = (as_the_set_writes_it, again_by_polars, packed_another_way, by_another_library)
    assert len({fingerprint_of_a_file(path) for path in four_ways}) == 4
    assert [fingerprint_of_rows(pl.read_parquet(path)) for path in four_ways] == [fingerprint_of_rows(trades)] * 4


def test_each_change_to_the_rows_gives_another_fingerprint():
    first, second, third = THREE_TRADES
    trades = trades_of(THREE_TRADES)
    changed = {
        "a number changed in its last digit": trades_of((("AB", NINE, math.nextafter(10.0, 11.0), ["late_report", "odd"]), second, third)),
        "a number made empty": trades_of((first, ("C", TEN, None, []), third)),
        "an empty number made nought": trades_of((first, second, ("D", NINE, 0.0, None))),
        "a text changed by a letter": trades_of((first, ("c", TEN, 10.5, []), third)),
        "a letter moved from a text to the next": trades_of((("A", NINE, 10.0, ["late_report", "odd"]), ("BC", TEN, 10.5, []), third)),
        "a text made empty": trades_of((first, second, (None, NINE, None, None))),
        "a text of no letters, not empty": trades_of((first, second, ("", NINE, None, None))),
        "a doubt moved from a row to the next": trades_of((("AB", NINE, 10.0, ["late_report"]), ("C", TEN, 10.5, ["odd"]), third)),
        "a list of no doubts made empty": trades_of((first, ("C", TEN, 10.5, None), third)),
        "empty doubts made a list of none": trades_of((first, second, ("D", NINE, None, []))),
        "a doubt made empty": trades_of((("AB", NINE, 10.0, ["late_report", None]), second, third)),
        "a moment a millionth of a second later": trades_of((first, ("C", TEN + timedelta(microseconds=1), 10.5, []), third)),
        "two rows swapped": trades_of((second, first, third)),
        "the last row left out": trades_of((first, second)),
        "a column renamed": trades.rename({"price": "close"}),
        "two columns swapped": trades.select("security", "price", "at", "doubts"),
        "moments counted in microseconds": trades.with_columns(pl.col("at").dt.cast_time_unit("us")),
        "prices in 32 bits": trades.with_columns(pl.col("price").cast(pl.Float32)),
    }
    fingerprints = {said: fingerprint_of_rows(other) for said, other in changed.items()}
    assert fingerprint_of_rows(trades) not in fingerprints.values()
    assert len(set(fingerprints.values())) == len(changed), fingerprints
    assert fingerprint_of_rows(trades_of(THREE_TRADES)) == fingerprint_of_rows(trades)


def test_a_column_of_a_kind_the_fingerprint_has_no_word_for_is_refused_by_name():
    one_of_a_few_names = pl.DataFrame({"security": ["A"], "source": ["alpaca"]}).with_columns(pl.col("source").cast(pl.Categorical))
    with pytest.raises(ValueError, match=re.escape("a fingerprint of rows takes in texts, numbers, true or false, days, moments, lengths of time and lists of them, not source (Categorical")):
        fingerprint_of_rows(one_of_a_few_names)
    fills_with_their_parts = pl.DataFrame({"security": ["A"], "fills": [[{"price": 10.0}]], "at": [{"day": 1}]})
    with pytest.raises(ValueError, match=r"not fills \(List\(Struct.*\), at \(Struct"):
        fingerprint_of_rows(fills_with_their_parts)

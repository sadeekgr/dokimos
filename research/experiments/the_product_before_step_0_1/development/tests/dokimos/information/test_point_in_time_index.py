import ctypes
from ctypes import wintypes
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from dokimos import _core
from dokimos.data.declarations import dataset_declared_in
from dokimos.information.context import ServedDataset
from dokimos.information.working_copy import WorkingCopy

DATA = Path(__file__).resolve().parents[4] / "archive" / "data"
REFINED_SET = DATA / "refined" / "sp500"
ONE_MINUTE = 60_000_000_000
MOMENT = pl.Datetime("ns", "UTC")
A, B, C = "US:A@2021-01-04", "US:B@2021-01-04", "US:C@2021-01-04"
DISNEY = "US:DIS@2021-01-04"


def test_the_rows_known_by_a_moment_are_the_rows_a_plain_polars_query_counts_on_real_known_times():
    year = REFINED_SET / "bars_1day" / "year=2021.parquet"
    if not year.exists():
        pytest.skip(f"the refined set is not on this machine: {year}")
    disney = pl.read_parquet(year).filter(pl.col("security") == DISNEY).sort("day")
    known_at = pl.col("close_known_at").dt.epoch("ns")
    known_times = disney.select(known_at)["close_known_at"].to_list()
    close_of_10_march = disney.filter(pl.col("day") == pl.date(2021, 3, 10)).select(known_at).item()
    moments = [known_times[0] - 1, known_times[0], close_of_10_march - ONE_MINUTE, close_of_10_march - 1, close_of_10_march, close_of_10_march + 1, known_times[-1], known_times[-1] + 1]
    counted_by_polars = [disney.filter(known_at <= moment).height for moment in moments]
    assert [_core.rows_known_by(known_times, moment) for moment in moments] == counted_by_polars
    assert counted_by_polars == [0, 1, 45, 45, 46, 46, 252, 252]
    assert _core.rows_known_by([], close_of_10_march) == 0
    assert _core.rows_known_by([5, 5, 5], 5) == 3


def in_new_york(*moment):
    return datetime(*moment, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)


def nanoseconds(moment):
    return pl.Series([moment], dtype=MOMENT).dt.epoch("ns").item()


def written_as_a_working_copy_writes(rows, arrow_file, **options):
    rows.write_ipc(arrow_file, compression="uncompressed", compat_level=pl.CompatLevel.oldest(), **{"record_batch_size": rows.height, **options})
    return arrow_file


def rows_of_three_securities(names):
    nine_thirty = in_new_york(2021, 11, 24, 9, 30)
    rows = [
        (A, nine_thirty, date(2021, 11, 24), 10.25, 5), (A, in_new_york(2021, 11, 24, 9, 31), date(2021, 11, 24), 10.5, None), (A, in_new_york(2021, 11, 24, 9, 31), date(2021, 11, 24), 10.75, 6),
        (A, in_new_york(2021, 11, 26, 12, 59), date(2021, 11, 26), 11.0, 7), (C, nine_thirty, date(2021, 11, 24), 30.0, 1), (C, in_new_york(2021, 11, 24, 16, 4), date(2021, 11, 24), 31.0, 2),
    ]
    return pl.DataFrame(rows, schema={"security": pl.Enum(names), "start": MOMENT, "day": pl.Date, "close": pl.Float64, "trades": pl.Int64}, orient="row")


def stretches_counted_by_polars(rows, codes, latest):
    code, known = pl.col("security").to_physical(), pl.col("start").dt.epoch("ns") <= latest
    counted = []
    for asked in codes:
        first = rows.filter(code < asked).height
        counted.append((first, first + rows.filter((code == asked) & known).height))
    return counted


def test_a_mapped_file_hands_over_each_column_as_it_is_written_and_the_codes_of_its_names(tmp_path):
    rows = rows_of_three_securities([A, B, C])
    mapped = _core.MappedFile(written_as_a_working_copy_writes(rows, tmp_path / "rows.arrow"))
    assert mapped.number_of_rows() == 6
    for name in ("start", "day", "close", "trades"):
        handed_over = pl.Series(name, mapped.column(name))
        assert handed_over.dtype == rows.schema[name] and handed_over.equals(rows[name]) and handed_over.n_chunks() == 1
        assert pl.Series(mapped.column(name)).name == name
    codes = pl.Series(mapped.codes("security"))
    assert codes.dtype == pl.UInt8 and codes.to_list() == [0, 0, 0, 0, 2, 2] and codes.name == "security" and codes.null_count() == 0
    assert pl.Series("security", mapped.column("security")).cast(pl.String).to_list() == [A, A, A, A, C, C]
    with pytest.raises(ValueError, match="close does not hold names as codes"):
        mapped.codes("close")
    with pytest.raises(Exception, match="no_such_column"):
        mapped.column("no_such_column")


def test_the_known_rows_of_each_security_are_the_rows_a_plain_polars_query_counts(tmp_path):
    rows = rows_of_three_securities([A, B, C])
    mapped = _core.MappedFile(written_as_a_working_copy_writes(rows, tmp_path / "rows.arrow"))
    with_no_row, named_by_no_code_of_the_file, too_large_for_a_code_of_one_byte = 1, 3, 300
    codes = [2, 0, with_no_row, named_by_no_code_of_the_file]
    first_minute, second, last = nanoseconds(in_new_york(2021, 11, 24, 9, 30)), nanoseconds(in_new_york(2021, 11, 24, 9, 31)), nanoseconds(in_new_york(2021, 11, 26, 12, 59))
    for latest in (first_minute - 1, first_minute, second - 1, second, second + 1, last - 1, last, last + ONE_MINUTE):
        assert mapped.rows_known("security", codes, "start", latest) == stretches_counted_by_polars(rows, codes, latest)
    at_the_second_minute = mapped.rows_known("security", [*codes, too_large_for_a_code_of_one_byte], "start", second)
    minute_held_twice_is_known_twice = (0, 3)
    assert at_the_second_minute == [(4, 5), minute_held_twice_is_known_twice, (4, 4), (6, 6), (6, 6)]
    assert mapped.rows_known("security", [], "start", last) == []
    with pytest.raises(ValueError, match="close holds Float64, not moments to the nanosecond"):
        mapped.rows_known("security", codes, "close", last)
    with pytest.raises(ValueError, match="start holds .*, not names as codes"):
        mapped.rows_known("start", codes, "start", last)


def test_the_codes_of_a_set_of_many_securities_take_two_bytes_and_are_searched_the_same(tmp_path):
    names = [f"US:S{place:03}@2021-01-04" for place in range(300)]
    held = [names[7], names[7], names[255], names[256], names[256], names[299]]
    minutes = [in_new_york(2021, 11, 24, 9, 30 + minute) for minute in (0, 1, 0, 0, 5, 0)]
    rows = pl.DataFrame({"security": held, "start": minutes}, schema={"security": pl.Enum(names), "start": MOMENT})
    mapped = _core.MappedFile(written_as_a_working_copy_writes(rows, tmp_path / "rows.arrow"))
    assert pl.Series("security", mapped.codes("security")).dtype == pl.UInt16
    codes = [256, 7, 255, 299, 8, 70_000]
    for latest in (nanoseconds(minutes[0]) - 1, nanoseconds(minutes[0]), nanoseconds(minutes[1]), nanoseconds(minutes[4])):
        assert mapped.rows_known("security", codes, "start", latest) == stretches_counted_by_polars(rows, codes, latest)
    assert mapped.rows_known("security", codes, "start", nanoseconds(minutes[1])) == [(3, 4), (0, 2), (2, 3), (5, 6), (2, 2), (6, 6)]


def test_a_file_of_no_rows_is_mapped_and_a_file_that_is_no_copy_s_is_refused_by_its_name(tmp_path):
    rows = rows_of_three_securities([A, B, C])
    of_no_rows = _core.MappedFile(written_as_a_working_copy_writes(rows.head(0), tmp_path / "no_rows.arrow"))
    assert of_no_rows.number_of_rows() == 0 and of_no_rows.rows_known("security", [0, 2], "start", 0) == [(0, 0), (0, 0)]
    assert pl.Series("close", of_no_rows.column("close")).to_list() == [] and pl.Series("security", of_no_rows.codes("security")).to_list() == []
    in_two_batches = written_as_a_working_copy_writes(rows, tmp_path / "two_batches.arrow", record_batch_size=3)
    with pytest.raises(OSError, match=r"two_batches\.arrow: .*2 batches of rows, where a working copy's file holds one"):
        _core.MappedFile(in_two_batches)
    rows.write_parquet(tmp_path / "rows.parquet")
    with pytest.raises(OSError, match=r"rows\.parquet: .*footer"):
        _core.MappedFile(tmp_path / "rows.parquet")
    (tmp_path / "short.arrow").write_bytes(b"ARROW1")
    with pytest.raises(OSError, match=r"short\.arrow: .*too short to be an Arrow file"):
        _core.MappedFile(tmp_path / "short.arrow")
    whole = written_as_a_working_copy_writes(rows, tmp_path / "whole.arrow").read_bytes()
    footer_and_what_follows_it = int.from_bytes(whole[-10:-6], "little") + 10
    (tmp_path / "with_its_rows_cut_out.arrow").write_bytes(whole[:8] + whole[-footer_and_what_follows_it:])
    with pytest.raises(OSError, match=r"with_its_rows_cut_out\.arrow: .*a block of the file ends beyond the file's end"):
        _core.MappedFile(tmp_path / "with_its_rows_cut_out.arrow")
    with pytest.raises(OSError, match=r"not_there\.arrow"):
        _core.MappedFile(tmp_path / "not_there.arrow")


class RegionOfMemory(ctypes.Structure):
    _fields_ = [
        ("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p), ("AllocationProtect", wintypes.DWORD), ("PartitionId", wintypes.WORD),
        ("RegionSize", ctypes.c_size_t), ("State", wintypes.DWORD), ("Protect", wintypes.DWORD), ("Type", wintypes.DWORD),
    ]


PROGRAM_S_OWN_MEMORY, MAPPED_FILE = 0x20000, 0x40000
KERNEL32, PSAPI = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
KERNEL32.VirtualQuery.argtypes = [ctypes.c_void_p, ctypes.POINTER(RegionOfMemory), ctypes.c_size_t]
KERNEL32.VirtualQuery.restype = ctypes.c_size_t
KERNEL32.GetCurrentProcess.restype = wintypes.HANDLE
PSAPI.GetMappedFileNameW.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.LPWSTR, wintypes.DWORD]


# What Windows itself says of the memory a column's values lie in: its kind, and the file it is mapped from.
def where_the_values_lie(column):
    address = column.to_arrow().buffers()[1].address
    region = RegionOfMemory()
    assert KERNEL32.VirtualQuery(address, ctypes.byref(region), ctypes.sizeof(region)) > 0
    file_name = ctypes.create_unicode_buffer(1024)
    PSAPI.GetMappedFileNameW(KERNEL32.GetCurrentProcess(), address, file_name, 1024)
    return region.Type, file_name.value.rsplit("\\", 1)[-1]


def test_a_column_handed_over_is_the_file_s_own_bytes_and_still_reads_after_the_file_and_its_folder_are_deleted(tmp_path):
    rows = rows_of_three_securities([A, B, C])
    (tmp_path / "of_a_run").mkdir()
    arrow_file = written_as_a_working_copy_writes(rows, tmp_path / "of_a_run" / "rows.arrow")
    mapped = _core.MappedFile(arrow_file)
    closes, moments, codes = pl.Series("close", mapped.column("close")), pl.Series("start", mapped.column("start")), pl.Series("security", mapped.codes("security"))
    for handed_over in (closes, moments, codes):
        assert where_the_values_lie(handed_over) == (MAPPED_FILE, "rows.arrow")
    assert where_the_values_lie(closes.slice(2, 3)) == (MAPPED_FILE, "rows.arrow")
    assert where_the_values_lie(rows["close"]) == (PROGRAM_S_OWN_MEMORY, "") and where_the_values_lie(closes + 1.0) == (PROGRAM_S_OWN_MEMORY, "")
    del mapped, moments, codes, handed_over
    arrow_file.unlink()
    arrow_file.parent.rmdir()
    assert not arrow_file.parent.exists()
    system_keeps_the_bytes_until_the_last_column_is_dropped = closes.to_list() == [10.25, 10.5, 10.75, 11.0, 30.0, 31.0] and where_the_values_lie(closes)[0] == MAPPED_FILE
    assert system_keeps_the_bytes_until_the_last_column_is_dropped


def test_on_a_real_month_the_known_rows_of_every_security_are_the_rows_a_plain_polars_query_counts():
    march = REFINED_SET / "bars_1min" / "month=2021-03.parquet"
    if not march.exists():
        pytest.skip(f"the refined set is not on this machine: {march}")
    names = pl.read_parquet(REFINED_SET / "securities.parquet")["security"]
    as_parquet = pl.read_parquet(march, columns=["security", "start", "close"])
    first_start, last_start = nanoseconds(as_parquet["start"].min()), nanoseconds(as_parquet["start"].max())
    four_past_four_on_10_march = nanoseconds(in_new_york(2021, 3, 10, 16, 4))
    moments = [first_start - 1, first_start, four_past_four_on_10_march - ONE_MINUTE - 1, four_past_four_on_10_march - ONE_MINUTE, four_past_four_on_10_march, last_start - 1, last_start]
    known_at_each_moment = [(pl.col("start").dt.epoch("ns") <= latest).sum().alias(f"known at {latest}") for latest in moments]
    counted = as_parquet.group_by("security").agg(pl.len().alias("rows"), *known_at_each_moment)
    of_every_security = pl.DataFrame({"security": names}).join(counted, on="security", how="left", maintain_order="left").fill_null(0)
    first_rows = (of_every_security["rows"].cum_sum() - of_every_security["rows"]).to_list()
    assert of_every_security["rows"].sum() == as_parquet.height and (of_every_security["rows"] == 0).sum() == 30
    with WorkingCopy(DATA) as working_copy:
        served_set = ServedDataset(dataset_declared_in(Path(__file__).resolve().parents[3] / "configs" / "datasets" / "sp500.json"), REFINED_SET, working_copy)
        mapped = served_set.file_of_the_copy(served_set.table_of_bars("1min"), march).mapped
        assert mapped.number_of_rows() == as_parquet.height
        for latest in moments:
            by_polars = [(first, first + known) for first, known in zip(first_rows, of_every_security[f"known at {latest}"].to_list())]
            assert mapped.rows_known("security", list(range(names.len())), "start", latest) == by_polars
        disney = names.to_list().index(DISNEY)
        closes = pl.Series("close", mapped.column("close"))
        assert closes.equals(as_parquet["close"]) and where_the_values_lie(closes) == (MAPPED_FILE, "month=2021-03.arrow")
        bar_of_16_03_is_the_newest_known_at_16_04 = mapped.rows_known("security", [disney], "start", four_past_four_on_10_march - ONE_MINUTE)[0][1] - 1
        assert closes[bar_of_16_03_is_the_newest_known_at_16_04] == 195.25 and closes[bar_of_16_03_is_the_newest_known_at_16_04 + 1] == 195.06
        del mapped, closes

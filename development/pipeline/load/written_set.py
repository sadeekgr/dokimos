from datetime import datetime, timezone
from pathlib import Path

import polars as pl

from pipeline.load.build_record import file_identifiers, fingerprint_of_rows, raw_files_read, remove_the_files_not_written
from pipeline.load.legend import legend_of_the_tables
from pipeline.load.table_files import write_a_file, write_the_pieces
from pipeline.shared.file_tables import FILE_IDENTIFIERS, LEGEND, RAW_FILES_READ

FILE_IDENTIFIERS_FILE = "file_identifiers.parquet"
RAW_FILES_READ_FILE = "raw_files_read.parquet"
LEGEND_FILE = "legend.parquet"
TABLES_WRITTEN_BESIDE_THE_PIECES = {"raw_files_read": RAW_FILES_READ, "file_identifiers": FILE_IDENTIFIERS, "legend": LEGEND}


# A set's recipe states tables and period_of_each_file, keeps raw and files_read, and hands out pieces_in_order().
class WrittenSet:
    # A set's folder is archive/data/<tier>/<set>/, and its name those two folders: refined/sp500.
    def write(self, folder):
        folder = Path(folder)
        dataset = f"{folder.parent.name}/{folder.name}"
        written = write_the_pieces(self.pieces_in_order(), folder, self.tables, self.period_of_each_file)
        written.append(write_a_file(raw_files_read(self.raw, self.files_read), RAW_FILES_READ, folder / RAW_FILES_READ_FILE))
        written.append(write_a_file(legend_of_the_tables(self.tables_of_the_legend()), LEGEND, folder / LEGEND_FILE))
        removed = remove_the_files_not_written(folder, written, leaving_out={FILE_IDENTIFIERS_FILE})
        fingerprints = {path.relative_to(folder).as_posix(): fingerprint_of_rows(pl.read_parquet(path)) for path, rows in written}
        built_at = datetime.now(timezone.utc)
        write_a_file(file_identifiers(folder, written, fingerprints, dataset, built_at), FILE_IDENTIFIERS, folder / FILE_IDENTIFIERS_FILE)
        print(f"written to {folder}: {len(written)} files, {sum(rows for path, rows in written)} rows, from {len(self.files_read)} raw files")
        print(f"removed: {removed}")
        return written

    def tables_of_the_legend(self):
        return {**self.tables, **TABLES_WRITTEN_BESIDE_THE_PIECES}

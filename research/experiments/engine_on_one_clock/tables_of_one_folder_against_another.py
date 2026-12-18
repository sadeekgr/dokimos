# Every Parquet file of one folder set against the file of the same name in another: the very same rows, in order.
import sys
from pathlib import Path

import polars as pl


def main():
    before, after = Path(sys.argv[1]), Path(sys.argv[2])
    for file in sorted(before.glob("*.parquet")):
        one, other = pl.read_parquet(file), pl.read_parquet(after / file.name)
        print(f"{file.name}: {one.height:,} rows before, {other.height:,} after; the very same: {one.equals(other, null_equal=True)}")
    print("files after only:", sorted(set(each.name for each in after.glob("*.parquet")) - set(each.name for each in before.glob("*.parquet"))))


main()

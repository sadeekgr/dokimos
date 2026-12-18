# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/which_price_an_order_gets/when_the_official_close_is_made.py
#
# Design B hands an order that comes inside a session's last bar, or inside a day on daily bars, the day's official
# close. Is that price surely made after the order? The official close is the price of the closing auction, where all
# who want to trade at the close meet as the session ends. Where no auction is held, an exchange may take the last
# trade of the day as its official close, which can be minutes or hours old.
# The set states when each official close became known (`close_known_at`): the end of the busiest minute in the 30
# minutes from the session's end whose range holds the official close, never a minute before the session's end. So
# where it is stated, a trade at the official close was made as the session ended or after. Where it is empty, no such
# minute was found, and the official close may be an old trade. Both are counted here, over the whole set.
import polars as pl

from orders_and_bars import SET


def main():
    sessions = pl.read_parquet(SET / "sessions.parquet").select("day", "session_end")
    daily = pl.concat([pl.read_parquet(file, columns=["security", "day", "close", "close_known_at"]) for file in sorted((SET / "bars_1day").glob("*.parquet"))])
    daily = daily.join(sessions, on="day").with_columns(after=(pl.col("close_known_at") - pl.col("session_end")).dt.total_seconds() / 60.0)
    stated = daily.filter(pl.col("close_known_at").is_not_null())
    print(f"Daily bars of the set: {len(daily):,}. With an official close whose known time is stated: {len(stated):,}; with none: {len(daily) - len(stated):,}.")
    print(f"   Known before the session's end: {stated.filter(pl.col('after') < 0).height:,}.")
    for low, high, name in ((0, 1, "within the session's last minute"), (1, 2, "a minute after the session's end"), (2, 6, "2 to 5 minutes after"), (6, 31, "6 to 30 minutes after")):
        count = stated.filter((pl.col("after") >= low) & (pl.col("after") < high)).height
        print(f"   Known {name}: {count:,} ({100 * count / len(stated):.3f}%)")
    print("The days with no stated known time:")
    for security, day, close in daily.filter(pl.col("close_known_at").is_null()).sort("day", "security").select("security", "day", "close").iter_rows():
        print(f"   {security} on {day}: official close {close}")


if __name__ == "__main__":
    main()

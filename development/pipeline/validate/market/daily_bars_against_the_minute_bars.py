import polars as pl

from pipeline.shared.market.bar_tables import CLOSE, CLOSE_KNOWN_AT, DAY, DAY_OF_THE_MINUTE, END, HIGH, LOW, OPEN, OPEN_KNOWN_AT, SECURITY, START, VOLUME

VALUE = "value"
PRICE = "price"
PLACE = "place"
DISTANCE = "distance"
INSIDE = "inside its minute"
OUTSIDE = "outside its minute"
NO_BAR_IN_ITS_MINUTE = "no bar in its minute"
NO_KNOWN_TIME = "no known time"
GAIN = "gain"
MINUTE_VOLUME = "minute_volume"
PART_OF_THE_DAILY_VOLUME = "part_of_the_daily_volume"


# A known time is the end of the minute the official price shows up in.
def official_prices_against_the_minute_of_their_known_time(daily_bars, minute_bars):
    bars = minute_bars.select(SECURITY, START, LOW, HIGH)
    prices = pl.concat([
        daily_bars.select(SECURITY, DAY, pl.lit(value).alias(VALUE), pl.col(value).alias(PRICE), pl.col(known_at).dt.offset_by("-1m").alias(START))
        for value, known_at in ((OPEN, OPEN_KNOWN_AT), (CLOSE, CLOSE_KNOWN_AT))
    ])
    prices = prices.join(bars, on=[SECURITY, START], how="left")
    distance = pl.when(pl.col(LOW).is_not_null()).then(pl.max_horizontal(pl.col(LOW) - pl.col(PRICE), pl.col(PRICE) - pl.col(HIGH), pl.lit(0.0)) / pl.col(PRICE))
    place = (
        pl.when(pl.col(START).is_null()).then(pl.lit(NO_KNOWN_TIME))
        .when(pl.col(LOW).is_null()).then(pl.lit(NO_BAR_IN_ITS_MINUTE))
        .when(distance == 0).then(pl.lit(INSIDE))
        .otherwise(pl.lit(OUTSIDE))
    )
    return prices.select(SECURITY, DAY, VALUE, PRICE, place.alias(PLACE), distance.alias(DISTANCE)).sort(SECURITY, DAY, VALUE)


# A trade is valued from the last price seen at the decision. Filled at the next minute's open it would hide a leak:
# the minute that holds the closing auction opens at the close.
def trades_toward_the_close(daily_bars, minute_bars, decision_time, minutes_held):
    decisions = daily_bars.select(SECURITY, DAY, CLOSE, decision_time.alias("decided_at")).drop_nulls("decided_at").sort("decided_at")
    bars = minute_bars.select(SECURITY, START, pl.col(CLOSE).alias("bar_close")).sort(START)
    seen = decisions.join_asof(
        bars.select(SECURITY, pl.col(START).alias("seen_at"), pl.col("bar_close").alias("entry")), left_on="decided_at", right_on="seen_at", by=SECURITY, strategy="backward",
        allow_exact_matches=False, check_sortedness=False,
    )
    seen = seen.with_columns(pl.col("decided_at").dt.offset_by(f"{minutes_held}m").alias("left_by")).sort("left_by")
    trades = seen.join_asof(
        bars.select(SECURITY, pl.col(START).alias("left_at"), pl.col("bar_close").alias("exit")), left_on="left_by", right_on="left_at", by=SECURITY, strategy="backward",
        allow_exact_matches=False, check_sortedness=False,
    ).filter(pl.col("left_at") >= pl.col("decided_at"))
    toward_the_close = pl.when(pl.col(CLOSE) > pl.col("entry")).then(1.0).when(pl.col(CLOSE) < pl.col("entry")).then(-1.0).otherwise(0.0)
    return trades.select(SECURITY, DAY, "entry", "exit", (toward_the_close * (pl.col("exit") / pl.col("entry") - 1)).alias(GAIN)).sort(SECURITY, DAY)


# The closing auction can show up after the session's close, so the minutes are counted to the end of the close's minute.
def minute_volume_against_daily_volume(daily_bars, minute_bars):
    days = daily_bars.select(SECURITY, DAY, START, pl.coalesce(CLOSE_KNOWN_AT, END).alias("counted_until"), VOLUME)
    bars = minute_bars.select(SECURITY, DAY_OF_THE_MINUTE.alias(DAY), pl.col(START).alias("minute"), pl.col(VOLUME).alias("volume_of_the_minute"))
    counted = days.join(bars, on=[SECURITY, DAY]).filter((pl.col("minute") >= pl.col(START)) & (pl.col("minute") < pl.col("counted_until")))
    volumes = counted.group_by(SECURITY, DAY).agg(pl.col("volume_of_the_minute").sum().alias(MINUTE_VOLUME))
    days = days.join(volumes, on=[SECURITY, DAY], how="left").with_columns(pl.col(MINUTE_VOLUME).fill_null(0.0))
    return days.select(SECURITY, DAY, MINUTE_VOLUME, VOLUME, (pl.col(MINUTE_VOLUME) / pl.col(VOLUME)).alias(PART_OF_THE_DAILY_VOLUME)).sort(SECURITY, DAY)

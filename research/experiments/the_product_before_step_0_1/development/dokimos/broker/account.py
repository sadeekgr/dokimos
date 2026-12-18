import polars as pl

from dokimos.core.moments import MOMENT
# The columns of the fills and of the orders not yet filled, as the core hands them over: what a fill or an order is in
# words ("market", "limit", "stop", "stop loss", "take profit"), and where in its bar a fill came ("open", "level",
# "close").
FILLS = {
    "moment": pl.Int64, "security": pl.UInt32, "units": pl.Float64, "price": pl.Float64, "decided_at": pl.Int64, "received_at": pl.Int64,
    "kind": pl.String, "fee": pl.Float64, "price_shown": pl.Float64, "number": pl.UInt64, "in_its_bar": pl.String,
}
ORDERS_NOT_YET_FILLED = {
    "number": pl.UInt64, "decided_at": pl.Int64, "security": pl.UInt32, "kind": pl.String, "price": pl.Float64, "money": pl.Float64, "units": pl.Float64, "sells_every_unit": pl.Boolean,
}


# A table of what the core hands back by number: a security by its place among the run's securities, and an order by
# its number, as the name the strategy gave it.
def as_named(rows, names, name_of_each_number):
    return rows.with_columns(
        names.gather(rows["security"]), rows["number"].replace_strict(name_of_each_number, default=None, return_dtype=pl.String).alias("order"),
    ).drop("number")


# The fills of a run as a table, from the core's columns: units bought are above nought, and units sold below. The price
# is the one paid or received for a unit, and the price shown the bars', before half the spread and the slippage; the
# fee is the order's.
def fills_as_a_table(fills, names, name_of_each_number):
    as_they_come = pl.DataFrame(fills, schema=FILLS)
    return as_named(as_they_come.with_columns(pl.col("moment", "decided_at", "received_at").cast(MOMENT)), names, name_of_each_number)


# The changes an event makes to the account, as the core hands them over: the units of a security it adds or takes away,
# and the cash it pays, as it pays it.
CHANGES_BY_EVENTS = {"moment": pl.Int64, "security": pl.UInt32, "units": pl.Float64, "cash": pl.Float64}
INTEREST_PAID = {"moment": pl.Int64, "cash": pl.Float64}
DOES_NOT_BALANCE = {"moment": pl.Int64, "security": pl.UInt32, "what": pl.String, "recorded": pl.Float64, "from_the_changes": pl.Float64}


# Where the account does not balance (§7.9, accounting), from what the run recorded, apart from the code that keeps the
# account. Its cash at each valuing is the cash it started with and every change before: each fill pays for what it
# bought and its fee, or brings in what it sold less its fee, an event pays its cash as it pays it, and interest is paid
# on the cash. The units it holds of each security then are those its fills and its events added or took away. What
# ends at a moment comes before what starts at it: a fill at a level or at a close counts at a valuing of its moment;
# interest, an event and a fill at an open come after it. The last valuing, made as the replay ends, counts everything
# of its moment: where it follows a valuing of the same moment, it shows what changed after that one. The units held
# are listed at each valuing, in the order of the valuings, for each security held then or at the valuing before, so at
# the last moment the last row of each security is the last valuing's. Each row is a valuing where the cash, or the units of a security, differ from
# what the changes make them by more than floating-point rounding can: each change can be off by a few parts in ten
# million billion of the largest sum in play, so the bound grows with the number of changes and that sum.
ROUNDING = 8 * 2.0 ** -52


def where_the_account_does_not_balance(fills, changes_by_events, interest_paid, at_each_close, units_held, starting_cash):
    after_a_valuing_of_its_moment = pl.when(pl.col("in_its_bar") == "open").then(1).otherwise(0)
    changes = pl.concat([
        fills.select((pl.col("moment") + after_a_valuing_of_its_moment).alias("moment"), "security", "units", (-(pl.col("units") * pl.col("price")) - pl.col("fee")).alias("cash")),
        changes_by_events.select((pl.col("moment") + 1).alias("moment"), "security", "units", "cash"),
        interest_paid.select((pl.col("moment") + 1).alias("moment"), pl.lit(None, dtype=pl.UInt32).alias("security"), pl.lit(0.0).alias("units"), "cash"),
    ])
    the_last = pl.int_range(pl.len()) == pl.len() - 1
    valuings = at_each_close.select("moment", (pl.col("moment") + pl.when(the_last).then(1).otherwise(0)).alias("counts_until"), pl.col("cash").alias("recorded")).sort("counts_until")
    last_moment = at_each_close["moment"].max()
    cash_so_far = changes.group_by("moment").agg(pl.col("cash").sum().alias("change"), pl.col("cash").abs().max().alias("largest"), pl.len().alias("how_many")).sort("moment").select(
        pl.col("moment").alias("counts_until"), (starting_cash + pl.col("change").cum_sum()).alias("from_the_changes"),
        pl.col("largest").cum_max().alias("largest"), pl.col("how_many").cum_sum().alias("how_many"),
    )
    cash = valuings.join_asof(cash_so_far, on="counts_until", strategy="backward").with_columns(
        pl.col("from_the_changes").fill_null(float(starting_cash)), pl.col("largest", "how_many").fill_null(0),
    ).with_columns(
        (ROUNDING * (pl.col("how_many") + 1) * pl.max_horizontal(pl.col("largest"), pl.col("from_the_changes").abs(), pl.col("recorded").abs(), pl.lit(abs(float(starting_cash))), pl.lit(1.0))).alias("bound"),
    )
    units_so_far = changes.filter(pl.col("security").is_not_null()).group_by("security", "moment").agg(
        pl.col("units").sum(), pl.col("units").abs().max().alias("largest"), pl.len().alias("how_many"),
    ).sort("security", "moment").select(
        "security", pl.col("moment").alias("counts_until"), pl.col("units").cum_sum().over("security").alias("from_the_changes"),
        pl.col("largest").cum_max().over("security").alias("largest"), pl.col("how_many").cum_sum().over("security").alias("how_many"),
    )
    of_the_last_valuing = (pl.col("moment") == pl.lit(last_moment, dtype=pl.Int64)) & pl.col("security").is_last_distinct()
    held_at_each_valuing = units_held.select((pl.col("moment") + pl.when(of_the_last_valuing).then(1).otherwise(0)).alias("counts_until"), "security", pl.col("units").alias("recorded"))
    every_valuing_of_each = valuings.select("moment", "counts_until").join(units_so_far.select("security").unique(), how="cross").sort("security", "counts_until")
    units = every_valuing_of_each.join_asof(units_so_far, on="counts_until", by="security", strategy="backward", check_sortedness=False).join(
        held_at_each_valuing, on=["counts_until", "security"], how="left",
    ).with_columns(pl.col("recorded", "from_the_changes", "largest").fill_null(0.0), pl.col("how_many").fill_null(0)).with_columns(
        (ROUNDING * (pl.col("how_many") + 1) * pl.max_horizontal(pl.col("largest"), pl.col("from_the_changes").abs(), pl.col("recorded").abs(), pl.lit(1.0))).alias("bound"),
    )
    beyond_rounding = (pl.col("recorded") - pl.col("from_the_changes")).abs() > pl.col("bound")
    return pl.concat([
        cash.filter(beyond_rounding).select("moment", pl.lit(None, dtype=pl.UInt32).alias("security"), pl.lit("cash").alias("what"), "recorded", "from_the_changes"),
        units.filter(beyond_rounding).select("moment", "security", pl.lit("units").alias("what"), "recorded", "from_the_changes"),
    ]).cast(DOES_NOT_BALANCE).sort("moment", "what", "security")


# The account as a strategy sees it at a decision: its cash; the units it holds of each security it holds; what each
# holding is worth at the last price known of it, or nothing where none is known yet; every fill so far; and the orders
# made and not yet filled, their money or units above nought where they buy and below where they sell. A fill at a
# bar's close is seen by a decision made as that bar ends; one at a bar's open, by the decision after.
class Portfolio:
    def __init__(self, cash, units, worth_of_each_holding, fills_so_far, orders_not_yet_filled, names, name_of_each_number, receivable=0.0):
        name_of_each = names.to_list()
        self.cash, self.receivable = cash, receivable
        self.units = {name_of_each[place]: held for place, held in enumerate(units) if held != 0.0}
        self.worth_of_each_holding = {name_of_each[place]: (None if worth != worth else worth) for place, worth in enumerate(worth_of_each_holding) if units[place] != 0.0}
        self.fills_so_far, self.as_orders_come, self.names, self.name_of_each_number = fills_so_far, orders_not_yet_filled, names, name_of_each_number

    # Its cash, its receivable (cash owed to it, known and not yet paid: §26.2, rule 11), and each holding at the last
    # price known of it. A holding with no price known counts as nought.
    @property
    def worth(self):
        return self.cash + self.receivable + sum(worth for worth in self.worth_of_each_holding.values() if worth is not None)

    @property
    def fills(self):
        return fills_as_a_table(self.fills_so_far, self.names, self.name_of_each_number)

    # A price, money or units the order does not state is empty.
    @property
    def orders_not_yet_filled(self):
        as_they_come = pl.DataFrame(self.as_orders_come, schema=ORDERS_NOT_YET_FILLED).with_columns(pl.col("decided_at").cast(MOMENT), pl.col("price", "money", "units").fill_nan(None))
        return as_named(as_they_come, self.names, self.name_of_each_number)

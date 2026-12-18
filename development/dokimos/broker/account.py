import math
from collections import namedtuple

import polars as pl

from dokimos.core.moments import MOMENT

# `kind` is "market", "limit", "stop", "stop loss" or "take profit"; `in_its_bar` is "open", "level", "close" or
# "official close"; `order` is the id the engine gave the order, which for a closing order is its lot's.
FILLS = {
    "moment": pl.Int64, "security": pl.UInt32, "units": pl.Float64, "price": pl.Float64, "decided_at": pl.Int64, "received_at": pl.Int64,
    "kind": pl.String, "fee": pl.Float64, "price_shown": pl.Float64, "order": pl.UInt64, "in_its_bar": pl.String,
}
# A lot as its account shows it: `units` below nought where it is sold short. `step` is what it trades in, with or
# without `over_whole_steps`, what an event left over whole steps. `stop_loss` and `take_profit` are its closing
# orders' prices, None where it has none.
Lot = namedtuple("Lot", ("lot", "security", "units", "step", "over_whole_steps", "stop_loss", "take_profit"))
# An order still waiting, as its account shows it. `decided_at` is in nanoseconds. Its `price` is the level it waits
# for, None at the market. Of `money`, `units` and `every_unit` it states one: money or units above nought to buy,
# below to sell. `lot` is the lot it closes, None where it opens one. `at_the_broker` is false while it is on its way.
OrderWaiting = namedtuple("OrderWaiting", ("order", "decided_at", "security", "kind", "price", "money", "units", "every_unit", "lot", "at_the_broker"))
# `required`: the own money that what the account holds and is short of requires while it does. `not_tied_up`: its own
# money those do not tie up as a lot is opened, which may be below nought. Each part is of a lot's price, and must be
# its own money.
WhatItCarries = namedtuple("WhatItCarries", ("required", "not_tied_up", "part_for_a_purchase", "part_for_a_short_sale", "it_may_sell_short"))


def named(rows, names):
    return rows.with_columns(names.gather(rows["security"]))


# `units` is above nought for a purchase, below for a sale. `price_shown` is the bars', before half the spread and the
# slippage.
def fills_as_a_table(fills, names):
    as_they_come = pl.DataFrame(fills, schema=FILLS)
    return named(as_they_come.with_columns(pl.col("moment", "decided_at", "received_at").cast(MOMENT)), names)


AFTER_THE_VALUING_OF_ITS_INSTANT = "after_the_valuing_of_its_instant"
CHANGES_BY_EVENTS = {"moment": pl.Int64, "security": pl.UInt32, "units": pl.Float64, "cash": pl.Float64}
INTEREST_PAID = {"moment": pl.Int64, "cash": pl.Float64}
BORROW_FEES_PAID = {"moment": pl.Int64, "security": pl.UInt32, "cash": pl.Float64}
DOES_NOT_BALANCE = {"moment": pl.Int64, "security": pl.UInt32, "what": pl.String, "recorded": pl.Float64, "from_the_changes": pl.Float64}


# Each change can be off by 8 * 2**-52 of the largest sum in play, so the bound grows with the number of changes and
# that sum.
ROUNDING = 8 * 2.0 ** -52


# The fills a run made, each with whether it came after the valuing of its instant, as the core says of each.
def fills_with_their_place_in_their_instant(gives):
    after_the_valuing = pl.Series(AFTER_THE_VALUING_OF_ITS_INSTANT, gives["fills_made_after_the_valuing_of_their_instant"], dtype=pl.Boolean)
    return pl.DataFrame(gives["fills"], schema=FILLS).with_columns(after_the_valuing)


# A fill counts at a valuing of its moment, unless it came after that valuing, as a fill at a first price made at that
# very instant does: `fills` says so of each. Interest, a borrow fee and an event count after it (the + 1). The last
# valuing, made as the replay ends, counts everything of its moment, and at that moment each security's last row is
# that valuing's.
def where_the_account_does_not_balance(fills, changes_by_events, interest_paid, borrow_fees_paid, at_each_close, units_held, starting_cash):
    after_a_valuing_of_its_moment = pl.col(AFTER_THE_VALUING_OF_ITS_INSTANT).cast(pl.Int64)
    changes = pl.concat([
        fills.select((pl.col("moment") + after_a_valuing_of_its_moment).alias("moment"), "security", "units", (-(pl.col("units") * pl.col("price")) - pl.col("fee")).alias("cash")),
        changes_by_events.select((pl.col("moment") + 1).alias("moment"), "security", "units", "cash"),
        interest_paid.select((pl.col("moment") + 1).alias("moment"), pl.lit(None, dtype=pl.UInt32).alias("security"), pl.lit(0.0).alias("units"), "cash"),
        borrow_fees_paid.select((pl.col("moment") + 1).alias("moment"), pl.lit(None, dtype=pl.UInt32).alias("security"), pl.lit(0.0).alias("units"), "cash"),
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


# The most a lot may be opened for, where `part` of its price must be the account's own money.
def most_it_opens(not_tied_up, part):
    if not_tied_up <= 0.0:
        return 0.0
    return not_tied_up / part if part > 0.0 else math.inf


def lots_as_records(lots, name_of_each):
    securities = [name_of_each[place] for place in lots["security"]]
    return tuple(map(Lot, lots["lot"], securities, lots["units"], lots["step"], lots["over_whole_steps"], lots["stop_loss"], lots["take_profit"]))


def orders_as_records(orders, name_of_each):
    securities = [name_of_each[place] for place in orders["security"]]
    return tuple(map(
        OrderWaiting, orders["order"], orders["decided_at"], securities, orders["kind"], orders["price"], orders["money"], orders["units"], orders["every_unit"], orders["lot"],
        orders["at_the_broker"],
    ))


# The account of a run, as it stands by the run's clock: one for the run, which holds no copy. Each value is read from
# the run when it is asked for, and nothing is made that is not asked for. What was read is kept while the run stands
# still. The run counts each time it moves on or takes a decision, and the account compares that count at every read, so
# it never says what stood before; what a strategy wants to remember from one decision to the next, it keeps itself. A
# price, and a holding's worth, are None where no price of the security is known yet.
class Portfolio:
    def __init__(self, run, names):
        self.run, self.names, self.name_of_each = run, names, names.to_list()
        self.place_of_each = {name: place for place, name in enumerate(self.name_of_each)}
        self.read, self.read_when_the_run_had_moved_on = {}, None

    def read_as_it_stands(self):
        moved_on = self.run.times_moved_on()
        if moved_on != self.read_when_the_run_had_moved_on:
            self.read, self.read_when_the_run_had_moved_on = {}, moved_on
        return self.read

    @property
    def cash(self):
        return self.run.cash()

    # Cash owed to the account, known and not yet paid.
    @property
    def receivable(self):
        return self.run.receivable()

    @property
    def borrowed(self):
        return max(-self.cash, 0.0)

    @property
    def loans_have_cost(self):
        return self.run.loans_have_cost()

    @property
    def shorts_have_cost(self):
        return self.run.shorts_have_cost()

    @property
    def what_it_carries(self):
        read = self.read_as_it_stands()
        if "what it carries" not in read:
            read["what it carries"] = WhatItCarries(*self.run.what_it_carries())
        return read["what it carries"]

    @property
    def required(self):
        return self.what_it_carries.required

    # The most a purchase may spend, its fee aside.
    @property
    def room(self):
        carried = self.what_it_carries
        return most_it_opens(carried.not_tied_up, carried.part_for_a_purchase)

    # The most a short sale may sell for, its fee aside.
    @property
    def room_to_sell_short(self):
        carried = self.what_it_carries
        return most_it_opens(carried.not_tied_up, carried.part_for_a_short_sale) if carried.it_may_sell_short else 0.0

    @property
    def prices(self):
        read = self.read_as_it_stands()
        if "prices" not in read:
            read["prices"] = dict(zip(self.name_of_each, self.run.prices()))
        return read["prices"]

    # Each security held, in the order of the run's securities: (its name, its units, its price or None).
    @property
    def holdings(self):
        read = self.read_as_it_stands()
        if "holdings" not in read:
            read["holdings"] = tuple((self.name_of_each[place], units, price) for place, units, price in self.run.holdings())
        return read["holdings"]

    @property
    def units(self):
        read = self.read_as_it_stands()
        if "units" not in read:
            read["units"] = {security: units for security, units, price in self.holdings}
        return read["units"]

    @property
    def worth_of_each_holding(self):
        read = self.read_as_it_stands()
        if "worth of each holding" not in read:
            read["worth of each holding"] = {security: (None if price is None else units * price) for security, units, price in self.holdings}
        return read["worth of each holding"]

    @property
    def worth(self):
        read = self.read_as_it_stands()
        if "worth" not in read:
            read["worth"] = self.cash + self.receivable + sum(worth for worth in self.worth_of_each_holding.values() if worth is not None)
        return read["worth"]

    # Every lot, oldest first.
    @property
    def lots(self):
        read = self.read_as_it_stands()
        if "lots" not in read:
            read["lots"] = lots_as_records(self.run.lots(), self.name_of_each)
        return read["lots"]

    # The lots of one security, oldest first.
    def lots_of(self, security):
        read = self.read_as_it_stands()
        if ("lots of", security) not in read:
            place = self.place_of_each.get(security)
            read["lots of", security] = () if place is None else lots_as_records(self.run.lots_of(place), self.name_of_each)
        return read["lots of", security]

    # The orders the broker has, then those still on their way to it, each in the order they were placed.
    @property
    def orders_waiting(self):
        read = self.read_as_it_stands()
        if "orders waiting" not in read:
            read["orders waiting"] = orders_as_records(self.run.orders(), self.name_of_each)
        return read["orders waiting"]

    # Every fill so far.
    @property
    def fills(self):
        read = self.read_as_it_stands()
        if "fills" not in read:
            read["fills"] = fills_as_a_table(self.run.fills(), self.names)
        return read["fills"]

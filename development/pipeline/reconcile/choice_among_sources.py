import polars as pl

from pipeline.shared.table import DOUBTS, ONE_SOURCE, SOURCE, SOURCES_DIFFER, SOURCES_SPLIT


def rows_a_source_holds_once(rows, key):
    return rows.unique().filter(pl.len().over(key) == 1)


def rows_of_each_source_side_by_side(rows_by_source, key, columns_of_each_source, sources_that_make_a_row):
    others = [source for source in rows_by_source if source not in sources_that_make_a_row]
    side_by_side = None
    for source in [*sources_that_make_a_row, *others]:
        columns = columns_of_each_source[source]
        rows = rows_a_source_holds_once(rows_by_source[source].select(*key, *columns), key).select(*key, *[pl.col(column).alias(f"{column}_of_{source}") for column in columns])
        side_by_side = rows if side_by_side is None else side_by_side.join(rows, on=list(key), how="full" if source in sources_that_make_a_row else "left", coalesce=True, nulls_equal=True)
    return side_by_side


def numbers_agree(one, other, margin):
    gap = (pl.col(one) - pl.col(other)).abs()
    return (gap <= margin * pl.min_horizontal(pl.col(one).abs(), pl.col(other).abs())).fill_null(False)


def source_gives(source, values_compared):
    return pl.all_horizontal([pl.col(f"{value}_of_{source}").is_not_null() for value in values_compared])


def sources_agree(source, other, values_compared, margin):
    return pl.all_horizontal([numbers_agree(f"{value}_of_{source}", f"{value}_of_{other}", margin) for value in values_compared])


def source_agrees_with_what_is_taken(source, values_compared, margin):
    return pl.all_horizontal([numbers_agree(f"{value}_of_{source}", value, margin) for value in values_compared])


def sources_grouped_by_vendor(sources, sources_of_the_same_vendor):
    together = [[source for source in sources if source in group] for group in sources_of_the_same_vendor]
    alone = [[source] for source in sources if not any(source in group for group in together)]
    return [vendor for vendor in together + alone if vendor]


def number_of_vendors_backing(source, values_compared, margin, vendors, witnesses=(), margin_towards_a_witness=None):
    backing = []
    for vendor in vendors:
        if source in vendor:
            backing.append(source_gives(source, values_compared))
        else:
            backing.append(pl.any_horizontal([sources_agree(source, other, values_compared, margin_towards_a_witness if other in witnesses else margin) for other in vendor]))
    return pl.sum_horizontal(backing)


def narrowed_to_the_largest(still_in, count_of_each_source):
    largest = pl.max_horizontal([pl.when(is_in).then(count_of_each_source[source]) for source, is_in in still_in.items()])
    return {source: is_in & (count_of_each_source[source] == largest) for source, is_in in still_in.items()}


# Trust decides only between equals: three poor sources that share a fault win against two good ones, and a doubt
# says another group disagrees.
# - The margin is a part of the smaller number, never an amount: a cent is much for a share at 2 and nothing at 1,000.
# - Sources of one vendor can share a fault (a day the vendor lost, a bad price it kept), so they count as one.
# - A witness's number, worked out from other data, is never the very same as a source's: two sources that share
#   a fault to the cent would always win against one source the witness backs, unless a witness within the margin
#   counts as the very same.
# - A value that comes along, taken from another source that agrees, describes the same thing.
def rows_with_the_values_most_vendors_agree_on(
    rows, values_compared, values_that_come_along, sources_by_trust, witnesses, sources_of_the_same_vendor, margin, source_column,
    witness_within_the_margin_gives_the_very_same=False, values_come_along_from_any_source_that_agrees=False,
):
    vendors = sources_grouped_by_vendor([*sources_by_trust, *witnesses], sources_of_the_same_vendor)
    margin_towards_a_witness = margin if witness_within_the_margin_gives_the_very_same else 0.0
    rows = rows.with_columns(
        *[number_of_vendors_backing(source, values_compared, margin, vendors).alias(f"{source_column}_backing_of_{source}") for source in sources_by_trust],
        *[number_of_vendors_backing(source, values_compared, 0.0, vendors, witnesses, margin_towards_a_witness).alias(f"{source_column}_backing_of_the_same_numbers_of_{source}") for source in sources_by_trust],
    )
    gives = {source: source_gives(source, values_compared) for source in sources_by_trust}
    backing = {source: pl.col(f"{source_column}_backing_of_{source}") for source in sources_by_trust}
    backing_of_the_same_numbers = {source: pl.col(f"{source_column}_backing_of_the_same_numbers_of_{source}") for source in sources_by_trust}
    most_backed = narrowed_to_the_largest(gives, backing)
    most_backed_with_the_same_numbers = narrowed_to_the_largest(most_backed, backing_of_the_same_numbers)
    most_trusted_of_those = pl.coalesce([pl.when(is_in).then(pl.lit(source)) for source, is_in in most_backed_with_the_same_numbers.items()])
    rows = rows.with_columns(most_trusted_of_those.alias(source_column))
    rows = rows.with_columns(
        *[pl.coalesce([pl.when(pl.col(source_column) == source).then(pl.col(f"{value}_of_{source}")) for source in sources_by_trust]).alias(value) for value in [*values_compared, *values_that_come_along]],
        pl.coalesce([pl.when(pl.col(source_column) == source).then(backing[source]) for source in sources_by_trust]).alias(f"{source_column}_backing"),
        pl.sum_horizontal([pl.any_horizontal([source_gives(source, values_compared) for source in vendor]) for vendor in vendors]).alias(f"{source_column}_vendors_giving"),
    )
    if values_come_along_from_any_source_that_agrees:
        of_the_sources_that_agree = {value: [pl.when(source_agrees_with_what_is_taken(source, values_compared, margin)).then(pl.col(f"{value}_of_{source}")) for source in sources_by_trust] for value in values_that_come_along}
        rows = rows.with_columns([pl.coalesce([pl.col(value), *of_the_sources_that_agree[value]]).alias(value) for value in values_that_come_along])
    another_group = pl.any_horizontal([(backing[source] >= 2) & ~source_agrees_with_what_is_taken(source, values_compared, margin) for source in sources_by_trust])
    return rows.with_columns(another_group.alias(f"{source_column}_another_group_agrees"))


def no_other_vendor_agrees(source_column):
    return pl.col(f"{source_column}_backing") == 1


def other_vendors_give_it_too(source_column):
    return pl.col(f"{source_column}_vendors_giving") > 1


def another_group_agrees_on_something_else(source_column):
    return pl.col(f"{source_column}_another_group_agrees")


def doubts_about_the_choice(source_column, one_source, sources_differ, sources_split):
    return [
        pl.when(no_other_vendor_agrees(source_column) & other_vendors_give_it_too(source_column)).then(pl.lit(sources_differ)),
        pl.when(no_other_vendor_agrees(source_column) & ~other_vendors_give_it_too(source_column)).then(pl.lit(one_source)),
        pl.when(another_group_agrees_on_something_else(source_column)).then(pl.lit(sources_split)),
    ]


def sources_of_the_same_vendor(vendor_of_each_source):
    sources_of_each_vendor = {}
    for source, vendor in vendor_of_each_source.items():
        sources_of_each_vendor.setdefault(vendor, []).append(source)
    return [tuple(sources) for sources in sources_of_each_vendor.values() if len(sources) > 1]


def rows_with_every_value(rows, table, values):
    given = rows.collect_schema().names()
    return rows.with_columns([pl.lit(None, dtype=table.columns[name]).alias(name) for name in values if name not in given])


def rows_chosen_among_sources(
    rows_by_source, table, values_compared, margin, sources_of_the_same_vendor, doubts=None, witnesses=None, witness_within_the_margin_gives_the_very_same=False,
    values_come_along_from_any_source_that_agrees=False,
):
    if not rows_by_source:
        return pl.LazyFrame(schema=table.columns)
    sources_by_trust = list(rows_by_source)
    witnesses = witnesses or {}
    values_that_come_along = [name for name in table.columns if name not in (*table.key, *values_compared, SOURCE, DOUBTS)]
    values = [*values_compared, *values_that_come_along]
    with_every_value = {source: rows_with_every_value(rows, table, values) for source, rows in rows_by_source.items()}
    columns_of_each = {**{source: values for source in sources_by_trust}, **{witness: values_compared for witness in witnesses}}
    rows = rows_of_each_source_side_by_side({**with_every_value, **witnesses}, table.key, columns_of_each, sources_by_trust)
    rows = rows_with_the_values_most_vendors_agree_on(
        rows, values_compared=values_compared, values_that_come_along=values_that_come_along, sources_by_trust=sources_by_trust, witnesses=tuple(witnesses),
        sources_of_the_same_vendor=sources_of_the_same_vendor, margin=margin, source_column=SOURCE,
        witness_within_the_margin_gives_the_very_same=witness_within_the_margin_gives_the_very_same, values_come_along_from_any_source_that_agrees=values_come_along_from_any_source_that_agrees,
    )
    doubts = doubts or doubts_about_the_choice(SOURCE, ONE_SOURCE, SOURCES_DIFFER, SOURCES_SPLIT)
    rows = rows.with_columns(pl.concat_list(doubts).list.drop_nulls().alias(DOUBTS))
    return rows.select([pl.col(name).cast(dtype) for name, dtype in table.columns.items()]).sort(table.key)


ROWS_JUDGED = "rows_two_other_vendors_agree_on"
ROWS_APART = "rows_it_stands_apart_on"


# Only evidence for the order of trust: two vendors that share a fault make the right source stand apart.
def times_each_source_stands_apart(rows_by_source, key, values_compared, margin, sources_of_the_same_vendor):
    sources = list(rows_by_source)
    vendors = sources_grouped_by_vendor(sources, sources_of_the_same_vendor)
    if len(vendors) < 3:
        return pl.LazyFrame(schema={SOURCE: pl.String, ROWS_JUDGED: pl.UInt32, ROWS_APART: pl.UInt32})
    rows = rows_of_each_source_side_by_side(rows_by_source, key, {source: values_compared for source in sources}, sources)
    counts = []
    for source in sources:
        other_vendors = [vendor for vendor in vendors if source not in vendor]
        pairs = [(one, other) for place, vendor in enumerate(other_vendors) for later_vendor in other_vendors[place + 1:] for one in vendor for other in later_vendor]
        two_others_agree = pl.any_horizontal([sources_agree(one, other, values_compared, margin) for one, other in pairs])
        agrees_with_neither = pl.any_horizontal([
            sources_agree(one, other, values_compared, margin) & ~sources_agree(source, one, values_compared, margin) & ~sources_agree(source, other, values_compared, margin)
            for one, other in pairs
        ])
        gives = source_gives(source, values_compared)
        counts.append(rows.select(pl.lit(source).alias(SOURCE), (gives & two_others_agree).sum().alias(ROWS_JUDGED), (gives & agrees_with_neither).sum().alias(ROWS_APART)))
    return pl.concat(counts)

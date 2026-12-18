# An experiment, not the product. From the project's root:
#   archive/infrastructure/.venv/Scripts/python.exe -X utf8 research/experiments/engine_instant_by_instant/orders_between_the_price_points.py [cases]
#
# Your points of 2026-12-03 on orders and the clock, each put to the test engine.
#
# The data gives a broker a few price points only: a bar's first price and its last (and the levels its range reached).
# An order can arrive at any moment. Four questions:
#
# 1. By hand: on hourly bars, which price does an order get, and when does its fill take effect, for six moments of
#    sending, under three tables: a first price known as its bar starts (what today's engine takes for granted); known
#    a minute after the bar starts (finer bars say so); and nothing finer, all of a bar known as it ends.
# 2. Does the broker need the moment an order arrived at all? It is told either that moment, or only the order's first
#    price points, worked out once from the table's clock as the order arrives. The two must give the same.
# 3. Must a strategy decide only at the instants the data has, or at any moment? The same cases are run with their
#    decisions as drawn, at any ten seconds, and with each decision moved to the next instant something becomes known.
# 4. On the real set: how wrong are coarse bars, and what does a short delay cost on them? Half-hour bars are built
#    from the one-minute bars of five securities over May 2022. One unit of each is bought at every half hour. The
#    same orders filled on the one-minute bars are the measure. Four delays, and three ways to treat a delay on the
#    coarse bars: strictly; with a minute of grace after a bar starts; with ten minutes of grace.
import random
import sys
import time
from dataclasses import replace
from pathlib import Path

import polars as pl

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from scenarios_drawn_by_chance import EIGHT_O_CLOCK, MINUTE, SECOND, scenario_drawn, stretches_of  # noqa: E402
from the_test_engine import Bar, Decided, Design, Order, Run  # noqa: E402

HOUR = 60 * MINUTE
HALF_AN_HOUR = 30 * MINUTE
SET = HERE.parents[2] / "archive" / "data" / "refined" / "sp500"


class Recorded:
    def __init__(self, at_each_moment):
        self.at_each_moment = at_each_moment

    def __call__(self, shown):
        return self.at_each_moment.get(shown.now, Decided())


def clock(moment, since=EIGHT_O_CLOCK, hour_of_since=8):
    seconds = (moment - since) // SECOND + hour_of_since * 3600
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


# ---- 1. six moments of sending, by hand ---------------------------------------------------------------------------

def by_hand():
    ten = EIGHT_O_CLOCK + 2 * HOUR
    prices = ((100.0, 106.0, 99.0, 104.0), (105.0, 107.0, 102.0, 103.0), (102.0, 104.0, 100.0, 101.0))
    tables = (
        ("a first price known as its bar starts", 0, 0),
        ("a first price known a minute after its bar starts", MINUTE, HOUR),
        ("nothing finer: all of a bar known as it ends", HOUR, HOUR),
    )
    sent = (
        ("9:59:50", ten - 10 * SECOND, 0), ("10:00:00", ten, 0), ("10:00:00, two seconds on its way", ten, 2 * SECOND), ("10:30:00", ten + 30 * MINUTE, 0),
        ("10:59:59", ten + HOUR - SECOND, 0), ("11:00:00", ten + HOUR, 0),
    )
    names = {100.0: "the first price of the hour from ten", 104.0: "the last price of the hour from ten", 105.0: "the first price of the hour from eleven", 103.0: "the last price of the hour from eleven"}
    print("1. Hourly bars. The hour from ten opens at 100 and ends at 104; the hour from eleven opens at 105 and ends at 103. One unit bought at the market, sent at six moments.")
    for moment_said, decided_at, on_its_way in sent:
        said = []
        for table, first_known_after, absent_after in tables:
            bars = [[Bar(ten + hour * HOUR, ten + (hour + 1) * HOUR, *prices[hour], ten + hour * HOUR + first_known_after, ten + (hour + 1) * HOUR) for hour in range(3)]]
            decisions = {decided_at: Decided((Order(1, 0, 1.0),))}
            run = Run(bars, Design(latency=on_its_way), 10_000.0, Recorded(decisions), list(decisions), stretches=(ten, HOUR, absent_after)).replayed()
            fill = run.fills[0]
            said.append((names[fill.price], clock(fill.moment)))
        print(f"   sent at {moment_said + ':':36} it gets {said[0][0]}. The fill takes effect at {said[0][1]}, at {said[1][1]}, at {said[2][1]}")
    print("   (the three moments: a first price known as its bar starts; known a minute after; nothing finer than the hour)")


# ---- 2. the moment an order arrived, or its first price points ----------------------------------------------------

def what_a_run_gives(run):
    return [(fill.moment, fill.security, fill.units, round(fill.price, 6), fill.number) for fill in run.fills], [(each.now, round(each.cash, 6), each.units, each.waiting) for each in run.shown]


def moment_or_price_points(cases):
    print(f"2. The broker told the moment an order arrived, against the broker told only the order's first price points ({cases} cases for each row): the very same fills and decisions")
    rules = (
        ("the first price to an order there as the bar started", {}),
        ("... or within 20 seconds of its start", {"grace": 20 * SECOND}),
        ("... to any order that came before it was known", {"a_bar_s_first_price_goes_to": "an order the broker had before that price was known"}),
        ("... to an order that came in the first half of the bar", {"a_bar_s_first_price_goes_to": "an order that came in the first half of the bar"}),
    )
    for how_known in ("as each bar ends", "as today's engine takes it", "drawn"):
        for rule, settings in rules:
            said = []
            for on_its_way in (0, 7 * SECOND, 70 * SECOND):
                the_same = 0
                for seed in range(cases):
                    bars_of_each, at_each_moment = scenario_drawn(seed, how_known=how_known)
                    told_the_moment = Run(bars_of_each, Design(latency=on_its_way, **settings), 3_000.0, Recorded(at_each_moment), list(at_each_moment), stretches=stretches_of(how_known)).replayed()
                    told_the_points = Run(bars_of_each, Design(latency=on_its_way, the_broker_is_told="the first price points it can have", **settings), 3_000.0, Recorded(at_each_moment),
                                          list(at_each_moment), stretches=stretches_of(how_known)).replayed()
                    the_same += what_a_run_gives(told_the_moment) == what_a_run_gives(told_the_points)
                said.append(f"{the_same} of {cases}")
            print(f"   prices known {how_known}; {rule}: an order 0, 7 and 70 seconds on its way: {', '.join(said)}")


# ---- 3. decisions at any moment, or only at the instants the data has ---------------------------------------------

def moved_to_the_next_instant(bars_of_each, at_each_moment):
    instants = sorted({moment for bars in bars_of_each for bar in bars for moment in (bar.first_price_known_at, bar.other_prices_known_at)})
    moved = {}
    for decided_at in sorted(at_each_moment):
        later = [instant for instant in instants if instant >= decided_at]
        at = later[0] if later else decided_at
        before = moved.get(at, Decided())
        moved[at] = Decided(before.orders + at_each_moment[decided_at].orders, before.cancelled + at_each_moment[decided_at].cancelled)
    return moved


def any_moment_or_only_instants(cases):
    print(f"3. Decisions at any moment, against the same decisions moved to the next instant something becomes known ({cases} cases):")
    for how_known in ("as each bar ends", "drawn"):
        other_trades, moved_in_all, decisions_in_all = 0, 0, 0
        for seed in range(cases):
            bars_of_each, at_each_moment = scenario_drawn(seed, how_known=how_known)
            moved = moved_to_the_next_instant(bars_of_each, at_each_moment)
            moved_in_all += sum(moment not in moved for moment in at_each_moment)
            decisions_in_all += len(at_each_moment)
            free = Run(bars_of_each, Design(), 3_000.0, Recorded(at_each_moment), list(at_each_moment), stretches=stretches_of(how_known)).replayed()
            only_instants = Run(bars_of_each, Design(), 3_000.0, Recorded(moved), list(moved), stretches=stretches_of(how_known)).replayed()
            other_trades += sorted((fill.security, fill.units, fill.price, fill.number) for fill in free.fills) != sorted((fill.security, fill.units, fill.price, fill.number) for fill in only_instants.fills)
        print(f"   prices known {how_known}: {moved_in_all:,} of {decisions_in_all:,} decisions were between two instants and had to be moved; other trades in {other_trades} of {cases} cases")


# ---- 4. coarse bars against fine bars, on the real set -------------------------------------------------------------

def bars_of_may_2022(securities):
    sessions = pl.read_parquet(SET / "sessions.parquet")
    rows = pl.read_parquet(SET / "bars_1min" / "month=2022-05.parquet").filter(pl.col("security").is_in(securities))
    rows = rows.with_columns(day=pl.col("start").dt.convert_time_zone("America/New_York").dt.date()).join(sessions, on="day")
    rows = rows.filter((pl.col("start") >= pl.col("session_start")) & (pl.col("start") < pl.col("session_end")))
    rows = rows.with_columns(starts=pl.col("start").dt.epoch("ns"), opens_at=pl.col("session_start").dt.epoch("ns")).sort("security", "starts")
    rows = rows.with_columns(half_hour=pl.col("opens_at") + (pl.col("starts") - pl.col("opens_at")) // HALF_AN_HOUR * HALF_AN_HOUR)
    coarse = rows.group_by("security", "half_hour", maintain_order=True).agg(
        pl.col("open").first(), pl.col("high").max(), pl.col("low").min(), pl.col("close").last(), first_minute_ends=pl.col("starts").min() + MINUTE,
    )
    by_the_minute, by_the_half_hour = [], []
    for security in securities:
        its = rows.filter(pl.col("security") == security)
        by_the_minute.append([Bar(start, start + MINUTE, opens, high, low, closes, start + MINUTE, start + MINUTE) for start, opens, high, low, closes in its.select("starts", "open", "high", "low", "close").iter_rows()])
        its = coarse.filter(pl.col("security") == security)
        by_the_half_hour.append([Bar(start, start + HALF_AN_HOUR, opens, high, low, closes, first_minute_ends, start + HALF_AN_HOUR)
                                 for start, opens, high, low, closes, first_minute_ends in its.select("half_hour", "open", "high", "low", "close", "first_minute_ends").iter_rows()])
    marks = sorted(set(coarse["half_hour"].to_list()))
    return by_the_minute, by_the_half_hour, marks


def first_fill_of_each_order(run):
    first = {}
    for fill in run.fills:
        first.setdefault(fill.number, fill)
    return first


def middle_and_nine_in_ten(values):
    series = pl.Series(values)
    return series.median(), series.quantile(0.9)


def coarse_against_fine():
    securities = ["US:A@2021-01-04", "US:AAPL@2021-01-04", "US:ABBV@2021-01-04", "US:ABT@2021-01-04", "US:ACN@2021-01-04"]
    by_the_minute, by_the_half_hour, marks = bars_of_may_2022(securities)
    decisions, number = {}, 0
    for mark in marks:
        orders = []
        for security in range(len(securities)):
            number += 1
            orders.append(Order(number, security, 1.0))
        decisions[mark] = Decided(tuple(orders))
    first = min(bars[0].start for bars in by_the_minute)
    print(f"4. On the real set: {len(securities)} securities over May 2022, {sum(len(bars) for bars in by_the_minute):,} one-minute bars made into {sum(len(bars) for bars in by_the_half_hour):,} half-hour bars; {number:,} orders, one unit of each security bought at every half hour")
    print("   Set against the same orders filled on the one-minute bars. Price apart: in hundredths of a percent of the price. Later: how much later the fill takes effect, in minutes.")
    print(f"   {'':20} {'':22} {'a first price known as its first minute ends':>46} {'nothing finer than the half hour':>46}")
    print(f"   {'delay of an order':20} {'a late order':22} {'price apart: middle, 9 in 10; later':>46} {'price apart: middle, 9 in 10; later':>46}")
    started = time.perf_counter()
    on_the_minutes = Run(by_the_minute, Design(), 1e9, Recorded(decisions), list(decisions), stretches=(first, MINUTE, MINUTE)).replayed()
    took_on_the_minutes = time.perf_counter() - started
    started = time.perf_counter()
    on_the_half_hours = Run(by_the_half_hour, Design(), 1e9, Recorded(decisions), list(decisions), stretches=(marks[0], HALF_AN_HOUR, HALF_AN_HOUR)).replayed()
    took_on_the_half_hours = time.perf_counter() - started
    print(f"   What it costs to fill on the finer bars, in this test engine: {on_the_minutes.instants:,} instants and {took_on_the_minutes:.2f} s on the one-minute bars, {on_the_half_hours.instants:,} instants and {took_on_the_half_hours:.2f} s on the half-hour bars")
    for on_its_way in (0, 2 * SECOND, 30 * SECOND, 5 * MINUTE):
        truth = first_fill_of_each_order(Run(by_the_minute, Design(latency=on_its_way), 1e9, Recorded(decisions), list(decisions), stretches=(first, MINUTE, MINUTE)).replayed())
        for name, grace in (("strictly", 0), ("a minute of grace", MINUTE), ("ten minutes of grace", 10 * MINUTE)):
            said = []
            for bars in (by_the_half_hour, [[replace(bar, first_price_known_at=bar.end) for bar in each] for each in by_the_half_hour]):
                run = Run(bars, Design(latency=on_its_way, grace=grace), 1e9, Recorded(decisions), list(decisions), stretches=(marks[0], HALF_AN_HOUR, HALF_AN_HOUR)).replayed()
                fills = first_fill_of_each_order(run)
                both = [order for order in fills if order in truth]
                middle, nine_in_ten = middle_and_nine_in_ten([abs(fills[order].price - truth[order].price) / truth[order].price * 10_000 for order in both])
                later = pl.Series([(fills[order].moment - truth[order].moment) / MINUTE for order in both]).median()
                said.append(f"{middle:>8.2f}, {nine_in_ten:>8.2f}; {later:>4.0f} min")
            print(f"   {str(on_its_way // SECOND) + ' seconds':20} {name:22} {said[0]:>46} {said[1]:>46}")


# ---- 5. which orders a bar's first price goes to, on the real set --------------------------------------------------

RULES = (
    ("an order the broker had as the bar started", Design()),
    ("... or that came within a minute of its start", Design(grace=MINUTE)),
    ("... or within ten minutes of its start", Design(grace=10 * MINUTE)),
    ("any order that came before that price was known", Design(a_bar_s_first_price_goes_to="an order the broker had before that price was known")),
    ("an order that came in the first half of the bar", Design(a_bar_s_first_price_goes_to="an order that came in the first half of the bar")),
)


def sent_at_any_second():
    securities =["US:A@2021-01-04", "US:AAPL@2021-01-04", "US:ABBV@2021-01-04", "US:ABT@2021-01-04", "US:ACN@2021-01-04"]
    by_the_minute, by_the_half_hour, marks = bars_of_may_2022(securities)
    chance, decisions, number, sent_at = random.Random(20261203), {}, 0, {}
    for mark in marks:
        for security in range(len(securities)):
            for _ in range(2):
                number += 1
                moment = mark + chance.randrange(1, 1800) * SECOND
                before = decisions.get(moment, Decided())
                decisions[moment] = Decided(before.orders + (Order(number, security, 1.0),))
                sent_at[number] = moment - mark
    first = min(bars[0].start for bars in by_the_minute)
    truth = first_fill_of_each_order(Run(by_the_minute, Design(), 1e9, Recorded(decisions), list(decisions), stretches=(first, MINUTE, MINUTE)).replayed())
    print(f"5. On the real set, the same half-hour bars: {number:,} orders, each one unit bought at the market, sent at a second drawn by chance inside a half hour. Set against the same orders filled on the one-minute bars.")
    print("   Price apart, in hundredths of a percent of the price: at the middle and for 9 orders in 10. Then the same for the orders sent in the first minute of their half hour, and for those sent in its second half.")
    tables = (
        ("a half-hour's first price known as its first minute ends", by_the_half_hour),
        ("nothing finer: all of a half hour known as it ends", [[replace(bar, first_price_known_at=bar.end) for bar in each] for each in by_the_half_hour]),
    )
    for table, bars in tables:
        print(f"   {table}:")
        for name, design in RULES:
            run = Run(bars, design, 1e9, Recorded(decisions), list(decisions), stretches=(marks[0], HALF_AN_HOUR, HALF_AN_HOUR)).replayed()
            fills = first_fill_of_each_order(run)
            both = [order for order in fills if order in truth]
            apart = {order: abs(fills[order].price - truth[order].price) / truth[order].price * 10_000 for order in both}
            in_the_first_minute = [apart[order] for order in both if sent_at[order] < 60 * SECOND]
            in_the_second_half = [apart[order] for order in both if sent_at[order] >= 900 * SECOND]
            middle, nine_in_ten = middle_and_nine_in_ten(list(apart.values()))
            first_middle, first_nine = middle_and_nine_in_ten(in_the_first_minute)
            second_middle, second_nine = middle_and_nine_in_ten(in_the_second_half)
            later = pl.Series([(fills[order].moment - truth[order].moment) / MINUTE for order in both]).median()
            print(f"      {name + ':':52} all orders {middle:>6.2f}, {nine_in_ten:>6.2f};  first minute {first_middle:>6.2f}, {first_nine:>6.2f};  second half {second_middle:>6.2f}, {second_nine:>6.2f};  takes effect {later:>4.0f} min later")


def main():
    cases = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    by_hand()
    moment_or_price_points(cases)
    any_moment_or_only_instants(cases)
    coarse_against_fine()
    sent_at_any_second()


if __name__ == "__main__":
    main()

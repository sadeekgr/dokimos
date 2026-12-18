# An experiment, not the product. A small engine in plain Python, on which designs are tried before any is built.
# It is slow and it is short on purpose: every rule is in one place and can be read, and every design choice that was
# discussed is a setting of `Design`, so that two designs can be run on the same case and set side by side.
#
# What it holds: one account (cash, and units of each security) replayed over bars. Each bar states when its first
# price is known and when its other prices are. A strategy is asked at its moments and answers with orders and cancels;
# an order can be a weight. The broker keeps a list of waiting orders and checks it at every instant that brings a
# price.
#
# What it leaves out, since no design question here turns on it: costs (fees, spread, slippage), session types, order
# expiries other than a cancel, finer bars. The rules for which price an order gets are the product's
# (broker/fills.rs), copied by hand; `against_the_second_model.py` checks the copy.
#
# Two things it was found not to hold as the product does, on 2026-12-02:
#   - a weight. The product's three rules for one are settings of `Design` since then (what a holding is valued at, a
#     weight of nought, a sum spent to the cent); `weights_against_today_s_core.py` checks them.
#   - a stop-loss and a take-profit. Here each is one more waiting order. The product settles them bar by bar with
#     rules of its own (broker/orders.rs). `exits_against_today_s_core.py` measures how far the two are apart. This
#     file is not the reference for exits.
import heapq
import math
from dataclasses import dataclass, field

NEVER = 1 << 62
WHOLE_BAR, FIRST_PRICE = 0, 1
BILLIONTH = 1e-9
# A sum of money too small to trade: a ten-thousandth of a cent. Fractions of units leave such sums behind, and a
# purchase that tried to spend them would go on for ever.
DUST = 1e-6
MOST_PASSES = 10_000


@dataclass(frozen=True)
class Bar:
    start: int
    end: int
    open: float
    high: float
    low: float
    close: float
    first_price_known_at: int
    other_prices_known_at: int


# An order as a strategy states it. Units above nought buy, below nought sell. A limit or a stop states its price.
# `money` in place of units states a sum to spend (above nought) or to raise. `share` makes it a weight: the part of the
# account's worth wanted in the security. `closes` names the order whose position a sale closes. A purchase may state a
# stop-loss and a take-profit: prices at which what it bought is sold again.
@dataclass(frozen=True)
class Order:
    number: int
    security: int
    units: float = 0.0
    kind: str = "market"
    price: float = None
    money: float = None
    share: float = None
    closes: int = None
    stop_loss: float = None
    take_profit: float = None


@dataclass(frozen=True)
class Decided:
    orders: tuple = ()
    cancelled: tuple = ()


@dataclass(frozen=True)
class Split:
    moment: int
    security: int
    units_for_each_held: float


@dataclass(frozen=True)
class Dividend:
    moment: int
    security: int
    cash_for_each_unit: float


# The choices a design makes. The defaults are the design written down on 2026-12-02 ("How a run goes, instant by
# instant").
@dataclass(frozen=True)
class Design:
    # "jumps": from one instant to the next at which something can change. "ticks": every `tick` nanoseconds.
    clock: str = "jumps"
    tick: int = 0
    # The order of the checks inside one instant:
    #   "the bars' order, then sales first"  prices made earlier in their bars are settled first (a first price before
    #                                        a last one); among prices of one place, sales before purchases
    #   "all together, sales first"          every price that became known at the instant in one pool, sales first
    #   "as placed"                          every order in the order it was placed, whichever side
    #   "purchases first"                    purchases before sales
    in_one_instant: str = "the bars' order, then sales first"
    repeated_until_nothing_trades: bool = True
    # What a purchase does that the cash cannot pay in full:
    #   "the rest is dropped"    buys what the cash pays, and the order is over (today's "trimmed")
    #   "the rest waits"         buys what the cash pays, and the rest stays with the broker
    #   "the whole order waits"  buys nothing until the whole of it can be paid
    #   "refused"                buys nothing, and the order is over
    when_cash_is_short: str = "the rest waits"
    latency: int = 0
    report_delay: int = 0
    units: str = "whole"
    penetration: float = 0.01
    # Each security's bars take effect in the order they happened, each no sooner than the one before it.
    each_security_s_bars_in_order: bool = True
    # A split of a security while a bar from before it may not be known yet:
    #   "the fill is adjusted"      the split takes effect at its moment; a waiting order stays for the bars from before
    #                               it, and a fill found there is in the units and at the price of after it
    #   "the run stops"             where an order waits in the security
    #   "its orders are cancelled"  as the split takes effect, whatever is still to become known
    a_split_with_a_bar_not_known: str = "the fill is adjusted"
    # A weight stated again while its earlier order waits:
    #   "replaced"           the earlier order is cancelled, unless it may still fill in a bar that started before the
    #                        cancel: then it stays, and its money counts as on its way (today's rule)
    #   "replaced, even where it may still fill"  it is cancelled from then on in any case, and its money still counts
    #                        as on its way where it may still fill: a slip of this file's first form, kept to show it
    #   "kept"               the earlier order is never cancelled, and what it still has to trade is counted
    #   "sized as it fills"  an order carries its weight and is sized at the instant it fills; the earlier is cancelled
    a_weight_stated_again: str = "replaced"
    # Sized as it fills needs one more rule: of two weight orders of one security at one price point, the earlier
    # trades first, whichever side each is on.
    a_weight_sized_as_it_fills_waits_its_turn: bool = True
    # The units a stop-loss or a take-profit sells:
    #   "one holding"     the security's units are one holding; an exit sells what is there, up to its units
    #   "closed by name"  as "one holding", and a sale that names the order it closes ends that order's exits
    #   "by lot"          each purchase is a lot; a sale takes the oldest lots, and an exit goes with its lot
    exits: str = "one holding"
    # A market order's rest, or one that could not be paid at a bar's first price, may trade at the same bar's last.
    a_market_order_tries_the_close_too: bool = True
    # After a moment, how long until every bar that started before it is surely known. From then a stretch with no bar
    # is known to be empty.
    known_within: int = 0
    # What the broker is told of an order's arrival:
    #   "the moment it arrived"              and it sets that moment against each bar's start and end
    #   "the first price points it can have" worked out once, as the order arrives, from the table's clock: the stretch
    #                                        before which no bar can fill it, and the first stretch whose first price it
    #                                        can have. The broker then holds no moment inside a stretch at all
    the_broker_is_told: str = "the moment it arrived"
    # Which orders a bar's first price goes to. An order that arrives after that price has become known never gets it,
    # whatever is set here.
    #   "an order the broker had as the bar started"          (today's rule) and no other; an order that arrives
    #                                                         inside the bar gets the bar's last price
    #   "an order the broker had before that price was known" any order that had arrived by the instant it is known
    #   "an order that came in the first half of the bar"     and before that price was known
    a_bar_s_first_price_goes_to: str = "an order the broker had as the bar started"
    # With today's rule: an order that arrives within this long after a bar starts still gets that bar's first price.
    grace: int = 0
    # When the cash of a sale can pay for a purchase:
    #   "at once"                         from the sale's own price point on (sales are checked first)
    #   "from a later place in the bars"  not at the price point the sale was made at
    #   "from a later bar"                not in the bar the sale was made in
    #   "from the next instant"
    a_sale_s_cash_can_be_spent: str = "at once"
    # Three rules of the product for a weight, which this file did not hold until 2026-12-02; the defaults keep what it
    # did before, so that the earlier experiments give what they gave.
    # What a holding is valued at as a weight is turned into a sum of money:
    #   "the last price known of it"              a bar's first price or its last, whichever became known last
    #   "its last close known, or its last fill"  the product's rule: the last official price known, and where none is
    #                                             known yet, the price of the account's last fill of the security
    a_holding_is_valued_at: str = "the last price known of it"
    # A weight of nought:
    #   "a sum of money"    sells the sum the holding is valued at, which is more or fewer units than are held once the
    #                       price has moved
    #   "sells every unit"  the product's rule
    a_weight_of_nought: str = "a sum of money"
    # A purchase stated as a sum:
    #   "units times the price"  lowers the cash by the units bought times their price, which can differ from the sum in
    #                            the last digit
    #   "to the cent"            the product's rule: the cash is lowered by the sum itself
    a_sum_is_spent: str = "units times the price"
    # How numbers are rounded:
    #   "a billionth forgiven, dust not traded"  whole units are rounded down after a billionth is added, and a sum of
    #                                            less than a ten-thousandth of a cent buys nothing
    #   "as the product: nothing forgiven"       whole units are rounded down as they are, and any sum above nought
    #                                            buys; only for setting this file beside today's core
    rounding: str = "a billionth forgiven, dust not traded"
    # A purchase of a fraction of a unit that the cash cannot pay in full (your rule of 2026-12-02):
    #   "buys what the cash pays"     a smaller fraction, as today's product does. With the rest left waiting, each
    #                                 leftover of a rounding was cash again and bought a still smaller fraction: that is
    #                                 what the smallest sum that can trade was needed for
    #   "waits until it can buy all"  a quantity with a fraction, or a sum where units come in fractions, is bought in
    #                                 one piece or not at all. A whole number of units is bought unit by unit, each on
    #                                 its own. Nothing is left over, and no smallest sum is needed
    a_fraction_short_of_cash: str = "buys what the cash pays"


def at_or_below(price, level):
    return price <= level + abs(level) * BILLIONTH


def at_or_above(price, level):
    return price >= level - abs(level) * BILLIONTH


def at_or_beyond(price, level, waits_for_it_to_come_down):
    return at_or_below(price, level) if waits_for_it_to_come_down else at_or_above(price, level)


class StopsTheRun(Exception):
    pass


# One thing that becomes known of a bar: its first price, or the whole of it. `happened_at` is its place in the bar's
# own time: the start for a first price, the end for the whole.
@dataclass(frozen=True, order=True)
class Thing:
    happened_at: int
    kind: int
    security: int
    bar_number: int


# The part that holds the bars and the clock. Only `advance_to` moves the clock, and only forward. No other question
# names a time: each is answered as of the clock.
#
# Where bars are taken in the order they happened, a bar takes effect no sooner than everything before it of its
# security is settled. `stretches` states the table's clock: where its first stretch starts, how long a stretch is, and
# how long after a stretch starts it is known to be empty where no bar of it is known. With it, an empty stretch counts
# as settled only once that time has passed: until then nobody can know that no bar of it will still be published.
# Without it, only the bars that exist are waited for, which takes for known that no other bar is coming.
class Gate:
    def __init__(self, bars_of_each_security, in_order, stretches=None):
        self._bars, self._stretches = bars_of_each_security, stretches
        self._now = -NEVER
        self._newly_known = []
        things = []
        for security, bars in enumerate(bars_of_each_security):
            settled = -NEVER
            next_stretch = stretches[0] if stretches is not None else None
            for bar_number, bar in enumerate(bars):
                if in_order and stretches is not None and bar.start > next_stretch:
                    settled = max(settled, bar.start - stretches[1] + stretches[2])
                first = max(settled, bar.first_price_known_at)
                whole = max(first, bar.other_prices_known_at)
                if in_order:
                    settled = whole
                if stretches is not None:
                    next_stretch = bar.start + stretches[1]
                things.append((first, Thing(bar.start, FIRST_PRICE, security, bar_number)))
                things.append((whole, Thing(bar.end, WHOLE_BAR, security, bar_number)))
        things.sort()
        self._things, self._handed_out = things, 0
        self._known = set()
        self._number_of_the_bar_that_starts_at = [{bar.start: bar_number for bar_number, bar in enumerate(bars)} for bars in bars_of_each_security]

    def now(self):
        return self._now

    def securities(self):
        return len(self._bars)

    def advance_to(self, moment):
        if moment < self._now:
            raise ValueError("the clock does not go back")
        self._now = moment
        self._newly_known = []
        while self._handed_out < len(self._things) and self._things[self._handed_out][0] <= moment:
            thing = self._things[self._handed_out][1]
            self._newly_known.append(thing)
            self._known.add((thing.security, thing.bar_number, thing.kind))
            self._handed_out += 1

    # What became known as the clock was last moved.
    def newly_known(self):
        return list(self._newly_known)

    # The moment the next thing becomes known, or none.
    def next_instant(self):
        return self._things[self._handed_out][0] if self._handed_out < len(self._things) else None

    # A bar as far as it is known: its start and its end, its first price where that is known, its other prices where
    # they are. What is not known yet is no number.
    def bar(self, security, bar_number):
        bar = self._bars[security][bar_number]
        first = bar.open if (security, bar_number, FIRST_PRICE) in self._known else math.nan
        whole = (security, bar_number, WHOLE_BAR) in self._known
        return Bar(bar.start, bar.end, first, bar.high if whole else math.nan, bar.low if whole else math.nan, bar.close if whole else math.nan, 0, 0)

    # Whether the first price of the bar of a security that starts at a moment is known: by now, or already before the
    # clock was last moved, which leaves out what became known as it was moved.
    def first_price_is_known(self, security, start, already_before_this_instant):
        bar_number = self._number_of_the_bar_that_starts_at[security].get(start)
        if bar_number is None or (security, bar_number, FIRST_PRICE) not in self._known:
            return False
        if already_before_this_instant:
            for thing in self._newly_known:
                if thing.security == security and thing.bar_number == bar_number and thing.kind == FIRST_PRICE:
                    return False
        return True

    # The last price of the latest bar of a security that is known whole, as of the clock; no number where none is.
    def last_close(self, security):
        for bar_number in range(len(self._bars[security]) - 1, -1, -1):
            if (security, bar_number, WHOLE_BAR) in self._known:
                return self._bars[security][bar_number].close
        return math.nan

    # Whether a bar of a security that started before a moment may still become known: one is known to exist and is not
    # known whole, or the time within which every such bar is surely known has not passed.
    def a_bar_from_before_may_still_come(self, security, before, known_within=0):
        known_whole_from = None
        for bar_number, bar in enumerate(self._bars[security]):
            if bar.start >= before:
                break
            if (security, bar_number, FIRST_PRICE) in self._known and (security, bar_number, WHOLE_BAR) not in self._known:
                return True
            if (security, bar_number, WHOLE_BAR) in self._known:
                known_whole_from = bar.start
        if self._stretches is None:
            return self._now < before + known_within
        first_start, length, absent_after = self._stretches
        if before <= first_start:
            return False
        latest = first_start + ((before - 1 - first_start) // length) * length
        return known_whole_from != latest and self._now < latest + absent_after


@dataclass
class Waiting:
    place: int
    order: Order
    decided_at: int
    received_at: int
    remaining: float = 0.0
    money_left: float = None
    level: float = None
    no_bar_from: int = NEVER
    done: bool = False
    outcome: str = None
    traded: float = 0.0
    exit_of: int = None
    other_exit: object = None
    lot: object = None
    becomes: float = 1.0
    not_before: int = None
    opens_from: int = None
    decided_step: int = 0
    arrived: bool = True
    every_unit: bool = False
    used_up: set = field(default_factory=set)

    # Whether it buys; none for a weight not yet sized.
    def buys(self):
        if self.every_unit:
            return False
        if self.order.share is not None and self.money_left is None:
            return None
        return self.money_left > 0.0 if self.money_left is not None else self.remaining > 0.0


@dataclass
class Lot:
    number: int
    security: int
    units: float


@dataclass(frozen=True)
class Fill:
    moment: int
    security: int
    units: float
    price: float
    number: int
    what: str


@dataclass(frozen=True)
class Shown:
    now: int
    cash: float
    units: tuple
    fills: tuple
    waiting: tuple
    last_prices: tuple


class Run:
    def __init__(self, bars_of_each_security, design, cash, decide, moments_of_decision, splits=(), gate=None, stretches=None, dividends=()):
        self.design, self.decide = design, decide
        self.dividends, self.dividends_paid = sorted(dividends, key=moment_of), 0
        self.gate = Gate(bars_of_each_security, design.each_security_s_bars_in_order, stretches) if gate is None else gate
        securities = self.gate.securities()
        self.cash, self.units = float(cash), [0.0] * securities
        self.reported_cash, self.reported_units = float(cash), [0.0] * securities
        self.last_prices = [math.nan] * securities
        self.last_closes, self.last_fill_prices = [math.nan] * securities, [math.nan] * securities
        self.waiting, self.fills, self.reports, self.reported_fills = [], [], [], []
        self.moments_of_decision, self.decisions_asked = sorted(moments_of_decision), 0
        self.splits, self.splits_done = sorted(splits, key=moment_of), 0
        self.lots = []
        self.placed, self.instants, self.passes_at_most = 0, 0, 0
        self.shown, self.outcomes, self.orders_of_the_strategy, self.number_of_each_place = [], {}, [], {}
        self.purchases_the_cash_could_not_pay, self.short_before, self.missing_as_they_came = set(), set(), 0.0
        self.stretches, self.held_back, self.first_price_known_at = stretches, [], {}
        self.on_their_way, self.first_price_shown_at_step = [], {}
        self.step, self.settled_at_step, self.fills_at_a_price_already_shown = 0, {}, 0

    # The next instant: the smallest moment after now at which something can change. Asked of the part that holds the
    # data, of the strategy's own moments, and of what is set for a moment.
    def next_instant(self):
        candidates = []
        of_the_data = self.gate.next_instant()
        if of_the_data is not None:
            candidates.append(of_the_data)
        if self.decisions_asked < len(self.moments_of_decision):
            candidates.append(self.moments_of_decision[self.decisions_asked])
        if self.splits_done < len(self.splits):
            candidates.append(self.splits[self.splits_done].moment)
        if self.dividends_paid < len(self.dividends):
            candidates.append(self.dividends[self.dividends_paid].moment)
        if self.reports:
            candidates.append(self.reports[0][0])
        if self.on_their_way:
            candidates.append(self.on_their_way[0][0])
        if not candidates:
            return None
        if self.design.clock == "ticks" and self.gate.now() != -NEVER:
            return self.gate.now() + self.design.tick
        return min(candidates)

    def replayed(self):
        while True:
            instant = self.next_instant()
            if instant is None:
                break
            self.at(instant)
        self.end()
        return self

    # One instant: the clock is moved; the broker checks its waiting orders against what became known; what is set for
    # the instant is done; the strategy is asked where this is one of its moments. The first price of a bar that
    # starts at this very instant, where it is known at once, comes after the decision: an order decided as a bar
    # starts can fill at that bar's first price.
    def at(self, instant):
        opens_of_bars_that_start_now = self.up_to_the_question(instant)
        while self.a_decision_is_due(instant):
            self.ask(self.moments_of_decision[self.decisions_asked], instant)
            self.decisions_asked += 1
        self.after_the_answer(instant, opens_of_bars_that_start_now)

    # The first half of an instant, up to the point where the strategy is asked. It gives back the first prices of the
    # bars that start at this very instant and are known at once, which are checked only after the answer.
    def up_to_the_question(self, instant):
        self.gate.advance_to(instant)
        self.instants += 1
        things = self.gate.newly_known()
        while self.on_their_way and self.on_their_way[0][0] <= instant:
            arrived = heapq.heappop(self.on_their_way)[2]
            arrived.arrived = True
            self.note_its_first_price_points(arrived, False)
        opens_of_bars_that_start_now = [thing for thing in things if thing.kind == FIRST_PRICE and thing.happened_at == instant]
        self.check([thing for thing in things if not (thing.kind == FIRST_PRICE and thing.happened_at == instant)])
        self.splits_due(instant)
        self.dividends_due(instant)
        self.reports_due(instant)
        return opens_of_bars_that_start_now

    def a_decision_is_due(self, instant):
        return self.decisions_asked < len(self.moments_of_decision) and self.moments_of_decision[self.decisions_asked] <= instant

    def after_the_answer(self, instant, opens_of_bars_that_start_now):
        self.check(opens_of_bars_that_start_now)
        self.reports_due(instant)
        self.held_back = [held for held in self.held_back if held[2]]
        for waiting in self.waiting:
            waiting.used_up.clear()
        self.tidy_the_list()

    def tidy_the_list(self):
        self.waiting = [waiting for waiting in self.waiting if not waiting.done]

    # A dividend is paid in cash for each unit held as its day starts.
    def dividends_due(self, instant):
        while self.dividends_paid < len(self.dividends) and self.dividends[self.dividends_paid].moment <= instant:
            dividend = self.dividends[self.dividends_paid]
            self.dividends_paid += 1
            paid = self.units[dividend.security] * dividend.cash_for_each_unit
            self.cash += paid
            self.reported_cash += paid

    # ---- the broker's check of the waiting orders against what became known -------------------------------------

    def check(self, things):
        if not things:
            return
        for thing in sorted(things):
            bar = self.as_of_now(self.gate.bar(thing.security, thing.bar_number), thing.security)
            self.last_prices[thing.security] = bar.open if thing.kind == FIRST_PRICE else bar.close
            if thing.kind == WHOLE_BAR:
                self.last_closes[thing.security] = bar.close
            if thing.kind == FIRST_PRICE:
                self.first_price_known_at[(thing.security, bar.start)] = self.gate.now()
                self.first_price_shown_at_step.setdefault((thing.security, bar.start), self.step)
        if self.design.in_one_instant == "the bars' order, then sales first":
            groups, group = [], []
            for thing in sorted(things):
                if group and (group[0].happened_at, group[0].kind) != (thing.happened_at, thing.kind):
                    groups.append(group)
                    group = []
                group.append(thing)
            groups.append(group)
        else:
            groups = [sorted(things)]
        for group in groups:
            self.settle(group)

    def stages(self):
        if self.design.in_one_instant == "as placed":
            return ("every order",)
        if self.design.in_one_instant == "purchases first":
            return ("purchases", "sales")
        return ("sales that have their units", "purchases", "sales")

    # The waiting orders are gone through stage by stage, and again, until a whole pass trades nothing. A sale that is
    # short of units waits, inside the instant, for as long as a purchase of its security may still trade there; once
    # nothing more trades it sells what there is.
    def settle(self, things):
        of_each_security = {}
        place_in_the_bars = (things[0].happened_at, things[0].kind)
        self.held_back = [held for held in self.held_back if held[1] is None or held[1] > place_in_the_bars]
        for thing in things:
            of_each_security.setdefault(thing.security, []).append(thing)
            self.settled_at_step.setdefault((thing.security, thing.bar_number, thing.kind), self.step)
        self.step += 1
        passes = 0
        while True:
            passes += 1
            traded = False
            for stage in self.stages():
                for waiting in list(self.waiting):
                    if waiting.done or waiting.order.security not in of_each_security:
                        continue
                    if self.trade_where_it_can(waiting, of_each_security[waiting.order.security], stage, of_each_security, False):
                        traded = True
            if not traded or not self.design.repeated_until_nothing_trades:
                break
            if passes > MOST_PASSES:
                raise RuntimeError("the checks of one instant do not come to an end")
        for waiting in list(self.waiting):
            if not waiting.done and waiting.order.security in of_each_security and waiting.buys() is not True:
                self.trade_where_it_can(waiting, of_each_security[waiting.order.security], "sales", of_each_security, True)
        self.passes_at_most = max(self.passes_at_most, passes)

    def a_purchase_of_it_may_still_trade(self, security, things_of_each_security):
        for other in self.waiting:
            if not other.done and other.order.security == security and other.buys() is not False and self.price_point(other, things_of_each_security[security]) is not None:
                return True
        return False

    def trade_where_it_can(self, waiting, things, stage, things_of_each_security, nothing_more_will_trade):
        point = self.price_point(waiting, things)
        if point is None:
            return False
        thing, price = point
        to_be_sized = waiting.order.share is not None and waiting.money_left is None and not waiting.every_unit
        if to_be_sized:
            # A weight sized as it fills is sized at the very moment it trades, after the earlier orders of its
            # security have traded at this price point: until its turn comes, the sum is only looked at to see which
            # side it is on.
            if self.design.a_weight_sized_as_it_fills_waits_its_turn and self.an_earlier_weight_of_it_is_still_to_be_sized(waiting, things):
                return False
            sum_it_asks = self.sum_a_weight_asks(waiting, price)
            if abs(sum_it_asks) < 0.005:
                if nothing_more_will_trade or self.design.a_weight_sized_as_it_fills_waits_its_turn:
                    self.over(waiting, "nothing to trade")
                return False
            buying = sum_it_asks > 0.0
        else:
            buying = waiting.buys()
        if stage == "purchases" and not buying or stage in ("sales", "sales that have their units") and buying:
            return False
        if to_be_sized:
            waiting.money_left = sum_it_asks
        if not buying and not nothing_more_will_trade:
            wanted = -waiting.remaining * waiting.becomes if waiting.money_left is None else -waiting.money_left / (price / waiting.becomes)
            if (waiting.every_unit or wanted > self.units_it_can_sell(waiting) + BILLIONTH) and self.a_purchase_of_it_may_still_trade(waiting.order.security, things_of_each_security):
                return False
        units = self.buy(waiting, price, thing) if buying else self.sell(waiting, price, thing)
        return units != 0.0

    # The first of an instant's price points an order can trade at: the thing, and the price it gets there.
    def price_point(self, waiting, things):
        if not waiting.arrived:
            return None
        for thing in things:
            key = (thing.bar_number, thing.kind)
            if key in waiting.used_up:
                continue
            bar = self.gate.bar(thing.security, thing.bar_number)
            if self.it_had_ended_as_the_order_came(waiting, bar):
                waiting.used_up.add(key)
                continue
            if bar.start >= waiting.no_bar_from:
                self.over(waiting, "cancelled" + (" after trading in part" if waiting.traded else ""))
                return None
            price = self.price_it_gets(waiting, bar, thing.kind)
            if price is None:
                waiting.used_up.add(key)
                continue
            return thing, price
        return None

    # A bar from before a split that has taken effect, in the units of now: each of its prices divided by the units
    # one unit of its time has become since.
    def as_of_now(self, bar, security):
        become = 1.0
        for split in self.splits[: self.splits_done]:
            if split.security == security and bar.start < split.moment:
                become *= split.units_for_each_held
        if become == 1.0:
            return bar
        return Bar(bar.start, bar.end, bar.open / become, bar.high / become, bar.low / become, bar.close / become, 0, 0)

    # The price an order gets at one price point of a bar, or none: the product's rule (broker/fills.rs). At the
    # market: the bar's first price where the broker had the order as the bar started, its last where the order came
    # inside the bar. Waiting for a level: the first price where the bar opens at the level or beyond it, the order's
    # own price where the bar's range reaches the level, and for an order that came inside the bar its last price
    # where that is at the level or beyond.
    def price_it_gets(self, waiting, bar, kind):
        order, from_its_start = waiting.order, self.the_broker_had_it_as_the_bar_started(waiting, bar)
        if order.kind == "market":
            if kind == FIRST_PRICE:
                return bar.open if from_its_start else None
            if not from_its_start or self.design.a_market_order_tries_the_close_too:
                return bar.close
            return None
        buying = waiting.buys()
        comes_down = buying if order.kind == "limit" else not buying
        level = waiting.level
        through = self.design.penetration if order.kind == "limit" else 0.0
        trigger = level - through if comes_down else level + through
        if kind == FIRST_PRICE:
            if from_its_start and at_or_beyond(bar.open, level, comes_down) and at_or_beyond(bar.open, trigger, comes_down):
                return bar.open
            return None
        if not from_its_start:
            return bar.close if at_or_beyond(bar.close, trigger, comes_down) else None
        extreme = bar.low if comes_down else bar.high
        return level if at_or_beyond(extreme, trigger, comes_down) else None

    def whole(self, units):
        if self.design.units != "whole":
            return units
        return math.floor(units + BILLIONTH) if self.design.rounding == "a billionth forgiven, dust not traded" else math.floor(units)

    # A price point is found in the units of its own bar. Where the security has split since the order was placed, the
    # trade is made in the units of now: `becomes` units for each of the order's, at the price divided by it.
    def buy(self, waiting, price, thing):
        price = price / waiting.becomes
        wanted = waiting.remaining * waiting.becomes if waiting.money_left is None else waiting.money_left / price
        can_be_spent = self.cash - sum(held[0] for held in self.held_back)
        forgiving = self.design.rounding == "a billionth forgiven, dust not traded"
        in_pieces = self.design.a_fraction_short_of_cash == "buys what the cash pays"
        dust = DUST if forgiving and in_pieces else 0.0
        # Bought in one piece or not at all: a quantity with a fraction, or a sum, where units come in fractions.
        in_one_piece = not in_pieces and self.design.units == "fractional" and (waiting.money_left is not None or abs(wanted - round(wanted)) > BILLIONTH)
        the_cash_pays = can_be_spent / price if can_be_spent > dust else 0.0
        if wanted * price <= dust:
            waiting.used_up.add((thing.bar_number, thing.kind))
            self.over(waiting, "filled" if waiting.traded else "traded nothing: too little to buy a unit")
            return 0.0
        key = (thing.bar_number, thing.kind)
        way = self.design.when_cash_is_short
        short = wanted > the_cash_pays + (BILLIONTH if forgiving else 0.0)
        if not forgiving and waiting.money_left is not None:
            # The product sets the sum against the cash, not the units each buys: the two can differ in the last digit.
            short = waiting.money_left > can_be_spent
        if short:
            self.purchases_the_cash_could_not_pay.add(waiting.place)
            self.missing_as_they_came += (wanted - the_cash_pays) * price if waiting.place not in self.short_before else 0.0
            self.short_before.add(waiting.place)
        if not short:
            units = self.whole(wanted)
        elif in_one_piece:
            units = 0.0
        elif way in ("the rest is dropped", "the rest waits"):
            units = self.whole(the_cash_pays) if in_pieces else float(math.floor(the_cash_pays + BILLIONTH))
        else:
            units = 0.0
        if units > 0.0:
            spent = units * price
            if self.design.a_sum_is_spent == "to the cent":
                if not short and waiting.money_left is not None and units == wanted:
                    spent = waiting.money_left
                elif short and units == the_cash_pays:
                    spent = can_be_spent
            self.cash -= spent
            self.units[waiting.order.security] += units
            if waiting.money_left is None:
                waiting.remaining -= units / waiting.becomes
            else:
                waiting.money_left -= spent
            self.record(waiting, units, price, thing)
            if self.design.exits == "by lot":
                self.lots.append(Lot(waiting.order.number, waiting.order.security, units))
            self.place_its_exits(waiting, units)
        if not short:
            waiting.used_up.add(key)
            self.over(waiting, "filled" if waiting.traded else "traded nothing: too little to buy a unit")
        elif way == "the rest is dropped":
            waiting.used_up.add(key)
            self.over(waiting, "filled in part, the rest dropped" if waiting.traded else "traded nothing: no cash")
        elif way == "refused":
            waiting.used_up.add(key)
            self.over(waiting, "refused: not enough cash")
        return units

    def units_it_can_sell(self, waiting):
        if self.design.exits == "by lot" and waiting.exit_of is not None:
            return waiting.lot.units if waiting.lot is not None else 0.0
        return self.units[waiting.order.security]

    def sell(self, waiting, price, thing):
        price = price / waiting.becomes
        wanted = -waiting.remaining * waiting.becomes if waiting.money_left is None else -waiting.money_left / price
        units = self.whole(min(wanted, self.units_it_can_sell(waiting)))
        if waiting.every_unit:
            wanted = units = self.units[waiting.order.security]
        waiting.used_up.add((thing.bar_number, thing.kind))
        if units > 0.0:
            self.cash += units * price
            self.hold_back_what_cannot_be_spent_yet(units * price, thing)
            self.units[waiting.order.security] -= units
            if waiting.money_left is None:
                waiting.remaining += units / waiting.becomes
            self.take_from_the_lots(waiting, units)
            self.record(waiting, -units, price, thing)
            if waiting.order.closes is not None and self.design.exits == "closed by name":
                self.end_the_exits_of(waiting.order.closes, "its order was closed")
            if waiting.other_exit is not None:
                self.over(waiting.other_exit, "the other exit filled")
        if units >= wanted - BILLIONTH and not (waiting.every_unit and units == 0.0):
            self.over(waiting, "filled")
        else:
            self.over(waiting, "filled in part, the rest dropped" if units > 0.0 else "traded nothing: nothing to sell")
        return units

    # The cash of a sale that cannot pay for a purchase yet: the sum, the place in the bars from which it can, and
    # whether it is held back beyond this instant.
    def hold_back_what_cannot_be_spent_yet(self, proceeds, thing):
        way = self.design.a_sale_s_cash_can_be_spent
        if way == "from a later place in the bars":
            self.held_back.append((proceeds, (thing.happened_at, thing.kind + 0.5), False))
        elif way == "from a later bar":
            self.held_back.append((proceeds, (self.gate.bar(thing.security, thing.bar_number).end, FIRST_PRICE), True))
        elif way == "from the next instant":
            self.held_back.append((proceeds, None, False))

    # The stretch of the table's clock that starts at a moment or first after it, and the stretch a moment lies
    # strictly inside, if it does: its start.
    def stretch_at_or_after(self, moment):
        first, length = self.stretches[0], self.stretches[1]
        if moment <= first:
            return first
        whole, rest = divmod(moment - first, length)
        return first + (whole + (1 if rest else 0)) * length

    def stretch_it_is_inside(self, moment):
        first, length = self.stretches[0], self.stretches[1]
        if moment <= first:
            return None
        whole, rest = divmod(moment - first, length)
        return first + whole * length if rest else None

    # The two rules that say which of a bar's price points an order can have. Told the moment the order arrived, the
    # broker sets it against the bar's end and its start. Told the order's first price points instead, it sets the
    # bar's start against two stretches worked out as the order arrived, and holds no moment inside a stretch.
    def it_had_ended_as_the_order_came(self, waiting, bar):
        if waiting.not_before is not None:
            return bar.start < waiting.not_before
        return bar.end <= waiting.received_at

    # Whether an order can have a bar's first price. One rule holds whatever the design: never where the order arrived
    # after that price had become known, since its decision may then have been shown it.
    def the_broker_had_it_as_the_bar_started(self, waiting, bar):
        if waiting.opens_from is not None:
            return bar.start >= waiting.opens_from
        if waiting.received_at <= bar.start:
            return True
        if waiting.received_at > self.first_price_known_at.get((waiting.order.security, bar.start), self.gate.now()):
            return False
        if self.first_price_shown_at_step.get((waiting.order.security, bar.start), self.step) < waiting.decided_step:
            return False
        way = self.design.a_bar_s_first_price_goes_to
        if way == "an order the broker had before that price was known":
            return True
        if way == "an order that came in the first half of the bar":
            return waiting.received_at - bar.start <= (bar.end - bar.start) // 2
        return waiting.received_at - self.design.grace <= bar.start

    def record(self, waiting, units, price, thing):
        now = self.gate.now()
        waiting.traded += abs(units)
        self.last_fill_prices[waiting.order.security] = price
        if self.settled_at_step.get((thing.security, thing.bar_number, thing.kind), self.step) < waiting.decided_step:
            self.fills_at_a_price_already_shown += 1
        fill = Fill(now, waiting.order.security, units, price, waiting.order.number, waiting.order.kind if waiting.exit_of is None else waiting.order.kind + " exit")
        self.fills.append(fill)
        heapq.heappush(self.reports, (now + self.design.report_delay, len(self.fills) - 1))

    # An order is over, in exactly one way.
    def over(self, waiting, outcome):
        if waiting.done:
            return
        waiting.done, waiting.outcome = True, outcome
        self.outcomes.setdefault(waiting.place, []).append(outcome)

    def placed_as_waiting(self, order, decided_at, received_at, **what):
        self.placed += 1
        self.number_of_each_place[self.placed] = (order.number, what.get("exit_of") is not None)
        waiting = Waiting(self.placed, order, decided_at, received_at, level=order.price, decided_step=self.step, **what)
        if self.design.the_broker_is_told == "the first price points it can have":
            if received_at <= self.gate.now():
                self.note_its_first_price_points(waiting, True)
            else:
                waiting.arrived = False
                heapq.heappush(self.on_their_way, (received_at, waiting.place, waiting))
        self.waiting.append(waiting)
        return waiting

    # An order's first price points, worked out once, at the instant it reaches the broker, from the table's clock and
    # from what is known at that instant: the stretch before which no bar can fill it, and the first stretch whose
    # first price it can have. That is the stretch it arrived inside where that stretch's first price is not known yet
    # and the design lets a late order have it; otherwise the next stretch. An order decided at this very instant has
    # been shown what became known at it; an order decided earlier, which only arrives now, has not.
    def note_its_first_price_points(self, waiting, decided_at_this_instant):
        arrived_at = waiting.received_at
        inside = self.stretch_it_is_inside(arrived_at)
        waiting.not_before = inside if inside is not None else self.stretch_at_or_after(arrived_at)
        waiting.opens_from = self.stretch_at_or_after(arrived_at)
        if inside is None or self.gate.first_price_is_known(waiting.order.security, inside, not decided_at_this_instant):
            return
        way = self.design.a_bar_s_first_price_goes_to
        if way == "an order the broker had before that price was known":
            waiting.opens_from = inside
        elif way == "an order that came in the first half of the bar" and arrived_at - inside <= self.stretches[1] // 2:
            waiting.opens_from = inside
        elif way == "an order the broker had as the bar started" and arrived_at - self.design.grace <= inside:
            waiting.opens_from = inside

    # ---- exits ----------------------------------------------------------------------------------------------------

    # The exits of a purchase are sales of the units it bought, which the broker has from the instant of the purchase:
    # a stop at the stop-loss, a limit at the take-profit. Where one fills, the other is over.
    def place_its_exits(self, waiting, units):
        order, now = waiting.order, self.gate.now()
        placed = []
        lot = self.lots[-1] if self.design.exits == "by lot" and self.lots else None
        for level, kind in ((order.stop_loss, "stop"), (order.take_profit, "limit")):
            if level is None:
                continue
            exit_order = Order(order.number, order.security, -units, kind, level)
            placed.append(self.placed_as_waiting(exit_order, waiting.decided_at, now, remaining=-units, exit_of=order.number, lot=lot))
            # An exit is part of the order that set it: it was decided when that order was. Counted as decided when it
            # was placed, an exit already beyond its level as the position is taken, which fills there and then by the
            # product's own rule, was counted as a fill at a price already shown (found on 2026-12-02).
            placed[-1].decided_step = waiting.decided_step
        if len(placed) == 2:
            placed[0].other_exit, placed[1].other_exit = placed[1], placed[0]

    def end_the_exits_of(self, number, why):
        for waiting in self.waiting:
            if waiting.exit_of == number and not waiting.done:
                self.over(waiting, why)

    # A sale takes units from the oldest lots; an exit takes them from its own lot. A lot emptied by another sale ends
    # its exits.
    def take_from_the_lots(self, waiting, units):
        if self.design.exits != "by lot":
            return
        left = units
        own = waiting.exit_of is not None and waiting.lot is not None
        lots = [waiting.lot] if own else [lot for lot in self.lots if lot.security == waiting.order.security and lot.units > BILLIONTH]
        for lot in lots:
            taken = min(left, lot.units)
            lot.units -= taken
            left -= taken
            if lot.units <= BILLIONTH:
                for other in self.waiting:
                    if other.lot is lot and other is not waiting and not other.done and other is not waiting.other_exit:
                        self.over(other, "its lot was sold")
            if left <= BILLIONTH:
                break

    # ---- weights --------------------------------------------------------------------------------------------------

    def worth_as_known(self):
        worth = self.reported_cash
        for security, units in enumerate(self.reported_units):
            if units != 0.0 and not math.isnan(self.last_prices[security]):
                worth += units * self.last_prices[security]
        return worth

    def held_in(self, security):
        price = self.last_prices[security]
        if self.design.a_holding_is_valued_at == "its last close known, or its last fill":
            price = self.last_closes[security] if not math.isnan(self.last_closes[security]) else self.last_fill_prices[security]
            return 0.0 if math.isnan(price) or self.reported_units[security] == 0.0 else self.reported_units[security] * price
        return 0.0 if math.isnan(price) else self.reported_units[security] * price

    # A weight becomes an order in money: the share wanted of the account's worth, less what is held in the security,
    # less what earlier weight orders of it still have on their way.
    def weight_placed(self, order, decided_at, received_at):
        way, on_its_way = self.design.a_weight_stated_again, 0.0
        buys_on_its_way, sells_every_unit_on_its_way = False, False
        for earlier in self.waiting:
            if earlier.done or earlier.order.share is None or earlier.order.security != order.security:
                continue
            if way == "kept":
                on_its_way += earlier.money_left
                continue
            may_still_fill = self.gate.a_bar_from_before_may_still_come(order.security, received_at, self.design.known_within)
            if way == "replaced" and may_still_fill:
                if earlier.every_unit:
                    on_its_way -= self.held_in(order.security)
                    sells_every_unit_on_its_way = True
                else:
                    on_its_way += earlier.money_left
                    buys_on_its_way = buys_on_its_way or earlier.money_left > 0.0
                continue
            if way == "replaced, even where it may still fill" and may_still_fill:
                on_its_way += earlier.money_left
            earlier.no_bar_from = min(earlier.no_bar_from, received_at)
            if not may_still_fill:
                self.over(earlier, "replaced by a weight stated again" + (" after trading in part" if earlier.traded else ""))
        if self.design.a_weight_of_nought == "sells every unit" and order.share == 0.0:
            # The product's rule: every unit is sold, where there is one to sell or one on its way, and none already
            # being sold.
            if buys_on_its_way or (self.reported_units[order.security] > 0.0 and not sells_every_unit_on_its_way):
                self.placed_as_waiting(order, decided_at, received_at, every_unit=True)
            return
        placed = self.placed_as_waiting(order, decided_at, received_at)
        if way != "sized as it fills" and self.design.a_holding_is_valued_at == "its last close known, or its last fill":
            # The product's sum, written as the product writes it: a weight of one spends the cash to the cent.
            held_in_the_others = 0.0
            for security in range(len(self.reported_units)):
                if security != order.security:
                    held_in_the_others += self.held_in(security)
            placed.money_left = order.share * (self.reported_cash + held_in_the_others) - (1.0 - order.share) * self.held_in(order.security) - on_its_way
            if placed.money_left == 0.0:
                self.over(placed, "nothing to trade")
        elif way != "sized as it fills":
            placed.money_left = order.share * self.worth_as_known() - self.held_in(order.security) - on_its_way
            if abs(placed.money_left) < 0.005:
                self.over(placed, "nothing to trade")

    # A weight sized as it fills: from the account as it stands at that instant, with its own security at the price it
    # fills at.
    # Whether an order of an earlier weight of the same security is still to be sized at this price point. A weight
    # sized as it fills must wait for it: sales are checked before purchases, so a later weight that sells would
    # otherwise trade before an earlier one that buys, and the earlier would then undo it.
    def an_earlier_weight_of_it_is_still_to_be_sized(self, waiting, things):
        for other in self.waiting:
            if other.place >= waiting.place:
                break
            if not other.done and other.order.security == waiting.order.security and other.order.share is not None and other.money_left is None and not other.every_unit and self.price_point(other, things) is not None:
                return True
        return False

    def sum_a_weight_asks(self, waiting, price):
        worth = self.cash
        for security, units in enumerate(self.units):
            if units != 0.0 and security == waiting.order.security:
                worth += units * price
            elif units != 0.0 and not math.isnan(self.last_prices[security]):
                worth += units * self.last_prices[security]
        return waiting.order.share * worth - self.units[waiting.order.security] * price

    # ---- splits ---------------------------------------------------------------------------------------------------

    def splits_due(self, instant):
        while self.splits_done < len(self.splits) and self.splits[self.splits_done].moment <= instant:
            split = self.splits[self.splits_done]
            way, became = self.design.a_split_with_a_bar_not_known, split.units_for_each_held
            waits_in_it = [waiting for waiting in self.waiting if waiting.order.security == split.security and not waiting.done]
            if way == "the run stops" and waits_in_it and self.gate.a_bar_from_before_may_still_come(split.security, split.moment, self.design.known_within):
                raise StopsTheRun("an order waits in a security whose units change while a bar from before the change may not be known yet")
            self.splits_done += 1
            self.units[split.security] *= became
            self.reported_units[split.security] *= became
            if not math.isnan(self.last_prices[split.security]):
                self.last_prices[split.security] /= became
            self.last_closes[split.security] /= became
            self.last_fill_prices[split.security] /= became
            for lot in self.lots:
                if lot.security == split.security:
                    lot.units *= became
            for waiting in waits_in_it:
                if way == "the fill is adjusted" and self.gate.a_bar_from_before_may_still_come(split.security, split.moment, self.design.known_within):
                    waiting.no_bar_from = min(waiting.no_bar_from, split.moment)
                    waiting.becomes *= became
                else:
                    self.over(waiting, "cancelled: its security's units changed" + (" after trading in part" if waiting.traded else ""))

    # ---- what the strategy is shown, and what it answers -----------------------------------------------------------

    def reports_due(self, instant):
        while self.reports and self.reports[0][0] <= instant:
            fill = self.fills[heapq.heappop(self.reports)[1]]
            self.reported_cash -= fill.units * fill.price
            self.reported_units[fill.security] += fill.units
            self.reported_fills.append(fill)
        # Once every fill is reported, what was reported is the account itself. Without this line the two drift apart
        # in the last digit where a sum is spent to the cent, since the report counts units times the price.
        if not self.reports and self.design.a_sum_is_spent == "to the cent":
            self.reported_cash, self.reported_units = self.cash, list(self.units)

    # The strategy is asked the decision set for a moment, at an instant: the same, where the clock jumps.
    def ask(self, set_for, instant):
        self.take(self.decide(self.what_is_shown(set_for)), instant)

    # What a strategy is shown as it is asked: the account as reported to it, the fills reported since it was last
    # asked, the orders still with the broker, and each security's last known price.
    def what_is_shown(self, set_for):
        waiting = tuple((each.order.number, each.order.security, each.remaining if each.money_left is None else each.money_left) for each in self.waiting if not each.done)
        shown = Shown(set_for, self.reported_cash, tuple(self.reported_units), tuple(self.reported_fills), waiting, tuple(self.last_prices))
        self.reported_fills = []
        self.shown.append(shown)
        self.step += 1
        return shown

    # What the strategy answered is taken: its cancels, then its orders, each on its way to the broker.
    def take(self, decided, instant):
        received_at = instant + self.design.latency
        for number in decided.cancelled:
            for each in self.waiting:
                if each.order.number == number and not each.done:
                    each.no_bar_from = min(each.no_bar_from, received_at)
        for order in decided.orders:
            self.orders_of_the_strategy.append(order.number)
            if order.share is not None:
                self.weight_placed(order, instant, received_at)
            elif order.money is not None:
                self.placed_as_waiting(order, instant, received_at, money_left=order.money)
            else:
                self.placed_as_waiting(order, instant, received_at, remaining=order.units)

    def end(self):
        for waiting in self.waiting:
            if not waiting.done:
                why = "cancelled" if waiting.no_bar_from < NEVER else "still waiting as the data ends"
                self.over(waiting, why + (" after trading in part" if waiting.traded else ""))


def moment_of(split):
    return split.moment


# Decisions made beforehand: at each moment, what is answered whatever is shown.
class DecidedBeforehand:
    def __init__(self, at_each_moment):
        self.at_each_moment = at_each_moment

    def __call__(self, shown):
        return self.at_each_moment.get(shown.now, Decided())


def replayed(bars_of_each_security, design, cash, at_each_moment, splits=()):
    return Run(bars_of_each_security, design, cash, DecidedBeforehand(at_each_moment), list(at_each_moment), splits).replayed()

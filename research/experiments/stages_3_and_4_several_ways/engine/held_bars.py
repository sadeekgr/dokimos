# An experiment, not the product. Stage 3 written afresh, part 1: the part that holds the bars and the clock.
#
# It is the only part that holds the bars, and the only one that holds the run's clock. Two rules make it a gate:
#   - only `advance_to` moves the clock, only forward, and never past a moment at which a price becomes known;
#   - no question to it names a time. Every answer is as of the clock: a bar of which nothing is known yet cannot be
#     had at all, and one known in part gives its first price and nothing else.
# The loop holds this part and moves it. Every other part is handed `KnownBars`, which can ask and cannot move.
#
# Each bar gives two price points: its first price, and its other prices (highest, lowest, last). Each becomes known
# at its own moment, stated by the table. A security's bars take effect in the order they happened: a bar waits until
# every stretch before it holds a known bar or is known to be empty (rule 2 of step 0.1, research/plan_of_changes.md).
#
# An instant has two halves. A first price known the very moment its bar starts is handed out only once the strategy
# has answered: an order decided as a bar starts can fill at that bar's first price, so the strategy must not have been
# shown it. No real table is so; today's engine takes every table to be so.
#
# How the next price point is found is the one thing built in two ways here:
#   BarsPutInOrderBeforeTheRun  every price point of every security is put in one list and sorted before the run
#   BarsMergedAsTheRunGoes      each security keeps its own place, and the earliest of them is taken from a heap
import bisect
import heapq
import math
from dataclasses import dataclass

NEVER = 1 << 62
OTHER_PRICES, FIRST_PRICE, OFFICIAL_PRICE = 0, 1, 2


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


# One thing that becomes known: a bar's first price, its other prices, or a price an account is valued at. `happened_at`
# is its place in the bars' own time: the bar's start for a first price, its end for the others.
@dataclass(frozen=True, order=True)
class PricePoint:
    happened_at: int
    kind: int
    security: int
    bar_number: int


@dataclass(frozen=True)
class OfficialPrice:
    known_at: int
    made_at: int
    price: float


class ClockMovedWrongly(Exception):
    pass


class NotKnownYet(Exception):
    pass


# The price points of one security's bars, in the order they take effect, each with its moment.
class PricePointsOfASecurity:
    def __init__(self, security, bars, table_clock):
        self.security, self.bars, self.table_clock = security, bars, table_clock
        self.bar_number, self.settled, self.expected, self.other_prices_at = 0, -NEVER, table_clock.first_stretch(), None

    def following(self):
        if self.other_prices_at is not None:
            moment, bar = self.other_prices_at, self.bars[self.bar_number]
            self.other_prices_at, self.bar_number = None, self.bar_number + 1
            return moment, PricePoint(bar.end, OTHER_PRICES, self.security, self.bar_number - 1)
        if self.bar_number >= len(self.bars):
            return None
        bar = self.bars[self.bar_number]
        if bar.start < self.expected:
            raise ValueError("the bars of a security come in the order they start, one for each stretch of their table")
        if bar.first_price_known_at < bar.start or bar.other_prices_known_at < bar.end:
            raise ValueError("a bar states a price as known before it was made")
        if bar.start > self.expected:
            # Stretches with no bar lie before this one. The last of them is known to be empty the latest.
            self.settled = max(self.settled, self.table_clock.known_empty_from(self.table_clock.before(bar.start)))
        first = max(self.settled, bar.first_price_known_at)
        self.other_prices_at = max(first, bar.other_prices_known_at)
        self.settled, self.expected = self.other_prices_at, self.table_clock.after(bar.start)
        return first, PricePoint(bar.start, FIRST_PRICE, self.security, self.bar_number)


# The prices one security is valued at, in the order they became known.
class OfficialPricesOfASecurity:
    def __init__(self, security, prices):
        self.security, self.prices, self.number = security, prices, 0

    def following(self):
        if self.number >= len(self.prices):
            return None
        price = self.prices[self.number]
        if self.number > 0 and price.known_at < self.prices[self.number - 1].known_at:
            raise ValueError("the prices an account is valued at come in the order they became known")
        self.number += 1
        return price.known_at, PricePoint(price.made_at, OFFICIAL_PRICE, self.security, self.number - 1)


class HeldBars:
    def __init__(self, bars_of_each_security, table_clock, valued_on=None):
        self._bars, self._table_clock, self._valued_on = bars_of_each_security, table_clock, valued_on
        self._starts = [[bar.start for bar in bars] for bars in bars_of_each_security]
        securities = len(bars_of_each_security)
        # What is known of a security: how many of its bars have their first price known, and how many are known whole.
        self._with_first_price, self._whole = [0] * securities, [0] * securities
        self._now, self.moved = -NEVER, 0
        self._newly_known, self._newly_valued, self._after_the_question = [], [], []

    def streams(self):
        streams = [PricePointsOfASecurity(security, bars, self._table_clock) for security, bars in enumerate(self._bars)]
        if self._valued_on is not None:
            streams.extend(OfficialPricesOfASecurity(security, prices) for security, prices in enumerate(self._valued_on))
        return streams

    # ---- the clock: moved here, and nowhere else -----------------------------------------------------------------

    def advance_to(self, moment):
        if moment < self._now:
            raise ClockMovedWrongly("the clock does not go back")
        if self._after_the_question:
            raise ClockMovedWrongly("the instant before this one was left unfinished")
        upcoming = self.next_instant()
        if upcoming is not None and upcoming < moment:
            raise ClockMovedWrongly("the clock was moved past a moment at which a price becomes known")
        self._now, self.moved = moment, self.moved + 1
        self._newly_known, self._newly_valued = [], []
        while True:
            upcoming = self.next_instant()
            if upcoming is None or upcoming > moment:
                break
            point = self.taken()
            if point.kind == OFFICIAL_PRICE:
                self._newly_valued.append(point)
            elif point.kind == FIRST_PRICE and point.happened_at == moment:
                self._after_the_question.append(point)
            else:
                self.mark(point)
                self._newly_known.append(point)

    def mark(self, point):
        if point.kind == FIRST_PRICE:
            self._with_first_price[point.security] = point.bar_number + 1
        else:
            self._whole[point.security] = point.bar_number + 1

    # The second half of an instant: the first prices of the bars that start at this very instant.
    def known_once_the_question_is_answered(self):
        points, self._after_the_question = self._after_the_question, []
        for point in points:
            self.mark(point)
        self._newly_known = self._newly_known + points
        return points

    # ---- what is known, as of the clock ---------------------------------------------------------------------------

    def now(self):
        return self._now

    def securities(self):
        return len(self._bars)

    def table_clock(self):
        return self._table_clock

    def newly_known(self):
        return list(self._newly_known)

    def newly_valued(self):
        return [(point.security, self._valued_on[point.security][point.bar_number]) for point in self._newly_valued]

    def is_valued_on_its_bars(self):
        return self._valued_on is None

    def bar(self, security, bar_number):
        bar = self._bars[security][bar_number]
        if bar_number < self._whole[security]:
            return bar
        if bar_number < self._with_first_price[security]:
            return Bar(bar.start, bar.end, bar.open, math.nan, math.nan, math.nan, bar.first_price_known_at, NEVER)
        raise NotKnownYet("nothing is known yet of this bar")

    # Whether a bar of a security that started before a moment may still become known: one is known in part, or the
    # latest stretch before that moment holds no known bar and is not yet known to be empty.
    def a_bar_from_before_may_still_come(self, security, before):
        starts, whole = self._starts[security], self._whole[security]
        if self._with_first_price[security] > whole and starts[whole] < before:
            return True
        # A bar that starts at this very instant, its first price held back until the strategy has answered, is under
        # way all the same.
        for point in self._after_the_question:
            if point.security == security and point.happened_at < before:
                return True
        latest = self._table_clock.latest_before(before)
        if latest is None:
            return False
        last_known_whole = min(whole, bisect.bisect_left(starts, before)) - 1
        if last_known_whole >= 0 and starts[last_known_whole] == latest:
            return False
        return self._now < self._table_clock.known_empty_from(latest)


class BarsPutInOrderBeforeTheRun(HeldBars):
    def __init__(self, bars_of_each_security, table_clock, valued_on=None):
        super().__init__(bars_of_each_security, table_clock, valued_on)
        points = []
        for stream in self.streams():
            following = stream.following()
            while following is not None:
                points.append(following)
                following = stream.following()
        points.sort()
        self._points, self._handed_out = points, 0

    def next_instant(self):
        return self._points[self._handed_out][0] if self._handed_out < len(self._points) else None

    def taken(self):
        self._handed_out += 1
        return self._points[self._handed_out - 1][1]


class BarsMergedAsTheRunGoes(HeldBars):
    def __init__(self, bars_of_each_security, table_clock, valued_on=None):
        super().__init__(bars_of_each_security, table_clock, valued_on)
        self._streams, self._front = self.streams(), []
        for place in range(len(self._streams)):
            self.put_its_next_at_the_front(place)

    def put_its_next_at_the_front(self, place):
        following = self._streams[place].following()
        if following is not None:
            heapq.heappush(self._front, (following[0], following[1], place))

    def next_instant(self):
        return self._front[0][0] if self._front else None

    def taken(self):
        point, place = heapq.heappop(self._front)[1:]
        self.put_its_next_at_the_front(place)
        return point


# What every part but the loop is handed: it can ask what is known, and has nothing to move the clock with.
class KnownBars:
    def __init__(self, held):
        self._held = held

    def now(self):
        return self._held.now()

    def securities(self):
        return self._held.securities()

    def table_clock(self):
        return self._held.table_clock()

    def bar(self, security, bar_number):
        return self._held.bar(security, bar_number)

    def a_bar_from_before_may_still_come(self, security, before):
        return self._held.a_bar_from_before_may_still_come(security, before)

    def is_valued_on_its_bars(self):
        return self._held.is_valued_on_its_bars()


# The guard of rule 2: whether every bar's first price is known no sooner than the other prices of the bar before it.
def known_in_the_order_of_their_bars(bars):
    for earlier, later in zip(bars, bars[1:]):
        if later.first_price_known_at < earlier.other_prices_known_at or later.first_price_known_at < earlier.first_price_known_at:
            return False
    return True

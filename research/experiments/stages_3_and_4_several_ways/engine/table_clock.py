# An experiment, not the product. Stage 3 written afresh: the clock of a table of bars.
#
# A table of bars has stretches of time, one for each bar it can hold: the minutes of a table of one-minute bars, the
# sessions of a table of daily bars. The table states them, and states for each the moment by which a bar of it is
# known at the latest. Two things need that:
#   - a stretch with no bar is known to be empty only from that moment. Before it, nobody can tell an empty stretch
#     from a bar that is published late;
#   - an order is told, as it reaches the broker, the first stretches it can fill in. After that the broker holds no
#     moment inside a stretch.
# A table that states none of this is refused: orders cannot fill on it (rule 2 of step 0.1, research/plan_of_changes.md).
import bisect

NEVER = 1 << 62


# Stretches of one length that follow each other with no gap: the first starts at `first`. A stretch with no bar is
# known to be empty `known_within` after it starts.
class StretchesOfOneLength:
    def __init__(self, first, length, known_within):
        self.first, self.length, self.known_within = first, length, known_within

    def first_stretch(self):
        return self.first

    # The start of the stretch that starts at a moment, or first after it.
    def at_or_after(self, moment):
        if moment <= self.first:
            return self.first
        whole, rest = divmod(moment - self.first, self.length)
        return self.first + (whole + (1 if rest else 0)) * self.length

    # The start of the stretch a moment lies strictly inside, or none.
    def inside(self, moment):
        if moment <= self.first:
            return None
        whole, rest = divmod(moment - self.first, self.length)
        return self.first + whole * self.length if rest else None

    # The start of the latest stretch that starts before a moment, or none.
    def latest_before(self, moment):
        if moment <= self.first:
            return None
        return self.first + ((moment - 1 - self.first) // self.length) * self.length

    def before(self, start):
        return start - self.length

    def after(self, start):
        return start + self.length

    def known_empty_from(self, start):
        return start + self.known_within


# Stretches listed one by one, as the sessions of a calendar are: each with its start, its end, and the moment by which
# a bar of it is known at the latest. Between two of them there can be a gap, as a night is.
class StretchesListed:
    def __init__(self, starts, ends, known_by):
        if list(starts) != sorted(starts):
            raise ValueError("the stretches of a table are listed in the order they start")
        self.starts, self.ends, self.known_by = list(starts), list(ends), list(known_by)

    def first_stretch(self):
        return self.starts[0]

    def at_or_after(self, moment):
        place = bisect.bisect_left(self.starts, moment)
        return self.starts[place] if place < len(self.starts) else NEVER

    def inside(self, moment):
        place = bisect.bisect_left(self.starts, moment) - 1
        return self.starts[place] if place >= 0 and moment < self.ends[place] else None

    def latest_before(self, moment):
        place = bisect.bisect_left(self.starts, moment) - 1
        return self.starts[place] if place >= 0 else None

    def place_of(self, start):
        place = bisect.bisect_left(self.starts, start)
        if place >= len(self.starts) or self.starts[place] != start:
            raise ValueError("a bar starts at a moment that is no stretch of its table")
        return place

    def before(self, start):
        return self.starts[self.place_of(start) - 1]

    def after(self, start):
        place = self.place_of(start) + 1
        return self.starts[place] if place < len(self.starts) else NEVER

    def known_empty_from(self, start):
        return self.known_by[self.place_of(start)]

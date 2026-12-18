# An experiment, not the product. Stage 4, part 1: what a strategy declared it reads, served by the run's clock.
#
# It stands in for the Context as the gate (step 5 of the plan of changes). Its one job: what may be known, by whom, at
# a moment. A strategy declares what it reads, by name: which values, of which securities, how far back. The declared
# rows are loaded once, each with the moment it became known. At each question the rows known by then are cut out and
# handed over. Anything not declared is refused, naming what was declared. It computes nothing.
#
# It is built in several ways, to be set side by side:
#   whose moment            RowsByTheRunSClock reads the run's clock, which it cannot move, and no read names a time.
#                           RowsToldTheMoment is told the moment by whoever asks, as today's Context is.
#   how the cut is found    by bisection among the moments the rows became known; or by a place that only moves
#                           forward, which a clock that only moves forward makes possible.
#   what is handed          copies of the rows, which hold nothing else; or cuts of the loaded table, which are quicker
#                           and leave a way back to the whole table.
import bisect

import numpy as np


class NotDeclared(Exception):
    pass


class LoadedRows:
    def __init__(self, columns, known_from, back):
        if len(known_from) > 1 and not bool(np.all(known_from[1:] >= known_from[:-1])):
            raise ValueError("rows are loaded in the order they became known")
        self.columns, self.known_from, self.back = columns, known_from, back
        self.moments, self.place = known_from.tolist(), 0


class DeclaredRows:
    def __init__(self, finds="by bisection", hands="copies"):
        self.finds, self.hands, self.reads, self.asked = finds, hands, {}, 0

    # A read is declared and loaded: for each security, its columns in the order their rows became known, the moment
    # each row became known, and how many rows back the strategy may look.
    def declare(self, name, of_each_security, back):
        self.reads[name] = {security: LoadedRows({column: values for column, values in columns.items() if column != "known_from"}, columns["known_from"], back) for security, columns in of_each_security.items()}

    def rows_declared(self, name):
        if name not in self.reads:
            raise NotDeclared(f"this strategy declared no read named {name}: it declared {', '.join(sorted(self.reads)) or 'none'}")
        return self.reads[name]

    def how_far_back(self, name):
        for rows in self.rows_declared(name).values():
            return rows.back
        return 0

    def known_by(self, name, security, moment):
        loaded = self.rows_declared(name)
        if security not in loaded:
            raise NotDeclared(f"the read {name} was not declared for {security}")
        rows = loaded[security]
        self.asked += 1
        if self.finds == "by bisection":
            known = bisect.bisect_right(rows.moments, moment)
        else:
            if rows.place > 0 and rows.moments[rows.place - 1] > moment:
                raise ValueError("a place that only moves forward was asked for an earlier moment")
            while rows.place < len(rows.moments) and rows.moments[rows.place] <= moment:
                rows.place += 1
            known = rows.place
        first = max(0, known - rows.back)
        handed = {column: values[first:known] for column, values in rows.columns.items()}
        handed["known_from"] = rows.known_from[first:known]
        if self.hands == "copies":
            handed = {column: values.copy() for column, values in handed.items()}
        # What is handed can be read and not written: two calculations may be handed the same rows.
        for values in handed.values():
            values.flags.writeable = False
        return handed


# The rows as of the run's clock. `clock` is anything that says `now()`: the reader's face of the part that holds the
# bars. No read names a time, so no read can name a wrong one.
class RowsByTheRunSClock(DeclaredRows):
    def __init__(self, clock, finds="by bisection", hands="copies"):
        super().__init__(finds, hands)
        self.clock = clock

    def at_the_question(self, shown):
        pass

    def rows(self, name, security):
        return self.known_by(name, security, self.clock.now())


# The rows as of a moment it is told, as today's Context is made for a moment: whoever asks the strategy tells it the
# moment of the question first.
class RowsToldTheMoment(DeclaredRows):
    def __init__(self, finds="by bisection", hands="copies"):
        super().__init__(finds, hands)
        self.moment = None

    def at_the_question(self, shown):
        self.moment = shown.now

    def rows(self, name, security):
        return self.known_by(name, security, self.moment)

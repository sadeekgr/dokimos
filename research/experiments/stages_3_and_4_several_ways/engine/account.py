# An experiment, not the product. Stage 3 written afresh, part 4: the account.
#
# One balance sheet: cash, and units of each security. The broker asks it two things before a trade: the most a
# purchase can spend, and the most units a sale can sell. It is built in two ways.
#
#   AccountWithThreeLimits  today's account. Its limits are written into it: a purchase spends at most the cash, a sale
#                           sells at most what is held, and so the cash never goes below nought.
#   AccountHeldToOneTest    step 3 of the plan of changes. One test in place of the three limits: after a trade, the
#                           account's own money must be at least what is required. Cash below nought is a loan, units
#                           below nought are a short. What is required is a percentage of what is held, a model with
#                           its settings. With 100% required and no short selling the test gives today's three limits,
#                           and is written so that it gives them to the last digit.
#
# Its own money: cash, plus what it holds, less what it is short of, each at the price its holding is valued at.
from dataclasses import dataclass


class AccountWithThreeLimits:
    def __init__(self, cash, securities):
        self.cash, self.units = float(cash), [0.0] * securities

    def most_a_purchase_can_spend(self, security, price, valued):
        return self.cash

    def most_units_a_sale_can_sell(self, security, price, valued):
        return self.units[security]

    def bought(self, security, units, spent):
        self.cash -= spent
        self.units[security] += units

    def sold(self, security, units, received):
        self.cash += received
        self.units[security] -= units

    def paid(self, cash):
        self.cash += cash

    def each_unit_becomes(self, security, units_for_each_held):
        self.units[security] *= units_for_each_held


# The margin model `by_percentage`: how much of its own money the account must have for what it holds. Each number is a
# percentage of the value held: as a purchase is made, while it is held, as a short sale is made, while short. Below
# `least_to_borrow` of its own money the account borrows nothing, and below `least_to_sell_short` it sells nothing
# short.
@dataclass(frozen=True)
class MarginByPercentage:
    for_a_purchase: float = 100.0
    while_held: float = 100.0
    for_a_short_sale: float = 100.0
    while_short: float = 100.0
    least_to_borrow: float = 0.0
    least_to_sell_short: float = 0.0


AS_TODAY = MarginByPercentage()
# The US rules, as one profile: half of a purchase from its own money, a quarter while held; half and 30% for a short;
# 2,000 dollars as the least.
US_RULES = MarginByPercentage(50.0, 25.0, 50.0, 30.0, 2_000.0, 2_000.0)


class AccountHeldToOneTest(AccountWithThreeLimits):
    def __init__(self, cash, securities, margin=AS_TODAY, short_selling="never"):
        super().__init__(cash, securities)
        self.margin, self.short_selling = margin, short_selling

    # What is held and what is short, in money: each holding at the price it is valued at, and the security being
    # traded at the price of the trade.
    def held_and_short(self, valued, security=None, price=None):
        held, short = 0.0, 0.0
        for each, units in enumerate(self.units):
            if units == 0.0:
                continue
            at = price if each == security else valued.price_to_value(each)
            if at != at:
                continue
            if units > 0.0:
                held += units * at
            else:
                short -= units * at
        return held, short

    def own_money(self, valued):
        held, short = self.held_and_short(valued)
        return self.cash + held - short

    def required(self, valued):
        held, short = self.held_and_short(valued)
        return held * self.margin.while_held / 100.0 + short * self.margin.while_short / 100.0

    # A purchase first buys back what the account is short of in the security, which the test always lets it do, since
    # that lowers what is required. Beyond that it may spend, of its own money and of a loan, as far as the test holds
    # after the trade:   own money >= for_a_purchase x held + while_short x short
    # which, with own money = cash + held - short, gives the sum below. At 100% it is the cash itself: held is
    # multiplied by nought, and nothing is added to the cash and taken away again.
    def most_a_purchase_can_spend(self, security, price, valued):
        held, short = self.held_and_short(valued, security, price)
        buys_back = -self.units[security] * price if self.units[security] < 0.0 else 0.0
        part = self.margin.for_a_purchase / 100.0
        if self.cash + held - short < self.margin.least_to_borrow:
            part = 1.0
        room = (self.cash - buys_back) / part + held * (1.0 - part) / part - (short - buys_back) * (1.0 + self.margin.while_short / 100.0) / part
        return buys_back + max(room, 0.0) if buys_back > 0.0 else room

    # A sale first sells what is held. Where short selling is allowed, it may go on below nought as far as the test
    # holds after the trade:   own money >= while_held x held + for_a_short_sale x short
    def most_units_a_sale_can_sell(self, security, price, valued):
        has = max(self.units[security], 0.0)
        if self.short_selling == "never":
            return has
        held, short = self.held_and_short(valued, security, price)
        own = self.cash + held - short
        if own < self.margin.least_to_sell_short:
            return has
        held_after = held - has * price
        room = (own - held_after * self.margin.while_held / 100.0) / (self.margin.for_a_short_sale / 100.0) - short
        return has + max(room, 0.0) / price

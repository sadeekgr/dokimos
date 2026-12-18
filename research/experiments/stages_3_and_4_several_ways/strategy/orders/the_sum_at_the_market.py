# How a strategy orders: what it wants to hold of each security, a part of its account, becomes a market order for the
# sum of money that is missing or too much. It is the strategy's own part, not the broker's: another part could order
# with a limit, or in units, from the same wishes.
#
# The sum: the part wanted of the account's worth, less what is held in the security, less what this strategy's own
# orders of it still have on their way. Each holding counts at the worth the account is shown. A part of nought takes
# back the purchases still waiting and sells the units held.
#
# It is handed the account as the strategy is shown it, and this strategy's orders the broker still has, each as
# (its number, its security, "a sum" or "units", what it still has to trade). It answers with what to state:
# ("a sum", security, money), ("units", security, units) or ("cancel", number).
TAKES = {}


def ordered(wanted, account, waiting, settings):
    stated = []
    for security in sorted(wanted):
        part = wanted[security]
        on_its_way, sells_units = 0.0, False
        for number, of, what, left in waiting:
            if of == security and what == "a sum":
                on_its_way += left
            if of == security and what == "units" and left < 0.0:
                sells_units = True
        if part == 0.0:
            for number, of, what, left in waiting:
                if of == security and what == "a sum" and left > 0.0:
                    stated.append(("cancel", number))
            if account.units[security] > 0.0 and not sells_units:
                stated.append(("units", security, -account.units[security]))
            continue
        held_in_the_others = 0.0
        for other, worth in enumerate(account.worth_of_each_holding):
            if other != security:
                held_in_the_others += worth
        # Written so that a part of one spends the cash to the cent, with no holding added to it and taken away again.
        money = part * (account.cash + held_in_the_others) - (1.0 - part) * account.worth_of_each_holding[security] - on_its_way
        if money != 0.0:
            stated.append(("a sum", security, money))
    return stated

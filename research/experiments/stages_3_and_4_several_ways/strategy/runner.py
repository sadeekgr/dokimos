# An experiment, not the product. Stage 4, part 3: the runner of a strategy.
#
# A strategy is a file of settings, not code: what it reads, when it decides, its calculations, how it decides. The
# runner is the product's part that makes it run. At each question of the engine it asks for the declared rows known
# then, hands them to the calculations, hands their numbers to the rule that decides, and turns the weights the rule
# gives into the engine's answer. A written part is handed rows and numbers and never the part that serves them: it
# has nothing to ask another moment, another security or another table with.
#
# The file is checked whole before anything runs: every name, every setting, and that no calculation needs more rows
# than the strategy declared it reads.
#
# How a file states its calculations is built in two ways, which must give the same answers:
#   RunnerOfNamedCalculations  the file lists its calculations, each under a name, and the rule names those it uses.
#                              One calculation can feed several parts and is computed once at each question.
#   RunnerOfNestedParts        the rule holds its calculations in place, each stating its own in place in turn.
#                              The file reads like a sentence; a calculation used twice is stated twice.
import json
from pathlib import Path

from broker import Decided
from parts import StrategyRefused, name_and_settings, settings_checked
from waiting_orders import Order

IT_STATES = ("name", "note", "securities", "reads", "decides", "calculations", "holds", "orders")


def strategy_read_from(file):
    return json.loads(Path(file).read_text(encoding="utf-8"))


class Runner:
    def __init__(self, strategy, rows, parts):
        for stated in strategy:
            if stated not in IT_STATES:
                raise StrategyRefused(f"a strategy states {', '.join(IT_STATES)}, and not {stated}")
        for needed in ("name", "securities", "reads", "decides", "holds", "orders"):
            if needed not in strategy:
                raise StrategyRefused(f"the strategy does not state its {needed}")
        self.strategy, self.rows, self.parts = strategy, rows, parts
        self.securities, self.places = list(strategy["securities"]), range(len(strategy["securities"]))
        self.number, self.asked, self.rows_now = 0, 0, {}
        name, settings = name_and_settings(strategy["holds"], "holds")
        self.rule, self.rule_name, self.rule_settings = parts.named("a rule", name, "holds"), name, settings
        settings_checked(name, self.rule.TAKES, settings, strategy["reads"], f"holds.{name}")
        # How it orders: the strategy's own part that turns what it wants to hold into orders. The broker takes orders
        # and nothing else.
        name, settings = name_and_settings(strategy["orders"], "orders")
        self.way_to_order, self.its_settings = parts.named("a way to order", name, "orders"), settings
        settings_checked(name, self.way_to_order.TAKES, settings, strategy["reads"], f"orders.{name}")
        self.what_each_order_is, self.wanted = {}, {}

    def moments(self, calendar):
        name, settings = name_and_settings(self.strategy["decides"], "decides")
        stated = self.parts.named("moments", name, "decides")
        settings_checked(name, stated.TAKES, settings, self.strategy["reads"], f"decides.{name}")
        return stated.moments(calendar, settings)

    def calculation_checked(self, stated, where):
        name, settings = name_and_settings(stated, where)
        calculation = self.parts.named("a calculation", name, where)
        settings_checked(name, calculation.TAKES, settings, self.strategy["reads"], f"{where}.{name}")
        if hasattr(calculation, "needs") and calculation.needs(settings) > self.rows.how_far_back(settings["of"]):
            raise StrategyRefused(f"{where}.{name}: it needs {calculation.needs(settings)} rows of {settings['of']}, and the strategy declared that it reads {self.rows.how_far_back(settings['of'])}")
        return name, calculation, settings

    # The rows of a read known at this question, cut once however many calculations use them.
    def rows_of(self, read, place):
        if (read, place) not in self.rows_now:
            self.rows_now[(read, place)] = self.rows.rows(read, self.securities[place])
        return self.rows_now[(read, place)]

    # The rule says what to hold; the strategy's way to order turns that into orders, from the account as it is shown
    # and from this strategy's own orders the broker still has.
    def answered(self, numbers, shown):
        self.wanted = self.rule.decided(numbers, shown, self.rule_settings, self.places)
        waiting = [(number, security, self.what_each_order_is[number], left) for number, security, left in shown.waiting if number in self.what_each_order_is]
        orders, cancelled = [], []
        for stated in self.way_to_order.ordered(self.wanted, shown, waiting, self.its_settings):
            if stated[0] == "cancel":
                cancelled.append(stated[1])
                continue
            self.number += 1
            self.what_each_order_is[self.number] = stated[0]
            if stated[0] == "a sum":
                orders.append(Order(self.number, stated[1], money=stated[2]))
            else:
                orders.append(Order(self.number, stated[1], stated[2]))
        return Decided(tuple(orders), tuple(cancelled))

    def at_a_question(self, shown):
        self.asked += 1
        self.rows_now = {}
        self.rows.at_the_question(shown)


class RunnerOfNamedCalculations(Runner):
    def __init__(self, strategy, rows, parts):
        super().__init__(strategy, rows, parts)
        self.calculations, named = [], set()
        for name, stated in strategy.get("calculations", {}).items():
            its_name, calculation, settings = self.calculation_checked(stated, f"calculations.{name}")
            self.names_checked(its_name, calculation, settings, named, f"calculations.{name}")
            self.calculations.append((name, calculation, settings))
            named.add(name)
        self.names_checked(self.rule_name, self.rule, self.rule_settings, named, "holds")

    # Where a setting takes a calculation, the file names one stated before it.
    def names_checked(self, part, stated, settings, named, where):
        for setting, kind in stated.TAKES.items():
            if kind == "a number of each security" and settings[setting] not in named:
                raise StrategyRefused(f"{where}.{part}.{setting}: no calculation stated before it is named {settings[setting]!r}; there are {', '.join(sorted(named)) or 'none'}")

    def __call__(self, shown):
        self.at_a_question(shown)
        computed = {}
        for name, calculation, settings in self.calculations:
            of_each = {}
            for place in self.places:
                if hasattr(calculation, "combined"):
                    of_each[place] = calculation.combined({setting: computed[settings[setting]][place] for setting, kind in calculation.TAKES.items() if kind == "a number of each security"}, settings)
                else:
                    of_each[place] = calculation.computed(self.rows_of(settings["of"], place), settings)
            computed[name] = of_each
        numbers = {setting: computed[self.rule_settings[setting]] for setting, kind in self.rule.TAKES.items() if kind == "a number of each security"}
        return self.answered(numbers, shown)


class RunnerOfNestedParts(Runner):
    def __init__(self, strategy, rows, parts):
        super().__init__(strategy, rows, parts)
        if "calculations" in strategy:
            raise StrategyRefused("in this form of file a calculation is stated in place, where it is used, and there is no list of calculations")
        self.tree = self.held_in_place(self.rule, self.rule_settings, f"holds.{self.rule_name}")

    # The calculations a part holds in place, each checked, and each holding its own in turn.
    def held_in_place(self, stated, settings, where):
        held = {}
        for setting, kind in stated.TAKES.items():
            if kind == "a number of each security":
                name, calculation, its_settings = self.calculation_checked(settings[setting], f"{where}.{setting}")
                held[setting] = (calculation, its_settings, self.held_in_place(calculation, its_settings, f"{where}.{setting}.{name}"))
        return held

    def number_of(self, node, place):
        calculation, settings, held = node
        if hasattr(calculation, "combined"):
            return calculation.combined({setting: self.number_of(inner, place) for setting, inner in held.items()}, settings)
        return calculation.computed(self.rows_of(settings["of"], place), settings)

    def __call__(self, shown):
        self.at_a_question(shown)
        numbers = {setting: {place: self.number_of(node, place) for place in self.places} for setting, node in self.tree.items()}
        return self.answered(numbers, shown)

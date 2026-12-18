# An experiment, not the product. Stage 4, part 2: the written parts of a strategy, found by their files.
#
# A part is one file: a calculation (rows in, a number out), a rule that decides (numbers in, weights out), or the
# moments a strategy decides at. It is found by its file's name, as a model of the broker is, and it declares what
# each of its settings takes (step 2 of the plan of changes). A strategy's file is checked against those declarations
# before anything runs: a name no part has, a setting a part does not take, a number out of its range are refused,
# each naming where in the file it stands.
#
# A setting takes one of:
#   "a read"                       the name of a read the strategy declared
#   "a text"
#   ("a whole number", least, most)
#   ("a number", least, most)
#   "a number of each security"    a calculation: by its name where calculations are named, or stated in place
import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent


class StrategyRefused(Exception):
    pass


def found_in(folder):
    found = {}
    for file in sorted((HERE / folder).glob("*.py")):
        described = importlib.util.spec_from_file_location(f"{folder}_{file.stem}", file)
        module = importlib.util.module_from_spec(described)
        described.loader.exec_module(module)
        found[file.stem] = module
    return found


class Parts:
    def __init__(self):
        self.calculations, self.rules, self.moments, self.orders = found_in("calculations"), found_in("rules"), found_in("moments"), found_in("orders")

    def named(self, kind, name, where):
        of_the_kind = {"a calculation": self.calculations, "a rule": self.rules, "moments": self.moments, "a way to order": self.orders}[kind]
        if name not in of_the_kind:
            raise StrategyRefused(f"{where}: no {kind if kind != 'moments' else 'way to state moments'} is named {name}; there are {', '.join(sorted(of_the_kind))}")
        return of_the_kind[name]


# A part as a file states it, {its name: {its settings}}: the name and the settings.
def name_and_settings(stated, where):
    if not isinstance(stated, dict) or len(stated) != 1:
        raise StrategyRefused(f"{where}: a part is stated as {{its name: {{its settings}}}}, not as {stated!r}")
    for name, settings in stated.items():
        if not isinstance(settings, dict):
            raise StrategyRefused(f"{where}: the settings of {name} are {{setting: value}}, not {settings!r}")
        return name, settings


# The settings a file states for a part, checked against what the part says it takes. Settings that take a calculation
# are left to whoever reads the file: they are named in one build and stated in place in the other.
def settings_checked(part, takes, settings, reads, where):
    for name in settings:
        if name not in takes:
            raise StrategyRefused(f"{where}: {part} takes no setting named {name}; it takes {', '.join(sorted(takes)) or 'none'}")
    for name, kind in takes.items():
        if name not in settings:
            raise StrategyRefused(f"{where}: {part} needs its setting {name}")
        value = settings[name]
        if kind == "a read" and value not in reads:
            raise StrategyRefused(f"{where}.{name}: the strategy declared no read named {value}; it declared {', '.join(sorted(reads)) or 'none'}")
        if kind == "a text" and not isinstance(value, str):
            raise StrategyRefused(f"{where}.{name}: a text is wanted, not {value!r}")
        if isinstance(kind, tuple):
            what, least, most = kind
            is_whole = isinstance(value, int) and not isinstance(value, bool)
            if (what == "a whole number" and not is_whole) or (what == "a number" and not (is_whole or isinstance(value, float))):
                raise StrategyRefused(f"{where}.{name}: {what} is wanted, not {value!r}")
            if not least <= value <= most:
                raise StrategyRefused(f"{where}.{name}: {value} is not between {least} and {most}")

import itertools
import json
from dataclasses import dataclass, field
from pathlib import Path

from dokimos import _core
from dokimos.core.sessions import AFTER_HOURS, PRE_MARKET, REGULAR

# The order types an order may name, each a way of the broker's order types (§26.2, rule 8), as the core lists them: the
# first, at the market, the type of an order that names none.
ORDER_TYPES = tuple(name for name, parameters in _core.order_types())
MARKET = ORDER_TYPES[0]
SESSION_TYPES_AN_ORDER_CAN_FILL_IN = (PRE_MARKET, REGULAR, AFTER_HOURS)
NAME, FILLS_IN = "name", "fills_in"


# Every concept of the broker's ways, as the core lists them (broker/ways/): for each concept, its ways, the first its
# default; for each way, its parameters, each (name, default, lowest, highest, whether a whole number), the lowest and
# the highest both taken, and the highest infinite where no top is assumed.
def every_way():
    return {concept: {way: parameters for way, parameters in ways} for concept, ways in _core.broker_ways()}


def as_number(concept, way, parameter, value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{concept} {way}: {parameter} is {value!r}, not a number")
    return float(value)


# One concept's way as a profile names it, as the core takes it: (its name, ((parameter, value), ...)). A way is named
# alone, "whole", or with the values of its parameters, {"by_parts": {"per_order": 1.0}}.
def way_named(concept, stated):
    if isinstance(stated, str):
        return stated, ()
    if isinstance(stated, dict) and len(stated) == 1:
        [(way, parameters)] = stated.items()
        if isinstance(parameters, dict):
            return way, tuple((parameter, as_number(concept, way, parameter, value)) for parameter, value in parameters.items())
    raise ValueError(f"{concept} names one way, by its name or as {{its name: {{parameter: value}}}}, not {stated!r}")


# A broker profile (§7.6, §26): its name; for each session type, the order types that fill in it (D106); and, for each
# concept of the broker's ways it names, a way and the values of its parameters. A concept left out takes its default
# way, and a parameter left out its default. The core checks the ways as the profile is made, and refuses in plain
# words a concept, a way or a parameter that does not exist, and a value outside its range.
#   BrokerProfile("example", {"regular": ["market", "limit", "stop"]},
#                 {"fees": {"by_parts": {"per_order": 1.0}}, "units": "fractional", "resolver": "optimistic"})
@dataclass(frozen=True)
class BrokerProfile:
    name: str
    fills_in: dict
    ways: dict = field(default_factory=dict)

    def __post_init__(self):
        not_session_types = [session_type for session_type in self.fills_in if session_type not in SESSION_TYPES_AN_ORDER_CAN_FILL_IN]
        if not_session_types:
            raise ValueError(f"{self.name} lets orders fill in {', '.join(not_session_types)}: the session types are {', '.join(SESSION_TYPES_AN_ORDER_CAN_FILL_IN)}")
        not_order_types = sorted({order_type for order_types in self.fills_in.values() for order_type in order_types if order_type not in ORDER_TYPES})
        if not_order_types:
            raise ValueError(f"{self.name} lets {', '.join(not_order_types)} fill: the order types are {', '.join(ORDER_TYPES)}")
        try:
            self.ways_in_full()
        except ValueError as refused:
            raise ValueError(f"{self.name}: {refused}") from None

    # The ways as the core takes them: (concept, way, ((parameter, value), ...)) for each concept the profile names.
    def ways_as_the_core_takes_them(self):
        return tuple((concept, *way_named(concept, stated)) for concept, stated in self.ways.items())

    # Every concept, with its way and every parameter's value, the defaults of what the profile leaves out included:
    # what a run records (D36).
    def ways_in_full(self):
        return _core.ways_in_full(list(self.ways_as_the_core_takes_them()))


def one_or_each(value):
    return value if isinstance(value, list) else [value]


# The ways one concept of a declared set names, each as a profile names one: a way's name alone; a list of ways, each a
# name or {name: parameters}; or {name: parameters}. Each parameter takes one value or a list of values, and each
# combination of them is a way to try.
def ways_tried(concept, stated):
    if isinstance(stated, str):
        return [stated]
    if isinstance(stated, list):
        ways = [way for each in stated for way in ways_tried(concept, each)]
        if not ways:
            raise ValueError(f"{concept} names no way")
        return ways
    if not isinstance(stated, dict) or not stated or not all(isinstance(parameters, dict) for parameters in stated.values()):
        raise ValueError(f"{concept} names a way by its name, {{its name: {{parameter: value}}}}, or a list of them, not {stated!r}")
    ways = []
    for way, parameters in stated.items():
        names = list(parameters)
        values_of_each = [one_or_each(parameters[name]) for name in names]
        with_no_value = [name for name, values in zip(names, values_of_each) if not values]
        if with_no_value:
            raise ValueError(f"{concept} {way}: {', '.join(with_no_value)} names no value")
        ways.extend({way: dict(zip(names, values))} for values in itertools.product(*values_of_each))
    return ways


# The profiles a declared set makes (§26.1): a profile in JSON whose concepts may name a list of ways, and whose
# parameters may take a list of values. Every combination is a profile, in the order the set names the concepts, the
# last one's ways changing fastest. With more than one, each is named by the set's name and its number.
#   {"name": "costs", "fills_in": {"regular": ["market", "limit", "stop"]},
#    "slippage": {"by_order_kind": {"market": [0, 0.0002, 0.0005]}}, "resolver": ["cautious", "optimistic"]}
def profiles_of(stated):
    if NAME not in stated or FILLS_IN not in stated:
        raise ValueError(f"a broker profile states its {NAME} and its {FILLS_IN}: the order types that fill in each session type")
    concepts = [concept for concept in stated if concept not in (NAME, FILLS_IN)]
    every_concept = every_way()
    not_concepts = [concept for concept in concepts if concept not in every_concept]
    if not_concepts:
        raise ValueError(f"a broker profile names {', '.join(not_concepts)}: besides its {NAME} and its {FILLS_IN}, it names the broker's concepts, {', '.join(every_concept)}")
    combinations = list(itertools.product(*[ways_tried(concept, stated[concept]) for concept in concepts]))
    profiles = []
    for number, chosen in enumerate(combinations, start=1):
        name = stated[NAME] if len(combinations) == 1 else f"{stated[NAME]} {number} of {len(combinations)}"
        profiles.append(BrokerProfile(name=name, fills_in=stated[FILLS_IN], ways=dict(zip(concepts, chosen))))
    return profiles


def profiles_declared_in(json_file):
    return profiles_of(json.loads(Path(json_file).read_text(encoding="utf-8")))


# One profile, in JSON: its name, the order types that fill in each session type, and for each concept it names, one
# way and one value of each parameter.
#   {"name": "example", "fills_in": {"regular": ["market", "limit", "stop"]},
#    "fees": {"by_parts": {"per_order": 1.0}}, "penetration": {"distance": {"price": 0.01}}}
def broker_profile_declared_in(json_file):
    profiles = profiles_declared_in(json_file)
    if len(profiles) != 1:
        raise ValueError(f"{json_file} declares {len(profiles)} profiles, and a profile is one: profiles_declared_in reads them all")
    return profiles[0]

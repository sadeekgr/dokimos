import itertools
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from dokimos import _core
from dokimos.core.sessions import AFTER_HOURS, ALWAYS_OPEN, PRE_MARKET, REGULAR

# The first is the type of an order that names none.
ORDER_TYPES = tuple(name for name, settings in _core.order_types())
MARKET = ORDER_TYPES[0]
SESSION_TYPES_AN_ORDER_CAN_FILL_IN = (PRE_MARKET, REGULAR, AFTER_HOURS, ALWAYS_OPEN)
NAME, FILLS_IN, CURRENCY = "name", "fills_in", "currency"
A_MODEL, A_LIST_OF_MODELS = "a model", "a list of models"


# A question's first model is its default. Each setting comes with what it takes: `takes` is a number, a whole number,
# a text, one of (a name `among` a few), a model or a list of models (`of` a question); a number has its `default`,
# `lowest`, `highest` and `unit`, and a default of None must be given.
def every_model():
    return {question: {model: dict(settings) for model, settings in models} for question, models in _core.broker_models()}


# A number, a text, a model as model_named gives it, or a list of such models. A text also names a model that is given
# no setting.
def value_stated(question, model, setting, value):
    if isinstance(value, (int, float, str)) and not isinstance(value, bool):
        return value
    if isinstance(value, dict):
        return model_named(f"{question} {model}: {setting}", value)
    if isinstance(value, list):
        return [model_named(f"{question} {model}: {setting}", each) for each in value]
    raise ValueError(f"{question} {model}: {setting} is {value!r}, not a number, a text, a model or a list of models")


# (its name, [(setting, value)]), as the core takes a model.
def model_named(question, stated):
    if isinstance(stated, str):
        return stated, []
    if isinstance(stated, dict) and len(stated) == 1:
        [(model, settings)] = stated.items()
        if isinstance(settings, dict):
            return model, [(setting, value_stated(question, model, setting, value)) for setting, value in settings.items()]
    raise ValueError(f"{question} names one model, by its name or as {{its name: {{setting: value}}}}, not {stated!r}")


def is_a_currency(stated):
    return isinstance(stated, str) and re.fullmatch("[A-Z]{3}", stated) is not None


# `currency`: what its fees are charged in, by its three-letter code.
@dataclass(frozen=True)
class BrokerProfile:
    name: str
    fills_in: dict
    currency: str
    models: dict = field(default_factory=dict)

    def __post_init__(self):
        if not is_a_currency(self.currency):
            raise ValueError(f"{self.name} charges its fees in {self.currency!r}: a currency is its code of three capital letters, as USD")
        not_session_types = [session_type for session_type in self.fills_in if session_type not in SESSION_TYPES_AN_ORDER_CAN_FILL_IN]
        if not_session_types:
            raise ValueError(f"{self.name} lets orders fill in {', '.join(not_session_types)}: the session types are {', '.join(SESSION_TYPES_AN_ORDER_CAN_FILL_IN)}")
        not_order_types = sorted({order_type for order_types in self.fills_in.values() for order_type in order_types if order_type not in ORDER_TYPES})
        if not_order_types:
            raise ValueError(f"{self.name} lets {', '.join(not_order_types)} fill: the order types are {', '.join(ORDER_TYPES)}")
        try:
            self.models_in_full()
        except ValueError as refused:
            raise ValueError(f"{self.name}: {refused}") from None

    def models_as_the_core_takes_them(self):
        return tuple((question, *model_named(question, stated)) for question, stated in self.models.items())

    def models_in_full(self):
        return _core.models_in_full(list(self.models_as_the_core_takes_them()))

    # One line a question, every setting with its unit: "fees by_parts: 1 for each order, 0.1% of the value traded".
    def in_words(self):
        return _core.models_in_words(list(self.models_as_the_core_takes_them()))


def one_or_each(value):
    return value if isinstance(value, list) else [value]


# The values a setting is tried at. A list means "try each of these", but for a setting that takes a list of models:
# its list is one value, and each model in it may still name several to try.
def values_tried(question, model, setting, stated, every_question):
    takes = every_question.get(question, {}).get(model, {}).get(setting, {})
    if takes.get("takes") == A_MODEL:
        return models_tried(takes["of"], stated, every_question)
    if takes.get("takes") == A_LIST_OF_MODELS and isinstance(stated, list):
        return [list(models) for models in itertools.product(*[models_tried(takes["of"], each, every_question) for each in stated])]
    return one_or_each(stated)


def models_tried(question, stated, every_question):
    if isinstance(stated, str):
        return [stated]
    if isinstance(stated, list):
        models = [model for each in stated for model in models_tried(question, each, every_question)]
        if not models:
            raise ValueError(f"{question} names no model")
        return models
    if not isinstance(stated, dict) or not stated or not all(isinstance(settings, dict) for settings in stated.values()):
        raise ValueError(f"{question} names a model by its name, {{its name: {{setting: value}}}}, or a list of them, not {stated!r}")
    models = []
    for model, settings in stated.items():
        names = list(settings)
        values_of_each = [values_tried(question, model, name, settings[name], every_question) for name in names]
        with_no_value = [name for name, values in zip(names, values_of_each) if not values]
        if with_no_value:
            raise ValueError(f"{question} {model}: {', '.join(with_no_value)} names no value")
        models.extend({model: dict(zip(names, values))} for values in itertools.product(*values_of_each))
    return models


def profiles_of(stated):
    if NAME not in stated or FILLS_IN not in stated or CURRENCY not in stated:
        raise ValueError(f"a broker profile states its {NAME}, its {FILLS_IN}, the order types that fill in each session type, and its {CURRENCY}, the one its fees are charged in")
    questions = [question for question in stated if question not in (NAME, FILLS_IN, CURRENCY)]
    every_question = every_model()
    not_questions = [question for question in questions if question not in every_question]
    if not_questions:
        raise ValueError(f"a broker profile names {', '.join(not_questions)}: besides its {NAME}, its {FILLS_IN} and its {CURRENCY}, it names the broker's questions, {', '.join(every_question)}")
    combinations = list(itertools.product(*[models_tried(question, stated[question], every_question) for question in questions]))
    profiles = []
    for number, chosen in enumerate(combinations, start=1):
        name = stated[NAME] if len(combinations) == 1 else f"{stated[NAME]} {number} of {len(combinations)}"
        profiles.append(BrokerProfile(name=name, fills_in=stated[FILLS_IN], currency=stated[CURRENCY], models=dict(zip(questions, chosen))))
    return profiles


def profiles_declared_in(json_file):
    return profiles_of(json.loads(Path(json_file).read_text(encoding="utf-8")))


def broker_profile_declared_in(json_file):
    profiles = profiles_declared_in(json_file)
    if len(profiles) != 1:
        raise ValueError(f"{json_file} declares {len(profiles)} profiles, and a profile is one: profiles_declared_in reads them all")
    return profiles[0]

import math
import re

import pytest

from dokimos import _core
from dokimos.core.sessions import ALWAYS_OPEN
from dokimos.broker.profiles import BrokerProfile, every_model, model_named, models_tried
from replays import CENT, ONE_HOUR, SESSIONS, Placer, core_order, at, event, replayed_on_hourly_bars
from test_orders import LAPSED, FILLED, STOP, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102

INFINITE = math.inf
BAR, NEXT_BAR = (at(8), 100.0, 104.0, 96.0, 101.0), (at(9), 101.0, 102.0, 98.0, 100.0)
US_TICKS = [(0.0, 0.0001), (1.0, 0.01)]


def replayed_by(models, bars, placer, cash=100_000.0, sessions=SESSIONS, ticks=CENT, cash_rate=()):
    return replayed_on_hourly_bars(bars, placer, placer.moments, models, cash=cash, sessions=sessions, ticks=ticks, cash_rate=cash_rate)


def buy_limit(price):
    return Placer({at(7, 30): [core_order(limit=price, units=1.0)]})


def prices_filled(models, bars, placer, ticks=CENT):
    return [fill[3] for fill in replayed_by(models, bars, placer, ticks=ticks).fills]


def test_a_limit_must_go_through_by_one_tick_by_default_and_a_level_with_a_floating_point_remainder_meets_its_price():
    touched_at_98, through_by_a_cent = [(at(8), 100.0, 101.0, 98.0, 100.0)], [(at(8), 100.0, 101.0, 97.99, 100.0)]
    bare_touch_fills_no_buy_limit_by_default = prices_filled((), touched_at_98, buy_limit(98.0)) == []
    assert bare_touch_fills_no_buy_limit_by_default and prices_filled((), through_by_a_cent, buy_limit(98.0)) == [98.0]
    no_penetration = [("penetration", "distance", [("price", 0.0)])]
    assert prices_filled(no_penetration, touched_at_98, buy_limit(98.0)) == [98.0]
    under_a_dollar_a_tick_is_a_hundredth_of_a_cent = [(at(8), 0.60, 0.61, 0.5799, 0.60)]
    assert prices_filled((), under_a_dollar_a_tick_is_a_hundredth_of_a_cent, buy_limit(0.58), ticks=US_TICKS) == [0.58]
    assert prices_filled((), [(at(8), 0.60, 0.61, 0.58, 0.60)], buy_limit(0.58), ticks=US_TICKS) == []
    worked_out_with_a_remainder = 94.82000000000001
    assert worked_out_with_a_remainder != 94.82 and prices_filled(no_penetration, [(at(8), 95.0, 96.0, 94.82, 95.5)], buy_limit(worked_out_with_a_remainder)) == [worked_out_with_a_remainder]


# One unit bought at eight, then a take-profit, a limit, stated for its lot at 8:30.
class ATakeProfitStatedForLot1:
    moments = [at(7, 30), at(8, 30)]

    def __call__(self, moment, shown, run):
        if moment == at(7, 30):
            return [core_order(units=1.0)], []
        run.decided(orders=[], cancelled=[], closing_orders=[{"lot": 1, "stop_loss": None, "take_profit": 104.0, "units": None}])
        return [], []


def test_a_limit_is_refused_where_the_penetration_counts_ticks_and_the_dataset_states_none_and_tick_sizes_must_rise():
    touched_below = [(at(8), 100.0, 101.0, 97.0, 100.0)]
    with pytest.raises(ValueError, match="the profile's penetration counts the dataset's ticks, and the dataset states no tick sizes"):
        replayed_by((), touched_below, buy_limit(98.0), ticks=[])
    with pytest.raises(ValueError, match="the profile's penetration counts the dataset's ticks, and the dataset states no tick sizes"):
        replayed_by((), [*touched_below, (at(9), 100.0, 101.0, 99.0, 100.0)], ATakeProfitStatedForLot1(), ticks=[])
    market_order_needs_no_tick = prices_filled((), touched_below, Placer({at(7, 30): [core_order(units=1.0)]}), ticks=[])
    by_distance_a_limit_needs_none = prices_filled([("penetration", "distance", [("price", 0.0)])], touched_below, buy_limit(98.0), ticks=[])
    assert market_order_needs_no_tick == [100.0] and by_distance_a_limit_needs_none == [98.0]
    for wrong in ([(1.0, 0.01), (0.0, 0.0001)], [(0.0, 0.0)], [(0.0, float("nan"))]):
        with pytest.raises(ValueError, match=re.escape("the tick sizes are (the lowest price of a band, its tick), the bands rising and each tick above nought")):
            replayed_by((), touched_below, buy_limit(98.0), ticks=wrong)


# The check in replays.py rebuilds the cash and the units, not the worth.
def accounts_balance(replayed, bars):
    close_at_each_end = {start + ONE_HOUR: close for start, opened, high, low, close in bars}
    held_at_each_moment = {}
    for moment, security, units in replayed.units_held:
        held_at_each_moment[moment] = held_at_each_moment.get(moment, 0.0) + units * close_at_each_end[moment]
    return all(abs(each - (in_cash + held_at_each_moment.get(moment, 0.0))) < 1e-6 for moment, in_cash, each in zip(replayed.valued_at, replayed.cash, replayed.worth))


# A rate is named: a broker that sells short is refused a run that names none.
def test_every_model_of_every_question_runs_at_its_defaults_and_the_accounts_balance_with_it():
    bracket_and_a_limit = Placer({at(7, 30): [core_order(units=10.0, stop_loss=97.0, take_profit=103.0), core_order(limit=98.0, units=5.0)]})
    for question, models in every_model().items():
        for model in models:
            replayed = replayed_by([(question, model, [])], [BAR, NEXT_BAR], bracket_and_a_limit, cash_rate=[(at(0), 0.05)])
            assert replayed.fills, f"{question} {model} filled nothing"
            assert accounts_balance(replayed, [BAR, NEXT_BAR]), f"{question} {model}: the accounts do not balance"


def test_every_model_keeps_its_question_s_contract():
    told = _core.contracts_of_the_models()
    asked_of_each = {(question, model): asked for question, model, asked, problems in told}
    every_model_of_every_question = {(question, model) for question, models in every_model().items() for model in models} | {("order_type", name) for name, settings in _core.order_types()}
    assert set(asked_of_each) == every_model_of_every_question and min(asked_of_each.values()) > 0
    assert [problem for question, model, asked, problems in told for problem in problems] == []


# What a decision is shown holds no numbers where no price is known, which equal nothing, so it is left out.
def what_a_replay_gave(replayed):
    return replayed.fills, replayed.valued_at, replayed.cash, replayed.worth, replayed.units_held, replayed.endings, replayed.cases_that_cannot_be_told


def nought_or_more(unit):
    return {"takes": "a number", "default": 0.0, "lowest": 0.0, "highest": INFINITE, "unit": unit}


def percentage(unit):
    return {"takes": "a number", "default": 0.0, "lowest": 0.0, "highest": 100.0, "unit": unit}


def test_a_question_a_profile_leaves_out_takes_its_default_and_every_model_is_listed_with_its_settings():
    assert _core.models_in_full([]) == [
        ("latency", "fixed", [("seconds", 0.0)]),
        ("units", "whole", []),
        ("fees", "by_parts", [("per_order", 0.0), ("per_unit", 0.0), ("least", 0.0), ("percentage_of_value_traded", 0.0)]),
        ("spread", "fixed", [("half_spread_percentage_of_price", 0.0)]),
        ("slippage", "by_order_kind", [("market_percentage_of_price", 0.0), ("stop_percentage_of_price", 0.0)]),
        ("penetration", "ticks", [("count", 1.0)]),
        ("fill_probability", "always", []),
        ("resolver", "cautious", []),
        ("data_delay", "fixed", [("seconds", 0.0)]),
        ("settlement", "at_once", []),
        ("not_enough_cash", "refused", []),
        ("orders_when_units_change", "cancelled", []),
        ("event_cash", "on_the_pay_date", []),
        ("fractions_after_events", "kept", []),
        ("exits_with_no_payout", "stop_the_run", []),
        ("cash_interest", "at_the_rate", [("kept_percentage_a_year", 0.0)]),
        ("margin", "by_percentage", [
            ("percentage_for_a_purchase", 100.0), ("percentage_while_held", 100.0), ("least_own_money_to_borrow", 0.0),
            ("percentage_for_a_short_sale", 100.0), ("percentage_while_short", 100.0), ("least_own_money_to_sell_short", 0.0),
        ]),
        ("loan_interest", "at_the_rate", [("added_percentage_a_year", 0.0)]),
        ("short_selling", "never", []),
        ("held_and_short_together", "never", []),
        ("borrow_fee", "nothing", []),
    ]
    bars = [(at(8), 100.0, 103.0, 95.0, 100.0), (at(9), 100.0, 101.0, 99.0, 100.5)]
    by_default = what_a_replay_gave(replayed_by((), bars, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), cash=10_000.0))
    with_the_defaults_named = what_a_replay_gave(replayed_by(_core.models_in_full([]), bars, bracket_of_10_units_bought_at_98_with_a_stop_at_96_and_a_target_at_102(), cash=10_000.0))
    assert by_default == with_the_defaults_named and len(by_default[0]) == 2
    assert every_model() == {
        "latency": {"fixed": {"seconds": nought_or_more("s")}},
        "units": {"whole": {}, "fractional": {}},
        "fees": {"by_parts": {
            "per_order": nought_or_more("for each order"), "per_unit": nought_or_more("for each unit"), "least": nought_or_more("at the least"),
            "percentage_of_value_traded": percentage("% of the value traded"),
        }},
        "spread": {"fixed": {"half_spread_percentage_of_price": percentage("% of the price as half the spread")}},
        "slippage": {"by_order_kind": {"market_percentage_of_price": percentage("% of the price at the market"), "stop_percentage_of_price": percentage("% of the price after a level")}},
        "penetration": {
            "ticks": {"count": {"takes": "a whole number", "default": 1.0, "lowest": 0.0, "highest": INFINITE, "unit": "times the tick"}},
            "distance": {"price": nought_or_more("in price")},
        },
        "fill_probability": {"always": {}},
        "resolver": {"cautious": {}, "optimistic": {}},
        "data_delay": {"fixed": {"seconds": nought_or_more("s")}},
        "settlement": {"at_once": {}},
        "not_enough_cash": {"refused": {}, "trimmed": {}},
        "orders_when_units_change": {"cancelled": {}},
        "event_cash": {"on_the_pay_date": {}, "as_the_day_starts": {}},
        "fractions_after_events": {"kept": {}},
        "exits_with_no_payout": {"stop_the_run": {}},
        "cash_interest": {"at_the_rate": {"kept_percentage_a_year": percentage("% a year kept by the broker")}, "nothing": {}},
        "margin": {"by_percentage": {
            "percentage_for_a_purchase": {"takes": "a number", "default": 100.0, "lowest": 0.0, "highest": 100.0, "unit": "% of what is held from its own money as a purchase is made"},
            "percentage_while_held": {"takes": "a number", "default": 100.0, "lowest": 0.0, "highest": 100.0, "unit": "% of what is held from its own money while it is held"},
            "least_own_money_to_borrow": nought_or_more("of its own money at the least to borrow"),
            "percentage_for_a_short_sale": {"takes": "a number", "default": 100.0, "lowest": 0.0, "highest": 1000.0, "unit": "% of what is short from its own money as a short sale is made"},
            "percentage_while_short": {"takes": "a number", "default": 100.0, "lowest": 0.0, "highest": 1000.0, "unit": "% of what is short from its own money while it is short"},
            "least_own_money_to_sell_short": nought_or_more("of its own money at the least to sell short"),
        }},
        "loan_interest": {"at_the_rate": {"added_percentage_a_year": percentage("% a year added by the broker")}, "nothing": {}},
        "short_selling": {"never": {}, "always": {}},
        "held_and_short_together": {"never": {}, "always": {}},
        "borrow_fee": {"nothing": {}, "fixed": {"percentage_a_year": percentage("% a year of the worth of what is short")}},
    }
    every_question_s_default_comes_first = [list(models)[0] for models in every_model().values()]
    assert every_question_s_default_comes_first == [model for question, model, settings in _core.models_in_full([])]
    a_price_that_must_be_given = [("price", {"takes": "a number", "default": None, "lowest": 0.0, "highest": INFINITE, "unit": "a unit"})]
    assert _core.order_types() == [("market", []), ("limit", a_price_that_must_be_given), ("stop", a_price_that_must_be_given)]


class DecisionThatCounts:
    def __init__(self):
        self.asked, self.moments = 0, [at(7, 30), at(9, 30)]

    def __call__(self, moment, shown, run):
        self.asked += 1
        return [], []


REFUSED = (
    ([("fees", "flat", [])], "fees has no model flat: its models are by_parts"),
    ([("units", "in_lots", [])], "units has no model in_lots: its models are whole and fractional"),
    (
        [("costs", "by_parts", [])],
        "a profile names the question costs, and the questions, with their models, are latency: fixed; units: whole and fractional; fees: by_parts; spread: fixed; "
        "slippage: by_order_kind; penetration: ticks and distance; fill_probability: always; resolver: cautious and optimistic; data_delay: fixed; settlement: at_once; not_enough_cash: refused and trimmed; orders_when_units_change: cancelled; event_cash: on_the_pay_date and as_the_day_starts; fractions_after_events: kept; exits_with_no_payout: stop_the_run",
    ),
    ([("fees", "by_parts", [("minimum", 1.0)])], "fees by_parts has no setting minimum: its settings are per_order, per_unit, least and percentage_of_value_traded"),
    ([("units", "whole", [("lot", 100.0)])], "units whole has no setting lot: it has none"),
    ([("penetration", "distance", [("price", -0.01)])], "penetration distance: price is -0.01, and must be a number of 0 or more"),
    ([("spread", "fixed", [("half_spread_percentage_of_price", float("nan"))])], "spread fixed: half_spread_percentage_of_price is NaN, and must be a number from 0 to 100"),
    ([("latency", "fixed", [("seconds", -60.0)])], "latency fixed: seconds is -60, and must be a number of 0 or more"),
    ([("fees", "by_parts", [("percentage_of_value_traded", 100.5)])], "fees by_parts: percentage_of_value_traded is 100.5, and must be a number from 0 to 100"),
    ([("slippage", "by_order_kind", [("market_percentage_of_price", 0.02), ("stop_percentage_of_price", 101.0)])], "slippage by_order_kind: stop_percentage_of_price is 101, and must be a number from 0 to 100"),
    ([("cash_interest", "at_the_rate", [("kept_percentage_a_year", -1.0)])], "cash_interest at_the_rate: kept_percentage_a_year is -1, and must be a number from 0 to 100"),
    ([("resolver", "cautious", []), ("resolver", "optimistic", [])], "the profile names resolver twice"),
    ([("slippage", "by_order_kind", [("stop_percentage_of_price", 0.1), ("stop_percentage_of_price", 0.2)])], "slippage by_order_kind is given its stop_percentage_of_price twice"),
)


def test_models_are_refused_before_anything_is_replayed_where_they_name_what_does_not_exist_or_a_value_outside_its_range():
    bars = [(at(8), 100.0, 103.0, 95.0, 100.0)]
    good_models_are_asked_twice = DecisionThatCounts()
    replayed_by((), bars, good_models_are_asked_twice)
    assert good_models_are_asked_twice.asked == 2
    for models, refusal in REFUSED:
        counting = DecisionThatCounts()
        with pytest.raises(ValueError, match=re.escape(refusal)):
            replayed_by(models, bars, counting)
        assert counting.asked == 0
        with pytest.raises(ValueError, match=re.escape(refusal)):
            _core.models_in_full(models)


# Two hundredths of a percent of the price was meant, and the part 0.0002 written: said back, it reads as the
# percentage it is taken for.
def test_a_profile_says_its_settings_back_in_words_each_number_with_its_unit():
    profile = BrokerProfile(name="said", currency="USD", fills_in={"regular": ["market"]}, models={
        "latency": {"fixed": {"seconds": 1}}, "units": "fractional", "fees": {"by_parts": {"per_unit": 0.005, "least": 1, "percentage_of_value_traded": 0.1}},
        "slippage": {"by_order_kind": {"market_percentage_of_price": 0.0002}}, "penetration": {"distance": {"price": 0.01}}, "cash_interest": {"at_the_rate": {"kept_percentage_a_year": 1.5}},
    })
    assert profile.in_words() == [
        "latency fixed: 1 s",
        "units fractional",
        "fees by_parts: 0 for each order, 0.005 for each unit, 1 at the least, 0.1% of the value traded",
        "spread fixed: 0% of the price as half the spread",
        "slippage by_order_kind: 0.0002% of the price at the market, 0% of the price after a level",
        "penetration distance: 0.01 in price",
        "fill_probability always",
        "resolver cautious",
        "data_delay fixed: 0 s",
        "settlement at_once",
        "not_enough_cash refused",
        "orders_when_units_change cancelled",
        "event_cash on_the_pay_date",
        "fractions_after_events kept",
        "exits_with_no_payout stop_the_run",
        "cash_interest at_the_rate: 1.5% a year kept by the broker",
        "margin by_percentage: 100% of what is held from its own money as a purchase is made, 100% of what is held from its own money while it is held, 0 of its own money at the least to borrow, "
        "100% of what is short from its own money as a short sale is made, 100% of what is short from its own money while it is short, 0 of its own money at the least to sell short",
        "loan_interest at_the_rate: 0% a year added by the broker",
        "short_selling never",
        "held_and_short_together never",
        "borrow_fee nothing",
    ]


# What the settings of two made-up questions take, as the core lists them: a charge capped at a most holds a model of
# charge, and a trigger that fires while all of a list do holds a list of models of trigger.
MADE_UP = {
    "charge": {"by_value": {"percentage_of_value": percentage("% of the value")}, "flat": {}, "capped": {"of": {"takes": "a model", "of": "charge"}, "most": nought_or_more("at the most")}},
    "trigger": {
        "threshold": {"input": {"takes": "a text", "default": None}, "side": {"takes": "one of", "default": "above", "among": ["above", "below"]}, "level": nought_or_more("as its level")},
        "all_of": {"of": {"takes": "a list of models", "of": "trigger"}},
    },
}


def test_a_model_as_a_profile_writes_it_is_stated_to_the_core_by_its_name_and_its_settings_at_any_depth():
    capped = {"capped": {"most": 5, "of": {"by_value": {"percentage_of_value": 1}}}}
    assert model_named("charge", capped) == ("capped", [("most", 5.0), ("of", ("by_value", [("percentage_of_value", 1.0)]))])
    assert model_named("charge", {"capped": {"of": "flat"}}) == ("capped", [("of", "flat")])
    both = {"all_of": {"of": [{"threshold": {"input": "trend", "level": 1}}, {"threshold": {"input": "curve", "side": "below"}}, "threshold"]}}
    assert model_named("trigger", both) == ("all_of", [("of", [("threshold", [("input", "trend"), ("level", 1.0)]), ("threshold", [("input", "curve"), ("side", "below")]), ("threshold", [])])])
    with pytest.raises(ValueError, match=re.escape("charge capped: of names one model, by its name or as {its name: {setting: value}}, not {'by_value': {}, 'flat': {}}")):
        model_named("charge", {"capped": {"of": {"by_value": {}, "flat": {}}}})
    with pytest.raises(ValueError, match="charge capped: most is None, not a number, a text, a model or a list of models"):
        model_named("charge", {"capped": {"most": None}})


LENDS_HALF = ("margin", "by_percentage", [("percentage_for_a_purchase", 50.0), ("percentage_while_held", 25.0)])
LOANS_COST_NOTHING = ("loan_interest", "nothing", [])
MONDAY_AT_100_AND_TUESDAY_AT_110 = [(at(8), 100.0, 101.0, 99.0, 100.0), (at(8, day=23), 110.0, 111.0, 109.0, 110.0)]


# 10,000 of cash at a broker that lends half of a purchase, and an order decided at half past seven on Monday.
def borrowing(units, *models, rates=()):
    return replayed_on_hourly_bars(MONDAY_AT_100_AND_TUESDAY_AT_110, Placer({at(7, 30): [core_order(units=units)]}), [at(7, 30)], [LENDS_HALF, *models], cash=10_000.0, cash_rate=list(rates))


# 200 units at Monday's open of 100 cost 20,000: a loan of 10,000. It costs the rate, 5% a year, and the 1% the broker
# adds, as Tuesday's pre-market starts at seven, for the 23 and a half hours since the decision, of a year of 360
# days: 10,000 x 0.06 x 23.5 / 8,640 = 1.631944. On Tuesday the units are worth 110 each: 22,000 less the loan.
def test_a_loan_costs_the_rate_in_effect_and_what_the_broker_adds_as_each_day_starts():
    adds_one_percent = ("loan_interest", "at_the_rate", [("added_percentage_a_year", 1.0)])
    replayed = borrowing(200.0, adds_one_percent, rates=[(at(0), 0.05)])
    assert [(units, price) for moment, security, units, price, *rest in replayed.fills] == [(200.0, 100.0)]
    assert [(moment, round(cash, 6)) for moment, cash in replayed.interest_paid] == [(at(7, day=23), -1.631944)]
    assert [round(cash, 6) for cash in replayed.cash] == [-10_000.0, -10_001.631944] and [round(worth, 6) for worth in replayed.worth] == [10_000.0, 11_998.368056]
    at_the_rate_alone = borrowing(200.0, rates=[(at(0), 0.05)])
    assert [(moment, round(cash, 6)) for moment, cash in at_the_rate_alone.interest_paid] == [(at(7, day=23), round(-10_000.0 * 0.05 * 23.5 / 8_640.0, 6))]
    at_no_cost = borrowing(200.0, LOANS_COST_NOTHING, rates=[(at(0), 0.05)])
    assert at_no_cost.interest_paid == [] and at_no_cost.cash == [-10_000.0, -10_000.0] and at_no_cost.worth == [10_000.0, 12_000.0]


# A loan that costs the run's rate has no cost where the run names none, so such a run is refused before anything is
# replayed; one whose profile says a loan costs nothing, or whose broker lends nothing, needs no rate.
def test_a_run_that_names_no_rate_is_refused_where_its_broker_lends_at_the_run_s_rate():
    with pytest.raises(ValueError, match=re.escape("the broker lends, and a loan costs the run's rate: the run names a rate, or its profile states what a loan costs without one")):
        borrowing(200.0)
    assert borrowing(200.0, LOANS_COST_NOTHING).cash == [-10_000.0, -10_000.0]
    lends_nothing = replayed_on_hourly_bars(MONDAY_AT_100_AND_TUESDAY_AT_110, Placer({at(7, 30): [core_order(units=100.0)]}), [at(7, 30)], [], cash=10_000.0)
    assert lends_nothing.cash == [0.0, 0.0]


# 201 units would need 10,050 of the account's own money, and it has 10,000: refused whole, and said to be more than
# its own money carries. The model that trims buys the 200 and drops the one left. A broker that lends nothing says the
# cash does not pay.
def test_a_purchase_the_account_s_own_money_does_not_carry_is_refused_whole_or_trimmed():
    refused = borrowing(201.0, LOANS_COST_NOTHING)
    assert refused.fills == [] and [ending for order, security, decided_at, ending, traded in refused.endings] == ["refused: its own money does not carry it"]
    assert refused.cash == [10_000.0, 10_000.0]
    trimmed = borrowing(201.0, LOANS_COST_NOTHING, ("not_enough_cash", "trimmed", []))
    assert [(units, price) for moment, security, units, price, *rest in trimmed.fills] == [(200.0, 100.0)]
    assert [(ending, traded) for order, security, decided_at, ending, traded in trimmed.endings] == [("filled in part, the rest dropped", True)]
    lending_nothing = replayed_on_hourly_bars(MONDAY_AT_100_AND_TUESDAY_AT_110, Placer({at(7, 30): [core_order(units=101.0)]}), [at(7, 30)], [], cash=10_000.0)
    assert [ending for order, security, decided_at, ending, traded in lending_nothing.endings] == ["refused: the cash does not pay for it"]


SELLS_SHORT = [("short_selling", "always", []), LOANS_COST_NOTHING]


# 10,000 of cash, and 100 units sold short at Monday's open of 100: the cash is 20,000.
def a_hundred_sold_short(*models, events=()):
    sold_short = Placer({at(7, 30): [core_order(units=-100.0)]})
    return replayed_on_hourly_bars(MONDAY_AT_100_AND_TUESDAY_AT_110, sold_short, [at(7, 30)], [*SELLS_SHORT, *models], cash=10_000.0, events=list(events))


# The 100 units are worth 10,000 at Monday's close. At 3.6% a year they cost 10,000 x 0.036 x 23.5 / 8,640 = 0.979167
# as Tuesday's pre-market starts, for the 23 and a half hours since the decision. The run names no rate.
def test_what_is_sold_short_costs_its_borrow_fee_as_each_day_starts():
    charged = a_hundred_sold_short(("borrow_fee", "fixed", [("percentage_a_year", 3.6)]))
    assert [(units, price) for moment, security, units, price, *rest in charged.fills] == [(-100.0, 100.0)]
    assert [(moment, security, round(cash, 6)) for moment, security, cash in charged.borrow_fees_paid] == [(at(7, day=23), 0, -0.979167)]
    assert [round(cash, 6) for cash in charged.cash] == [20_000.0, 19_999.020833] and [round(worth, 6) for worth in charged.worth] == [10_000.0, 8_999.020833]
    for free in (a_hundred_sold_short(), a_hundred_sold_short(("borrow_fee", "fixed", [("percentage_a_year", 0.0)]))):
        assert free.borrow_fees_paid == [] and free.cash == [20_000.0, 20_000.0] and free.worth == [10_000.0, 9_000.0]


# What an event gives for each unit held, an account that is short of the unit gives. Half a dollar a unit is 50 paid
# as Tuesday starts. Two units for one leave it short of 200.
def test_an_account_short_of_a_security_pays_its_dividend_and_owes_the_units_of_its_split():
    pays_as_the_day_starts = ("event_cash", "as_the_day_starts", [])
    paying = a_hundred_sold_short(pays_as_the_day_starts, events=[event(at(7, day=23), cash_for_each_held=0.5)])
    assert paying.cash == [20_000.0, 19_950.0] and paying.worth == [10_000.0, 8_950.0] and [units for moment, security, units in paying.units_held] == [-100.0, -100.0]
    split = a_hundred_sold_short(events=[event(at(7, day=23), units_for_each_held=2.0)])
    assert split.cash == [20_000.0, 20_000.0] and [units for moment, security, units in split.units_held] == [-100.0, -200.0] and split.worth == [10_000.0, -2_000.0]


# No model of the broker takes a text, a model or a list of models yet, so the core is asked what it read, and gives a
# model made up for the purpose back.
def test_a_value_of_each_kind_crosses_to_the_core_and_back():
    assert _core.a_value_as_the_core_reads_it(5) == "Number(5.0)" and _core.a_value_as_the_core_reads_it(0.1) == "Number(0.1)"
    assert _core.a_value_as_the_core_reads_it("trend") == 'Text("trend")'
    capped = model_named("charge", {"capped": {"most": 5, "of": {"by_value": {"percentage_of_value": 1}}}})
    held_inside = 'Model(ModelStated { model: "by_value", settings: [("percentage_of_value", Number(1.0))] })'
    assert _core.a_value_as_the_core_reads_it(capped) == f'Model(ModelStated {{ model: "capped", settings: [("most", Number(5.0)), ("of", {held_inside})] }})'
    two = [model_named("trigger", {"threshold": {"input": "trend"}}), model_named("trigger", "always")]
    assert _core.a_value_as_the_core_reads_it(two) == 'Models([ModelStated { model: "threshold", settings: [("input", Text("trend"))] }, ModelStated { model: "always", settings: [] }])'
    assert _core.a_value_as_the_core_reads_it([]) == "Models([])"
    for neither in (None, {"capped": {}}, ("capped",), [("capped", [("most", None)])]):
        with pytest.raises(ValueError, match=re.escape("a setting is given a number, a text, a model as (its name, its settings), or a list of such models")):
            _core.a_value_as_the_core_reads_it(neither)
    by_value = ("by_value", [("percentage_of_value", 0.1)])
    assert _core.a_model_in_full_with_a_value_of_each_kind() == ("capped", [("most", 5.0), ("named", "the cap"), ("of", by_value), ("each", [by_value, ("flat", [])])])


# A list means "try each of these". A cap of 3 or of 5, on 0.1% or 0.2% of the value or on a flat charge: two caps
# times three models held, six. A trigger's list of models is one value: the trend above 1 or above 2, and the curve
# below, are two lists of two, not three models to try one by one.
def test_a_list_in_a_profile_means_try_each_but_where_the_setting_takes_a_list_of_models():
    capped = {"capped": {"most": [3, 5], "of": [{"by_value": {"percentage_of_value": [0.1, 0.2]}}, "flat"]}}
    assert models_tried("charge", capped, MADE_UP) == [
        {"capped": {"most": 3, "of": {"by_value": {"percentage_of_value": 0.1}}}}, {"capped": {"most": 3, "of": {"by_value": {"percentage_of_value": 0.2}}}}, {"capped": {"most": 3, "of": "flat"}},
        {"capped": {"most": 5, "of": {"by_value": {"percentage_of_value": 0.1}}}}, {"capped": {"most": 5, "of": {"by_value": {"percentage_of_value": 0.2}}}}, {"capped": {"most": 5, "of": "flat"}},
    ]
    curve_below = {"threshold": {"input": "curve", "side": "below"}}
    both = {"all_of": {"of": [{"threshold": {"input": "trend", "level": [1, 2]}}, curve_below]}}
    assert models_tried("trigger", both, MADE_UP) == [
        {"all_of": {"of": [{"threshold": {"input": "trend", "level": 1}}, curve_below]}}, {"all_of": {"of": [{"threshold": {"input": "trend", "level": 2}}, curve_below]}},
    ]
    assert models_tried("trigger", {"all_of": {"of": []}}, MADE_UP) == [{"all_of": {"of": []}}]
    assert models_tried("trigger", {"threshold": {"input": ["trend", "curve"], "side": ["above", "below"]}}, MADE_UP) == [
        {"threshold": {"input": "trend", "side": "above"}}, {"threshold": {"input": "trend", "side": "below"}}, {"threshold": {"input": "curve", "side": "above"}}, {"threshold": {"input": "curve", "side": "below"}},
    ]
    with pytest.raises(ValueError, match="trigger threshold: level names no value"):
        models_tried("trigger", {"threshold": {"input": "trend", "level": []}}, MADE_UP)


# A stop to buy one unit at 103, until the end of the day, decided a minute before Monday's session ends at four. Only
# Tuesday's bar reaches 103.
def stop_until_the_end_of_the_day():
    return Placer({at(15, 59): [core_order(stop=103.0, units=1.0, expires="at the end of the day")]})


def test_the_core_finds_the_end_of_the_day_from_the_moment_the_broker_has_the_order():
    bars = [(at(15), 100.0, 101.0, 99.0, 100.0), (at(8, day=23), 100.0, 105.0, 99.0, 104.0)]
    with_no_latency = replayed_by((), bars, stop_until_the_end_of_the_day())
    it_lapses_as_monday_s_session_ends = with_no_latency.fills == [] and with_no_latency.endings == [(1, 0, at(15, 59), LAPSED, False)]
    assert it_lapses_as_monday_s_session_ends
    two_minutes_late = replayed_by([("latency", "fixed", [("seconds", 120.0)])], bars, stop_until_the_end_of_the_day())
    had_after_monday_s_session_it_waits_for_tuesday_s = [(fill[0], fill[3], fill[5], fill[6]) for fill in two_minutes_late.fills] == [(at(9, day=23), 103.0, at(16, 1), STOP)]
    assert had_after_monday_s_session_it_waits_for_tuesday_s and two_minutes_late.endings == [(1, 0, at(15, 59), FILLED, True)]
    with pytest.raises(ValueError, match="order 1 waits until the end of its day, and its market is always open"):
        replayed_by((), bars, stop_until_the_end_of_the_day(), sessions=ALWAYS_OPEN)


# Cash of 10,000 decided on at half past seven on Monday and held, the rate stated from Monday's midnight: interest is
# paid as Tuesday's pre-market starts at seven, for the 23 and a half hours since, a year's rate over 360 days.
def interest_paid(rates, models=()):
    bars = [(at(8), 100.0, 101.0, 99.0, 100.0), (at(8, day=23), 100.0, 101.0, 99.0, 100.0)]
    replayed = replayed_on_hourly_bars(bars, Placer({at(7, 30): []}), [at(7, 30)], list(models), cash=10_000.0, cash_rate=rates)
    return [(moment, round(cash, 9)) for moment, cash in replayed.interest_paid], replayed.cash


def test_cash_earns_the_rate_in_effect_as_each_day_starts_less_what_the_broker_keeps():
    monday = at(0)
    at_five_percent, cash_at_each_close = interest_paid([(monday, 0.05)])
    assert at_five_percent == [(at(7, day=23), round(10_000.0 * 0.05 * 23.5 / (360 * 24), 9))] and round(cash_at_each_close[-1] - 10_000.0, 9) == at_five_percent[0][1]
    five_then_three_from_half_past_seven_in_the_evening = interest_paid([(monday, 0.05), (at(19, 30), 0.03)])[0]
    assert five_then_three_from_half_past_seven_in_the_evening == [(at(7, day=23), round(10_000.0 * (0.05 * 12 + 0.03 * 11.5) / (360 * 24), 9))]
    a_point_kept = interest_paid([(monday, 0.05)], [("cash_interest", "at_the_rate", [("kept_percentage_a_year", 1.0)])])[0]
    assert a_point_kept == [(at(7, day=23), round(10_000.0 * 0.04 * 23.5 / (360 * 24), 9))]
    assert interest_paid([(monday, 0.05)], [("cash_interest", "nothing", [])])[0] == [] and interest_paid([])[0] == []
    no_rate_before_the_first_stated = interest_paid([(at(19, 30), 0.03)])[0] == [(at(7, day=23), round(10_000.0 * 0.03 * 11.5 / (360 * 24), 9))]
    assert no_rate_before_the_first_stated

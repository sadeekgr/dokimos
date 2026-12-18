"""The time rule (D107), as the engine checks it on every fill: each way a fill can break it is caught, and a sound fill
passes."""

from dokimos import _core

ONE_HOUR = 3_600_000_000_000
START, END = 10 * ONE_HOUR, 11 * ONE_HOUR
BAR = (100.0, 103.0, 95.0, 101.0)


# What the rule says of a fill in the bar from ten to eleven that opens at 100, reaches 103 and 95 and closes at 101:
# recorded at `moment`, its order reaching the broker at `received_at`, decided then unless `decided_at` is given,
# coming at the bar's open, at a level inside it or at its close, at the price the bars show for it, and, at a level,
# for an order that waits for the price to come down to it unless said otherwise.
def what_the_rule_says(moment, received_at, where_in_its_bar, price, decided_at=None, an_exit=False, comes_down=True):
    return _core.how_a_fill_breaks_the_time_rule(
        moment=moment, decided_at=received_at if decided_at is None else decided_at, received_at=received_at, where_in_its_bar=where_in_its_bar, start=START, end=END,
        an_exit=an_exit, price_shown=price, bar=BAR, comes_down=comes_down,
    )


def test_a_fill_comes_only_at_a_price_its_bar_shows_at_or_after_its_order_reached_the_broker():
    sound = [
        what_the_rule_says(START, START, "open", 100.0),
        what_the_rule_says(START, START - 1, "open", 100.0),
        what_the_rule_says(END, START, "level", 98.0),
        what_the_rule_says(END, START, "level", 102.0, comes_down=False),
        what_the_rule_says(END, END - 1, "close", 101.0),
        what_the_rule_says(END, END, "level", 96.0, an_exit=True),
        what_the_rule_says(START, START, "open", 100.0, an_exit=True),
    ]
    assert sound == [None] * 7
    caught = [
        what_the_rule_says(START, START + 1, "open", 100.0),
        what_the_rule_says(END, END, "close", 101.0),
        what_the_rule_says(END, START + 1, "level", 98.0),
        what_the_rule_says(START, START, "close", 101.0),
        what_the_rule_says(START + 1, START, "open", 100.0),
        what_the_rule_says(END, START, "open", 100.0, decided_at=START + 1),
        what_the_rule_says(START, END, "level", 96.0, an_exit=True),
        what_the_rule_says(END, END + 1, "level", 96.0, an_exit=True),
        what_the_rule_says(START, START, "open", 99.0),
        what_the_rule_says(END, END - 1, "close", 100.5),
        what_the_rule_says(END, START, "level", 94.0),
        what_the_rule_says(END, START, "level", 104.0, comes_down=False),
    ]
    a_close_signal_filled_at_the_same_close = caught[1]
    assert a_close_signal_filled_at_the_same_close == "a fill in a bar that ended as or before the order reached the broker"
    assert caught == [
        "a fill at an open the order reached the broker after",
        "a fill in a bar that ended as or before the order reached the broker",
        "a fill at a level inside a bar the order reached the broker during",
        "a fill inside a bar recorded away from its bar's end",
        "a fill at an open recorded away from its bar's start",
        "the order reached the broker before it was decided",
        "a fill inside a bar recorded away from its bar's end",
        "an exit filled before its entry",
        "a fill at an open at a price other than the open",
        "a fill at a close at a price other than the close",
        "a fill at a level its bar never reached",
        "a fill at a level its bar never reached",
    ]

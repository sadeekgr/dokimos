from dokimos import _core

ONE_HOUR, ONE_MINUTE = 3_600_000_000_000, 60_000_000_000
START, END = 10 * ONE_HOUR, 11 * ONE_HOUR
FIRST_PRICE_KNOWN = START + ONE_MINUTE
BAR = (100.0, 103.0, 95.0, 101.0)


# A fill in the bar from ten to eleven that opens at 100, reaches 103 and 95 and closes at 101. Its table states the
# first price as known a minute after ten, and the other prices at eleven. A fill at an official close: that of a session
# from ten to eleven, which ends with an official close of 101, known at eleven.
def what_the_rule_says(moment, received_at, where_in_its_bar, price, decided_at=None, a_closing_order=False, comes_down=True):
    return _core.how_a_fill_breaks_the_time_rule(
        moment=moment, decided_at=received_at if decided_at is None else decided_at, received_at=received_at, where_in_its_bar=where_in_its_bar, start=START, end=END,
        known_at=FIRST_PRICE_KNOWN if where_in_its_bar == "open" else END, a_closing_order=a_closing_order, price_shown=price, bar=BAR, comes_down=comes_down,
    )


def test_a_fill_comes_only_at_a_price_made_after_its_order_reached_the_broker_and_counts_once_that_price_is_known():
    sound = [
        what_the_rule_says(FIRST_PRICE_KNOWN, START, "open", 100.0),
        what_the_rule_says(FIRST_PRICE_KNOWN, START - 1, "open", 100.0),
        what_the_rule_says(FIRST_PRICE_KNOWN + 5 * ONE_MINUTE, START, "open", 100.0),
        what_the_rule_says(END, START, "level", 98.0),
        what_the_rule_says(END, START, "level", 102.0, comes_down=False),
        what_the_rule_says(END, START, "close", 101.0),
        what_the_rule_says(END, END - 1, "official close", 101.0),
        what_the_rule_says(END, END, "official close", 101.0, a_closing_order=True),
        what_the_rule_says(END, END, "level", 96.0, a_closing_order=True),
        what_the_rule_says(FIRST_PRICE_KNOWN, START, "open", 100.0, a_closing_order=True),
    ]
    assert sound == [None] * 10
    caught = [
        what_the_rule_says(FIRST_PRICE_KNOWN, START + 1, "open", 100.0),
        what_the_rule_says(END, END - 1, "close", 101.0),
        what_the_rule_says(END, START + 1, "level", 98.0),
        what_the_rule_says(END, END, "official close", 101.0),
        what_the_rule_says(END - 1, START, "close", 101.0),
        what_the_rule_says(START, START, "open", 100.0),
        what_the_rule_says(FIRST_PRICE_KNOWN - 1, START, "open", 100.0),
        what_the_rule_says(END - 1, START, "official close", 101.0),
        what_the_rule_says(END, START, "open", 100.0, decided_at=START + 1),
        what_the_rule_says(START, END, "level", 96.0, a_closing_order=True),
        what_the_rule_says(END, END + 1, "level", 96.0, a_closing_order=True),
        what_the_rule_says(END + 1, END + 1, "official close", 101.0, a_closing_order=True),
        what_the_rule_says(FIRST_PRICE_KNOWN, START, "open", 99.0),
        what_the_rule_says(END, START, "close", 100.5),
        what_the_rule_says(END, END - 1, "official close", 100.5),
        what_the_rule_says(END, START, "level", 94.0),
        what_the_rule_says(END, START, "level", 104.0, comes_down=False),
    ]
    assert caught == [
        "a fill at an open the order reached the broker after",
        "a fill in a bar that started before the order reached the broker",
        "a fill in a bar that started before the order reached the broker",
        "a fill at an official close made as or before the order reached the broker",
        "a fill written before its table says its price was known",
        "a fill written before its table says its price was known",
        "a fill written before its table says its price was known",
        "a fill written before its table says its price was known",
        "the order reached the broker before it was decided",
        "a fill written before its table says its price was known",
        "a closing order filled before its entry",
        "a closing order filled before its entry",
        "a fill at an open at a price other than the open",
        "a fill at a close at a price other than the close",
        "a fill at an official close at a price other than that close",
        "a fill at a level its bar never reached",
        "a fill at a level its bar never reached",
    ]

# A calculation: the last value known.
TAKES = {"of": "a read", "value": "a text"}


def needs(settings):
    return 1


def computed(rows, settings):
    values = rows[settings["value"]]
    return float(values[-1]) if len(values) else float("nan")

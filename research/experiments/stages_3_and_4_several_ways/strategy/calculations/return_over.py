# A calculation: the return over the last `rows` rows: the last value over the value `rows` rows before it, less one.
TAKES = {"of": "a read", "value": "a text", "rows": ("a whole number", 1, 100_000)}


def needs(settings):
    return settings["rows"] + 1


def computed(rows, settings):
    values = rows[settings["value"]]
    if len(values) <= settings["rows"]:
        return float("nan")
    return float(values[-1] / values[-1 - settings["rows"]] - 1.0)

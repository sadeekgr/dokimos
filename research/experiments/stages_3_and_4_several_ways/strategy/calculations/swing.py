# A calculation: the swing of the last `rows` returns from one row to the next: their standard deviation.
TAKES = {"of": "a read", "value": "a text", "rows": ("a whole number", 2, 100_000)}


def needs(settings):
    return settings["rows"] + 1


def computed(rows, settings):
    values = rows[settings["value"]][-settings["rows"] - 1:]
    if len(values) <= settings["rows"]:
        return float("nan")
    returns = values[1:] / values[:-1] - 1.0
    return float(returns.std(ddof=1))

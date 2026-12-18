# A calculation: the average of the last `rows` values known, or of those there are where fewer are known.
TAKES = {"of": "a read", "value": "a text", "rows": ("a whole number", 1, 100_000)}


def needs(settings):
    return settings["rows"]


def computed(rows, settings):
    values = rows[settings["value"]][-settings["rows"]:]
    return float(values.mean()) if len(values) else float("nan")

# A rule that decides: a security is held, at a stated weight, while one number of it is above another. Otherwise it is
# not held. A number that is missing counts as not above.
TAKES = {"this": "a number of each security", "that": "a number of each security", "weight": ("a number", 0.0, 1.0)}


def decided(numbers, account, settings, securities):
    weights = {}
    for security in securities:
        weights[security] = settings["weight"] if numbers["this"][security] > numbers["that"][security] else 0.0
    return weights

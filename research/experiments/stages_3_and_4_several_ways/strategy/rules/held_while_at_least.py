# A rule that decides: a security is held, at a stated weight, while a number of it is above a stated level.
TAKES = {"this": "a number of each security", "level": ("a number", -1e12, 1e12), "weight": ("a number", 0.0, 1.0)}


def decided(numbers, account, settings, securities):
    return {security: settings["weight"] if numbers["this"][security] > settings["level"] else 0.0 for security in securities}

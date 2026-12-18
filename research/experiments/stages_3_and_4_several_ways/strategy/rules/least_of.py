# A rule that decides: the `how_many` securities with the least of a number are held, each in proportion to one over
# its number; the others are not held. A security whose number is missing is not held.
TAKES = {"by": "a number of each security", "how_many": ("a whole number", 1, 10_000)}


def number_of(pair):
    return pair[0]


def decided(numbers, account, settings, securities):
    with_a_number = sorted([(numbers["by"][security], security) for security in securities if numbers["by"][security] == numbers["by"][security] and numbers["by"][security] > 0.0], key=number_of)
    chosen = with_a_number[: settings["how_many"]]
    in_all = sum(1.0 / number for number, security in chosen)
    weights = {security: 0.0 for security in securities}
    for number, security in chosen:
        weights[security] = (1.0 / number) / in_all
    return weights

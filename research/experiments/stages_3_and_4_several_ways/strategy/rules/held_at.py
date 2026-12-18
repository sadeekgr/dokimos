# A rule that decides: every security the strategy names is held at one stated weight, whatever happens. A weight above
# one borrows; a weight below nought sells short. Whether the account may do either is the broker's to say.
TAKES = {"weight": ("a number", -10.0, 10.0)}


def decided(numbers, account, settings, securities):
    return {security: settings["weight"] for security in securities}

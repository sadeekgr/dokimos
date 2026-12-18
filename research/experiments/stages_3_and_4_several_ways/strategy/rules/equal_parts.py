# A rule that decides: every security the strategy names gets the same part of the account.
TAKES = {}


def decided(numbers, account, settings, securities):
    return {security: 1.0 / len(securities) for security in securities}

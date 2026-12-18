# When a strategy decides: as each minute of the regular session ends.
TAKES = {}
MINUTE = 60_000_000_000


def moments(calendar, settings):
    each = []
    for start, end in zip(calendar["session_starts"], calendar["session_ends"]):
        each.extend(range(start + MINUTE, end + 1, MINUTE))
    return each

# When a strategy decides: once each session, at a clock time of the market's own time zone.
from datetime import datetime
from zoneinfo import ZoneInfo

TAKES = {"hour": ("a whole number", 0, 23), "minute": ("a whole number", 0, 59), "every": ("a whole number", 1, 10_000)}


def moments(calendar, settings):
    zone = ZoneInfo(calendar["zone"])
    each = []
    for day in calendar["days"][:: settings["every"]]:
        each.append(int(datetime(day.year, day.month, day.day, settings["hour"], settings["minute"], tzinfo=zone).timestamp()) * 1_000_000_000)
    return each

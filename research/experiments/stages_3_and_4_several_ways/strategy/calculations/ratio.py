# A calculation made of two others: one number over another.
TAKES = {"this": "a number of each security", "that": "a number of each security"}


def combined(numbers, settings):
    return numbers["this"] / numbers["that"] if numbers["that"] != 0.0 else float("nan")

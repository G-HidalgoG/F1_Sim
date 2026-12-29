"""Checks of the values that arrive from the page. Each one takes the text and the values already
checked, and returns the value or raises `ValueError` with what is wrong."""

from pitwall import explain
from pitwall.engines import compare
from ui import catalog

MOST_RACES = 1_000_000


def calibration(text, _):
    if text not in catalog.calibrations() or catalog.describe(text) is None:
        raise ValueError(f"there is no calibration called {str(text)[:40]!r} with its race stored")
    return text


def car(text, options):
    drivers = catalog.describe(options["calibration"])["drivers"]
    return _one_of(text, [driver["car"] for driver in drivers], "car")


def car_with_pace(text, options):
    """With the pace of the race itself, a car without clean laps cannot be simulated."""
    number = car(text, options)
    drivers = catalog.describe(options["calibration"])["drivers"]
    simulated = next(driver["simulated"] for driver in drivers if driver["car"] == number)
    if options["pace"] == "race" and not simulated:
        raise ValueError(
            f"car {number} has no clean laps in this race, so its pace is not known: "
            "choose another driver, or the pace of before the race"
        )
    return number


def target(text, _):
    text = str(text)
    if explain.target_position(text) > 22:
        raise ValueError("the target must be 22nd or better")
    return text


def races(text, _):
    return _between(text, 100, MOST_RACES, "the number of races")


def seed(text, _):
    return _between(text, 0, compare.LAST_SEED, "the seed")


def scenario(text, _):
    return _between(text, 0, MOST_RACES - 1, "the race")


def pace(text, _):
    if text not in ("race", "before"):
        raise ValueError("the pace must be `race` or `before`")
    return text


def check(given: dict, checks: dict) -> dict:
    """The values of `given` that `checks` asks for, in its order. Any other name is an error."""
    if unknown := set(given) - set(checks):
        raise ValueError(f"unknown option: {', '.join(sorted(map(str, unknown)))[:80]}")
    if missing := set(checks) - set(given):
        raise ValueError(f"missing option: {', '.join(sorted(missing))}")
    options = {}
    for name, of_value in checks.items():
        options[name] = of_value(given[name], options)
    return options


def _between(text, least, most, what):
    text = str(text)
    if not (text.isascii() and text.isdecimal() and len(text) < 12 and least <= int(text) <= most):
        raise ValueError(f"{what} must be a whole number from {least:,} to {most:,}")
    return int(text)


def _one_of(text, allowed, what):
    if str(text) not in map(str, allowed):
        raise ValueError(f"there is no {what} {str(text)[:20]!r} in this race")
    return int(text)

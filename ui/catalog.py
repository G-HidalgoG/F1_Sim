"""What there is to show, read from the files: the calibrations in `configs/`, and the stored race that
each one comes from. Nothing about a circuit, a driver, or a limit is written in the interface."""

import re
from functools import lru_cache

from pitwall import calibration
from pitwall.io import files, races

ORIGINS = "The parameters of the circuit come from the race of {year} itself, because there is only one."


def calibrations() -> list[str]:
    """Names of the files of the circuits, without their extension."""
    return sorted(p.stem for p in files.CONFIG_DIR.glob("*.yaml") if re.match(r"\d{4}_", p.stem))


def race_of(name: str) -> str:
    """The race that a calibration comes from, which gives its name to the stored data."""
    return files.load_config(name)["race"]


def describe(name: str) -> dict | None:
    """What the page needs of a calibration, or None if its race is not stored."""
    race = race_of(name)
    if not files.has_raw(race) or race not in files.stored_races() or not files.has_history():
        return None
    return _describe(name, race, (files.CONFIG_DIR / f"{name}.yaml").stat().st_mtime_ns)


@lru_cache(maxsize=64)
def _describe(name, race, _changed):
    config, results = files.load_config(name), files.load_raw(race)["results"]
    year, circuit = race.split("_", 1)
    with_pace = set(config["lap_time"]["base"]["cars"])
    grid = calibration.starting_places(races.load_grid(race)[0])
    loss = config["traffic"]["loss"]["value"]
    limits = [files.load_known_limits().get(race), ORIGINS.format(year=year)]
    if loss <= 0:
        limits.append("Its data show no cost of following another car, so the advice will add little here.")
    drivers = [
        {
            "car": int(row.driver_number),
            "name": last_name(row.driver_id),
            "grid": int(grid[row.driver_number]) if row.driver_number in grid else None,
            "simulated": row.driver_number in with_pace,
        }
        for row in results.itertuples()
    ]
    return {
        "calibration": name,
        "race": race,
        "circuit": f"{circuit.replace('_', ' ').title()} {year}",
        "laps": int(results["laps"].max()),
        "drivers": sorted(drivers, key=lambda one: one["grid"] or len(drivers)),
        "limits": [in_plain_words(text) for text in limits if text],
    }


def in_plain_words(text: str) -> str:
    """The limits are written for the terminal, which uses the names of the engine and of its reference."""
    text = " ".join(text.split())
    return text.replace("M2", "the advice").replace("the base policy", "the simple plan")


def last_name(driver_id: str) -> str:
    """From the identifier of the source, such as `max_verstappen`."""
    return driver_id.split("_")[-1].title()


def everything() -> list[dict]:
    return [found for name in calibrations() if (found := describe(name))]

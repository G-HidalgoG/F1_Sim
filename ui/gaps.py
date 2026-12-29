"""The gaps of a simulated race, which its stored result does not hold: they are read from the same race of
the simulator. It is apart from `answers.py` because it calculates nothing that is stored."""

from functools import lru_cache

from pitwall import monte_carlo
from pitwall.io import files, races
from ui import catalog, store


def of_race(calibration: str, pace: str, seed: int, scenario: int) -> dict:
    """Seconds behind the leader, by car, at the end of each lap that it ran, the second in which it ended
    each lap, and its positions, so that the page can tell whether it is the race that it is showing."""
    made_with = tuple(store.fingerprint(calibration).values())
    return _of_race(calibration, pace, seed, scenario, made_with)


@lru_cache(maxsize=64)
def _of_race(calibration, pace, seed, scenario, _made_with):
    config = files.load_config(calibration)
    race, _ = races.load_question(catalog.race_of(calibration), config, pace)
    table = monte_carlo.one_race(race, seed, scenario).sort_values(["car", "lap"])
    table["gap"] = table["H"] - table.groupby("lap")["H"].transform("min")
    cars = {int(car): mine for car, mine in table.groupby("car")}
    return {
        "gap": {car: mine["gap"].tolist() for car, mine in cars.items()},
        "crossed": {car: mine["H"].tolist() for car, mine in cars.items()},
        "position": {car: mine["position"].astype(int).tolist() for car, mine in cars.items()},
    }

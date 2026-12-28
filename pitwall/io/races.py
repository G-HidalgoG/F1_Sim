"""Loads a calibrated race, ready to simulate or to follow, from the local files."""

import pandas as pd

from pitwall import calibration, monte_carlo
from pitwall.io import files


def load_grid(race: str):
    """Rows of a race in the results of the seasons, and those of all the others. The history names the
    races by circuit, so it is found by its day."""
    results = files.load_history()["results"]
    mine = results["date"] == files.load_raw(race)["laps"]["date_start"].min()[:10]
    if not mine.any():
        raise ValueError(f"the results of the seasons do not have {race}")
    return results[mine], results[~mine]


def load_first_laps(without: str | None = None) -> dict:
    """First lap of each stored race, for `calibration.fit_start`, except that of one of them."""
    first_laps = {}
    for race in files.stored_races():
        if race == without:
            continue
        table = files.load_lap_table(race)
        times = table[table["lap"] == 1].set_index("car")["H"]
        places = calibration.starting_places(load_grid(race)[0])
        cars = pd.DataFrame({"place": places, "H": times})
        first_laps[race] = (cars, table.loc[table["clean"], "lap_time_s"].median())
    return first_laps


def load_race(race: str, config: dict):
    """A race from its real grid, with the pace of its `config`, and the cars that are left out."""
    result, _ = load_grid(race)
    places = calibration.starting_places(result)
    cars = list(config["lap_time"]["base"]["cars"])
    start = calibration.fit_start(load_first_laps())
    places, laps = places.loc[cars].rank(), int(result["laps"].max())
    ready = monte_carlo.Race(config, laps, places, start, load_tyres(race))
    return ready, sorted(set(result["driver_number"]) - set(cars))


def load_tyres(race: str):
    return monte_carlo.starting_tyres(files.load_raw(race)["stints"])


def load_before_race(race: str, config: dict):
    """Raw tables of a race, its `config` with the pace of the cars in the races run before it, and those
    races."""
    raw = files.load_raw(race)
    start = raw["laps"]["date_start"].min()
    others = [name for name in files.stored_races() if name != race]
    earlier = [r for r in others if files.load_raw(r)["laps"]["date_start"].min() < start]
    pace = calibration.pace_in_races({name: files.load_lap_table(name) for name in earlier})
    cars = sorted(raw["results"]["driver_number"])
    if missing := sorted(set(cars) - set(pace.index)):
        raise ValueError(f"no pace in the earlier races for cars {missing}")
    return raw, calibration.with_other_pace(config, pace.loc[cars]), earlier


def load_question(race: str, config: dict, pace: str):
    """Race of a question, with the pace the cars had in it (`race`) or that of the races run earlier, as
    the pitwall does, and the first lap of the other races (`before`). Also the cars left out."""
    if pace == "race":
        return load_race(race, config)
    raw, config, _ = load_before_race(race, config)
    result, _ = load_grid(race)
    places = calibration.starting_places(result)
    places = places.loc[list(config["lap_time"]["base"]["cars"])].rank()
    start = calibration.fit_start(load_first_laps(without=race))
    tyres = monte_carlo.starting_tyres(raw["stints"])
    ready = monte_carlo.Race(config, int(result["laps"].max()), places, start, tyres)
    return ready, sorted(set(result["driver_number"]) - set(places.index))

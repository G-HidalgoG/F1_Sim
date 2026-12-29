"""What the pitwall needs to compare the cars, taken from the stored race and from the state that the engine
sees. It is apart from `answers.py` because it changes none of the results stored by it."""

from functools import lru_cache

import numpy as np

from pitwall import calibration, policies, tracking
from pitwall.io import files, races
from ui import catalog, store

AROUND = 2  # cars shown on each side of the driver


def laps(calibration_name: str) -> dict:
    """Time of each lap of each car, and whether it was a clean one: under green, without a stop at its
    start or at its end, and not the first one, which starts from the grid."""
    race = catalog.race_of(calibration_name)
    table, last = files.load_lap_table(race), int(files.load_raw(race)["results"]["laps"].max())
    table = table[(table["lap"] <= last) & table["H"].notna()].sort_values(["car", "lap"])
    green = table["track_status"] == calibration.GREEN
    clean = green & (table["lap"] > 1) & ~table["pit_entry"] & ~table["pit_exit"] & table["lap_time_s"].notna()
    return {
        int(car): {"time": mine["lap_time_s"].tolist(), "clean": clean[mine.index].tolist()}
        for car, mine in table.groupby("car")
    }


def exits(calibration_name: str, car: int) -> dict:
    """For each lap with a decision, who the driver would meet if he stopped there. They take about 0.2 s per
    lap, so they are stored. The other results do not depend on this file, but this one does."""
    given = {"calibration": calibration_name, "car": car}
    made_with = store.fingerprint(calibration_name) | {"exits": store.code_now(("ui/analysis.py",))}
    found = store.load("exits", given)
    if found is None or found["fingerprint"] != made_with:
        found = store.save("exits", given, made_with, _exits(calibration_name, car))
    return found["answer"]


@lru_cache(maxsize=1)  # the last race asked for
def _before(name, _changed):
    return races.load_before_race(catalog.race_of(name), files.load_config(name))


def _exits(name, number):
    """The state is the one that the engine decides with, and the place that of `tracking.after_pitting`: here
    with the gaps, which the stored decisions do not hold."""
    race, made_with = catalog.race_of(name), tuple(store.fingerprint(name).values())
    raw, config, _ = _before(name, made_with)
    last, cars = int(raw["results"]["laps"].max()), list(config["lap_time"]["base"]["cars"])
    if number not in cars:
        return {}
    moments = tracking.decision_moments(raw, number).loc[:last]
    mean, found = policies.mean_parameters(config, last), {}
    for lap in moments.index:
        known = tracking.known_at(raw, moments[lap])
        seen = calibration.build_lap_table(race, known)
        state = tracking.track(known, seen, cars, number, lap, moments, mean).state
        loss = mean.typical_loss[0, state.z[0]]
        found[int(lap)] = around(state, cars, number, loss)
    return found


def around(state, cars, number, loss) -> list[dict]:
    """The cars closest to `number` in the order of the race if it lost `loss` seconds now and the others did not
    stop: place, and seconds behind it, negative for those ahead."""
    H, own = state.H[0].copy(), cars.index(number)
    H[own] += loss
    order = [i for i in np.argsort(H, kind="stable") if state.alive[0, i]]
    mine = order.index(own)
    near = range(max(0, mine - AROUND), min(len(order), mine + AROUND + 1))
    return [{"car": int(cars[order[i]]), "place": i + 1, "gap": float(H[order[i]] - H[own])} for i in near]

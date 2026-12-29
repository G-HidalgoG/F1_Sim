"""One race told in order: what happens to a car, lap by lap, as data and as short sentences
(specs/questions.md).

A race is a table with one row per car and lap run, with the columns of `monte_carlo.one_race`: `lap`,
`car`, `position`, `compound`, `stops`, `track`, and `retires`. Only the order at the end of each lap is
known, so nothing is said about where on the lap something happened.
"""

import pandas as pd

from pitwall.state import GREEN, SAFETY_CAR, VSC

CLOSE = 2  # positions before the lap: assumption
TRACK = {VSC: "VSC", SAFETY_CAR: "safety car"}


def ordinal(n: int) -> str:
    ending = "th" if n % 100 in (11, 12, 13) else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{ending}"


def picture(table: pd.DataFrame, places: pd.Series) -> dict:
    """The whole race as plain values, to draw it. `places` is the grid, by car, from 1. The lists of a
    car start on lap 1 and end on the last lap it ran."""
    rows = {int(car): mine.sort_values("lap") for car, mine in table.groupby("car")}
    track = table.drop_duplicates("lap").sort_values("lap")["track"]
    stops = {car: mine[mine["stops"].astype(bool)] for car, mine in rows.items()}
    return {
        "laps": int(table["lap"].max()),
        "grid": {car: int(places[car]) for car in rows},
        "position": {car: mine["position"].astype(int).tolist() for car, mine in rows.items()},
        "compound": {car: mine["compound"].tolist() for car, mine in rows.items()},
        "stops": {car: mine["lap"].astype(int).tolist() for car, mine in stops.items()},
        "retired": {car: len(mine) for car, mine in rows.items() if mine["retires"].iloc[-1]},
        "track": track.astype(int).tolist(),
    }


def tell(race: dict, car: int, everything: bool = False, names: dict | None = None) -> list[dict]:
    """The moments of a race from `picture`, in order. Each one has its `lap` (0 is the grid), its
    `kind`, the `text`, and the position of the car after it. With `everything`, also those of the
    others that do not affect the car."""
    names = names or {other: f"car {other}" for other in race["grid"]}
    start = _start(race, car, names)
    moments = [start, *_out_on_lap_1(race, car, start, everything, names)]
    last = race["laps"] if everything else len(race["position"][car])
    for lap in range(2, last + 1):
        moments += _track(race, lap)
        told = {car}
        if lap <= len(race["position"][car]):
            mine, swapped = _own_lap(race, car, lap, names)
            close = _rivals_close(race, car, lap, set() if everything else swapped, names)
            moments += mine + close
            told |= {moment["car"] for moment in close}
        if everything:
            for other in sorted(race["grid"], key=lambda one: _before(race, one, lap)):
                if other not in told and lap <= len(race["position"][other]):
                    moments += _other_lap(race, other, lap, names)
    if car not in race["retired"]:
        last, ran = race["position"][car][-1], len(race["position"][car])
        text = f"Finishes {ordinal(last)} after {ran} laps, {_number_of_stops(race, car)}."
        moments.append(_moment(ran, "finish", car, last, text))
    return moments


def changes(race: dict, car: int, lap: int) -> list[dict]:
    """The cars that `car` gets ahead of on a lap, or that get ahead of it, and why: `track`, `own stop`,
    `rival stop`, `both stop`, `retirement`, or `start` on lap 1."""
    found, now = [], race["position"][car][lap - 1]
    before = _before(race, car, lap)
    for other in sorted(race["grid"], key=lambda one: _before(race, one, lap)):
        if other == car or lap > len(race["position"][other]):
            continue
        was_ahead = _before(race, other, lap) < before
        is_ahead = race["position"][other][lap - 1] < now
        if was_ahead == is_ahead:
            continue
        own, its = (_stopping(race, one, lap) for one in (car, other))
        if race["retired"].get(other) == lap and was_ahead:
            why = "retirement"  # in a real race, it can also get ahead on its last lap
        elif lap == 1:
            why = "start"
        else:
            why = {(0, 0): "track", (1, 0): "own stop", (0, 1): "rival stop"}.get(
                (own, its), "both stop"
            )
        found.append({"car": other, "gained": was_ahead, "why": why})
    return found


def _stopping(race, car, lap):
    """Whether a stop costs time to the car on that lap. In a real race, it already does before the line, on
    the lap that enters the pits: `enters`, which a simulated race does not have."""
    return lap in race["stops"][car] or lap in race.get("enters", {}).get(car, ())


# Each part of the race


def _start(race, car, names):
    grid, now = race["grid"][car], race["position"][car][0]
    tyres = race["compound"][car][0].lower()
    text = f"Starts {ordinal(grid)} on {tyres} tyres. "
    if race["retired"].get(car) == 1:
        return _moment(1, "retirement", car, now, text + "Retires on lap 1.")
    swaps = changes(race, car, 1)
    if swaps:
        text += f"Lap 1: {_clauses(swaps, names)}. "
    text += f"It is {'still ' if now == grid else ''}{ordinal(now)} after lap 1."
    return _moment(1, "start", car, now, text, swaps)


def _out_on_lap_1(race, car, start, everything, names):
    """The retirements of the others on lap 1 that the start has not told: all, or those close to it."""
    told, ours = {car, *(swap["car"] for swap in start["changes"])}, race["grid"][car]
    return [
        _moment(
            1,
            "rival retirement",
            other,
            race["position"][other][0],
            f"Lap 1: {names[other]} retires.",
        )
        for other, lap in race["retired"].items()
        if lap == 1
        and other not in told
        and (everything or abs(race["grid"][other] - ours) <= CLOSE)
    ]


def _retires(race, car, lap, before):
    """A car can stop at the start of its last lap."""
    stops = lap in race["stops"][car]
    tyres = f"stops for {race['compound'][car][lap - 1].lower()} tyres and " if stops else ""
    return f"{tyres}retires, when it was {ordinal(before)}."


def _track(race, lap):
    status = race["track"][lap - 1]
    if status == GREEN or (lap > 1 and race["track"][lap - 2] == status):
        return []
    last = lap
    while last < race["laps"] and race["track"][last] == status:
        last += 1
    when = f"Lap {lap}" if last == lap else f"Laps {lap} to {last}"
    text = f"{when}: {TRACK[status]}."
    return [_moment(lap, "track", None, None, text) | {"status": status, "until": last}]


def _own_lap(race, car, lap, names):
    """What happens to the car on a lap, in one sentence, and the rivals named in it."""
    before, now = _before(race, car, lap), race["position"][car][lap - 1]
    if race["retired"].get(car) == lap:
        text = f"Lap {lap}: {_retires(race, car, lap, before)}"
        return [_moment(lap, "retirement", car, now, text)], set()
    swaps, stops = changes(race, car, lap), lap in race["stops"][car]
    if not swaps and not stops:
        return [], set()
    parts = [f"stops for {race['compound'][car][lap - 1].lower()} tyres"] if stops else []
    if swaps:
        parts.append(_clauses(swaps, names))
    text = f"Lap {lap}: {'; '.join(parts)}. {_from_to(before, now)}."
    return [_moment(lap, "stop" if stops else "place", car, now, text, swaps)], {
        swap["car"] for swap in swaps
    }


def _rivals_close(race, car, lap, told, names):
    found, ours = [], _before(race, car, lap)
    for other in sorted(race["grid"], key=lambda one: _before(race, one, lap)):
        close = abs(_before(race, other, lap) - ours) <= CLOSE
        if other != car and close and other not in told and lap <= len(race["position"][other]):
            found += _other_lap(race, other, lap, names, passes=False)
    return found


def _other_lap(race, car, lap, names, passes=True):
    """The retirement, the stop, or the passes on track of another car on a lap."""
    before, now = _before(race, car, lap), race["position"][car][lap - 1]
    if race["retired"].get(car) == lap:
        text = f"Lap {lap}: {names[car]} {_retires(race, car, lap, before)}"
        return [_moment(lap, "rival retirement", car, now, text)]
    if lap in race["stops"][car]:
        tyres = race["compound"][car][lap - 1].lower()
        text = f"Lap {lap}: {names[car]} stops for {tyres} tyres. {_from_to(before, now)}."
        return [_moment(lap, "rival stop", car, now, text)]
    passed = [s for s in changes(race, car, lap) if s["gained"] and s["why"] == "track"]
    if not passes or not passed:
        return []
    text = f"Lap {lap}: {names[car]} {_clauses(passed, names)}. It is {ordinal(now)}."
    return [_moment(lap, "rival pass", car, now, text, passed)]


# Words


_CLAUSES = {
    ("start", True): "gets ahead of {}",
    ("start", False): "falls behind {}",
    ("track", True): "passes {}",
    ("track", False): "is passed by {}",
    ("own stop", True): "gets ahead of {} with the stop",
    ("own stop", False): "falls behind {}",
    ("rival stop", True): "gets ahead of {} (pit stop)",
    ("rival stop", False): "falls behind {} despite its pit stop",
    ("both stop", True): "comes out ahead of {}, which also stops",
    ("both stop", False): "comes out behind {}, which also stops",
    ("retirement", True): "gains the place of {} (retired)",
}


def _clauses(swaps, names):
    """The places gained and lost, one part for each reason."""
    groups = {}
    for swap in swaps:
        groups.setdefault((swap["why"], swap["gained"]), []).append(names[swap["car"]])
    return "; ".join(_CLAUSES[key].format(_together(cars)) for key, cars in groups.items())


def _together(words):
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def _from_to(before, now):
    return f"Still {ordinal(now)}" if before == now else f"From {ordinal(before)} to {ordinal(now)}"


def _number_of_stops(race, car):
    n = len(race["stops"][car])
    return f"with {n or 'no'} stop{'' if n == 1 else 's'}"


def _moment(lap, kind, car, position, text, swaps=()):
    found = {"lap": lap, "kind": kind, "car": car, "position": position, "text": text}
    return found | {"changes": list(swaps)}


def _before(race, car, lap):
    """Position at the start of a lap. A car that is out goes last."""
    if lap == 1:
        return race["grid"][car]
    laps = race["position"][car]
    return laps[lap - 2] if lap <= len(laps) else len(race["grid"]) + 1

"""Full races from the grid: many at once with their summary, one in full detail, how well they
predict a real race, and how the cars choose their stops."""

from dataclasses import dataclass
from functools import cached_property

import numpy as np
import pandas as pd
from scipy import stats

from pitwall import calibration, policies, track
from pitwall.car import normal_quantile
from pitwall.core import advance_lap
from pitwall.core_numba import ActionTable, simulate
from pitwall.rng import PACE, PIT_STOP, RETIREMENT, TRACK, uniform
from pitwall.state import CONTINUE, GREEN, State, positions, repeat_state

POINTS = np.array([25, 18, 15, 12, 10, 8, 6, 4, 2, 1])
BATCH = 10_000  # races in memory at the same time


@dataclass
class Race:
    """A race before it starts."""

    config: dict  # file of the circuit
    laps: int
    places: pd.Series  # on the grid, from 1, by car, for the cars of `config`
    start: dict  # from `calibration.fit_start`
    tyres: pd.DataFrame  # `compound` and `age` at the start, by car, from `starting_tyres`

    @cached_property
    def tables(self) -> np.ndarray:
        """Actions of the cars, in the form of `ActionTable`. Each car follows one table per race."""
        return policies.rival_tables(self.config, self.laps)


@dataclass
class Counts:
    """What happened in `n` races, per car. They can be added."""

    n: int
    position: np.ndarray  # (C, C): races in each position
    finished: np.ndarray  # (C,)
    stop_lap: np.ndarray  # (C, T + 1): races with a stop on each lap
    stops: np.ndarray  # (C, T + 1): races with each number of stops

    def __add__(self, other):
        fields = ("position", "finished", "stop_lap", "stops")
        added = (getattr(self, name) + getattr(other, name) for name in fields)
        return Counts(self.n + other.n, *added)


def count(state, policy, parameters, seed, scenarios) -> Counts:
    """Simulate from any state to the end, and count. The stops are those from that state on."""
    cars, laps = state.H.shape[1], parameters.laps
    stops = np.zeros((len(scenarios), cars, laps + 1), np.int8)
    result = simulate(state, policy, parameters, seed, scenarios, stops=stops)
    return Counts(
        n=len(scenarios),
        position=_tally(result.position - 1, cars),
        finished=result.finished.sum(axis=0),
        stop_lap=stops.sum(axis=0, dtype=np.int64),
        stops=_tally(stops.sum(axis=2), laps + 1),
    )


def count_races(race: Race, seed: int, n: int, progress=None) -> Counts:
    """`n` races from the grid, in batches. `progress` is called after each one with the races done."""
    total = None
    for first in range(0, n, BATCH):
        scenarios = np.arange(first, min(first + BATCH, n))
        counts = count(*set_up(race, seed, scenarios), seed, scenarios)
        total = counts if total is None else total + counts
        if progress:
            progress(total.n)
    return total


def set_up(race: Race, seed: int, scenarios):
    """State after the first lap, policy, and parameters of each scenario."""
    parameters = calibration.race_parameters(race.config, race.laps, seed, scenarios)
    state = first_lap(race, parameters, seed, scenarios)
    return state, follow(race.tables, seed, scenarios, state.H.shape[1]), parameters


def follow(tables, seed, scenarios, cars):
    """Policy where each car follows one of the `tables` in each scenario."""
    # Lap 0 is never run, so this draw is not used by any stop.
    drawn = _draw(seed, scenarios, cars, 0, PIT_STOP)
    return ActionTable(tables, (drawn * len(tables)).astype(np.int64))


def first_lap(race: Race, parameters, seed: int, scenarios) -> State:
    """State at the start of lap 2. Each car gets its place on the grid plus a variation, and their
    order gives the gaps. The tyres are those it really started on. Lap 1 is green."""
    cars = list(race.config["lap_time"]["base"]["cars"])
    places, tyres = race.places.loc[cars], race.tyres.loc[cars]
    shape = (len(scenarios), len(places))
    draws = _draw(seed, scenarios, shape[1], 1, PACE)
    normal = np.array([normal_quantile(w) for w in draws.ravel()]).reshape(shape)
    reached = stats.rankdata(places.to_numpy() + race.start["deviation"] * normal, axis=1)
    green_lap = race.config["neutralized_laps"]["green_lap"]["value"]
    retires = _draw(seed, scenarios, shape[1], 1, RETIREMENT) < parameters.retirement[:, None]
    changes = parameters.status_changes
    statuses = [
        track.next_status(uniform(seed, scenario, 0, 2, TRACK), GREEN, 1, changes[n])
        for n, scenario in enumerate(scenarios)
    ]
    z = np.array(statuses, np.int8)
    return State(
        H=race.start["leader"] * green_lap + race.start["gaps"][reached.astype(int) - 1],
        c=np.tile(tyres["compound"].to_numpy(np.int8), (shape[0], 1)),
        e=np.tile(tyres["age"].to_numpy(np.int16) + np.int16(1), (shape[0], 1)),
        u=np.zeros(shape, np.int8),
        alive=np.where(retires, 0, 1).astype(np.int8),
        z=z,
        z_age=np.where(z == GREEN, 1, 0).astype(np.int16),
        t=2,
    )


def starting_tyres(stints: pd.DataFrame) -> pd.DataFrame:
    """Compound, as in the state, and age of the tyres each car starts on, from the raw stints."""
    first = stints[stints["lap_start"] == 1].set_index("driver_number")
    codes = {name: code for code, name in enumerate(calibration.COMPOUNDS)}
    unknown = first.loc[~first["compound"].isin(list(codes)), "compound"]
    if len(unknown):
        raise ValueError(f"starting compounds must be soft, medium, or hard: {unknown.to_dict()}")
    return pd.DataFrame({"compound": first["compound"].map(codes), "age": first["tyre_age_at_start"]})


def summary(counts: Counts, cars) -> pd.DataFrame:
    """Per car, the mean position, the points, and the stops, with their standard errors, and the
    probabilities of winning, of the podium, and of finishing, with their 95% intervals."""
    size = counts.position.shape[1]
    points = np.append(POINTS, np.zeros(max(size - len(POINTS), 0)))[:size]
    table = pd.DataFrame(index=pd.Index(cars, name="car"))
    of_stops = np.arange(counts.stops.shape[1])
    for name, tally, values in (
        ("position", counts.position, np.arange(1, size + 1)),
        ("points", counts.position, points),
        ("stops", counts.stops, of_stops),
    ):
        table[name], table[f"{name}_error"] = _mean(tally, values)
    events = {
        "win": counts.position[:, 0],
        "podium": counts.position[:, :3].sum(axis=1),
        "finish": counts.finished,
    }
    for name, times in events.items():
        table[name] = times / counts.n
        table[f"{name}_low"], table[f"{name}_high"] = proportion_interval(times, counts.n)
    return table


def proportion_interval(times, n, confidence=0.95):
    """Wilson interval of a probability, which also works when it never or always happened."""
    z2 = normal_quantile((1 + confidence) / 2) ** 2
    p = np.asarray(times) / n
    middle = p + z2 / (2 * n)
    half = np.sqrt(z2 * (p * (1 - p) / n + z2 / (4 * n**2)))
    return (middle - half) / (1 + z2 / n), (middle + half) / (1 + z2 / n)


def one_race(race: Race, seed: int, scenario: int) -> pd.DataFrame:
    """Every lap of one of the races of `count_races`, one row per car and lap still running, with the
    reference core."""
    scenarios = np.array([scenario])
    state, policy, parameters = set_up(race, seed, scenarios)
    cars = list(race.config["lap_time"]["base"]["cars"])
    rows, before = [_rows(state, cars, np.ones(len(cars), bool), CONTINUE, GREEN)], state
    while before.t <= race.laps:
        actions = policy(before)
        after = advance_lap(before, actions, parameters, seed, scenarios)
        rows.append(_rows(after, cars, before.alive[0] == 1, actions[0], before.z[0]))
        before = after
    return pd.concat(rows, ignore_index=True)


def _rows(state, cars, ran, actions, status):
    """What each car has done on the lap that ends at `state`, which was run with that `status`."""
    rows = pd.DataFrame(
        {
            "lap": state.t - 1,
            "car": cars,
            "position": positions(state.H, state.alive)[0],
            "H": state.H[0],
            "compound": np.array(calibration.COMPOUNDS)[state.c[0]],
            "age": state.e[0] - 1,
            "stops": actions != CONTINUE,
            "track": int(status),
            "retires": state.alive[0] == 0,
        }
    )
    return rows[ran].sort_values("position")


# Validation


def grid_frequencies(results: pd.DataFrame, size: int) -> np.ndarray:
    """Races, by place on the grid and final position. `results` has one row per race and car."""
    table = np.zeros((size, size))
    for _, race in results.groupby("date"):
        places = calibration.starting_places(race)
        final = race.set_index("driver_number")["position"].loc[places.index]
        np.add.at(table, (places.to_numpy() - 1, final.to_numpy() - 1), 1)
    return table


def probabilities(tally: np.ndarray) -> np.ndarray:
    """From counts, with one more race shared out among all the positions, so that none is 0."""
    more = tally + 1 / tally.shape[1]
    return more / more.sum(axis=1, keepdims=True)


def position_scores(probability: np.ndarray) -> np.ndarray:
    """Error of a prediction for each position that could be the real one, (C, C), in positions.

    It is the ranked probability score: the squared differences between the accumulated probabilities
    and what happened, added up. For a prediction without doubt, it is the distance to the real
    position. It cannot be improved by saying something else than what one believes.
    """
    size = probability.shape[1]
    happened = np.arange(size) >= np.arange(size)[:, None]  # by real position
    accumulated = probability.cumsum(axis=1)
    return ((accumulated[:, None] - happened) ** 2).sum(axis=2)


def validate(race: Race, final: pd.Series, others: pd.DataFrame, seed: int, n: int):
    """Compare what the simulator gave to the real positions, `final`, with two references: everyone
    finishes where they started, and the frequencies by place on the grid in `others`.

    Returns one row per car, and one per reference with the mean score of both, their difference,
    the `error` of that difference, and the difference `expected` if races were like the simulated
    ones. The error is the deviation of the difference over the simulated races, taken as real one by
    one: the cars of a race are not independent, so their number says little about it.
    """
    scenarios = np.arange(n)
    result = simulate(*set_up(race, seed, scenarios), seed, scenarios)
    cars = list(race.config["lap_time"]["base"]["cars"])
    size, place = len(cars), race.places.loc[cars].to_numpy() - 1
    simulated = result.position.astype(int) - 1
    given = {
        "simulator": probabilities(_tally(simulated, size)),
        "grid": np.eye(size)[place],
        "history": probabilities(grid_frequencies(others, size))[place],
    }
    scores = {name: position_scores(table) for name, table in given.items()}
    real, each = final.loc[cars].to_numpy() - 1, np.arange(size)
    by_car = pd.DataFrame({"place": place + 1, "real": real + 1}, index=pd.Index(cars, name="car"))
    low, high = np.quantile(simulated, [0.05, 0.95], axis=0, method="inverted_cdf") + 1
    by_car["low"], by_car["high"] = low.astype(int), high.astype(int)
    for name, table in given.items():
        by_car[f"probability_{name}"] = table[each, real]
        by_car[f"score_{name}"] = scores[name][each, real]
    rows = {}
    for name in ("grid", "history"):
        difference = scores["simulator"] - scores[name]
        by_race = difference[each, simulated].mean(axis=1)
        rows[name] = {
            "simulator": by_car["score_simulator"].mean(),
            "reference": by_car[f"score_{name}"].mean(),
            "difference": difference[each, real].mean(),
            "error": by_race.std(),
            "expected": by_race.mean(),
        }
    return by_car, pd.DataFrame.from_dict(rows, "index")


# Stops


def real_stops(table: pd.DataFrame, raw: dict) -> pd.DataFrame:
    """Stops of a real race, one row each: `car`, `lap`, and whether the car entered the pits on
    `green`, that is, without a VSC or a safety car. The lap is the first one on the new tyres, as in
    the simulator. A car that retires in the pits makes no stop."""
    stops, intervals = raw["pit_stops"], calibration.track_intervals(raw["race_control"])
    left = pd.to_datetime(stops["date"], format="ISO8601", utc=True)
    entered = left - pd.to_timedelta(stops["lane_duration"], unit="s")
    green = pd.Series(True, stops.index)
    for interval in intervals[intervals["status"] != calibration.YELLOW].itertuples():
        ends_later = pd.isna(interval.end) | (entered < interval.end)
        green &= ~((entered >= interval.start) & ends_later)
    found = pd.DataFrame({"car": stops["driver_number"], "lap": stops["lap_number"] + 1, "green": green})
    ran = pd.MultiIndex.from_frame(table[["car", "lap"]])
    return found[pd.MultiIndex.from_frame(found[["car", "lap"]]).isin(ran)].reset_index(drop=True)


def share_together(first: pd.DataFrame, compound: pd.Series) -> float:
    """Among the pairs of cars that started on the same compound and made their first stop on green,
    the share that made it on the same lap. `first` holds the first stop of each car."""
    laps = first[first["green"]].set_index("car")["lap"]
    same = total = 0
    for _, group in laps.groupby(compound.loc[laps.index]):
        times = group.value_counts()
        same += (times * (times - 1) / 2).sum()
        total += len(group) * (len(group) - 1) / 2
    return same / total if total else np.nan


def compare_stops(race: Race, table: pd.DataFrame, raw: dict, seed: int, n: int = 200):
    """P4. The shared first stops and the share of stops under a neutralization, in the real race and in
    `n` simulated ones from its gaps after lap 1, with one table for all the cars and with several.

    Returns the real values and, for each option, one row per simulated race.
    """
    cars, compound = list(race.config["lap_time"]["base"]["cars"]), race.tyres["compound"]
    stops = real_stops(table, raw).query("car in @cars").sort_values("lap")
    simulated = {}
    mean = policies.single_car_table(policies.mean_parameters(race.config, race.laps))[0]
    for option, tables in (("one table", mean[None]), ("several tables", race.tables)):
        scenarios = np.arange(n)
        parameters = calibration.race_parameters(race.config, race.laps, seed, scenarios)
        state = repeat_state(after_first_lap(race, table), n)
        marks = np.zeros((*state.H.shape, race.laps + 1), np.int8)
        policy = follow(tables, seed, scenarios, len(cars))
        simulate(state, policy, parameters, seed, scenarios, stops=marks)
        green = track_statuses(state, parameters, seed, scenarios) == GREEN
        rows = []
        for one, on_green in zip(marks, green):
            who, laps = np.nonzero(one)
            made = pd.DataFrame({"car": np.array(cars)[who], "lap": laps, "green": on_green[laps]})
            rows.append(_of_stops(made, compound, len(cars)))
        simulated[option] = pd.DataFrame(rows)
    return _of_stops(stops, compound, len(cars)), simulated


def _of_stops(stops, compound, cars):
    """What is compared of the stops of a race, sorted by lap within each car."""
    together = share_together(stops.drop_duplicates("car"), compound)
    neutralized = (~stops["green"]).mean() if len(stops) else np.nan
    return {"together": together, "neutralized": neutralized, "per_car": len(stops) / cars}


def after_first_lap(race: Race, table: pd.DataFrame) -> State:
    """State at the start of lap 2 with the real gaps, from the lap table, and the real tyres."""
    cars = list(race.config["lap_time"]["base"]["cars"])
    H = table[table["lap"] == 1].set_index("car")["H"].loc[cars].to_numpy(float)[None]
    tyres = race.tyres.loc[cars]
    return State(
        H=H,
        c=tyres["compound"].to_numpy(np.int8)[None],
        e=tyres["age"].to_numpy(np.int16)[None] + np.int16(1),
        u=np.zeros(H.shape, np.int8),
        alive=np.ones(H.shape, np.int8),
        z=np.full(1, GREEN, np.int8),
        z_age=np.ones(1, np.int16),
        t=2,
    )


def track_statuses(state, parameters, seed: int, scenarios) -> np.ndarray:
    """Track status of each lap from `state.t` on, (N, T + 1), with 0 before. It does not depend on the
    actions, so it is known without simulating the race, from the same draws as the core."""
    found = np.zeros((len(scenarios), parameters.laps + 1), np.int8)
    for n, scenario in enumerate(scenarios):
        z, z_age, changes = state.z[n], state.z_age[n], parameters.status_changes[n]
        found[n, state.t] = z
        for t in range(state.t + 1, parameters.laps + 1):
            new = track.next_status(uniform(seed, scenario, 0, t, TRACK), z, z_age + 1, changes)
            z, z_age = new, z_age + 1 if new == z else 0
            found[n, t] = z
    return found


def _tally(values, size):
    """Times that each value from 0 to `size` - 1 appears in each column."""
    return np.array([np.bincount(column, minlength=size) for column in np.asarray(values).T])


def _mean(tally, values):
    """Mean of each row of counts of `values`, and its standard error."""
    n = tally.sum(axis=1)
    mean = tally @ values / n
    variance = tally @ (np.asarray(values, dtype=float) ** 2) / n - mean**2
    return mean, np.sqrt(np.maximum(variance, 0) / n)


def _draw(seed, scenarios, cars, lap, use):
    return np.array([[uniform(seed, n, i, lap, use) for i in range(cars)] for n in scenarios])

"""Full races from the grid: many at once with their summary, one in full detail, and how well they
predict a real race."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats

from pitwall import calibration
from pitwall.car import normal_quantile
from pitwall.core import advance_lap
from pitwall.core_numba import ActionTable, simulate
from pitwall.rng import PACE, PIT_STOP, RETIREMENT, uniform
from pitwall.state import CONTINUE, GREEN, MEDIUM, PIT_HARD, State, positions

POINTS = np.array([25, 18, 15, 12, 10, 8, 6, 4, 2, 1])
BATCH = 10_000  # races in memory at the same time

# Provisional strategy, until Block 8: the one of the test R6. All are assumptions.
PLANS = 9  # different lengths of the stints, so that not every car stops on the same lap
EARLIEST, LATEST = 0.75, 1.25  # those lengths, over that of equal stints
UNDER_NEUTRALIZATION = 0.6  # part of its length from which a stint ends if the stop is cheaper
LAST_LAPS = 8  # without stops


@dataclass
class Race:
    """A race before it starts."""

    config: dict  # file of the circuit
    laps: int
    places: pd.Series  # on the grid, from 1, by car, for the cars of `config`
    start: dict  # from `calibration.fit_start`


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


def count_races(race: Race, seed: int, n: int) -> Counts:
    """`n` races from the grid, in batches."""
    total = None
    for first in range(0, n, BATCH):
        scenarios = np.arange(first, min(first + BATCH, n))
        counts = count(*set_up(race, seed, scenarios), seed, scenarios)
        total = counts if total is None else total + counts
    return total


def set_up(race: Race, seed: int, scenarios):
    """State after the first lap, policy, and parameters of each scenario."""
    parameters = calibration.race_parameters(race.config, race.laps, seed, scenarios)
    state = first_lap(race, parameters, seed, scenarios)
    # Lap 0 is never run, so this draw is not used by any stop.
    drawn = _draw(seed, scenarios, state.H.shape[1], 0, PIT_STOP)
    policy = ActionTable(stint_plans(race.config, race.laps), (drawn * PLANS).astype(np.int64))
    return state, policy, parameters


def first_lap(race: Race, parameters, seed: int, scenarios) -> State:
    """State at the start of lap 2. Each car gets its place on the grid plus a variation, and their
    order gives the gaps. All start on new mediums, an assumption that lasts until Block 8."""
    places = race.places.loc[list(race.config["lap_time"]["base"]["cars"])]
    shape = (len(scenarios), len(places))
    draws = _draw(seed, scenarios, shape[1], 1, PACE)
    normal = np.array([normal_quantile(w) for w in draws.ravel()]).reshape(shape)
    reached = stats.rankdata(places.to_numpy() + race.start["deviation"] * normal, axis=1)
    green_lap = race.config["neutralized_laps"]["green_lap"]["value"]
    retires = _draw(seed, scenarios, shape[1], 1, RETIREMENT) < parameters.retirement[:, None]
    return State(
        H=race.start["leader"] * green_lap + race.start["gaps"][reached.astype(int) - 1],
        c=np.full(shape, MEDIUM, np.int8),
        e=np.ones(shape, np.int16),
        u=np.zeros(shape, np.int8),
        alive=np.where(retires, 0, 1).astype(np.int8),
        z=np.full(shape[0], GREEN, np.int8),
        z_age=np.ones(shape[0], np.int16),
        t=2,
    )


def stint_plans(config: dict, laps: int) -> np.ndarray:
    """Actions of `ActionTable`: the number of equal stints that is fastest with the wear and the pit
    loss of the circuit, two or more, each plan a bit shorter or longer, always on to hards."""
    wear = config["lap_time"]["wear"]["HARD"]["value"]
    loss = config["pit_stop"]["typical_loss"]["green"]["value"]
    stints = min(range(2, 6), key=lambda k: wear * laps**2 / (2 * k) + (k - 1) * loss)
    length = laps / stints * np.linspace(EARLIEST, LATEST, PLANS)
    shape = (PLANS, laps + 1, 3, laps + 1, 2, 3)
    _, lap, _, age, _, status = np.ogrid[tuple(slice(size) for size in shape)]
    length = length.reshape(-1, 1, 1, 1, 1, 1)
    due = age >= np.where(status == GREEN, length, UNDER_NEUTRALIZATION * length)
    stops = due & (laps - lap > LAST_LAPS)
    return np.broadcast_to(np.where(stops, PIT_HARD, CONTINUE), shape).astype(np.int8)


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
    rows, before = [_rows(state, cars, np.ones(len(cars), bool), CONTINUE)], state
    while before.t <= race.laps:
        actions = policy(before)
        after = advance_lap(before, actions, parameters, seed, scenarios)
        rows.append(_rows(after, cars, before.alive[0] == 1, actions[0]))
        before = after
    return pd.concat(rows, ignore_index=True)


def _rows(state, cars, ran, actions):
    """What each car has done on the lap that ends at `state`."""
    rows = pd.DataFrame(
        {
            "lap": state.t - 1,
            "car": cars,
            "position": positions(state.H, state.alive)[0],
            "H": state.H[0],
            "compound": np.array(calibration.COMPOUNDS)[state.c[0]],
            "age": state.e[0] - 1,
            "stops": actions != CONTINUE,
            "track": int(state.z[0]),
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

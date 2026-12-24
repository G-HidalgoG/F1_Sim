"""Comparison between engines: each one plays the same races, from the same states, in a reality that
it does not know (specs/engines.md)."""

import copy
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd
from scipy import stats

from pitwall import calibration, monte_carlo
from pitwall.core import advance_lap
from pitwall.engines import rollout
from pitwall.state import CONTINUE, Parameters, Result, State, positions

PHASES = 4  # the races start at the beginning, and after 1/4, 1/2, and 3/4 of the laps
ERRORS_LOWER = 2  # of the midpoint of overtaking, with easy traffic
ACTION_NAMES = ("continue", "pit soft", "pit medium", "pit hard")
TRACK_NAMES = ("", "VSC", "safety car")
WIDER = 1.28  # normal intervals that cover 80% would cover 90%
LAST_SEED = 2**32 - 2  # of a race: with the next one, that of the engine does not fit in 64 bits


@dataclass
class Start:
    """A car and the moment of a simulated race when an engine takes it over."""

    scenario: int  # of the race
    car: int  # its index
    state: State


@dataclass
class Reality:
    """What really happens in one race. The engines never receive it."""

    parameters: Parameters
    policy: object  # of the rivals; what it says of our car is not used
    seed: int
    scenario: int


# Realities


def easy_traffic(parameters: Parameters, config: dict) -> Parameters:
    """The same draws, without traffic loss and with an easier overtaking."""
    lower = ERRORS_LOWER * config["overtaking"]["midpoint"]["error"]
    return replace(
        parameters,
        traffic_loss=np.zeros_like(parameters.traffic_loss),
        overtake_midpoint=parameters.overtake_midpoint - lower,
    )


def wider_errors(config: dict) -> dict:
    """The file of a circuit with all the errors, and the noise of the cars, `WIDER` times larger."""

    def widen(entry):
        if not isinstance(entry, dict):
            return entry
        return {k: v * WIDER if k == "error" else widen(v) for k, v in entry.items()}

    changed = widen(copy.deepcopy(config))
    for noise in changed["lap_time"]["noise"]["cars"].values():
        noise["value"] *= WIDER
    return changed


REALITIES = ("calibrated", "easy_traffic", "wider_errors")


def make_reality(race, seed: int, scenario: int, kind: str = "calibrated"):
    """The race `scenario` of `monte_carlo.set_up`, from lap 2, and its reality. Whatever the `kind`,
    the race starts the same and the rivals follow the same tables."""
    state, policy, parameters = monte_carlo.set_up(race, seed, [scenario])
    if kind == "easy_traffic":
        parameters = easy_traffic(parameters, race.config)
    elif kind == "wider_errors":
        wider = wider_errors(race.config)
        parameters = calibration.race_parameters(wider, race.laps, seed, [scenario])
    return state, Reality(parameters, policy, seed, scenario)


# Races


def seed_of_engine(seed: int, scenario: int) -> np.uint64:
    """Seed for the engine that plays a race, different for each one and never one of a reality. It is
    unsigned because Numba takes an `int` as signed, and half of the seeds would not fit."""
    if not 0 <= seed <= LAST_SEED:
        raise ValueError("the seed of a race must be between 0 and 2**32 - 2")
    return np.uint64(((seed + 1) << 32) + int(scenario))


def play(state, car, reality, engine, model, time_limit, engine_seed):
    """Play a race from `state` to the end, with `engine` deciding for `car` on every lap.

    Returns the `Result` and one row per lap of the car: the state before deciding, and what the
    engine said in `recommendation`.
    """
    if engine_seed == reality.seed:
        raise ValueError("with the seed of the race, the engine would see its future")
    rows = []
    while state.t <= reality.parameters.laps:
        actions = np.array(reality.policy(state))
        if state.alive[0, car]:
            told = engine(what_is_seen(state), car, model, time_limit, engine_seed)
            actions[0, car] = told.action
            rows.append(_row(state, car, told))
        else:
            actions[0, car] = CONTINUE  # it has no effect
        state = advance_lap(state, actions, reality.parameters, reality.seed, [reality.scenario])
    result = Result(positions(state.H, state.alive), state.H, state.alive == 1)
    return result, pd.DataFrame(rows)


def what_is_seen(state) -> State:
    """The state without the noise of each car, which only the reality knows."""
    return replace(state, r=np.zeros_like(state.r))


def _row(state, car, told):
    return {
        "lap": state.t,
        "track": int(state.z[0]),
        "position": int(positions(state.H, state.alive)[0, car]),
        "compound": int(state.c[0, car]),
        "age": int(state.e[0, car]),
        "recommendation": told,
    }


def make_starts(race, seed: int, number: int) -> list[Start]:
    """States of simulated races where every car follows its policy, ours the base one. The cars take
    turns in each phase of the race. A race where the car has already retired is skipped."""
    cars, starts, scenario = len(race.places), [], 0
    base = rollout.base_table(race.config, race.laps)
    while len(starts) < number:
        phase, car = len(starts) % PHASES, len(starts) // PHASES % cars
        first = 2 + phase * (race.laps - 2) // PHASES
        state, reality = make_reality(race, seed, scenario)
        while state.t < first and state.alive[0, car]:
            actions = np.array(reality.policy(state))
            actions[0, car] = _follow(base, state, car)
            state = advance_lap(state, actions, reality.parameters, seed, [scenario])
        if state.alive[0, car]:
            starts.append(Start(scenario, car, state))
        scenario += 1
    return starts


def _follow(table, state, car):
    return rollout.ActionTable(table[None])(state)[0, car]


def compare(race, starts, kind, engines, seed, time_limit) -> pd.DataFrame:
    """Each engine plays the race of each start to the end. One row per start and engine, with the
    value of the final position, the number of decisions that left the base, and the times."""
    tables = rollout.believed_tables(race.config, race.laps)
    rows = []
    for start in starts:
        _, reality = make_reality(race, seed, start.scenario, kind)
        model = rollout.Model(race.config, race.laps, start.car, tables)
        engine_seed = seed_of_engine(seed, start.scenario)
        if set(engines) - {"M0"}:
            model.prepare(engine_seed)
            if not rows:  # to compile
                rollout.two_stages(start.state, start.car, model, 0.0, engine_seed)
        for name in engines:
            result, laps = play(
                start.state,
                start.car,
                reality,
                rollout.ENGINES[name],
                model,
                time_limit,
                engine_seed,
            )
            told = list(laps["recommendation"])
            rows.append(
                {
                    "scenario": start.scenario,
                    "car": start.car,
                    "first_lap": start.state.t,
                    "engine": name,
                    "value": rollout.race_value(result, start.car)[0],
                    "position": result.position[0, start.car],
                    "left_base": sum(r.action != r.base for r in told),
                    "not_enough": sum(not r.enough for r in told),
                    "past_oldest": sum(r.past_oldest for r in told),
                    "blocks": [r.blocks for r in told],
                    "seconds": [r.seconds for r in told],
                }
            )
    return pd.DataFrame(rows)


def advantages(
    races: pd.DataFrame, column="value", reference="M0", confidence=0.95
) -> pd.DataFrame:
    """Mean of `column` of each engine minus that of the `reference`, race by race, with its error and
    its interval, for all the races and by the lap when they started."""
    values = races.pivot(index=["first_lap", "scenario"], columns="engine", values=column)
    differences = values.drop(columns=reference).sub(values[reference], axis=0)
    rows = []
    groups = {"all": differences} | dict(list(differences.groupby("first_lap")))
    for first_lap, group in groups.items():
        for name, difference in group.items():
            n, mean = len(difference), difference.mean()
            error = difference.std() / np.sqrt(n)
            half = stats.t.ppf((1 + confidence) / 2, n - 1) * error
            rows.append(
                {
                    "first_lap": first_lap,
                    "engine": name,
                    "races": n,
                    "difference": mean,
                    "error": error,
                    "low": mean - half,
                    "high": mean + half,
                    "better": (difference > 0).sum(),
                    "worse": (difference < 0).sum(),
                }
            )
    return pd.DataFrame(rows)


def times_of(races) -> pd.DataFrame:
    """Per engine, the time and the scenarios of each decision, and how often it left the base."""
    rows = {}
    for name, mine in races.groupby("engine"):
        seconds = np.concatenate(mine["seconds"].to_list())
        blocks = np.concatenate(mine["blocks"].to_list())
        rows[name] = {
            "decisions": len(seconds),
            "seconds": seconds.mean(),
            "seconds_95": np.quantile(seconds, 0.95),
            "scenarios": blocks.mean() * rollout.BLOCK,
            "not_enough": mine["not_enough"].sum() / len(seconds),
            "left_base": mine["left_base"].sum() / len(seconds),
            "races_changed": (mine["left_base"] > 0).mean(),
            "past_oldest": mine["past_oldest"].sum() / len(seconds),
        }
    return pd.DataFrame.from_dict(rows, "index")


def decision_table(played) -> pd.DataFrame:
    """The race of M2, one row per lap, and next to it that of the base policy. `played` holds what
    `play` returns for "M2" and "M0"."""
    alone = pd.DataFrame(
        {
            "lap": lap.lap,
            "base race: pos": str(lap.position),
            "tyre ": _tyre(lap),
            "does": ACTION_NAMES[lap.recommendation.action],
        }
        for lap in played["M0"][1].itertuples()
    )
    rows = pd.DataFrame(_told(lap) for lap in played["M2"][1].itertuples())
    return rows.merge(alone, on="lap", how="outer").fillna("")  # one of them may retire before


def _told(lap):
    """What M2 said on a lap. The best of the other actions is shown also when it is not followed."""
    told = lap.recommendation
    gains = told.values - told.values[told.base]
    gains[told.base] = np.nan

    def gain(action):
        return f"{gains[action]:+.2f} ± {told.errors[action]:.2f}"

    other = None if np.isnan(gains).all() else int(np.nanargmax(gains))
    return {
        "lap": lap.lap,
        "track": TRACK_NAMES[lap.track],
        "pos": str(lap.position),
        "tyre": _tyre(lap),
        "M2": ACTION_NAMES[told.action],
        "base": ACTION_NAMES[told.base],
        "gain": "0" if told.action == told.base else gain(told.action),
        "best other": "" if other is None else f"{ACTION_NAMES[other]} {gain(other)}",
    }


def _tyre(lap):
    return f"{calibration.COMPOUNDS[lap.compound].lower()} {lap.age}"


def stops_of(laps) -> list[str]:
    """The stops of a race of `play`."""
    actions = [(row.lap, row.recommendation.action) for row in laps.itertuples()]
    return [f"{ACTION_NAMES[a]} on lap {lap}" for lap, a in actions if a != CONTINUE]


# What the engines rest on


def variance_ratios(starts, model_of, seed) -> pd.DataFrame:
    """X3. Variance, between blocks, of the difference between stopping for each compound and
    continuing, with the same scenarios for both and with different ones: those of the next block.
    `model_of(car)` gives the model."""
    rows = []
    for start in starts:
        model, engine_seed = model_of(start.car), seed_of_engine(seed, start.scenario)
        ask = start.state, start.car, range(len(ACTION_NAMES)), model, engine_seed
        batches = [
            rollout.block_means(*ask, rollout.race_value, first)
            for first in range(0, rollout.MOST, rollout.FIRST)
        ]
        means = np.concatenate(batches, axis=1)
        for action in range(1, len(means)):
            others = np.roll(means[CONTINUE], 1)
            rows.append(
                {
                    "first_lap": start.state.t,
                    "scenario": start.scenario,
                    "action": action,
                    "same": (means[action] - means[CONTINUE]).var(ddof=1),
                    "independent": (means[action] - others).var(ddof=1),
                }
            )
    return pd.DataFrame(rows)


def one_draw(model, config, laps, seed, draw):
    """The same model, but sure that the parameters are those of a single draw."""
    parameters = calibration.race_parameters(config, laps, seed, [draw])
    return lambda seed, scenarios: (parameters, model(seed, scenarios)[1])


def calibration_changes(race, starts, model_of, seed, time_limit, draws=20) -> pd.DataFrame:
    """X8. What M2 decides in each start with the usual model, `usual`, and when it takes as exact each
    of several draws of the parameters, `action`."""
    rows = []
    for start in starts:
        model, engine_seed = model_of(start.car), seed_of_engine(seed, start.scenario)
        ask = (start.state, start.car), (time_limit, engine_seed)
        usual = rollout.two_stages(*ask[0], model, *ask[1])
        for draw in range(draws):
            sure = one_draw(model, race.config, race.laps, seed_of_engine(seed, 2**31), draw)
            told = rollout.two_stages(*ask[0], sure, *ask[1])
            rows.append(
                {
                    "first_lap": start.state.t,
                    "scenario": start.scenario,
                    "draw": draw,
                    "base": usual.base,
                    "usual": usual.action,
                    "action": told.action,
                }
            )
    changes = pd.DataFrame(rows)
    stops, stopped = changes["action"] != CONTINUE, changes["usual"] != CONTINUE
    changes["other_stop"] = stops != stopped
    changes["other_compound"] = stops & stopped & (changes["action"] != changes["usual"])
    return changes

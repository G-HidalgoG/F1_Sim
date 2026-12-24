"""Engines M0, M1, and M2: simulate the rest of the race after each action, and choose one
(specs/engines.md).

An engine is a function `decide(state, car, model, time_limit, seed, objective)` that returns a
`Recommendation`. `model(seed, scenarios)` returns the parameters and the policy of all the cars: what
the engine believes, never what the race it plays really is.
"""

import math
import time
import warnings
from dataclasses import dataclass, replace

import numpy as np
from scipy import stats

from pitwall import calibration, policies
from pitwall.core_numba import ActionTable, simulate
from pitwall.monte_carlo import POINTS, follow
from pitwall.state import ACTION_COMPOUND, CONTINUE, GREEN, NO_STOP

PLACE_VALUE = 0.1  # points per position, lambda: assumption
SMALLEST = 0.1  # points, delta: a smaller advantage is never followed. Assumption
RISK = 0.05  # alpha, of leaving the base without a reason: assumption
BLOCK = 100  # scenarios
FIRST = 20  # blocks of the first stage, and those added at a time
MOST = 40  # blocks drawn before the race: no decision uses more (reports/engines.md)
TABLES_SEED = 0x454E47494E45  # of the tables that the engine gives to the rivals, not the real ones


@dataclass
class Recommendation:
    """`values` and `errors` have one number per action, and are missing if it was not simulated."""

    action: int
    base: int  # what the base policy would do
    advantage: float  # of `action` over `base`, in the units of the objective
    error: float  # of the advantage, only that of the simulation
    values: np.ndarray  # mean of the objective
    errors: np.ndarray  # of the difference with `base`
    blocks: int  # simulated for each action
    enough: bool  # whether they are all those asked for; if not, the risk is not guaranteed
    past_oldest: bool  # on a green track, whether it runs tyres older than any in the data
    seconds: float


class Model:
    """The calibrated parameters with their errors, and rivals that follow one of `tables`. All of it
    is drawn with the seed of the engine, once per race. Our car follows the table of the mean."""

    def __init__(self, config: dict, laps: int, car: int, tables: np.ndarray):
        self.config, self.laps, self.car, self.tables = config, laps, car, tables
        self.seed, self.drawn = None, {}

    def __call__(self, seed, scenarios):
        if seed != self.seed:
            self.seed, self.drawn = seed, {}
        key = (int(scenarios[0]), len(scenarios))
        if key not in self.drawn:
            parameters = calibration.race_parameters(self.config, self.laps, seed, scenarios)
            cars = parameters.base.shape[1]
            plan = follow(self.tables[:-1], seed, scenarios, cars).plan
            plan[:, self.car] = len(self.tables) - 1
            self.drawn[key] = parameters, ActionTable(self.tables, plan)
        return self.drawn[key]

    def prepare(self, seed):
        """Draw everything before the race, so that it does not count as time to decide."""
        self(seed, np.arange(1))
        for first in range(0, MOST, FIRST):
            self(seed, _scenarios(first))


def believed_tables(config: dict, laps: int) -> np.ndarray:
    """Tables of the rivals as the engine imagines them, drawn like the real ones but with another
    seed, and in the last place that of our car."""
    drawn = calibration.race_parameters(config, laps, TABLES_SEED, np.arange(policies.RIVAL_TABLES))
    tables = [policies.single_car_table(drawn, n)[0] for n in range(policies.RIVAL_TABLES)]
    return np.stack([*tables, base_table(config, laps)])


def base_table(config: dict, laps: int) -> np.ndarray:
    """Actions of the base policy of our car: the table with the mean parameters."""
    return policies.single_car_table(policies.mean_parameters(config, laps))[0]


def race_value(result, car) -> np.ndarray:
    """Objective of the engines: points of the final position, and a bit for each place."""
    size = result.position.shape[1]
    points = np.append(POINTS, np.zeros(size))[:size]
    position = result.position[:, car]
    return points[position - 1] + PLACE_VALUE * (size - position)


# Engines


def follow_base(state, car, model, time_limit, seed, objective=race_value) -> Recommendation:
    """M0: the base policy, without simulating anything."""
    started = time.perf_counter()
    base = _base_action(state, car, model, seed)
    unknown = np.full(len(ACTION_COMPOUND), np.nan)
    past = _goes_past_oldest(state, car, base, model, seed)
    seconds = time.perf_counter() - started
    return Recommendation(base, base, 0.0, 0.0, unknown, unknown, 0, True, past, seconds)


def highest_mean(state, car, model, time_limit, seed, objective=race_value) -> Recommendation:
    """M1: the action with the highest mean, with all the scenarios that there are."""

    def choose(blocks, base):
        return int(np.argmax(blocks.mean(axis=1))), _errors(blocks, base, blocks.shape[1])

    return _rollout(state, car, model, time_limit, seed, objective, lambda first: MOST, choose)


def two_stages(state, car, model, time_limit, seed, objective=race_value) -> Recommendation:
    """M2: the first stage tells how many scenarios are needed, and the base is only left for an
    advantage that is larger than the noise and than `SMALLEST`."""
    return _rollout(state, car, model, time_limit, seed, objective, blocks_needed, select)


ENGINES = {"M0": follow_base, "M1": highest_mean, "M2": two_stages}


# Selection


def blocks_needed(first) -> int:
    """Blocks of the second stage, from the means of those of the first one, (actions, blocks)."""
    actions, n = first.shape
    pairs = first[:, None] - first[None]
    largest = pairs.var(axis=2, ddof=1).max()
    return max(n, math.ceil(_quantile(actions, n) ** 2 * largest / SMALLEST**2))


def select(blocks, base: int):
    """Row to follow, and the error of the difference of each one with the row `base`. The spread is
    that of the first stage, which decided how many blocks there are."""
    errors = _errors(blocks[:, :FIRST], base, blocks.shape[1])
    means = blocks.mean(axis=1)
    best = int(np.argmax(means))
    needed = max(SMALLEST, _quantile(len(blocks), FIRST) * errors[best])
    return (best if means[best] - means[base] > needed else base), errors


def _quantile(actions, n):
    return stats.t.ppf(1 - RISK / max(actions - 1, 1), n - 1)


def _errors(blocks, base, n):
    """Error of the mean of `n` blocks, from the spread of the differences in `blocks`."""
    return (blocks - blocks[base]).std(axis=1, ddof=1) / math.sqrt(n)


# Simulation


def _rollout(state, car, model, time_limit, seed, objective, needed, choose):
    """Simulate a first stage, then up to the blocks that it says are `needed`, and `choose`."""
    started = time.perf_counter()
    if not state.alive[0, car]:
        raise ValueError(f"car {car} is not in the race")
    base = _base_action(state, car, model, seed)
    actions = _possible_actions(state, car, model, seed)
    blocks = block_means(state, car, actions, model, seed, objective, 0)
    spent = time.perf_counter() - started
    wanted = needed(blocks) if len(actions) > 1 else FIRST
    while blocks.shape[1] < min(wanted, MOST):
        before = time.perf_counter()
        if before - started + spent > time_limit:  # the next ones would take about the same
            break
        more = block_means(state, car, actions, model, seed, objective, blocks.shape[1])
        blocks = np.append(blocks, more, axis=1)
        spent = time.perf_counter() - before
    chosen, of_actions = choose(blocks, actions.index(base))
    values, errors = np.full((2, len(ACTION_COMPOUND)), np.nan)
    values[actions], errors[actions] = blocks.mean(axis=1), of_actions
    action = actions[chosen]
    return Recommendation(
        action=action,
        base=base,
        advantage=float(values[action] - values[base]),
        error=float(errors[action]),
        values=values,
        errors=errors,
        blocks=blocks.shape[1],
        enough=blocks.shape[1] >= wanted,
        past_oldest=_goes_past_oldest(state, car, action, model, seed),
        seconds=time.perf_counter() - started,
    )


def block_means(state, car, actions, model, seed, objective, first) -> np.ndarray:
    """Mean of the objective in `FIRST` blocks from the number `first`, (actions, blocks). All the
    actions live the same scenarios."""
    scenarios = _scenarios(first)
    parameters, policy = model(seed, scenarios)
    means = []
    with warnings.catch_warnings():
        # Of any car: for ours, `past_oldest` says it.
        warnings.filterwarnings("ignore", message="tyres older")
        for action in actions:
            # As int8, like the table: otherwise the core makes a copy of the table that takes longer
            # than the races.
            result = simulate(state, policy, parameters, seed, scenarios, car, np.int8(action))
            means.append(objective(result, car).reshape(-1, BLOCK).mean(axis=1))
    return np.array(means)


def _scenarios(first):
    return np.arange(first * BLOCK, (first + FIRST) * BLOCK)


def _base_action(state, car, model, seed) -> int:
    return int(model(seed, np.arange(1))[1](state)[0, car])


def _possible_actions(state, car, model, seed) -> list[int]:
    """Those after which the rule of the two compounds can still be met."""
    laps = model(seed, np.arange(1))[0].laps
    changes = (ACTION_COMPOUND != NO_STOP) & (ACTION_COMPOUND != state.c[0, car])
    met = changes | (state.u[0, car] == 1) | (state.t < laps)
    return [int(action) for action in np.flatnonzero(met)]


def _goes_past_oldest(state, car, action, model, seed) -> bool:
    """Whether `action`, and then the base policy on a green track, run a lap on tyres older than any in
    the data."""
    parameters, policy = model(seed, np.arange(1))
    now = replace(state, **{name: getattr(state, name).copy() for name in ("c", "e", "u")})
    while now.t <= parameters.laps:
        if action != CONTINUE:
            fits = ACTION_COMPOUND[action]
            now.u[0, car] |= fits != now.c[0, car]
            now.c[0, car], now.e[0, car] = fits, 0
        if now.e[0, car] > parameters.oldest_tyre[now.c[0, car]]:
            return True
        now.e[0, car] += 1
        green = now.z == GREEN
        now = replace(
            now,
            z=np.zeros_like(now.z),
            z_age=np.where(green, now.z_age + 1, 0).astype(now.z_age.dtype),
            t=now.t + 1,
        )
        if now.t <= parameters.laps:
            action = int(policy(now)[0, car])
    return False

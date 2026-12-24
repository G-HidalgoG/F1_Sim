"""Parallel version of the core on the CPU: one compiled function per scenario, many at once.

It does the same as `core.py`, in the same order and with the same random numbers, so that both can
be compared. The rules are explained there; here, only what is done differently.
"""

import warnings
from dataclasses import dataclass
from typing import NamedTuple

import numpy as np
from numba import njit, prange

from pitwall import car, track
from pitwall.rng import OVERTAKING, PACE, PIT_STOP, RETIREMENT, TRACK, uniform
from pitwall.state import (
    ACTION_COMPOUND,
    GREEN,
    NO_STOP,
    SAFETY_CAR,
    Result,
    positions,
    repeat_state,
)

UNKNOWN_LOSS, OLD_TYRES = 1, 2  # what may go wrong in a scenario, one bit each


@dataclass
class ActionTable:
    """Policy stored as an array, which compiled code can read. It also works as `policy(state)`.

    `actions[plan, lap, compound, age, u, z, z_age]` is an action. The last age and the last `z_age`
    hold for the older ones.
    `plan` says which plan each car follows in each scenario, (N, C); by default, the first one.
    """

    actions: np.ndarray  # int8
    plan: np.ndarray | None = None

    def __call__(self, state):
        plan = 0 if self.plan is None else self.plan
        age = np.minimum(state.e, self.actions.shape[3] - 1)
        z_age = np.minimum(state.z_age, self.actions.shape[6] - 1)
        track_now = state.z[:, None], z_age[:, None]
        return self.actions[plan, state.t, state.c, age, state.u, *track_now]


class _Arrays(NamedTuple):
    """`Parameters` with every value that may vary per scenario as an array that starts with N."""

    base: np.ndarray
    fuel: np.ndarray
    compound_pace: np.ndarray
    wear: np.ndarray
    noise_deviation: np.ndarray
    typical_loss: np.ndarray
    traffic_loss: np.ndarray
    overtake_midpoint: np.ndarray
    overtake_spread: np.ndarray
    status_changes: np.ndarray
    neutral_lap: np.ndarray
    safety_car_gap: np.ndarray
    safety_car_kept: np.ndarray
    retirement: np.ndarray
    oldest_tyre: np.ndarray
    noise_persistence: float
    delay_median: float
    delay_spread: float
    traffic_reach: float
    separation: float
    neutral_known: bool  # without it, a neutralized lap takes the same as a green one


def simulate(state, policy, parameters, seed, scenarios, car=None, action=None, stops=None):
    """Same contract as `core.simulate`, with an `ActionTable` as the policy.

    `stops` is an optional array of zeros, (N, C, T + 1), where the lap of each stop gets a 1.
    """
    if (car is None) != (action is None):
        raise ValueError("car and action go together")
    if not isinstance(policy, ActionTable):
        raise TypeError("the compiled core needs an ActionTable as its policy")
    if len(state.H) == 1:
        state = repeat_state(state, len(scenarios))
    shape = state.H.shape
    if len(scenarios) != shape[0]:
        raise ValueError("state and scenarios must have the same number of scenarios")
    table = np.ascontiguousarray(policy.actions, dtype=np.int8)
    used = table if action is None else np.append(table, action)
    if used.min() < 0 or used.max() >= len(ACTION_COMPOUND):
        raise ValueError(f"actions must be between 0 and {len(ACTION_COMPOUND) - 1}")
    if table.shape[1] <= parameters.laps:
        raise ValueError("the table has no actions for the last laps")
    plan = np.zeros(shape, np.int64) if policy.plan is None else policy.plan
    plan = np.ascontiguousarray(np.broadcast_to(plan, shape), dtype=np.int64)
    if plan.min() < 0 or plan.max() >= len(table):
        raise ValueError(f"plans must be between 0 and {len(table) - 1}")
    if stops is None:
        stops = np.zeros((*shape, 0), np.int8)  # nothing is written
    elif stops.shape != (*shape, parameters.laps + 1) or stops.dtype != np.int8:
        raise ValueError("stops must be int8, with shape (N, C, T + 1)")

    columns = (state.H, state.r, state.c, state.e, state.u, state.alive, state.z, state.z_age)
    H, r, c, e, u, alive, z, z_age = (np.array(x, order="C") for x in columns)
    problems = np.zeros(shape[0], np.int8)
    forced = (-1, 0) if car is None else (range(shape[1])[car], int(action))
    _races(
        (H, r, c, e, u, alive, z, z_age), state.t, parameters.laps, table, plan, forced,
        _arrays(parameters, shape), np.uint64(seed), np.array(scenarios, np.int64), stops, problems,
    )  # fmt: skip
    if (problems & UNKNOWN_LOSS).any():
        raise ValueError("no pit loss is known for the track status of a stop")
    if (problems & OLD_TYRES).any():
        warnings.warn("tyres older than any in the data: their wear is extrapolated", stacklevel=2)
    return Result(positions(H, alive), H, alive == 1)


def _arrays(p, shape):
    n = shape[0]

    def full(values, *rest):
        return np.array(np.broadcast_to(values, (n, *rest)), dtype=np.float64, order="C")

    # Without changes of status, each one stays as it is.
    changes = np.eye(3)[:, None] if p.status_changes is None else np.asarray(p.status_changes)
    neutral = np.zeros(3) if p.neutral_lap is None else p.neutral_lap
    return _Arrays(
        base=full(p.base, shape[1]),
        fuel=full(p.fuel, shape[1]),
        compound_pace=full(p.compound_pace, 3),
        wear=full(p.wear, 3),
        noise_deviation=full(p.noise_deviation, shape[1]),
        typical_loss=full(p.typical_loss, 3),
        traffic_loss=full(p.traffic_loss),
        overtake_midpoint=full(p.overtake_midpoint),
        overtake_spread=full(p.overtake_spread),
        status_changes=full(changes, *changes.shape[-3:]),
        neutral_lap=full(neutral, 3),
        safety_car_gap=full(p.safety_car_gap),
        safety_car_kept=full(p.safety_car_kept),
        retirement=full(p.retirement),
        oldest_tyre=np.array(p.oldest_tyre, dtype=np.float64),
        noise_persistence=float(p.noise_persistence),
        delay_median=float(p.delay_median),
        delay_spread=float(p.delay_spread),
        traffic_reach=float(p.traffic_reach),
        separation=float(p.separation),
        neutral_known=p.neutral_lap is not None,
    )


@njit(parallel=True)
def _races(state, first_lap, laps, table, plan, forced, p, seed, scenarios, stops, problems):
    H, r, c, e, u, alive, z, z_age = state
    for n in prange(len(H)):
        # Views of one scenario, which only this iteration changes.
        cars = (H[n], r[n], c[n], e[n], u[n], alive[n])
        z[n], z_age[n], problems[n] = _race(
            cars, z[n], z_age[n], first_lap, laps, table, plan[n], forced, p, n, seed,
            scenarios[n], stops[n],
        )  # fmt: skip


@njit
def _race(cars, z, z_age, first_lap, laps, table, plan, forced, p, n, seed, scenario, stops):
    """One scenario, from `first_lap` to the end. It changes `cars` in place.

    It is longer than 45 lines, like the other compiled functions, to keep a lap in one place.
    """
    H, r, c, e, u, alive = cars
    n_cars, problem = len(H), 0
    running = n_cars  # the first ones of `order`; the rest of it means nothing
    order, final = np.arange(n_cars), np.empty(n_cars, np.int64)
    A, compound = np.empty(n_cars), np.empty(n_cars, np.int64)
    distance, closed = np.empty(n_cars), np.empty(n_cars)

    for t in range(first_lap, laps + 1):
        running = _sort_running(order[:running], H, alive)
        span = min(z_age, table.shape[6] - 1)
        for i in range(n_cars):
            if t == first_lap and i == forced[0]:
                action = forced[1]
            else:
                action = table[plan[i], t, c[i], min(e[i], table.shape[3] - 1), u[i], z, span]
            compound[i] = ACTION_COMPOUND[action] if alive[i] else NO_STOP

        w = uniform(seed, scenario, 0, t, TRACK)
        new = track.next_status(w, z, z_age, p.status_changes[n])
        z, z_age = new, z_age if new == z else 0

        ahead, last = -np.inf, 0.0
        for place in range(running):
            i = order[place]
            distance[i] = H[i] - ahead
            if compound[i] == NO_STOP:
                ahead = H[i]
            if place == 0:
                closed[i] = 0.0
            else:
                before, gap = order[place - 1], H[i] - last
                shorter = track.gap_behind_safety_car(gap, p.safety_car_gap[n], p.safety_car_kept[n])
                closed[i] = closed[before] + gap - shorter
            last = H[i]

        for place in range(running):
            i = order[place]
            pits = compound[i] != NO_STOP
            if pits:
                if compound[i] != c[i]:
                    u[i] = 1
                c[i], e[i] = compound[i], 0
                if stops.shape[1]:
                    stops[i, t] = 1
            if e[i] > p.oldest_tyre[c[i]]:
                problem |= OLD_TYRES
            w = uniform(seed, scenario, i, t, PACE)
            r[i] = car.next_noise(r[i], w, p.noise_persistence, p.noise_deviation[n, i])
            if z == GREEN or not p.neutral_known:
                time = car.lap_time(
                    c[i], e[i], t, p.base[n, i], p.fuel[n, i], p.compound_pace[n], p.wear[n], r[i]
                )
                if not pits:
                    time += track.traffic(distance[i], p.traffic_loss[n], p.traffic_reach)
            else:
                time = p.neutral_lap[n, z]
                if z == SAFETY_CAR:
                    time = max(time - closed[i], p.neutral_lap[n, GREEN])
            if pits:
                if np.isnan(p.typical_loss[n, z]):
                    return z, z_age, problem | UNKNOWN_LOSS
                w = uniform(seed, scenario, i, t, PIT_STOP)
                delay = car.pit_delay(w, p.delay_median, p.delay_spread)
                time += car.pit_time_lost(z, p.typical_loss[n], delay)
            A[i] = H[i] + time

        _encounters(A, order[:running], final, compound, z, t, p, n, seed, scenario)
        for i in order[:running]:
            H[i] = A[i]
            e[i] += 1
            if track.retires(uniform(seed, scenario, i, t, RETIREMENT), p.retirement[n]):
                alive[i] = 0
        z_age += 1
    return z, z_age, problem


@njit
def _sort_running(order, H, alive):
    """Put the cars still in the race first in `order`, by `H` and then by index, and count them.

    From one lap to the next the order hardly changes, so inserting each car is fast.
    """
    running = 0
    for i in order.copy():
        if not alive[i]:
            continue
        place = running
        while place > 0:
            other = order[place - 1]
            if H[other] < H[i] or (H[other] == H[i] and other < i):
                break
            order[place] = other
            place -= 1
        order[place] = i
        running += 1
    return running


@njit
def _encounters(A, order, final, compound, z, t, p, n, seed, scenario):
    """Correct the arrivals `A` of the cars in `order`. `final` is only room to work."""
    for place in range(len(order)):
        i = order[place]
        for other in range(place - 1, -1, -1):
            ahead = order[other]
            if compound[ahead] != NO_STOP:
                continue
            margin = A[ahead] - A[i]
            if margin > 0 and z == GREEN:
                w = uniform(seed, scenario, i, t, OVERTAKING, ahead)
                if w < track.overtake_probability(
                    margin, p.overtake_midpoint[n], p.overtake_spread[n]
                ):
                    continue
            A[i] = max(A[i], A[ahead] + p.separation)
    for place in range(len(order)):
        i = order[place]
        while place > 0 and A[final[place - 1]] >= A[i]:  # if level, first the one that was behind
            final[place] = final[place - 1]
            place -= 1
        final[place] = i
    for place in range(1, len(order)):
        A[final[place]] = max(A[final[place]], A[final[place - 1]] + p.separation)

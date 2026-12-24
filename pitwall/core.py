"""NumPy reference of the core: written to be read and checked, not to be fast."""

import itertools
import warnings

import numpy as np

from pitwall import car, track
from pitwall.rng import OVERTAKING, PACE, PIT_STOP, RETIREMENT, TRACK, uniform
from pitwall.state import (
    ACTION_COMPOUND,
    GREEN,
    NO_STOP,
    SAFETY_CAR,
    Result,
    State,
    positions,
    repeat_state,
)


def advance_lap(state, actions, parameters, seed, scenarios):
    """Run lap `state.t` and return the state at the start of the next one.

    `actions` has shape (N, C); those of retired cars must be valid but have no effect. `scenarios`
    holds the N scenario numbers. The track status of the lap is that of `state`, so the actions were
    decided knowing it; the last step draws that of the next one.
    """
    shape = state.H.shape
    if np.shape(actions) != shape or len(scenarios) != shape[0]:
        raise ValueError("state, actions, and scenarios must have the same number of scenarios")
    if np.any(np.less(actions, 0) | np.greater_equal(actions, len(ACTION_COMPOUND))):
        raise ValueError(f"actions must be between 0 and {len(ACTION_COMPOUND) - 1}")
    compounds = ACTION_COMPOUND[np.asarray(actions)]
    stops = (compounds != NO_STOP) & (state.alive == 1)

    c, e, u = _fit_tyres(state, compounds, stops)
    times, r = _lap_times(state, c, e, stops, parameters, seed, scenarios)
    arrivals = state.H + times
    _resolve_encounters(arrivals, state, stops, parameters, seed, scenarios)
    alive = _retirements(state, parameters, seed, scenarios)

    if np.any((state.alive == 1) & (e > np.asarray(parameters.oldest_tyre)[c])):
        warnings.warn("tyres older than any in the data: their wear is extrapolated", stacklevel=2)
    e = e + state.alive  # both int16 and int8, so the type does not change
    z, z_age = _next_track_status(state, parameters, seed, scenarios)
    return State(arrivals, c, e, u, alive, z, z_age, state.t + 1, r)


def _per_scenario(values, n, dimensions=0):
    """The values of each scenario, when one of them has that many `dimensions`."""
    values = np.asarray(values)
    return np.broadcast_to(values, (n, *values.shape[values.ndim - dimensions :]))


def _next_track_status(state, p, seed, scenarios):
    """Status of the next lap, and the laps the track will have already spent in it."""
    z, z_age = state.z.copy(), state.z_age + np.int16(1)
    if p.status_changes is None:
        return z, z_age
    changes = _per_scenario(p.status_changes, len(z), 3)
    for n, scenario in enumerate(scenarios):
        w = uniform(seed, scenario, 0, state.t + 1, TRACK)
        z[n] = track.next_status(w, state.z[n], z_age[n], changes[n])
        if z[n] != state.z[n]:
            z_age[n] = 0
    return z, z_age


def _fit_tyres(state, compounds, stops):
    """Compound, age, and two-compound flag after the stops."""
    u = np.where(stops & (compounds != state.c), 1, state.u).astype(state.u.dtype)
    c = np.where(stops, compounds, state.c).astype(state.c.dtype)
    e = np.where(stops, 0, state.e).astype(state.e.dtype)
    return c, e, u


def _lap_times(state, c, e, stops, p, seed, scenarios):
    """Time of each car on this lap, without the encounters on track, and its noise.

    Under a neutralization every car takes the same, except for the loss of the stops and, behind
    the safety car, the gaps that close, with no lap faster than a green one. The noise goes on, to
    be there when the track is green.
    """
    shape, z = state.H.shape, state.z
    base, fuel = np.broadcast_to(p.base, shape), np.broadcast_to(p.fuel, shape)
    deviation = np.broadcast_to(p.noise_deviation, shape)
    pace, wear, loss = (
        _per_scenario(x, shape[0], 1) for x in (p.compound_pace, p.wear, p.typical_loss)
    )
    traffic_loss = _per_scenario(p.traffic_loss, shape[0])
    distance = _distance_ahead(state, stops)
    times, r = np.zeros(shape), state.r.copy()
    if p.neutral_lap is not None:
        neutral = _per_scenario(p.neutral_lap, shape[0], 1)
        closed = _time_closed(state, p)

    for n, i in np.ndindex(shape):
        if not state.alive[n, i]:
            continue
        key = (seed, scenarios[n], i, state.t)
        r[n, i] = car.next_noise(r[n, i], uniform(*key, PACE), p.noise_persistence, deviation[n, i])
        if z[n] == GREEN or p.neutral_lap is None:
            times[n, i] = car.lap_time(
                c[n, i], e[n, i], state.t, base[n, i], fuel[n, i], pace[n], wear[n], r[n, i]
            )
            if not stops[n, i]:  # a stop leaves the car ahead behind; its loss has no traffic
                times[n, i] += track.traffic(distance[n, i], traffic_loss[n], p.traffic_reach)
        else:
            times[n, i] = neutral[n, z[n]]
            if z[n] == SAFETY_CAR:
                times[n, i] = max(times[n, i] - closed[n, i], neutral[n, GREEN])
        if stops[n, i]:
            if np.isnan(loss[n, z[n]]):
                raise ValueError(f"no pit loss is known for track status {z[n]}")
            delay = car.pit_delay(uniform(*key, PIT_STOP), p.delay_median, p.delay_spread)
            times[n, i] += car.pit_time_lost(z[n], loss[n], delay)
    return times, r


def _running(state, n):
    """Cars still in the race, from the first to the last at the start of the lap."""
    order = np.argsort(state.H[n], kind="stable")
    return order[state.alive[n, order] == 1]


def _distance_ahead(state, stops):
    """To the nearest car ahead that does not stop, or infinite."""
    distance = np.full(state.H.shape, np.inf)
    for n in range(len(distance)):
        ahead = -np.inf
        for i in _running(state, n):
            distance[n, i] = state.H[n, i] - ahead
            if not stops[n, i]:
                ahead = state.H[n, i]
    return distance


def _time_closed(state, p):
    """What each car would gain on the leader in a lap behind the safety car."""
    closed = np.zeros(state.H.shape)
    short_gap = _per_scenario(p.safety_car_gap, len(closed))
    kept = _per_scenario(p.safety_car_kept, len(closed))
    for n in range(len(closed)):
        order = _running(state, n)
        for ahead, i in itertools.pairwise(order):
            gap = state.H[n, i] - state.H[n, ahead]
            shorter = track.gap_behind_safety_car(gap, short_gap[n], kept[n])
            closed[n, i] = closed[n, ahead] + gap - shorter
    return closed


def _resolve_encounters(arrivals, state, stops, p, seed, scenarios):
    """Correct the arrivals of the cars that reach another one without being able to pass it.

    From front to back, each car meets those that were ahead of it, starting with the nearest. It
    goes on after one that it does not reach, because that one may have passed a slower car that is
    now in the way.
    """
    n_scenarios = len(arrivals)
    midpoint = _per_scenario(p.overtake_midpoint, n_scenarios)
    spread = _per_scenario(p.overtake_spread, n_scenarios)
    for n in range(n_scenarios):
        A = arrivals[n]
        order = _running(state, n)
        for place, i in enumerate(order):
            for ahead in order[:place][::-1]:
                if stops[n, ahead]:
                    continue
                margin = A[ahead] - A[i]
                if margin > 0 and state.z[n] == GREEN:
                    w = uniform(seed, scenarios[n], i, state.t, OVERTAKING, ahead)
                    if w < track.overtake_probability(margin, midpoint[n], spread[n]):
                        continue
                A[i] = max(A[i], A[ahead] + p.separation)
        # Those that stop or pass may be left too close to another car. Two cars held by the same
        # one arrive level: the one that started behind goes first, because it passed the other.
        last_first = order[::-1]
        final = last_first[np.argsort(A[last_first], kind="stable")]
        for ahead, i in itertools.pairwise(final):
            A[i] = max(A[i], A[ahead] + p.separation)


def _retirements(state, p, seed, scenarios):
    alive = state.alive.copy()
    probability = _per_scenario(p.retirement, len(alive))
    for n, i in np.ndindex(alive.shape):
        w = uniform(seed, scenarios[n], i, state.t, RETIREMENT)
        if alive[n, i] and track.retires(w, probability[n]):
            alive[n, i] = 0
    return alive


def simulate(state, policy, parameters, seed, scenarios, car=None, action=None):
    """Run from `state.t` to the end of the race.

    `policy(state)` returns the actions, with shape (N, C). If `car` and `action` are given, that
    action is forced on the first lap. A state with N = 1 is repeated for every scenario.
    """
    if (car is None) != (action is None):
        raise ValueError("car and action go together")
    if len(state.H) == 1:
        state = repeat_state(state, len(scenarios))
    forced = car is not None

    while state.t <= parameters.laps:
        actions = policy(state)
        if forced:
            actions = np.array(actions)
            actions[:, car] = action
            forced = False
        state = advance_lap(state, actions, parameters, seed, scenarios)

    return Result(positions(state.H, state.alive), state.H, state.alive == 1)

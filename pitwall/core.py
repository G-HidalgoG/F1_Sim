"""NumPy reference of the core: written to be read and checked, not to be fast."""

import warnings

import numpy as np

from pitwall import car
from pitwall.rng import PACE, PIT_STOP, uniform
from pitwall.state import ACTION_COMPOUND, NO_STOP, Result, State, positions, repeat_state


def advance_lap(state, actions, parameters, seed, scenarios):
    """Run lap `state.t` and return the state at the start of the next one.

    `actions` has shape (N, C); those of retired cars must be valid but have no effect. `scenarios`
    holds the N scenario numbers. The lap time is that of a green track: its status only changes
    the loss of a stop.
    """
    shape = state.H.shape
    if np.shape(actions) != shape or len(scenarios) != shape[0]:
        raise ValueError("state, actions, and scenarios must have the same number of scenarios")
    if np.any(np.less(actions, 0) | np.greater_equal(actions, len(ACTION_COMPOUND))):
        raise ValueError(f"actions must be between 0 and {len(ACTION_COMPOUND) - 1}")
    p = parameters
    base, fuel = np.broadcast_to(p.base, shape), np.broadcast_to(p.fuel, shape)
    deviation = np.broadcast_to(p.noise_deviation, shape)
    pace, wear, loss = (
        _per_scenario(x, shape[0]) for x in (p.compound_pace, p.wear, p.typical_loss)
    )
    H, c, e, u, r = (x.copy() for x in (state.H, state.c, state.e, state.u, state.r))

    for n, i in np.ndindex(shape):
        if not state.alive[n, i]:
            continue
        key = (seed, scenarios[n], i, state.t)
        compound = ACTION_COMPOUND[actions[n, i]]
        if compound != NO_STOP:
            if np.isnan(loss[n, state.z[n]]):
                raise ValueError(f"no pit loss is known for track status {state.z[n]}")
            delay = car.pit_delay(uniform(*key, PIT_STOP), p.delay_median, p.delay_spread)
            H[n, i] += car.pit_time_lost(state.z[n], loss[n], delay)
            if compound != c[n, i]:
                u[n, i] = 1
            c[n, i] = compound
            e[n, i] = 0
        r[n, i] = car.next_noise(r[n, i], uniform(*key, PACE), p.noise_persistence, deviation[n, i])
        H[n, i] += car.lap_time(
            c[n, i], e[n, i], state.t, base[n, i], fuel[n, i], pace[n], wear[n], r[n, i]
        )
        e[n, i] += 1

    if np.any((state.alive == 1) & (e - 1 > np.asarray(p.oldest_tyre)[c])):
        warnings.warn("tyres older than any in the data: their wear is extrapolated", stacklevel=2)
    # The track status does not change yet, so it only gets older.
    z, alive = state.z.copy(), state.alive.copy()
    return State(H, c, e, u, alive, z, state.z_age + 1, state.t + 1, r)


def _per_scenario(values, n):
    return np.broadcast_to(values, (n, np.shape(values)[-1]))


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

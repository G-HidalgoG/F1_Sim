"""NumPy reference of the core: written to be read and checked, not to be fast."""

import numpy as np

from pitwall.state import ACTION_COMPOUND, NO_STOP, Result, State, positions, repeat_state


def advance_lap(state, actions, parameters, seed, scenarios):
    """Run lap `state.t` and return the state at the start of the next one.

    `actions` has shape (N, C); those of retired cars must be valid but have no effect. `scenarios`
    holds the N scenario numbers. Times are constant, so `seed` and `scenarios` have no effect yet.
    """
    shape = state.H.shape
    if np.shape(actions) != shape or len(scenarios) != shape[0]:
        raise ValueError("state, actions, and scenarios must have the same number of scenarios")
    if np.any(np.less(actions, 0) | np.greater_equal(actions, len(ACTION_COMPOUND))):
        raise ValueError(f"actions must be between 0 and {len(ACTION_COMPOUND) - 1}")
    lap_time = np.broadcast_to(parameters.lap_time, shape)
    pit_loss = np.broadcast_to(parameters.pit_loss, shape)
    H, c, e, u = state.H.copy(), state.c.copy(), state.e.copy(), state.u.copy()

    for n, i in np.ndindex(shape):
        if not state.alive[n, i]:
            continue
        time = lap_time[n, i]
        compound = ACTION_COMPOUND[actions[n, i]]
        if compound != NO_STOP:
            time += pit_loss[n, i]
            if compound != c[n, i]:
                u[n, i] = 1
            c[n, i] = compound
            e[n, i] = 0
        H[n, i] += time
        e[n, i] += 1

    # The track status does not change yet, so it only gets older.
    return State(H, c, e, u, state.alive.copy(), state.z.copy(), state.z_age + 1, state.t + 1)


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

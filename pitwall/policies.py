"""What the cars do in the simulator: the best plan of a car alone on track, as a table of actions,
and the tables of the rivals (specs/policies.md)."""

import numpy as np
from numba import njit

from pitwall import calibration
from pitwall.car import lap_time, pit_time_lost
from pitwall.state import ACTION_COMPOUND, CONTINUE, GREEN, NO_STOP

RIVAL_TABLES = 50  # assumption
RIVAL_SEED = 0x52495641  # of the draws of their tables, apart from those of any race

# What a car knows of the status of the lap about to run, as a group per status: those in the same
# group cannot be told apart. Only the measurement of the delay (P5) uses another one than `LATE`.
LATE = (0, 0, 0)  # nothing: only that of the lap before

ONE_COMPOUND = 1e6  # s: lost by a car that ends without having used two compounds


def mean_parameters(config: dict, laps: int):
    """The values of the file of a circuit, without drawing them, for one scenario."""
    return calibration.race_parameters(_without_errors(config), laps, 0, [0])


def rival_tables(config: dict, laps: int) -> np.ndarray:
    """Actions of `RIVAL_TABLES` tables, each with one draw of the parameters: teams do not agree on
    which strategy is better either."""
    drawn = calibration.race_parameters(config, laps, RIVAL_SEED, np.arange(RIVAL_TABLES))
    return np.stack([single_car_table(drawn, n)[0][..., 0] for n in range(RIVAL_TABLES)])


def single_car_table(parameters, scenario=0, car=0, knows=LATE):
    """The actions that make the race of a car alone shortest on average, and minus the mean time that
    is left with them, both by state: `[lap, compound, age, u, z, z_age]`.

    `actions` has one more dimension, the group of `knows` of the lap about to run; with `LATE` there
    is only one. `scenario` chooses one of the draws of the parameters. The pace of the `car` counts
    for the time, but not for the actions. The last age and the last `z_age` hold for the older ones.
    """
    p, laps = parameters, parameters.laps

    def values(field, dimensions):
        field = np.asarray(field, dtype=float)
        return np.ascontiguousarray(field[scenario] if field.ndim > dimensions else field)

    loss = values(p.typical_loss, 1)
    if np.isnan(loss).any():
        raise ValueError("a table needs the pit loss of every track status")
    oldest = np.asarray(p.oldest_tyre, dtype=np.int64)
    # Two more than the oldest one: the first age past it, which cannot be reached by continuing, and
    # that of the cars that are already past it.
    ages = max(laps + 1, int(oldest.max()) + 2) + 1
    changes = np.eye(3)[:, None] if p.status_changes is None else values(p.status_changes, 3)
    times = np.empty((laps + 1, 3, ages, 3))
    _fill_times(
        times,
        float(np.atleast_1d(values(p.base, 1))[car]),
        float(np.ravel(values(p.fuel, 0))[0]),
        values(p.compound_pace, 1),
        values(p.wear, 1),
        np.full(3, np.nan) if p.neutral_lap is None else values(p.neutral_lap, 1),
    )
    losses = np.array([pit_time_lost(status, loss) for status in range(3)])
    return _backwards(times, losses, oldest, np.ascontiguousarray(changes), np.array(knows))


def _without_errors(entry):
    """A copy of a part of a file where every value is taken as exact."""
    if not isinstance(entry, dict):
        return entry
    return {k: 0.0 if k == "error" else _without_errors(v) for k, v in entry.items()}


@njit
def _fill_times(times, base, fuel, compound_pace, wear, neutral_lap):
    """Mean time of a lap without a stop, by lap, compound, age, and track status."""
    laps, compounds, ages, statuses = times.shape
    for t in range(laps):
        for c in range(compounds):
            for e in range(ages):
                green = lap_time(c, e, t, base, fuel, compound_pace, wear)
                for z in range(statuses):
                    known = z != GREEN and not np.isnan(neutral_lap[z])
                    times[t, c, e, z] = neutral_lap[z] if known else green


@njit
def _backwards(times, losses, oldest, changes, knows):
    """Backward recursion over the laps. It is longer than 45 lines to keep it next to the formula of
    the spec: the best action for each group of statuses, and the mean over the groups."""
    laps, compounds, ages, statuses = times.shape[0] - 1, *times.shape[1:]
    spans, groups, n_actions = changes.shape[1], knows.max() + 1, len(ACTION_COMPOUND)
    actions = np.zeros((laps + 1, compounds, ages, 2, statuses, spans, groups), np.int8)
    value = np.zeros((laps + 2, compounds, ages, 2, statuses, spans))
    value[laps + 1, :, :, 0] = -ONE_COMPOUND
    reward = np.empty((n_actions, statuses))
    tyres = np.empty((n_actions, 3), np.int64)  # compound, age, and `u` after the lap
    for t in range(laps, 0, -1):
        for c in range(compounds):
            for e in range(ages):
                for u in range(2):
                    for a in range(n_actions):
                        fits = ACTION_COMPOUND[a]
                        stops = fits != NO_STOP
                        new, age = (fits, 0) if stops else (c, e)
                        tyres[a] = new, min(age + 1, ages - 1), 1 if new != c else u
                        for z in range(statuses):
                            reward[a, z] = -times[t, new, age, z] - (losses[z] if stops else 0.0)
                    if e == oldest[c] + 1:  # the first lap past the oldest tyre
                        reward[CONTINUE] = -np.inf
                    for z in range(statuses):
                        for z_age in range(spans):
                            chance = changes[z, z_age]
                            total = 0.0
                            for g in range(groups):
                                of_group = 0.0
                                for new_z in range(statuses):
                                    if knows[new_z] == g:
                                        of_group += chance[new_z]
                                best, action = -np.inf, CONTINUE
                                for a in range(n_actions):
                                    mean = 0.0
                                    for new_z in range(statuses):
                                        if knows[new_z] != g:
                                            continue
                                        # Drawn parameters may allow what is impossible with these,
                                        # and it needs an action too.
                                        weight = chance[new_z] / of_group if of_group > 0 else 1.0
                                        if weight == 0:
                                            continue
                                        after = min(z_age + 1 if new_z == z else 1, spans - 1)
                                        c2, e2, u2 = tyres[a]
                                        later = value[t + 1, c2, e2, u2, new_z, after]
                                        mean += weight * (reward[a, new_z] + later)
                                    if mean > best:
                                        best, action = mean, a
                                actions[t, c, e, u, z, z_age, g] = action
                                if of_group > 0:
                                    total += of_group * best
                            value[t, c, e, u, z, z_age] = total
    return actions, value

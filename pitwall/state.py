"""State of the race, actions, and parameters shared by every version of the core.

N is the number of scenarios, C the number of cars, and T the number of laps.
"""

from dataclasses import dataclass, fields

import numpy as np

SOFT, MEDIUM, HARD = 0, 1, 2
GREEN, VSC, SAFETY_CAR = 0, 1, 2

# An action is an index of this list, and its value is the compound it fits. New actions go here.
NO_STOP = -1
ACTION_COMPOUND = np.array([NO_STOP, SOFT, MEDIUM, HARD], dtype=np.int8)
CONTINUE, PIT_SOFT, PIT_MEDIUM, PIT_HARD = range(4)


@dataclass
class State:
    """State at the start of lap `t`. Order and gaps are computed from `H`, never stored."""

    H: np.ndarray  # (N, C) float64, s: accumulated race time
    c: np.ndarray  # (N, C) int8: compound
    e: np.ndarray  # (N, C) int16, laps: tyre age
    u: np.ndarray  # (N, C) int8: 1 if two compounds have already been used
    alive: np.ndarray  # (N, C) int8: 1 if still in the race
    z: np.ndarray  # (N,) int8: track status
    z_age: np.ndarray  # (N,) int16, laps: time spent in `z`
    t: int  # lap about to start, from 1; T + 1 once the race is over


@dataclass
class Parameters:
    """Constant times. Each one is a number or an array that broadcasts to (N, C):
    (C,) if it varies per car, (N, 1) if it varies per scenario.
    """

    laps: int  # T
    lap_time: float | np.ndarray  # s
    pit_loss: float | np.ndarray  # s


@dataclass
class Result:
    """End of the race, per scenario and car."""

    position: np.ndarray  # (N, C) int16, from 1
    H: np.ndarray  # (N, C) float64, s
    finished: np.ndarray  # (N, C) bool


def repeat_state(state, n):
    """Copy a state with N = 1 for `n` scenarios."""
    if len(state.H) != 1:
        raise ValueError(f"only a state with one scenario can be repeated, not {len(state.H)}")
    arrays = {f.name: getattr(state, f.name) for f in fields(state) if f.name != "t"}
    return State(t=state.t, **{name: np.repeat(a, n, axis=0) for name, a in arrays.items()})


def positions(H, alive):
    """Position of each car, from 1. Retired cars go last, first the one that lasted longest.

    Equal times are ordered by car index.
    """
    retired = alive == 0
    order = np.lexsort((np.where(retired, -H, H), retired), axis=-1)
    return (np.argsort(order, axis=-1) + 1).astype(np.int16)

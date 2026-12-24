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
    z: np.ndarray  # (N,) int8: track status of lap `t`
    z_age: np.ndarray  # (N,) int16, laps: already spent in `z` before lap `t`
    t: int  # lap about to start, from 1; T + 1 once the race is over
    r: np.ndarray | None = None  # (N, C) float64, s: current noise of the lap time, 0 by default

    def __post_init__(self):
        if self.r is None:
            self.r = np.zeros(self.H.shape)


@dataclass
class Parameters:
    """What `car.py` and `track.py` need. To vary per scenario, an array takes N as its first
    dimension. By default there is nothing between cars: no traffic, neutralizations, or
    retirements, and every overtake succeeds."""

    laps: int  # T
    base: float | np.ndarray  # s: pace of each car, (C,) or (N, C)
    fuel: float | np.ndarray  # s/lap: gained on each lap, a number or (N, 1)
    compound_pace: np.ndarray  # s: per compound, when new, (3,) or (N, 3)
    wear: np.ndarray  # s/lap: per compound, (3,) or (N, 3)
    noise_persistence: float  # fraction of the noise kept from one lap to the next
    noise_deviation: float | np.ndarray  # s: of each car, (C,)
    typical_loss: np.ndarray  # s: of a stop, per track status, (3,) or (N, 3)
    delay_median: float  # s
    delay_spread: float
    oldest_tyre: np.ndarray  # laps: per compound, oldest age seen in the data, (3,)
    traffic_loss: float | np.ndarray = 0.0  # s: just behind another car, a number or (N,)
    traffic_reach: float = 1.0  # s: distance at which traffic disappears
    separation: float = 0.0  # s: minimum between two cars on track
    overtake_midpoint: float | np.ndarray = -np.inf  # s: margin with probability 1/2, or (N,)
    overtake_spread: float | np.ndarray = 1.0  # s, a number or (N,)
    # Probability of each new track status, by status and laps in it, (3, A, 3) or (N, 3, A, 3).
    status_changes: np.ndarray | None = None  # by default the status does not change
    # s: lap time of every car, per track status, (3,) or (N, 3). That of green is only the shortest
    # lap of a car that catches up with the safety car.
    neutral_lap: np.ndarray | None = None  # by default, the same as on a green track
    safety_car_gap: float | np.ndarray = 0.0  # s: that gaps close down to, a number or (N,)
    safety_car_kept: float | np.ndarray = 1.0  # fraction of the rest kept per lap, or (N,)
    retirement: float | np.ndarray = 0.0  # probability per car and lap, a number or (N,)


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

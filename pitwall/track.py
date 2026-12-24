"""Traffic, overtaking, neutralizations, and retirements of a single car (specs/race.md).

Random parts take a uniform from `rng.py`, so nothing here draws numbers. Times are in seconds.
"""

import math

from numba import njit


@njit
def traffic(distance, loss, reach):
    """Time lost behind another car. It fades with the distance and disappears at `reach`."""
    if distance >= reach:
        return 0.0
    return loss * (1 - distance / reach) ** 2


@njit
def overtake_probability(margin, midpoint, spread):
    """Of passing a car that would be reached `margin` before the end of the lap.

    `midpoint` is the margin that gives one half. With minus infinity, it always passes.
    """
    return 1 / (1 + math.exp(-(margin - midpoint) / spread))


@njit
def next_status(uniform, status, age, changes):
    """Track status of a lap from that of the previous one, which has lasted `age` laps.

    `changes[status, age, new]` are probabilities. The last age holds for the older ones.
    """
    row = changes[status, min(age, changes.shape[1] - 1)]
    added = 0.0
    for new in range(len(row)):
        added += row[new]
        if uniform < added:
            return new
    return status  # only if the row adds up to slightly less than 1


@njit
def gap_behind_safety_car(gap, short_gap, kept):
    """Gap after a lap behind the safety car: what exceeds `short_gap` shrinks to a part `kept`."""
    if gap <= short_gap:
        return gap
    return short_gap + kept * (gap - short_gap)


@njit
def retires(uniform, probability):
    """Whether the car retires on this lap."""
    return uniform < probability

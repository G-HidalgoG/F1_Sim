"""Lap time and pit stop of a single car: the only ones in the project (specs/car.md).

Random parts take a uniform from `rng.py`, so nothing here draws numbers. Times are in seconds.
"""

import math

from numba import njit

# Coefficients of `normal_quantile` in each range: numerator and denominator, highest power first.
CENTRAL = (
    (
        2509.0809287301227,
        33430.57558358813,
        67265.7709270087,
        45921.95393154987,
        13731.69376550946,
        1971.5909503065513,
        133.14166789178438,
        3.3871328727963665,
    ),
    (
        5226.495278852854,
        28729.085735721943,
        39307.89580009271,
        21213.794301586597,
        5394.196021424751,
        687.1870074920579,
        42.31333070160091,
        1.0,
    ),
)
MIDDLE = (
    (
        0.0007745450142783414,
        0.022723844989269184,
        0.2417807251774506,
        1.2704582524523684,
        3.6478483247632045,
        5.769497221460691,
        4.630337846156546,
        1.4234371107496835,
    ),
    (
        1.0507500716444169e-09,
        0.0005475938084995345,
        0.015198666563616457,
        0.14810397642748008,
        0.6897673349851,
        1.6763848301838038,
        2.053191626637759,
        1.0,
    ),
)
TAIL = (
    (
        2.0103343992922881e-07,
        2.7115555687434876e-05,
        0.0012426609473880784,
        0.026532189526576124,
        0.29656057182850487,
        1.7848265399172913,
        5.463784911164114,
        6.657904643501103,
    ),
    (
        2.0442631033899397e-15,
        1.421511758316446e-07,
        1.8463183175100548e-05,
        0.0007868691311456133,
        0.014875361290850615,
        0.1369298809227358,
        0.599832206555888,
        1.0,
    ),
)


@njit
def lap_time(compound, age, lap, base, fuel, compound_pace, wear, noise=0.0):
    """Lap time on a green track. Without `noise`, the expected one, which is used to plan.

    `base` is the pace of the car and `fuel` the seconds gained per lap. The other parameters are
    arrays with one value per compound: `compound_pace`, its pace when new relative to the soft,
    and `wear`, its degradation per lap of age.
    """
    return base - fuel * lap + compound_pace[compound] + wear[compound] * age + noise


@njit
def next_noise(noise, uniform, persistence, deviation):
    """Noise of this lap from that of the previous one: it keeps the fraction `persistence`.

    `deviation` is the standard deviation it settles at. It has zero mean and is normal.
    """
    fresh = math.sqrt(1 - persistence * persistence) * deviation * normal_quantile(uniform)
    return persistence * noise + fresh


@njit
def pit_time_lost(track_status, typical_loss, delay=0.0):
    """Time lost in a stop. `typical_loss` is an array with one value per track status."""
    return typical_loss[track_status] + delay


@njit
def pit_delay(uniform, median, spread):
    """Delay of a stop: a log-logistic minus its mean, with a long tail towards slow stops.

    `spread` is the scale of its logarithm. It must be between 0 and 1: from 1 on, there is no mean.
    """
    mean = median * math.pi * spread / math.sin(math.pi * spread)
    return median * (uniform / (1 - uniform)) ** spread - mean


@njit
def normal_quantile(p):
    """Inverse of the standard normal distribution, for p in (0, 1).

    Algorithm AS 241 (Wichura, 1988), as in Python's `statistics`, which Numba cannot compile.
    """
    q = p - 0.5
    if abs(q) <= 0.425:
        return q * ratio(CENTRAL, 0.180625 - q * q)
    r = math.sqrt(-math.log(min(p, 1 - p)))
    size = ratio(MIDDLE, r - 1.6) if r <= 5 else ratio(TAIL, r - 5)
    return math.copysign(size, q)


@njit
def ratio(coefficients, x):
    """Quotient of two polynomials of the same degree."""
    above, below = 0.0, 0.0
    for a, b in zip(coefficients[0], coefficients[1]):
        above = above * x + a
        below = below * x + b
    return above / below

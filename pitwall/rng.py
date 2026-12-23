"""Random numbers computed from their key, with the Philox4x32-10 counter-based generator.

Salmon et al. (2011), "Parallel random numbers: as easy as 1, 2, 3".
"""

import numpy as np
from numba import njit

# Values of `use`, one per type of draw. Changing them changes every simulation.
TRACK, PACE, PIT_STOP, RETIREMENT, OVERTAKING, PARAMETERS = range(6)

MASK = np.uint64(0xFFFFFFFF)
WORD = np.uint64(32)
MULTIPLIER_0 = np.uint64(0xD2511F53)
MULTIPLIER_1 = np.uint64(0xCD9E8D57)
KEY_STEP_0 = np.uint64(0x9E3779B9)
KEY_STEP_1 = np.uint64(0xBB67AE85)


@njit
def philox(x0, x1, x2, x3, k0, k1):
    """Mix a counter of four 32-bit words with a key of two. All of them are uint64."""
    for _ in range(10):
        p0 = MULTIPLIER_0 * x0
        p1 = MULTIPLIER_1 * x2
        x0, x1, x2, x3 = (p1 >> WORD) ^ x1 ^ k0, p1 & MASK, (p0 >> WORD) ^ x3 ^ k1, p0 & MASK
        k0 = (k0 + KEY_STEP_0) & MASK
        k1 = (k1 + KEY_STEP_1) & MASK
    return x0, x1, x2, x3


@njit
def uniform(seed, scenario, car, lap, use, rival=0):
    """Uniform in (0, 1), never exactly 0 or 1, so that it can go into an inverse distribution.

    `seed` has 64 bits; `scenario`, `car`, and `lap`, 32; `use` and `rival`, 16. None is negative.
    `rival` is only for overtaking. Draws of the whole track use car 0.
    """
    k = np.uint64(seed)
    x0, x1, _, _ = philox(
        np.uint64(scenario) & MASK,
        np.uint64(car) & MASK,
        np.uint64(lap) & MASK,
        np.uint64(use) | (np.uint64(rival) << np.uint64(16)),
        k & MASK,
        k >> WORD,
    )
    # The 52 highest bits, centred in their interval: exact in float64, so equal on every machine.
    bits = ((x0 << WORD) | x1) >> np.uint64(12)
    return (np.float64(bits) + 0.5) * 2.0**-52

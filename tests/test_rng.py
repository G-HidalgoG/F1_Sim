import numpy as np
import pytest
from numba import njit, prange

from pitwall.rng import OVERTAKING, PACE, philox, uniform

SEED = 2026
KEY = {"seed": SEED, "scenario": 0, "car": 3, "lap": 12, "use": PACE, "rival": 0}
# Largest sample in which every part of the key can move without leaving its 16 bits.
SAMPLE = 60_000


@njit(parallel=True)
def draw_all(seed, scenario, car, lap, use, rival):
    out = np.empty(len(scenario))
    for i in prange(len(scenario)):
        out[i] = uniform(seed[i], scenario[i], car[i], lap[i], use[i], rival[i])
    return out


def draws(**changes):
    """One draw per element, with the parts of the key that do not change taken from KEY."""
    columns = [np.broadcast_to(changes.get(name, KEY[name]), SAMPLE) for name in KEY]
    return draw_all(*[np.array(column, dtype=np.int64) for column in columns])


# Known answers published with the Random123 library of the authors of Philox (kat_vectors).
@pytest.mark.parametrize(
    "words, expected",
    [
        ([0] * 6, [0x6627E8D5, 0xE169C58D, 0xBC57AC4C, 0x9B00DBD8]),
        ([0xFFFFFFFF] * 6, [0x408F276D, 0x41C83B0E, 0xA20BC7C6, 0x6D5451FD]),
        (
            [0x243F6A88, 0x85A308D3, 0x13198A2E, 0x03707344, 0xA4093822, 0x299F31D0],
            [0xD16CFE09, 0x94FDCCEB, 0x5001E420, 0x24126EA1],
        ),
    ],
)
def test_philox_known_answers(words, expected):
    assert [int(x) for x in philox(*[np.uint64(w) for w in words])] == expected


@pytest.mark.parametrize("part", KEY)
def test_e5_uniforms(part):
    """E5, moving one part of the key: mean, variance, and correlation between neighbours.

    The margin is 4 standard errors. For uniforms they are sqrt(1/12/n) for the mean,
    sqrt(1/180/n) for the variance, and sqrt(1/n) for the correlation. With the 23 checks
    of E5, a perfect generator would fail one about once in 700 seeds; the seed is fixed.
    """
    x = draws(**{part: np.arange(SAMPLE)})
    assert x.min() > 0 and x.max() < 1
    assert abs(x.mean() - 1 / 2) < 4 * np.sqrt(1 / 12 / SAMPLE)
    assert abs(x.var() - 1 / 12) < 4 * np.sqrt(1 / 180 / SAMPLE)
    assert abs(np.corrcoef(x[:-1], x[1:])[0, 1]) < 4 * np.sqrt(1 / SAMPLE)


@pytest.mark.parametrize("part", [name for name in KEY if name != "scenario"])
def test_e5_neighbouring_keys_across_scenarios(part):
    """Same scenarios with neighbouring cars, laps, uses... are independent. Margin as above."""
    scenarios = np.arange(SAMPLE)
    x = draws(scenario=scenarios)
    y = draws(scenario=scenarios, **{part: KEY[part] + 1})
    assert abs(np.corrcoef(x, y)[0, 1]) < 4 * np.sqrt(1 / SAMPLE)


def test_order_of_computation_does_not_matter():
    scenarios = np.random.default_rng(SEED).permutation(SAMPLE)
    np.testing.assert_array_equal(
        draws(scenario=scenarios), draws(scenario=np.arange(SAMPLE))[scenarios]
    )
    one_by_one = [uniform(SEED, n, KEY["car"], KEY["lap"], PACE) for n in scenarios[:100]]
    np.testing.assert_array_equal(draws(scenario=scenarios)[:100], one_by_one)


def test_all_the_bits_of_the_seed_count():
    assert uniform(SEED, 0, 0, 1, PACE) != uniform(SEED + 2**32, 0, 0, 1, PACE)


@pytest.mark.gpu
def test_same_numbers_on_gpu():
    from numba import cuda

    @cuda.jit
    def kernel(out, seed):
        i = cuda.grid(1)
        if i < out.shape[1]:
            out[0, i] = uniform(seed, i, 3, 12, PACE)
            out[1, i] = uniform(seed, i, 3, 12, OVERTAKING, 7)

    out = cuda.device_array((2, SAMPLE), np.float64)
    kernel[SAMPLE // 256 + 1, 256](out, SEED)
    scenarios = np.arange(SAMPLE)
    expected = [draws(scenario=scenarios), draws(scenario=scenarios, use=OVERTAKING, rival=7)]
    np.testing.assert_array_equal(out.copy_to_host(), expected)

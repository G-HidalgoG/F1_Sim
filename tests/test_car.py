import numpy as np
import pytest
from numba import njit, prange
from scipy import stats

from pitwall import car
from pitwall.rng import PACE, uniform
from pitwall.state import GREEN, HARD, MEDIUM, SAFETY_CAR, SOFT, VSC

# Invented round numbers, only to check the formulas. They are not calibrated.
BASE, FUEL = 80.0, 0.05
COMPOUND_PACE = np.array([0.0, 0.5, 1.0])
WEAR = np.array([0.1, 0.06, 0.03])
TYRES = (COMPOUND_PACE, WEAR)
UNIFORMS = np.concatenate([[2.0**-53, 1e-12, 1e-6], np.linspace(0.001, 0.999, 999), [1 - 1e-12]])


def expected_time(compound, age, lap):
    return car.lap_time(compound, age, lap, BASE, FUEL, *TYRES)


def test_lap_time_by_hand():
    # 80 - 0.05 * 20 + 0.5 + 0.06 * 10
    assert expected_time(MEDIUM, 10, 20) == pytest.approx(80.1)
    with_noise = car.lap_time(MEDIUM, 10, 20, BASE, FUEL, *TYRES, noise=0.25)
    assert with_noise == pytest.approx(80.35)


@pytest.mark.parametrize("compound", [SOFT, MEDIUM, HARD])
def test_each_term_of_the_lap_time(compound):
    new = expected_time(compound, 0, 1)
    assert new == pytest.approx(BASE - FUEL + COMPOUND_PACE[compound])  # g(0) = 0
    assert expected_time(compound, 0, 2) == pytest.approx(new - FUEL)
    ages = [expected_time(compound, age, 1) for age in range(40)]
    assert np.all(np.diff(ages) > 0)


def test_state_types_give_the_same_time():
    """The state stores the compound in 8 bits and the age in 16."""
    small = expected_time(np.int8(HARD), np.int16(300), 60)
    assert small == expected_time(HARD, 300, 60)


def test_normal_quantile_matches_scipy():
    ours = [car.normal_quantile(p) for p in UNIFORMS]
    np.testing.assert_allclose(ours, stats.norm.ppf(UNIFORMS), rtol=1e-12, atol=1e-15)


@pytest.mark.parametrize("spread", [0.2, 0.7])
def test_delay_matches_scipy_minus_its_mean(spread):
    median = 2.0
    known = stats.fisk(1 / spread, scale=median)
    ours = [car.pit_delay(p, median, spread) for p in UNIFORMS]
    # SciPy's `ppf` of the log-logistic loses digits near 1; its `isf` does not.
    upper = UNIFORMS > 0.5
    quantiles = np.where(upper, known.isf(1 - UNIFORMS), known.ppf(UNIFORMS))
    np.testing.assert_allclose(ours, quantiles - known.mean(), rtol=1e-9)


def test_noise_settles_at_its_deviation_and_fades():
    """One long series. With a persistence of 0.5, n laps are worth about n / 3 independent ones
    for the mean and n * 0.6 for the variance; the margins are 4 standard errors."""
    n, persistence, deviation = 60_000, 0.5, 0.4
    uniforms = np.random.default_rng(2026).uniform(size=n)
    noise, series = 0.0, np.empty(n)
    for i, w in enumerate(uniforms):
        noise = series[i] = car.next_noise(noise, w, persistence, deviation)
    assert abs(series.mean()) < 4 * deviation * np.sqrt(3 / n)
    assert abs(series.std() / deviation - 1) < 4 * np.sqrt(1 / (2 * 0.6 * n))
    for lag in (1, 2, 5):
        found = np.corrcoef(series[:-lag], series[lag:])[0, 1]
        assert abs(found - persistence**lag) < 4 * np.sqrt(3 / n)


def test_pit_time_lost_uses_the_track_status():
    typical_loss = np.array([20.0, 14.0, 10.0])
    lost = [car.pit_time_lost(z, typical_loss, 1.5) for z in (GREEN, VSC, SAFETY_CAR)]
    assert lost == [21.5, 15.5, 11.5]


@njit
def one_stop_lap(seed, scenario, compound_pace, wear, typical_loss):
    """Every function of the module, called from compiled code."""
    w = uniform(seed, scenario, 3, 12, PACE)
    noise = car.next_noise(0.2, w, 0.5, 0.3)
    time = car.lap_time(1, 0, 12, BASE, FUEL, compound_pace, wear, noise)
    delay = car.pit_delay(w, 2.0, 0.3)
    return time + car.pit_time_lost(0, typical_loss, delay)


@njit(parallel=True)
def many_stop_laps(n, seed, *arrays):
    out = np.empty(n)
    for i in prange(n):
        out[i] = one_stop_lap(seed, i, *arrays)
    return out


def test_same_times_in_parallel():
    arrays = (*TYRES, np.array([20.0, 14.0, 10.0]))
    one_by_one = [one_stop_lap.py_func(2026, i, *arrays) for i in range(1000)]
    np.testing.assert_allclose(many_stop_laps(1000, 2026, *arrays), one_by_one, rtol=1e-14)


@pytest.mark.gpu
def test_same_times_on_gpu():
    from numba import cuda

    @cuda.jit
    def kernel(out, compound_pace, wear, typical_loss):
        i = cuda.grid(1)
        if i < len(out):
            out[i] = one_stop_lap(2026, i, compound_pace, wear, typical_loss)

    arrays = (*TYRES, np.array([20.0, 14.0, 10.0]))
    out = cuda.device_array(1024, np.float64)
    kernel[4, 256](out, *[cuda.to_device(a) for a in arrays])
    expected = many_stop_laps(1024, 2026, *arrays)
    np.testing.assert_allclose(out.copy_to_host(), expected, rtol=1e-12)

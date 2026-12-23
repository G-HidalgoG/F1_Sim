"""Checks of the libraries and data sources that the spec takes for granted (Block 1)."""

import numpy as np
import pytest
from numba import njit, prange

from pitwall.io import jolpica_source, openf1_source

SEED = 7
SCENARIOS = 4096
MASK = 0xFFFFFFFF


# Example of two single-car functions, one inside the other, written once for every version.
@njit
def mix(x, key):
    product = x * np.uint64(0xD256D193)
    high = product >> np.uint64(32)
    return (high ^ key ^ product) & np.uint64(MASK)


@njit
def draw(seed, scenario):
    x, key = np.uint64(scenario), np.uint64(seed)
    for _ in range(10):
        x = mix(x, key)
        key = (key + np.uint64(0x9E3779B9)) & np.uint64(MASK)
    return x


@njit(parallel=True)
def draw_all(seed, n):
    out = np.empty(n, np.uint64)
    for i in prange(n):
        out[i] = draw(seed, i)
    return out


def expected_draws():
    """The same calculation with Python integers, without NumPy or Numba."""
    values = []
    for x in range(SCENARIOS):
        key = SEED
        for _ in range(10):
            product = x * 0xD256D193
            x = ((product >> 32) ^ key ^ product) & MASK
            key = (key + 0x9E3779B9) & MASK
        values.append(x)
    return np.array(values, dtype=np.uint64)


def test_nested_njit_from_python():
    calls = np.array([draw(SEED, i) for i in range(SCENARIOS)], dtype=np.uint64)
    np.testing.assert_array_equal(calls, expected_draws())


def test_nested_njit_in_parallel():
    np.testing.assert_array_equal(draw_all(SEED, SCENARIOS), expected_draws())


@pytest.mark.gpu
def test_nested_njit_from_gpu_kernel():
    from numba import cuda

    @cuda.jit
    def kernel(out, seed):
        i = cuda.grid(1)
        if i < out.size:
            out[i] = draw(seed, i)

    out = cuda.device_array(SCENARIOS, np.uint64)
    kernel[SCENARIOS // 256, 256](out, SEED)
    np.testing.assert_array_equal(out.copy_to_host(), expected_draws())


@pytest.mark.gpu
def test_cupy():
    import cupy

    values = cupy.asarray(expected_draws())
    np.testing.assert_array_equal(cupy.asnumpy(cupy.sort(values)), np.sort(expected_draws()))


@pytest.fixture(scope="module")
def session_key():
    return openf1_source.find_race(2026, "Hungaroring")


@pytest.fixture(scope="module")
def openf1_laps(session_key):
    return openf1_source.load_laps(session_key)


@pytest.fixture(scope="module")
def jolpica_laps():
    race_round = jolpica_source.find_round(2026, "hungaroring")
    numbers = jolpica_source.load_results(2026, race_round)[["driver_id", "driver_number"]]
    return jolpica_source.load_lap_times(2026, race_round).merge(numbers, on="driver_id")


@pytest.mark.internet
def test_openf1_race(session_key, openf1_laps):
    assert openf1_laps["driver_number"].nunique() == 22
    assert openf1_laps["lap_number"].max() == 70

    stints = openf1_source.load_stints(session_key)
    assert set(stints["compound"]) <= {"SOFT", "MEDIUM", "HARD"}
    assert stints["tyre_age_at_start"].notna().all()

    # At most about 1% is missing in this race; 5% leaves room for small corrections of the data.
    sectors = ["duration_sector_1", "duration_sector_2", "duration_sector_3"]
    assert (openf1_laps[sectors].notna().mean() > 0.95).all()
    gaps = openf1_source.load_gaps(session_key)
    assert gaps["driver_number"].nunique() == 22
    assert (gaps[["gap_to_leader", "interval"]].notna().mean() > 0.95).all()

    assert openf1_source.load_pit_stops(session_key)["lane_duration"].notna().all()
    messages = openf1_source.load_race_control(session_key)["message"]
    assert messages.str.contains("VSC DEPLOYED").any()


@pytest.mark.internet
def test_timed_laps_have_one_stint(session_key, openf1_laps):
    timed = openf1_laps[openf1_laps["lap_duration"].notna()]
    stints = openf1_source.load_stints(session_key)
    pairs = timed.merge(stints, on="driver_number", how="left")
    inside = pairs["lap_number"].between(pairs["lap_start"], pairs["lap_end"])
    stints_per_lap = inside.groupby([pairs["driver_number"], pairs["lap_number"]]).sum()
    assert len(stints_per_lap) == len(timed)
    assert (stints_per_lap == 1).all()


@pytest.mark.internet
def test_jolpica_matches_openf1(openf1_laps, jolpica_laps):
    keys = ["driver_number", "lap_number"]
    both = openf1_laps.merge(jolpica_laps, on=keys, how="left").sort_values(keys)

    # Only laps left unfinished by a retirement have no time, and Jolpica does not have them.
    missing = both[both["lap_duration"].isna()]
    last_lap = openf1_laps.groupby("driver_number")["lap_number"].max()
    assert (missing["lap_number"] == missing["driver_number"].map(last_lap)).all()
    assert both["lap_time_s"].isna().equals(both["lap_duration"].isna())

    # Both publish milliseconds, so half of one separates equal from different.
    difference = both["lap_duration"] - both["lap_time_s"]
    first = both["lap_number"] == 1
    assert (difference[~first].dropna().abs() < 0.0005).all()
    assert difference[first].between(0.2, 0.5).all()

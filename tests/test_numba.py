"""The compiled core against the NumPy reference: N1 to N3. E6, for both."""

import itertools
import os
import time
import warnings
from dataclasses import replace

import numba
import numpy as np
import pytest
from test_race import everything, parameters, start

from pitwall import calibration, core, core_numba
from pitwall.core_numba import ActionTable
from pitwall.io import files
from pitwall.state import (
    CONTINUE,
    GREEN,
    HARD,
    PIT_HARD,
    PIT_MEDIUM,
    PIT_SOFT,
    SAFETY_CAR,
    SOFT,
    VSC,
    repeat_state,
)

SEED = 23
CIRCUITS = ("2026_hungaroring", "2026_spielberg", "2026_austin", "2026_catalunya")
SECONDS = 1e-6  # allowed difference in `H`: rounding is near 1e-11 s after 70 laps


def random_table(laps, seed=0, stops=0.08, plans=4):
    """Any action in any state, so that nothing depends on a sensible strategy."""
    random = np.random.default_rng(seed)
    shape = (plans, laps + 1, 3, 12, 2, 3, 4)
    actions = random.choice([PIT_SOFT, PIT_MEDIUM, PIT_HARD], shape)
    return np.where(random.random(shape) < stops, actions, CONTINUE).astype(np.int8)


def table_for(shape, laps, seed=0):
    plan = np.random.default_rng(seed + 1).integers(0, 4, shape)
    return ActionTable(random_table(laps, seed), plan)


def assert_equal(state, policy, p, scenarios, **forced):
    """Same order, same cars at the end, and same times up to rounding."""
    expected = core.simulate(state, policy, p, SEED, scenarios, **forced)
    found = core_numba.simulate(state, policy, p, SEED, scenarios, **forced)
    np.testing.assert_array_equal(found.position, expected.position)
    np.testing.assert_array_equal(found.finished, expected.finished)
    np.testing.assert_allclose(found.H, expected.H, rtol=0, atol=SECONDS)
    return found


# N1


@pytest.mark.parametrize("status", [GREEN, VSC, SAFETY_CAR])
def test_n1_everything_at_once(status):
    """Every source of randomness, with different parameters, tyres, and noise in each scenario."""
    n, cars = 150, 12
    scenarios = np.arange(n) * 7 + 3
    random = np.random.default_rng(status)
    grid = start(0.4 * np.arange(cars), status=status, n=n)
    grid.H += random.random(grid.H.shape)  # cars level, passed, and out of index order
    grid.c[:] = random.integers(0, 3, grid.c.shape)
    grid.e[:] = random.integers(0, 20, grid.e.shape)
    grid.r[:] = random.normal(0, 0.5, grid.r.shape)
    grid.alive[:, 5] = 0
    p = everything(
        base=90 + random.normal(0, 0.6, (n, cars)),
        fuel=random.normal(0.05, 0.01, (n, 1)),
        wear=random.normal(0.06, 0.02, (n, 3)),
        compound_pace=random.normal(0, 0.3, (n, 3)),
        typical_loss=np.array([20.0, 12, 11]) + random.normal(0, 1, (n, 3)),
        traffic_loss=random.random(n),
        overtake_midpoint=random.normal(0.8, 0.2, n),
        overtake_spread=0.2 + 0.2 * random.random(n),
        safety_car_kept=random.random(n),
        retirement=0.02 * random.random(n),
    )
    result = assert_equal(grid, table_for(grid.H.shape, p.laps), p, scenarios)
    assert not result.finished.all() and len(np.unique(result.position[:, 0])) > 5


@pytest.mark.parametrize("race", CIRCUITS)
def test_n1_calibrated_circuit(race):
    """Full race with the file of a circuit."""
    config, scenarios = files.load_config(race), np.arange(40)
    p = calibration.race_parameters(config, 70, SEED, scenarios)
    grid = start(0.5 * np.arange(p.base.shape[1]))
    policy = table_for((len(scenarios), p.base.shape[1]), p.laps)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # about old tyres
        assert_equal(grid, policy, p, scenarios)


def test_n1_level_cars_and_the_defaults():
    """Ties, no separation, and a model without anything between the cars."""
    scenarios = np.arange(5)
    level = start(np.zeros(6))
    policy = table_for((5, 6), 20)
    bare = {"status_changes": None, "neutral_lap": None, "overtake_midpoint": -np.inf}
    for changes in ({}, {"separation": 0.0}, bare, bare | {"separation": 0.0, "traffic_loss": 0.0}):
        assert_equal(level, policy, parameters(**changes), scenarios)
        # Under a neutralization without its own lap time.
        assert_equal(replace(level, z=np.array([VSC], np.int8)), policy, parameters(**changes), scenarios)


def test_n1_from_the_middle_of_a_race_and_with_a_forced_action():
    scenarios = np.arange(30)
    p = everything()
    policy = table_for((30, 8), p.laps)
    state = repeat_state(start(0.6 * np.arange(8), age=5), 30)
    for _ in range(9):
        state = core.advance_lap(state, policy(state), p, SEED, scenarios)
    untouched = state.H.copy()
    seen = [
        assert_equal(state, policy, p, scenarios, **forced).H
        for forced in ({}, {"car": 3, "action": PIT_SOFT}, {"car": 0, "action": CONTINUE})
    ]
    assert (seen[0] != seen[1]).any()
    np.testing.assert_array_equal(state.H, untouched)  # the caller keeps its state


def test_the_stops_are_the_ones_of_the_reference():
    scenarios, p = np.arange(20), everything()
    grid = repeat_state(start(0.6 * np.arange(8)), 20)
    policy = table_for((20, 8), p.laps)
    stops = np.zeros((20, 8, p.laps + 1), np.int8)
    core_numba.simulate(grid, policy, p, SEED, scenarios, stops=stops)
    state, expected = grid, np.zeros_like(stops)
    while state.t <= p.laps:
        actions, lap = policy(state), state.t
        expected[:, :, lap] = (actions != CONTINUE) & (state.alive == 1)
        state = core.advance_lap(state, actions, p, SEED, scenarios)
    np.testing.assert_array_equal(stops, expected)
    assert stops.any()


def test_the_table_is_read_by_plan_lap_and_state():
    """One cell has a stop, and only the car in exactly that state makes it."""
    actions = np.zeros((2, 4, 3, 5, 2, 3, 3), np.int8)
    actions[1, 1, SOFT, 4, 0, GREEN, 2] = PIT_HARD
    grid = start([0, 5, 10, 15], age=9)  # older than the table, so the last age holds
    grid.c[0] = [SOFT, SOFT, HARD, SOFT]
    grid.u[0, 3] = 1
    policy = ActionTable(actions, np.array([[1, 0, 1, 1]]))
    for z_age, stops in ((1, False), (2, True), (7, True)):  # the last `z_age` holds as well
        grid.z_age[:] = z_age
        np.testing.assert_array_equal(policy(grid), [[PIT_HARD * stops, 0, 0, 0]])
        result = assert_equal(grid, policy, parameters(laps=3), np.array([0]))
        assert result.position[0, 0] == (4 if stops else 1)


def test_wrong_input_is_an_error():
    grid, p = start([0, 5]), parameters()
    good = ActionTable(np.zeros((1, 21, 3, 5, 2, 3, 2), np.int8))
    for policy, error in (
        (lambda state: np.zeros((1, 2), int), TypeError),
        (ActionTable(good.actions + np.int8(4)), ValueError),
        (ActionTable(good.actions[:, :-1]), ValueError),
        (ActionTable(good.actions, np.array([[0, 1]])), ValueError),
    ):
        with pytest.raises(error):
            core_numba.simulate(grid, policy, p, SEED, [0])
    for wrong in ({"car": 0}, {"car": 0, "action": 9}, {"car": 0, "action": -1}):
        with pytest.raises(ValueError):
            core_numba.simulate(grid, good, p, SEED, [0], **wrong)
    with pytest.raises(IndexError):
        core_numba.simulate(grid, good, p, SEED, [0], car=2, action=PIT_HARD)


def test_unknown_losses_and_old_tyres_are_told():
    policy = ActionTable(np.zeros((1, 21, 3, 5, 2, 3, 2), np.int8))
    p = parameters(typical_loss=np.array([20, 12, np.nan]))
    grid = start([0, 5], status=SAFETY_CAR)
    core_numba.simulate(grid, policy, p, SEED, [0])
    with pytest.raises(ValueError, match="no pit loss"):
        core_numba.simulate(grid, policy, p, SEED, [0], car=1, action=PIT_HARD)
    # The oldest tyre runs the last lap with an age of 19.
    for oldest, warns in ((19, False), (18, True)):
        with warnings.catch_warnings(record=True) as told:
            warnings.simplefilter("always")
            p = parameters(oldest_tyre=np.full(3, oldest))
            core_numba.simulate(start([0, 5]), policy, p, SEED, [0])
        assert bool(told) == warns


# E6


def run_with_stops(simulate, policy, p, scenarios):
    """Final time of a car alone, and the laps on which `policy` stops, (N, T + 1)."""
    grid = start([0.0], n=len(scenarios))
    stops = np.zeros((len(scenarios), 1, p.laps + 1), np.int8)
    if simulate is core_numba.simulate:
        return simulate(grid, policy, p, SEED, scenarios, stops=stops).H[:, 0], stops[:, 0]

    def recorded(state):
        actions = policy(state)
        stops[:, :, state.t] = actions != CONTINUE
        return actions

    return simulate(grid, recorded, p, SEED, scenarios).H[:, 0], stops[:, 0]


BOTH = pytest.mark.parametrize("simulate", [core.simulate, core_numba.simulate], ids=["numpy", "numba"])


@BOTH
@pytest.mark.parametrize("status", [GREEN, VSC, SAFETY_CAR])
def test_e6_the_status_that_a_policy_sees_is_that_of_the_lap(simulate, status):
    """A car alone that stops on every lap where it sees `status`, with random changes. Ending the
    race on each lap gives the time of all of them."""
    n, laps = 60, 20
    actions = np.zeros((1, laps + 1, 3, 2, 2, 3, 1), np.int8)
    actions[..., status, :] = PIT_HARD
    lap_time, loss = np.array([90.0, 120, 135]), np.array([20.0, 12, 11])
    changes = {"wear": np.zeros(3), "noise_deviation": 0.0, "retirement": 0.0, "delay_median": 0.0}
    p, before = everything(typical_loss=loss, neutral_lap=lap_time, **changes), np.zeros(n)
    for lap in range(1, laps + 1):
        shorter = replace(p, laps=lap)
        H, stops = run_with_stops(simulate, ActionTable(actions), shorter, np.arange(n))
        time, saw = H - before, stops[:, lap] == 1
        np.testing.assert_allclose(time[saw], lap_time[status] + loss[status])
        others = np.delete(lap_time, status)
        assert np.isclose(time[~saw][:, None], others).any(axis=1).all()
        before = H
    assert 0 < stops.sum() < n * laps


@BOTH
@pytest.mark.parametrize("status", [VSC, SAFETY_CAR])
def test_e6_a_stop_on_the_first_neutralized_lap_has_the_reduced_loss(simulate, status):
    """The neutralization covers laps 5 and 6, and the car stops as soon as it sees it."""
    changes = np.zeros((3, 5, 3))
    changes[:, :, GREEN] = 1
    changes[GREEN, 4] = changes[status, 1] = np.eye(3)[status]
    actions = np.zeros((1, 9, 3, 2, 2, 3, 2), np.int8)
    actions[..., status, 0] = PIT_HARD
    p = parameters(laps=8, status_changes=changes)
    H, stops = run_with_stops(simulate, ActionTable(actions), p, np.arange(2))
    assert np.flatnonzero(stops[0]).tolist() == [5]
    tyres = 0.08 * (0 + 1 + 2 + 3) + 0.08 * (2 + 3)  # laps 1 to 4, and 7 and 8 on the new ones
    np.testing.assert_allclose(H, 6 * 90 + tyres + 2 * p.neutral_lap[status] + p.typical_loss[status])


# N2


def test_n2_the_number_of_threads_does_not_matter():
    n = 500
    grid, p = start(0.6 * np.arange(10)), everything()
    policy = table_for((n, 10), p.laps)
    before, seen = numba.get_num_threads(), []
    try:
        for threads in sorted({1, 2, 5, before} & set(range(1, before + 1))):
            numba.set_num_threads(threads)
            seen.append(core_numba.simulate(grid, policy, p, SEED, np.arange(n)))
    finally:
        numba.set_num_threads(before)
    if before == 1:
        pytest.skip("only one thread on this machine")
    for one, other in itertools.pairwise(seen):
        for name in ("position", "H", "finished"):
            np.testing.assert_array_equal(getattr(one, name), getattr(other, name), strict=True)


def test_e3_a_scenario_does_not_depend_on_the_others():
    grid, p, scenarios = start(0.6 * np.arange(6)), everything(), np.arange(50)
    policy = ActionTable(random_table(p.laps))
    whole = core_numba.simulate(grid, policy, p, SEED, scenarios)
    part = core_numba.simulate(grid, policy, p, SEED, scenarios[[40, 3]])
    np.testing.assert_array_equal(part.H, whole.H[[40, 3]])


# N3


def best_time(run, repetitions):
    times = []
    for _ in range(repetitions):
        begins = time.perf_counter()
        run()
        times.append(time.perf_counter() - begins)
    return min(times), np.median(times)


@pytest.mark.slow
@pytest.mark.filterwarnings("ignore:tyres older")
def test_n3_times():
    """Prints the table of `reports/timings.md`: `pytest -m slow -s tests/test_numba.py`. The race is
    Hungary with 22 cars and 70 laps, and the times do not include compiling nor drawing the
    parameters, which is measured apart."""
    config, laps, cars = files.load_config(CIRCUITS[0]), 70, 22
    threads = numba.get_num_threads()

    def race(n):
        p = calibration.race_parameters(config, laps, SEED, np.arange(n))
        two_more = np.concatenate([p.base, p.base[:, -2:] + 1], axis=1)
        p = replace(p, base=two_more, noise_deviation=np.full(cars, 0.5))
        return start(0.5 * np.arange(cars)), table_for((n, cars), laps), p, SEED, np.arange(n)

    print(f"\n{os.cpu_count()} logical CPUs, {threads} threads")
    begins = time.perf_counter()
    core_numba.simulate(*race(1))
    print(f"first call, with compilation: {time.perf_counter() - begins:.1f} s")
    print("version, threads, N, best (ms), median (ms), best per race (us)")
    found = {}

    def show(name, used, n, simulate, repetitions):
        inputs = race(n)
        best, median = best_time(lambda: simulate(*inputs), repetitions)
        found[name, used, n] = best
        print(f"{name}, {used}, {n}, {best * 1e3:.2f}, {median * 1e3:.2f}, {best / n * 1e6:.1f}")

    show("numpy", 1, 20, core.simulate, 3)
    for n in (100, 1_000, 10_000, 50_000):
        show("numba", threads, n, core_numba.simulate, 7)
    try:
        for used in sorted({1, 2, 4, 8, 16, threads} & set(range(1, threads + 1))):
            numba.set_num_threads(used)
            show("numba", used, 5_000, core_numba.simulate, 5)
    finally:
        numba.set_num_threads(threads)
    best, _ = best_time(lambda: calibration.race_parameters(config, laps, SEED, np.arange(1_000)), 3)
    print(f"drawing the parameters of 1,000 races: {best * 1e3:.0f} ms")
    assert found["numba", threads, 1_000] / 1_000 < found["numpy", 1, 20] / 20

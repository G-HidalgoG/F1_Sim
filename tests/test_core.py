"""Times are still constant, so the randomness of E1 to E4 comes from a policy that draws its
actions with `rng.uniform`. Any mix-up of scenarios, cars, or laps changes the result."""

import io
from dataclasses import asdict

import numpy as np
import pytest

from pitwall.core import advance_lap, simulate
from pitwall.rng import uniform
from pitwall.state import (
    ACTION_COMPOUND,
    CONTINUE,
    HARD,
    MEDIUM,
    PIT_HARD,
    PIT_MEDIUM,
    PIT_SOFT,
    SAFETY_CAR,
    SOFT,
    Parameters,
    State,
)

SEED = 11
CARS = 5
LAPS = 12
SCENARIOS = np.arange(8)
POLICY_USE = 1000  # Only for these tests; the uses of the project are in `rng.py`.


def grid(n=1):
    """Start of a race with cars 0.2 s apart, all on new mediums."""
    shape = (n, CARS)
    return State(
        H=np.broadcast_to(0.2 * np.arange(CARS), shape).copy(),
        c=np.full(shape, MEDIUM, dtype=np.int8),
        e=np.zeros(shape, dtype=np.int16),
        u=np.zeros(shape, dtype=np.int8),
        alive=np.ones(shape, dtype=np.int8),
        z=np.zeros(n, dtype=np.int8),
        z_age=np.zeros(n, dtype=np.int16),
        t=1,
    )


def parameters(scenarios=SCENARIOS):
    """Pace different per car, and pit loss different per scenario."""
    return Parameters(
        laps=LAPS,
        lap_time=90 + 0.1 * np.arange(CARS),
        pit_loss=20 + 0.5 * np.asarray(scenarios)[:, None],
    )


def random_policy(scenarios=SCENARIOS, seen=None):
    """Each car pits on one lap out of five. `seen` collects the draws of every lap."""

    def policy(state):
        draws = [
            [uniform(SEED, n, i, state.t, POLICY_USE) for i in range(CARS)] for n in scenarios
        ]
        if seen is not None:
            seen.append(draws)
        stop = len(ACTION_COMPOUND) - 1
        return np.maximum(0, np.ceil((np.array(draws) - 0.8) / 0.2 * stop)).astype(int)

    return policy


def run(state, scenarios=SCENARIOS, **kwargs):
    policy = random_policy(scenarios)
    return simulate(state, policy, parameters(scenarios), SEED, scenarios, **kwargs)


def assert_same(a, b):
    for name, value in asdict(a).items():
        np.testing.assert_array_equal(value, getattr(b, name), err_msg=name, strict=True)


def save_and_load(state):
    file = io.BytesIO()
    np.savez(file, **asdict(state))
    file.seek(0)
    saved = dict(np.load(file))
    return State(**{**saved, "t": int(saved["t"])})


def test_one_lap_by_hand():
    state = grid()
    state.e[:] = 7
    state.u[0, 2] = 1
    state.z[0] = SAFETY_CAR
    state.alive[0, 4] = 0
    actions = np.array([[CONTINUE, PIT_SOFT, PIT_MEDIUM, PIT_HARD, PIT_HARD]])
    after = advance_lap(state, actions, Parameters(LAPS, 90.0, 20.0), SEED, [0])

    np.testing.assert_allclose(after.H, [[90.0, 110.2, 110.4, 110.6, 0.8]])
    np.testing.assert_array_equal(after.c, [[MEDIUM, SOFT, MEDIUM, HARD, MEDIUM]])
    np.testing.assert_array_equal(after.e, [[8, 1, 1, 1, 7]])
    np.testing.assert_array_equal(after.u, [[0, 1, 1, 1, 0]])
    np.testing.assert_array_equal(after.alive, state.alive)
    assert (after.t, after.z[0], after.z_age[0]) == (2, SAFETY_CAR, 1)
    for name, value in asdict(state).items():
        assert np.asarray(value).dtype == np.asarray(getattr(after, name)).dtype, name


def test_advance_lap_does_not_change_its_input():
    state, original = grid(), grid()
    advance_lap(state, np.full((1, CARS), PIT_HARD), Parameters(LAPS, 90.0, 20.0), SEED, [0])
    assert_same(state, original)


@pytest.mark.parametrize("action", [-1, len(ACTION_COMPOUND)])
def test_actions_outside_the_list_are_rejected(action):
    actions = np.full((1, CARS), CONTINUE)
    actions[0, 2] = action
    with pytest.raises(ValueError, match="actions must be between"):
        advance_lap(grid(), actions, Parameters(LAPS, 90.0, 20.0), SEED, [0])


def test_result_at_the_end():
    state = grid()
    state.alive[0, 0] = 0

    def policy(state):
        return np.zeros(state.H.shape, dtype=int)

    result = simulate(state, policy, Parameters(LAPS, 90.0, 20.0), SEED, [0], 1, PIT_HARD)
    np.testing.assert_allclose(result.H, [[0, 1100.2, 1080.4, 1080.6, 1080.8]])
    np.testing.assert_array_equal(result.position, [[5, 4, 1, 2, 3]])
    np.testing.assert_array_equal(result.finished, [[False, True, True, True, True]])
    with pytest.raises(ValueError):
        simulate(state, policy, Parameters(LAPS, 90.0, 20.0), SEED, [0], car=1)


def test_forced_action_does_not_change_the_array_of_the_policy():
    actions = np.full((1, CARS), CONTINUE)
    parameters = Parameters(LAPS, 90.0, 20.0)
    result = simulate(grid(), lambda state: actions, parameters, SEED, [0], 1, PIT_HARD)
    np.testing.assert_array_equal(actions, np.full((1, CARS), CONTINUE))
    np.testing.assert_allclose(result.H[0, 1], 1100.2)  # It stops once, not on every lap.


def test_e1_same_input_same_result():
    first = run(grid())
    assert_same(first, run(grid()))
    assert len(np.unique(first.H[:, 0])) > 1  # The scenarios are really different.


def test_e2_stop_save_and_resume():
    complete = run(grid())
    policy = random_policy()
    state = grid(len(SCENARIOS))
    for _ in range(LAPS):
        state = advance_lap(state, policy(state), parameters(), SEED, SCENARIOS)
        assert_same(run(save_and_load(state)), complete)
    assert state.t == LAPS + 1


def test_e3_more_scenarios_do_not_change_the_others():
    everything = run(grid())
    for some in (SCENARIOS[:1], SCENARIOS[:3], SCENARIOS[[6, 2]]):
        part = run(grid(), some)
        for name in ("position", "H", "finished"):
            np.testing.assert_array_equal(getattr(part, name), getattr(everything, name)[some])


def test_e4_one_action_does_not_change_the_draws_of_the_others():
    seen, results = [], []
    for action in (CONTINUE, PIT_HARD):
        seen.append([])
        policy = random_policy(seen=seen[-1])
        results.append(simulate(grid(), policy, parameters(), SEED, SCENARIOS, 2, action))
    np.testing.assert_array_equal(seen[0], seen[1])
    others = np.arange(CARS) != 2
    np.testing.assert_array_equal(results[0].H[:, others], results[1].H[:, others])
    # The car itself loses exactly its pit loss: its later draws do not change either.
    lost = results[1].H[:, 2] - results[0].H[:, 2]
    np.testing.assert_allclose(lost, parameters().pit_loss[:, 0])

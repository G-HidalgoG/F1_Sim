"""The core draws its own numbers. E1 to E4 use a fixed plan of stops, so the noise of the laps and
the delay of the stops are the only randomness."""

import io
from dataclasses import asdict

import numpy as np
import pytest

from pitwall import car
from pitwall.core import advance_lap, simulate
from pitwall.rng import PACE, PIT_STOP, uniform
from pitwall.state import (
    ACTION_COMPOUND,
    CONTINUE,
    GREEN,
    HARD,
    MEDIUM,
    PIT_HARD,
    PIT_MEDIUM,
    PIT_SOFT,
    SAFETY_CAR,
    SOFT,
    VSC,
    Parameters,
    State,
)

SEED = 11
CARS = 5
LAPS = 12
SCENARIOS = np.arange(8)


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


def parameters(scenarios=SCENARIOS, **changes):
    """Invented values. The base pace and the pit loss vary per scenario."""
    varies = np.asarray(scenarios)[:, None]
    values = {
        "laps": LAPS,
        "base": 90 + 0.1 * np.arange(CARS) + 0.01 * varies,
        "fuel": 0.05,
        "compound_pace": np.array([0.0, 0.5, 0.9]),
        "wear": np.array([0.09, 0.05, 0.02]),
        "noise_persistence": 0.5,
        "noise_deviation": 0.3 + 0.05 * np.arange(CARS),
        "typical_loss": np.array([20.0, 12.0, np.nan]) + 0.5 * varies,
        "delay_median": 0.9,
        "delay_spread": 0.3,
        "oldest_tyre": np.full(3, 40),
    }
    return Parameters(**(values | changes))


def constant():
    """Every lap takes 90 s and every stop 20 s, whatever the tyre."""
    zeros = np.zeros(3)
    return parameters(
        [0],
        base=90.0,
        fuel=0.0,
        compound_pace=zeros,
        wear=zeros,
        noise_deviation=0.0,
        typical_loss=np.full(3, 20.0),
        delay_median=0.0,
    )


def plan(seen=None):
    """Car i stops on laps 3 + i and 8 + i. `seen` collects the noise of every lap."""

    def policy(state):
        if seen is not None:
            seen.append(state.r.copy())
        actions = np.full(state.H.shape, CONTINUE)
        actions[:, np.arange(CARS) == state.t - 3] = PIT_HARD
        actions[:, np.arange(CARS) == state.t - 8] = PIT_SOFT
        return actions

    return policy


def run(state, scenarios=SCENARIOS, **kwargs):
    return simulate(state, plan(), parameters(scenarios), SEED, scenarios, **kwargs)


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
    after = advance_lap(state, actions, constant(), SEED, [0])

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
    advance_lap(state, np.full((1, CARS), PIT_HARD), constant(), SEED, [0])
    assert_same(state, original)


@pytest.mark.parametrize("action", [-1, len(ACTION_COMPOUND)])
def test_actions_outside_the_list_are_rejected(action):
    actions = np.full((1, CARS), CONTINUE)
    actions[0, 2] = action
    with pytest.raises(ValueError, match="actions must be between"):
        advance_lap(grid(), actions, constant(), SEED, [0])


def test_result_at_the_end():
    state = grid()
    state.alive[0, 0] = 0

    def policy(state):
        return np.zeros(state.H.shape, dtype=int)

    result = simulate(state, policy, constant(), SEED, [0], 1, PIT_HARD)
    np.testing.assert_allclose(result.H, [[0, 1100.2, 1080.4, 1080.6, 1080.8]])
    np.testing.assert_array_equal(result.position, [[5, 4, 1, 2, 3]])
    np.testing.assert_array_equal(result.finished, [[False, True, True, True, True]])
    with pytest.raises(ValueError):
        simulate(state, policy, constant(), SEED, [0], car=1)


def test_forced_action_does_not_change_the_array_of_the_policy():
    actions = np.full((1, CARS), CONTINUE)
    parameters = constant()
    result = simulate(grid(), lambda state: actions, parameters, SEED, [0], 1, PIT_HARD)
    np.testing.assert_array_equal(actions, np.full((1, CARS), CONTINUE))
    np.testing.assert_allclose(result.H[0, 1], 1100.2)  # It stops once, not on every lap.


def test_lap_with_a_stop_by_hand():
    """Car 1 stops for softs with some noise from the lap before; the others continue."""
    state = grid()
    state.t = 4
    state.e[:] = 6
    state.r[:] = 0.2
    p = parameters([7])
    actions = np.full((1, CARS), CONTINUE)
    actions[0, 1] = PIT_SOFT
    after = advance_lap(state, actions, p, SEED, [7])

    noise = car.next_noise(0.2, uniform(SEED, 7, 1, 4, PACE), 0.5, 0.35)
    delay = car.pit_delay(uniform(SEED, 7, 1, 4, PIT_STOP), 0.9, 0.3)
    assert after.r[0, 1] == noise
    # Base of car 1 in scenario 7, 4 laps of fuel, new softs, and the green loss of scenario 7.
    assert after.H[0, 1] == pytest.approx(0.2 + 90.17 - 0.2 + noise + 23.5 + delay)
    noise = car.next_noise(0.2, uniform(SEED, 7, 0, 4, PACE), 0.5, 0.3)
    assert after.H[0, 0] == pytest.approx(90.07 - 0.2 + 0.5 + 0.05 * 6 + noise)


def test_the_loss_of_a_stop_depends_on_the_track_status():
    losses = []
    for status in (GREEN, VSC):
        state = grid()
        state.z[0] = status
        p = parameters([0])
        after = advance_lap(state, np.full((1, CARS), PIT_HARD), p, SEED, [0])
        losses.append(after.H)
    np.testing.assert_allclose(losses[0] - losses[1], 8.0)
    state.z[0] = SAFETY_CAR
    with pytest.raises(ValueError, match="no pit loss"):
        advance_lap(state, np.full((1, CARS), PIT_HARD), p, SEED, [0])


def test_tyres_older_than_the_data_give_a_warning():
    state = grid()
    state.e[0, 0] = 40
    p, actions = parameters([0]), np.full((1, CARS), CONTINUE)
    after = advance_lap(state, actions, p, SEED, [0])
    with pytest.warns(UserWarning, match="extrapolated"):
        advance_lap(after, actions, p, SEED, [0])


def test_e1_same_input_same_result():
    first = run(grid())
    assert_same(first, run(grid()))
    assert len(np.unique(first.H[:, 0])) > 1  # The scenarios are really different.


def test_e2_stop_save_and_resume():
    complete = run(grid())
    policy = plan()
    state = grid(len(SCENARIOS))
    for _ in range(LAPS):
        state = advance_lap(state, policy(state), parameters(), SEED, SCENARIOS)
        assert_same(run(save_and_load(state)), complete)
    assert state.t == LAPS + 1
    assert np.abs(state.r).min() > 0  # There was noise to save.


def test_e3_more_scenarios_do_not_change_the_others():
    everything = run(grid())
    for some in (SCENARIOS[:1], SCENARIOS[:3], SCENARIOS[[6, 2]]):
        part = run(grid(), some)
        for name in ("position", "H", "finished"):
            np.testing.assert_array_equal(getattr(part, name), getattr(everything, name)[some])


def test_e4_one_action_does_not_change_the_draws_of_the_others():
    noise, results = [], []
    for action in (CONTINUE, PIT_HARD):
        noise.append([])
        policy = plan(noise[-1])
        results.append(simulate(grid(), policy, parameters(), SEED, SCENARIOS, 2, action))
    # The noise does not change either for the car that stops.
    np.testing.assert_array_equal(noise[0], noise[1])
    others = np.arange(CARS) != 2
    np.testing.assert_array_equal(results[0].H[:, others], results[1].H[:, others])
    assert (results[0].H[:, 2] != results[1].H[:, 2]).all()


def full_race(**changes):
    """Final times of the full race, with the same draws whatever the changes."""
    return simulate(grid(), plan(), parameters(**changes), SEED, SCENARIOS).H


def test_more_wear_makes_the_race_longer():
    assert (full_race(wear=np.array([0.18, 0.10, 0.04])) > full_race()).all()


def test_more_fuel_effect_makes_the_race_shorter():
    assert (full_race(fuel=0.10) < full_race()).all()


def test_a_slower_compound_makes_the_race_longer():
    """Every car uses the hard for some laps."""
    assert (full_race(compound_pace=np.array([0.0, 0.5, 1.8])) > full_race()).all()


def test_more_noise_spreads_the_results():
    """With the noise as the only difference between scenarios, there is no sampling margin: the
    draws are the same, so twice the deviation gives twice the spread."""
    only_noise = {"base": 90.0, "typical_loss": np.full(3, 20.0), "delay_median": 0.0}
    spread = full_race(noise_deviation=0.3, **only_noise).std(axis=0)
    more = full_race(noise_deviation=0.6, **only_noise).std(axis=0)
    assert (spread > 0).all()
    np.testing.assert_allclose(more, 2 * spread)

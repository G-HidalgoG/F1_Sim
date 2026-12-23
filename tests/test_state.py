import numpy as np
import pytest

from pitwall.state import State, positions, repeat_state


def one_scenario():
    return State(
        H=np.array([[10.0, 12.0]]),
        c=np.array([[0, 2]], dtype=np.int8),
        e=np.array([[3, 0]], dtype=np.int16),
        u=np.array([[0, 1]], dtype=np.int8),
        alive=np.ones((1, 2), dtype=np.int8),
        z=np.array([1], dtype=np.int8),
        z_age=np.array([2], dtype=np.int16),
        t=5,
    )


def test_positions_follow_accumulated_time():
    H = np.array([[30.0, 10.0, 20.0], [1.0, 3.0, 2.0]])
    np.testing.assert_array_equal(positions(H, np.ones((2, 3))), [[3, 1, 2], [1, 3, 2]])


def test_retired_cars_go_last_and_ties_by_index():
    H = np.array([[90.0, 5.0, 100.0, 40.0, 90.0]])
    alive = np.array([[1, 0, 1, 0, 1]])
    np.testing.assert_array_equal(positions(H, alive), [[1, 5, 3, 4, 2]])


def test_repeat_state():
    state = one_scenario()
    np.testing.assert_array_equal(state.r, [[0.0, 0.0]])  # no noise by default
    state.r[0, 1] = 0.4
    repeated = repeat_state(state, 3)
    assert repeated.t == 5
    for name in ("H", "c", "e", "u", "alive", "z", "z_age", "r"):
        original, copy = getattr(state, name), getattr(repeated, name)
        assert copy.dtype == original.dtype
        assert copy.shape == (3, *original.shape[1:])
        assert (copy == original).all()

    repeated.H[0, 0] = 0
    assert state.H[0, 0] == repeated.H[1, 0] == 10
    with pytest.raises(ValueError):
        repeat_state(repeated, 2)

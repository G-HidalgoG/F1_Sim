"""Comparison between engines: X4, the races that they play, the other realities, and X8."""

from dataclasses import fields, replace

import numpy as np
import pandas as pd
import pytest
from scipy import stats
from test_monte_carlo import calibrated

from pitwall import calibration, core, monte_carlo, policies, rng
from pitwall.core import advance_lap
from pitwall.engines import compare, rollout
from pitwall.io import files
from pitwall.state import CONTINUE, GREEN, PIT_HARD, PIT_SOFT, State, positions

pytestmark = pytest.mark.filterwarnings("ignore:tyres older")
SEED, FAR = 5, 1e9
CAR = 4


@pytest.fixture(scope="module")
def race():
    return calibrated()


@pytest.fixture(scope="module")
def tables(race):
    return rollout.believed_tables(race.config, race.laps)


def asked(race, tables, scenario=0, change=lambda reality: reality, car=CAR, laps=3):
    """What the engine receives in the first laps of a race, and the reality of it."""
    state, reality = compare.make_reality(race, SEED, scenario)
    reality = change(reality)
    model, calls = rollout.Model(race.config, race.laps, car, tables), []

    def engine(state, car, model, time_limit, seed):
        calls.append((state, car, model(seed, np.arange(50)), time_limit, seed))
        if len(calls) == laps:
            raise StopIteration
        return rollout.follow_base(state, car, model, time_limit, seed)

    with pytest.raises(StopIteration):
        compare.play(
            state, car, reality, engine, model, FAR, compare.seed_of_engine(SEED, scenario)
        )
    return calls, reality


# X4


def test_x4_the_engine_and_the_reality_never_share_a_seed(race, tables):
    seeds = {compare.seed_of_engine(s, n) for s in (0, 1, SEED, 2**32 - 2) for n in range(50)}
    assert len(seeds) == 200 and min(seeds) >= 2**32  # those of a reality are below
    assert 0 < rng.uniform(max(seeds), 0, 0, 1, rng.PACE) < 1  # the largest one can be used
    for wrong in (-1, 2**32 - 1):
        with pytest.raises(ValueError, match="seed"):
            compare.seed_of_engine(wrong, 0)
    state, reality = compare.make_reality(race, SEED, 0)
    model = rollout.Model(race.config, race.laps, CAR, tables)
    with pytest.raises(ValueError, match="future"):
        compare.play(state, CAR, reality, rollout.follow_base, model, FAR, SEED)


def test_x4_no_random_number_of_the_race_is_one_of_the_engine(race, tables, monkeypatch):
    """The keys that each one asks for, from the seed on. The engine is the reference core here: the
    compiled one cannot be watched, and N1 says that both draw the same."""
    used, playing, uniform = {"reality": set(), "engine": set()}, ["reality"], rng.uniform

    def watched(seed, scenario, car, lap, use, rival=0):
        used[playing[0]].add((int(seed), int(scenario), int(car), int(lap), int(use), int(rival)))
        return uniform(seed, scenario, car, lap, use, rival)

    for module in (core, monte_carlo, rng):  # `calibration` uses that of `rng`
        monkeypatch.setattr(module, "uniform", watched)
    model = rollout.Model(race.config, race.laps, CAR, tables)

    def engine(state, car, model, time_limit, seed):
        playing[0] = "engine"
        parameters, policy = model(seed, np.arange(2))
        core.simulate(state, policy, parameters, seed, np.arange(2))
        told = rollout.follow_base(state, car, model, time_limit, seed)
        playing[0] = "reality"
        return told

    state, reality = compare.make_reality(race, SEED, 0)
    state.t = race.laps - 2
    compare.play(state, CAR, reality, engine, model, FAR, compare.seed_of_engine(SEED, 0))
    uses = {name: {key[4] for key in keys} for name, keys in used.items()}
    every = {rng.TRACK, rng.PACE, rng.PIT_STOP, rng.RETIREMENT, rng.OVERTAKING, rng.PARAMETERS}
    assert uses["reality"] == uses["engine"] == every
    assert not used["reality"] & used["engine"]


def test_x4_the_engine_does_not_know_the_tables_of_the_rivals_nor_the_parameters(race, tables):
    """With other tables for the rivals and other parameters in the race, the engine receives exactly
    the same on the first lap, and it draws the same: nothing tells it which ones are real."""

    def others(reality):
        parameters = calibration.race_parameters(race.config, race.laps, SEED + 1, [9])
        plan = (reality.policy.plan + 1) % policies.RIVAL_TABLES
        return replace(reality, parameters=parameters, policy=replace(reality.policy, plan=plan))

    (first, reality), (second, changed) = asked(race, tables), asked(race, tables, change=others)
    assert (reality.policy.plan != changed.policy.plan).all()
    assert (reality.parameters.base != changed.parameters.base).all()
    (state, car, (p, policy), *rest), (state2, car2, (p2, policy2), *rest2) = first[0], second[0]
    assert (car, rest) == (car2, rest2)
    for field in fields(state):
        np.testing.assert_array_equal(getattr(state, field.name), getattr(state2, field.name))
    np.testing.assert_array_equal(p.base, p2.base)
    np.testing.assert_array_equal(policy.plan, policy2.plan)
    # What it believes is not what is real, in any of its scenarios.
    rivals = np.delete(np.arange(len(race.places)), CAR)
    assert not (p.base == reality.parameters.base).any()
    assert not (policy.plan[:, rivals] == reality.policy.plan[:, rivals]).all(axis=1).any()
    # Its tables are not the real ones either: they are draws of its own.
    real = {table.tobytes() for table in race.tables}
    assert not real & {table.tobytes() for table in tables}


def test_x4_the_engine_does_not_see_the_noise_of_the_cars(race, tables):
    calls, _ = asked(race, tables)
    assert all((state.r == 0).all() for state, *_ in calls)
    state, _ = compare.make_reality(race, SEED, 0)
    state.r[:] = 1.0
    assert (compare.what_is_seen(state).r == 0).all() and (state.r == 1).all()


# Races


def test_the_engine_decides_every_lap_and_only_for_its_car(race, tables):
    """The race is the one of `one_race`, except for what our car does."""
    state, reality = compare.make_reality(race, SEED, 3)
    model = rollout.Model(race.config, race.laps, CAR, tables)

    def engine(state, car, model, time_limit, seed):
        told = rollout.follow_base(state, car, model, time_limit, seed)
        action = {10: PIT_HARD, 30: PIT_SOFT}.get(state.t, CONTINUE)
        return replace(told, action=action)

    result, laps = compare.play(state, CAR, reality, engine, model, FAR, 1 << 40)
    assert laps["lap"].tolist() == list(range(2, race.laps + 1))
    assert laps.set_index("lap")["compound"].loc[[10, 11, 30, 31]].tolist() == [1, 2, 2, 0]
    assert laps.set_index("lap")["age"].loc[[11, 31]].tolist() == [1, 1]
    now = state
    while now.t <= race.laps:
        assert positions(now.H, now.alive)[0, CAR] == laps["position"].iloc[now.t - 2]
        assert now.z[0] == laps["track"].iloc[now.t - 2]
        actions = np.array(reality.policy(now))
        actions[0, CAR] = {10: PIT_HARD, 30: PIT_SOFT}.get(now.t, CONTINUE)
        now = advance_lap(now, actions, reality.parameters, SEED, [3])
    np.testing.assert_array_equal(result.H, now.H)
    assert result.position[0, CAR] == positions(now.H, now.alive)[0, CAR]


def test_a_retired_car_stops_deciding_and_the_race_goes_on(race, tables):
    state, reality = compare.make_reality(race, SEED, 3)
    state.alive[0, CAR] = 0
    model = rollout.Model(race.config, race.laps, CAR, tables)
    result, laps = compare.play(state, CAR, reality, rollout.follow_base, model, FAR, 1 << 40)
    assert len(laps) == 0 and not result.finished[0, CAR]
    assert result.H[0].max() > 5000


def test_the_starts_go_through_the_race_and_the_cars(race):
    starts = compare.make_starts(race, SEED, 10)
    assert [s.state.t for s in starts] == [2, 19, 36, 53, 2, 19, 36, 53, 2, 19]
    assert [s.car for s in starts] == [0] * 4 + [1] * 4 + [2] * 2
    scenarios = [s.scenario for s in starts]
    assert len(set(scenarios)) == 10 and scenarios == sorted(scenarios)
    assert all(s.state.alive[0, s.car] and s.state.H.shape[0] == 1 for s in starts)
    # Until then our car follows the base, with M0 from the first lap.
    start = starts[3]
    state, reality = compare.make_reality(race, SEED, start.scenario)
    base = rollout.base_table(race.config, race.laps)
    while state.t < 53:
        actions = np.array(reality.policy(state))
        actions[0, 0] = rollout.ActionTable(base[None])(state)[0, 0]
        state = advance_lap(state, actions, reality.parameters, SEED, [start.scenario])
    np.testing.assert_array_equal(state.H, start.state.H)


def test_compare_plays_the_same_race_with_every_engine(race, monkeypatch):
    """With an engine that is the base with another name, there is no difference at all."""
    monkeypatch.setitem(rollout.ENGINES, "same", rollout.follow_base)
    monkeypatch.setattr(rollout, "MOST", rollout.FIRST)
    starts = compare.make_starts(race, SEED, 5)
    races = compare.compare(race, starts, "calibrated", ["M0", "same"], SEED, FAR)
    assert len(races) == 10 and (races["left_base"] == 0).all()
    found = compare.advantages(races)
    assert (found["difference"] == 0).all() and found["races"].iloc[0] == 5


@pytest.mark.parametrize("kind", compare.REALITIES)
def test_compare_changes_the_race_and_never_what_the_engine_believes(
    race, tables, monkeypatch, kind
):
    """The last three laps of two races, with an engine that writes down what it receives."""
    received, played, play = [], [], compare.play

    def engine(state, car, model, time_limit, seed):
        received.append((car, model, model(seed, np.arange(50)), time_limit, seed))
        return rollout.follow_base(state, car, model, time_limit, seed)

    def watched(state, car, reality, *rest):
        result, laps = play(state, car, reality, *rest)
        played.append((car, reality, result))
        return result, laps

    monkeypatch.setitem(rollout.ENGINES, "watched", engine)
    monkeypatch.setattr(compare, "play", watched)
    monkeypatch.setattr(rollout, "MOST", rollout.FIRST)
    starts = []
    for scenario, car in ((3, CAR), (8, 11)):
        state, _ = compare.make_reality(race, SEED, scenario)
        state.t = race.laps - 2
        starts.append(compare.Start(scenario, car, state))
    races = compare.compare(race, starts, kind, ["M0", "watched"], SEED, FAR)

    # The race: that of the start, in the reality asked for, and the same for both engines.
    config = compare.wider_errors(race.config) if kind == "wider_errors" else race.config
    assert races["scenario"].tolist() == [3, 3, 8, 8]
    assert races["engine"].tolist() == ["M0", "watched"] * 2
    for row, (car, reality, result) in zip(races.itertuples(), played, strict=True):
        expected = calibration.race_parameters(config, race.laps, SEED, [row.scenario])
        if kind == "easy_traffic":
            expected = compare.easy_traffic(expected, config)
        assert_same(reality.parameters, expected)
        assert (reality.seed, reality.scenario) == (SEED, row.scenario)
        assert reality.policy.actions is race.tables
        # The value is that of our car.
        assert car == row.car == {3: CAR, 8: 11}[row.scenario]
        assert row.position == result.position[0, car]
        assert row.value == rollout.race_value(result, car)[0]

    # The engine: the calibrated file, its own tables, and its own seed, in every reality.
    assert [car for car, *_ in received] == [CAR] * 3 + [11] * 3
    for n, (car, model, (believed, policy), time_limit, seed) in enumerate(received):
        assert seed == compare.seed_of_engine(SEED, starts[n // 3].scenario)
        expected = calibration.race_parameters(race.config, race.laps, seed, np.arange(50))
        assert_same(believed, expected)
        assert (model.car, time_limit) == (car, FAR)
        np.testing.assert_array_equal(policy.actions, tables)


def assert_same(parameters, expected):
    for field in fields(expected):
        found, wanted = getattr(parameters, field.name), getattr(expected, field.name)
        np.testing.assert_array_equal(found, wanted, err_msg=field.name)


def test_advantages_are_of_the_same_race():
    races = pd.DataFrame(
        {
            "first_lap": [2, 2, 2, 2, 9, 9, 9, 9],
            "scenario": [0, 0, 1, 1, 2, 2, 3, 3],
            "engine": ["M0", "M2"] * 4,
            "value": [10.0, 11.0, 5.0, 5.0, 1.0, 0.0, 2.0, 6.0],
        }
    )
    all_races, first, second = compare.advantages(races).to_dict("records")
    d = np.array([1.0, 0.0, -1.0, 4.0])
    low, high = stats.t.interval(0.95, 3, d.mean(), stats.sem(d))
    assert (all_races["difference"], all_races["races"]) == (1.0, 4)
    assert (all_races["low"], all_races["high"]) == pytest.approx((low, high))
    assert (all_races["better"], all_races["worse"]) == (2, 1)
    assert (first["difference"], second["difference"]) == (0.5, 1.5)


# Realities


def test_the_other_realities_change_only_what_they_say():
    config, scenarios = files.load_config("2026_spielberg"), np.arange(4000)
    wide = compare.wider_errors(config)
    p, w = (calibration.race_parameters(c, 71, SEED, scenarios) for c in (config, wide))
    easy = compare.easy_traffic(p, config)
    assert config == files.load_config("2026_spielberg")  # not touched
    assert (easy.traffic_loss == 0).all() and p.traffic_loss.mean() > 0
    lower = 2 * config["overtaking"]["midpoint"]["error"]
    np.testing.assert_allclose(easy.overtake_midpoint, p.overtake_midpoint - lower)
    changed = {"traffic_loss", "overtake_midpoint"}
    for field in fields(p):
        if field.name not in changed:
            assert getattr(easy, field.name) is getattr(p, field.name)
    np.testing.assert_allclose(w.noise_deviation, 1.28 * p.noise_deviation)
    for name in ("base", "fuel", "wear", "typical_loss", "overtake_midpoint"):
        usual, wider = getattr(p, name), getattr(w, name)
        np.testing.assert_allclose(wider.std(axis=0), 1.28 * usual.std(axis=0), rtol=1e-6)
        np.testing.assert_allclose(wider.mean(axis=0), usual.mean(axis=0), rtol=0.01)


def test_a_race_starts_the_same_in_every_reality(race):
    state, usual = compare.make_reality(race, SEED, 2)
    for kind in ("easy_traffic", "wider_errors"):
        other, reality = compare.make_reality(race, SEED, 2, kind)
        np.testing.assert_array_equal(other.H, state.H)
        np.testing.assert_array_equal(reality.policy.plan, usual.policy.plan)
        assert reality.policy.actions is race.tables
        assert (reality.parameters.overtake_midpoint != usual.parameters.overtake_midpoint).all()


# X3


def test_x3_compares_the_same_scenarios_and_different_ones(monkeypatch):
    """Continuing is worth x and action a, (1 + a) x, where x is 0 and 1 in turns. In the same block
    the difference is a x; with x of the next one, 1 - x, it is (2 + a) x - 1."""
    calls = []

    def block_means(state, car, actions, model, seed, objective, first):
        calls.append((state, car, model, seed, first))
        x = np.arange(first, first + rollout.FIRST) % 2
        return np.array([(1 + a) * x for a in actions], float)

    monkeypatch.setattr(rollout, "block_means", block_means)
    state = State(np.zeros((1, 20)), *[None] * 6, t=19)
    found = compare.variance_ratios([compare.Start(6, CAR, state)], lambda car: f"of {car}", SEED)
    seed = compare.seed_of_engine(SEED, 6)
    assert calls == [(state, CAR, f"of {CAR}", seed, first) for first in (0, 20)]
    variance = np.var(np.arange(rollout.MOST) % 2, ddof=1)
    assert found["action"].tolist() == [1, 2, 3]
    np.testing.assert_allclose(found["same"], np.array([1, 4, 9]) * variance)
    np.testing.assert_allclose(found["independent"], np.array([9, 16, 25]) * variance)


# X8


def test_x8_a_model_that_is_sure_of_one_draw(race, tables):
    model = rollout.Model(race.config, race.laps, CAR, tables)
    sure = compare.one_draw(model, race.config, race.laps, SEED, 7)
    p, policy = sure(1 << 40, np.arange(30))
    expected = calibration.race_parameters(race.config, race.laps, SEED, [7])
    np.testing.assert_array_equal(p.wear, expected.wear)
    np.testing.assert_array_equal(policy.plan, model(1 << 40, np.arange(30))[1].plan)
    state, _ = compare.make_reality(race, SEED, 0)
    assert state.z[0] == GREEN
    told = rollout.two_stages(state, CAR, sure, 0.0, 1 << 40)
    assert np.isfinite(told.values).all()


def test_x8_counts_apart_the_stop_and_the_compound(race, tables, monkeypatch):
    actions = iter([CONTINUE, CONTINUE, PIT_HARD, PIT_HARD, PIT_HARD, PIT_SOFT])

    def engine(state, car, model, time_limit, seed):
        told = rollout.follow_base(state, car, model, time_limit, seed)
        return replace(told, action=next(actions))

    monkeypatch.setattr(rollout, "two_stages", engine)
    starts = compare.make_starts(race, SEED, 2)

    def model_of(car):
        return rollout.Model(race.config, race.laps, car, tables)

    found = compare.calibration_changes(race, starts, model_of, SEED, FAR, draws=2)
    assert found["other_stop"].tolist() == [False, True, False, False]
    assert found["other_compound"].tolist() == [False, False, False, True]

"""Engines M0, M1, and M2: X1 to X3, and what a recommendation holds."""

import math
from dataclasses import replace

import numpy as np
import pytest
from test_race import parameters, start

from pitwall import policies
from pitwall.core import advance_lap
from pitwall.core_numba import ActionTable
from pitwall.engines import rollout
from pitwall.io import files
from pitwall.state import (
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
    Result,
)

SEED = 21
FAR = 1e9  # s: no limit of time


def least_time(result, car):
    return -result.H[:, car]


def exactly(p, table):
    """A model that is right about everything, where every car follows the same `table`."""
    return lambda seed, scenarios: (p, ActionTable(table[None]))


def alone(compound=MEDIUM, age=0, lap=1):
    state = start([0.0], age)
    state.c[:], state.t = compound, lap
    return state


def flat(action, laps, ages=30):
    """A table that says the same in every state."""
    return np.full((laps + 1, 3, ages, 2, 3, 1), action, np.int8)


# X1


def test_x1_alone_and_against_the_clock_m1_is_no_worse_than_the_optimal_table():
    """40 races of 10 laps with neutralizations and noise, the table and M1 in the same ones. Margin:
    3 errors of the mean difference, and 0.05 s because with no difference there is no error."""
    changes = np.zeros((3, 3, 3))
    changes[GREEN] = [0.7, 0.2, 0.1]
    changes[VSC] = changes[SAFETY_CAR] = [0.6, 0.2, 0.2]
    p = parameters(
        laps=10,
        status_changes=changes,
        wear=np.array([0.9, 0.6, 0.45]),
        compound_pace=np.array([0.0, 0.5, 1.0]),
        typical_loss=np.array([8.0, 4.0, 3.0]),
        noise_deviation=0.3,
        delay_median=0.5,
    )
    table = policies.single_car_table(p)[0]
    model, differences = exactly(p, table), []
    for scenario in range(40):
        finals = []
        for engine in (rollout.follow_base, rollout.highest_mean):
            state = alone(SOFT)
            while state.t <= p.laps:
                told = engine(state, 0, model, FAR, SEED, least_time)
                state = advance_lap(state, [[told.action]], p, SEED + 1, [scenario])
            assert state.u[0, 0] == 1
            finals.append(state.H[0, 0])
        differences.append(finals[1] - finals[0])
    error = np.std(differences, ddof=1) / math.sqrt(len(differences))
    assert np.mean(differences) < 3 * error + 0.05


def test_x1_with_a_bad_base_m1_finds_the_better_action():
    """One lap to go on tyres of 12 laps: stopping costs 1 s and new tyres give back 6."""
    p = parameters(laps=5, wear=np.full(3, 0.5), typical_loss=np.full(3, 1.0))
    state = alone(MEDIUM, age=12, lap=5)
    state.u[:] = 1
    told = rollout.highest_mean(state, 0, exactly(p, flat(CONTINUE, 5)), FAR, SEED, least_time)
    assert told.base == CONTINUE and told.action != CONTINUE
    assert told.advantage == pytest.approx(5.0)


# X2


def test_x2_with_two_equal_actions_m2_rarely_leaves_the_base():
    """The pace of the mediums and of the hards is drawn for each scenario from the same distribution,
    so both are worth the same on average, and in no scenario. It is the last lap and the car has only
    used softs, so there are no other actions.

    300 decisions. Margin: the frequency set, plus 3 errors of a proportion.
    """
    laps = 3

    def model(seed, scenarios):
        random = np.random.default_rng([seed, int(scenarios[0])])
        pace = np.zeros((len(scenarios), 3))
        pace[:, [MEDIUM, HARD]] = random.normal(0, 6, (len(scenarios), 2))
        p = parameters(laps=laps, compound_pace=pace, wear=np.array([50.0, 0, 0]))
        return p, ActionTable(flat(PIT_MEDIUM, laps)[None])

    state, left, largest = alone(SOFT, lap=laps), 0, 0.0
    for seed in range(300):
        told = rollout.two_stages(state, 0, model, FAR, seed, least_time)
        assert told.base == PIT_MEDIUM and told.action in (PIT_MEDIUM, PIT_HARD)
        left += told.action != told.base
        largest = max(largest, abs(told.values[PIT_HARD] - told.values[PIT_MEDIUM]))
    risk = rollout.RISK
    assert left / 300 <= risk + 3 * math.sqrt(risk * (1 - risk) / 300)
    assert largest > rollout.SMALLEST  # the noise was enough to leave it, without the selection


def test_the_selection_keeps_its_frequency_and_finds_a_real_advantage():
    """Block means of four actions, drawn from a normal: the noise is what limits, not `SMALLEST`.
    2,000 decisions, with the margin of X2."""
    random, n, risk = np.random.default_rng(3), rollout.FIRST, rollout.RISK
    left = found = 0
    for _ in range(2000):
        equal = random.normal(0, 2, (4, 3 * n))
        left += rollout.select(equal, 1)[0] != 1
        better = equal + np.array([0, 0, 3.0, 0])[:, None]
        found += rollout.select(better, 1)[0] == 2
    assert 0.01 < left / 2000 <= risk + 3 * math.sqrt(risk * (1 - risk) / 2000)
    assert found / 2000 > 0.95


def test_an_advantage_below_the_minimum_is_never_followed():
    """However sure it is: more scenarios do not reduce the errors of the model."""
    n = rollout.FIRST
    noise = np.random.default_rng(1).normal(0, 1e-4, (2, n))
    for advantage, chosen in ((0.9, 0), (1.1, 1)):
        blocks = noise + np.array([[0.0], [advantage * rollout.SMALLEST]])
        assert rollout.select(blocks, 0)[0] == chosen


def test_the_blocks_needed_grow_with_the_largest_variance_of_a_pair():
    first = np.random.default_rng(2).normal(0, 1, (3, 20))
    pairs = [first[i] - first[j] for i, j in ((0, 1), (0, 2), (1, 2))]
    h = rollout.stats.t.ppf(1 - 0.05 / 2, 19)
    expected = math.ceil(h**2 * max(np.var(d, ddof=1) for d in pairs) / 0.1**2)
    assert rollout.blocks_needed(first) == expected > 20
    assert rollout.blocks_needed(first * 1e-3) == 20  # never fewer than those already simulated


# X3


def test_x3_the_same_scenarios_give_a_smaller_variance():
    """Two tyres in the middle of a race of eight cars with every source of randomness. Margin: with
    100 blocks, the ratio of two equal variances is above 0.7 in 96% of the cases."""
    p = parameters(
        laps=20,
        base=90 + 0.1 * np.arange(8),
        wear=np.array([0.1, 0.09, 0.08]),
        noise_deviation=0.4,
        delay_median=0.8,
        retirement=0.003,
        status_changes=np.array([[[0.94, 0.04, 0.02]], [[0.7, 0.3, 0]], [[0.4, 0, 0.6]]]),
    )
    state = start(0.8 * np.arange(8), age=8)
    state.t, state.u[:] = 11, 1
    model, value = exactly(p, flat(CONTINUE, 20)), rollout.race_value
    medium, hard = np.concatenate(
        [
            rollout.block_means(state, 3, [PIT_MEDIUM, PIT_HARD], model, SEED, value, first)
            for first in range(0, 100, rollout.FIRST)
        ],
        axis=1,
    )
    same, independent = (hard - medium).var(ddof=1), (hard - np.roll(medium, 1)).var(ddof=1)
    assert same < 0.7 * independent


# Engines


def test_each_engine_has_its_name():
    assert rollout.ENGINES == {
        "M0": rollout.follow_base,
        "M1": rollout.highest_mean,
        "M2": rollout.two_stages,
    }


# Recommendation


def test_the_value_of_a_race():
    position = np.array([[1, 2], [10, 1], [11, 12], [22, 21]])
    result = Result(np.pad(position, ((0, 0), (0, 20))), None, None)
    np.testing.assert_allclose(rollout.race_value(result, 0), [25 + 2.1, 1 + 1.2, 0.1 * 11, 0])


def test_an_action_that_breaks_the_rule_of_two_compounds_is_not_considered():
    p = parameters(laps=6)
    model = exactly(p, flat(PIT_HARD, 6))
    last = rollout.highest_mean(alone(MEDIUM, lap=6), 0, model, FAR, SEED)
    assert np.isnan(last.values[[CONTINUE, PIT_MEDIUM]]).all()
    assert np.isfinite(last.values[[PIT_SOFT, PIT_HARD]]).all()
    before = rollout.highest_mean(alone(MEDIUM, lap=5), 0, model, FAR, SEED)
    assert np.isfinite(before.values).all()  # there is still a lap to change
    used = alone(MEDIUM, lap=6)
    used.u[:] = 1
    assert np.isfinite(rollout.highest_mean(used, 0, model, FAR, SEED).values).all()


def test_past_the_oldest_tyre():
    """On a green track, whatever the present status, and also when it is the base that goes past."""
    p = parameters(laps=9, oldest_tyre=np.array([5, 5, 5]))
    stays, state = exactly(p, flat(CONTINUE, 9)), alone(MEDIUM, age=1, lap=5)
    state.u[:] = 1
    told = rollout.follow_base(state, 0, stays, FAR, SEED)
    assert not told.past_oldest  # its last lap is run with an age of 5
    older = replace(state, e=state.e + np.int16(1))
    assert rollout.follow_base(older, 0, stays, FAR, SEED).past_oldest
    assert older.e[0, 0] == 2 and older.c[0, 0] == MEDIUM  # the state is not touched
    stops = exactly(p, flat(PIT_HARD, 9))
    assert not rollout.follow_base(older, 0, stops, FAR, SEED).past_oldest
    only_safety_car = flat(CONTINUE, 9)
    only_safety_car[..., SAFETY_CAR, :] = PIT_HARD
    older.z[:] = SAFETY_CAR
    told = rollout.follow_base(older, 0, exactly(p, only_safety_car), FAR, SEED)
    assert told.action == PIT_HARD and not told.past_oldest  # it stops now, and 5 laps are left


def test_the_time_limit_stops_the_simulation_and_says_so():
    p = parameters(laps=12, base=90 + 0.1 * np.arange(8), noise_deviation=0.5, retirement=0.01)
    state, model = start(0.8 * np.arange(8), age=4), exactly(p, flat(PIT_HARD, 12))
    state.t = 6
    short = rollout.highest_mean(state, 3, model, 0.0, SEED)
    whole = rollout.highest_mean(state, 3, model, FAR, SEED)
    assert short.blocks == rollout.FIRST and not short.enough
    assert whole.blocks == rollout.MOST and whole.enough
    again = rollout.highest_mean(state, 3, model, FAR, SEED)
    np.testing.assert_array_equal(whole.values, again.values)
    assert short.errors[CONTINUE] > whole.errors[CONTINUE] > 0


def test_a_retired_car_has_nothing_to_decide():
    state = start([0.0, 1.0])
    state.alive[0, 1] = 0
    with pytest.raises(ValueError, match="not in the race"):
        rollout.two_stages(state, 1, exactly(parameters(), flat(PIT_HARD, 20)), FAR, SEED)


# What the engine believes


def test_the_model_draws_once_and_our_car_follows_the_table_of_the_mean():
    config, laps, car = files.load_config("2026_hungaroring"), 70, 4
    tables = rollout.believed_tables(config, laps)
    base = rollout.base_table(config, laps)
    np.testing.assert_array_equal(tables[-1], base)
    model = rollout.Model(config, laps, car, tables)
    model.prepare(SEED)
    drawn = dict(model.drawn)
    p, policy = model(SEED, np.arange(rollout.FIRST * rollout.BLOCK))
    assert (policy.plan[:, car] == policies.RIVAL_TABLES).all()
    others = np.delete(policy.plan, car, axis=1)
    assert others.min() == 0 and others.max() == policies.RIVAL_TABLES - 1
    assert p.base[:, 0].std() == pytest.approx(0.275, rel=0.1)  # the error of the file
    assert model.drawn.keys() == drawn.keys()  # nothing new was drawn
    assert p is drawn[0, rollout.FIRST * rollout.BLOCK][0]
    model(SEED + 1, np.arange(1))
    assert len(model.drawn) == 1  # those of the last race are gone

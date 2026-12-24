"""The table of a car alone, and those of the rivals: P1 to P3."""

import itertools
from dataclasses import replace

import numpy as np
import pytest
from test_race import parameters, start

from pitwall import monte_carlo, policies
from pitwall.car import lap_time
from pitwall.core_numba import ActionTable, simulate
from pitwall.io import files
from pitwall.state import ACTION_COMPOUND, CONTINUE, GREEN, HARD, MEDIUM, SAFETY_CAR, SOFT, VSC

SEED = 11
CIRCUITS = {"2026_hungaroring": 70, "2026_spielberg": 71}


def alone(compound=MEDIUM, age=0, status=GREEN, n=1):
    state = start([0.0], age, status, n)
    state.c[:] = compound
    return state


def table_of(p, **options):
    actions, value = policies.single_car_table(p, **options)
    return ActionTable(actions[None, ..., 0]), value


# P1


def totals(p, compound, age, statuses):
    """Total time of every strategy that ends with two compounds and never continues past the oldest
    tyre, unless the car already was, adding up lap by lap."""
    for plan in itertools.product(range(4), repeat=p.laps):
        c, e, used, total, allowed = compound, age, False, 0.0, True
        for t, action in enumerate(plan, start=1):
            if action != CONTINUE:
                used |= ACTION_COMPOUND[action] != c
                c, e = ACTION_COMPOUND[action], 0
                total += p.typical_loss[statuses[t]]
            elif e == p.oldest_tyre[c] + 1:
                allowed = False
                break
            if statuses[t] == GREEN:
                total += lap_time(c, e, t, p.base, p.fuel, p.compound_pace, p.wear)
            else:
                total += p.neutral_lap[statuses[t]]
            e += 1
        if allowed and used:
            yield total


LONG = {"typical_loss": np.array([9.0, 3, 2]), "wear": np.array([0.5, 0.3, 0.2])}
SHORT_LIFE = {"typical_loss": np.array([1.0, 1, 1]), "oldest_tyre": np.array([1, 2, 2])}
CASES = {
    "one stop": ({}, MEDIUM, 0),
    "worn at the start": (LONG | {"wear": np.array([3.0, 2, 1.5])}, SOFT, 6),
    "different compounds": (LONG | {"compound_pace": np.array([0, 0.4, 2.0])}, HARD, 1),
    "the limit of age decides": (SHORT_LIFE, SOFT, 0),
    "already past the limit": (SHORT_LIFE | {"typical_loss": np.full(3, 30.0)}, MEDIUM, 4),
    "about to pass the limit": (SHORT_LIFE, MEDIUM, 3),
}


@pytest.mark.filterwarnings("ignore:tyres older")
@pytest.mark.parametrize("name", CASES)
def test_p1_the_table_is_the_best_strategy_of_a_short_race(name):
    """Also with a VSC and a safety car on known laps, which are not random either."""
    changes, compound, age = CASES[name]
    sure = np.zeros((3, 5, 3))
    sure[GREEN, :3, GREEN] = sure[GREEN, 3:, VSC] = 1  # green on laps 1 to 3
    sure[VSC, :, SAFETY_CAR] = sure[SAFETY_CAR, :, GREEN] = 1
    for track_changes, statuses in ((None, [0] * 8), (sure, [0, 0, 0, 0, 1, 2, 0, 0])):
        p = parameters(laps=7, fuel=0.05, status_changes=track_changes, **changes)
        best = min(totals(p, compound, age, statuses))
        policy, value = table_of(p)
        H = simulate(alone(compound, age), policy, p, SEED, [0]).H[0, 0]
        assert H == pytest.approx(best, abs=1e-9)
        assert -value[1, compound, age, 0, GREEN, 0] == pytest.approx(best, abs=1e-9)


# P2


def single_car(name):
    p = policies.mean_parameters(files.load_config(name), CIRCUITS[name])
    return replace(p, base=p.base[:, :1], noise_deviation=p.noise_deviation[:1], retirement=0.0)


@pytest.mark.parametrize("name", CIRCUITS)
def test_p2_the_mean_of_the_simulations_is_the_value(name):
    """Margin: 4 errors of the mean of 100,000 races, about 1.6 s."""
    p, n = single_car(name), 100_000
    policy, value = table_of(p)
    H = simulate(alone(SOFT, n=n), policy, p, SEED, np.arange(n)).H[:, 0]
    error = H.std() / np.sqrt(n)
    assert error < 0.5
    assert abs(H.mean() + value[1, SOFT, 0, 0, GREEN, 0]) < 4 * error


@pytest.mark.parametrize("kind", monte_carlo.KNOWS)
def test_p5_a_car_alone_gains_what_the_tables_say(kind):
    """The same races with and without knowing the status of the lap about to run. Margin: 4 errors of
    the mean of the paired differences."""
    p, n, at_once = single_car("2026_hungaroring"), 3_000, 300
    groups = np.array(monte_carlo.KNOWS[kind])
    late, before = table_of(p)
    told, after = policies.single_car_table(p, knows=groups)
    gains = []
    each = replace(p, status_changes=np.repeat(p.status_changes, at_once, axis=0))
    for scenarios in np.split(np.arange(n), n // at_once):
        state = alone(n=at_once)
        status = monte_carlo.track_statuses(state, each, SEED, scenarios)
        tables = monte_carlo.known_tables(told, groups[status])
        knows = ActionTable(tables, np.arange(at_once)[:, None])
        times = [simulate(state, policy, p, SEED, scenarios).H[:, 0] for policy in (late, knows)]
        gains.append(times[0] - times[1])
    gains = np.concatenate(gains)
    start_cell = (1, MEDIUM, 0, 0, GREEN, 0)
    expected = after[start_cell] - before[start_cell]
    assert expected > 0
    assert abs(gains.mean() - expected) < 4 * gains.std() / np.sqrt(n)


# P3


def always(table, laps, final, broken=None):
    """Whether following the table leads to `final`, (compound, age, u), from each state and with any
    track status at all. `broken` marks the states and actions that are not allowed."""
    ages, spans = table.shape[2], table.shape[5]
    good = np.broadcast_to(final[..., None, None], table.shape[1:])
    c, e, u, z, z_age = np.indices(table.shape[1:])
    for t in range(laps, 0, -1):
        fits = ACTION_COMPOUND[table[t]]
        stops = fits >= 0
        new, age = np.where(stops, fits, c), np.where(stops, 0, e)
        used = np.where(new != c, 1, u)
        after = [
            good[new, np.minimum(age + 1, ages - 1), used, s, np.where(s == z, np.minimum(z_age + 1, spans - 1), 1)]
            for s in range(3)
        ]
        good = np.logical_and.reduce(after)
        if broken is not None:
            good = good & ~(broken[..., None, None] & ~stops)
    return good


@pytest.mark.parametrize("name", CIRCUITS)
def test_p3_every_table_uses_two_compounds_and_respects_the_oldest_tyre(name):
    config, laps = files.load_config(name), CIRCUITS[name]
    mean = policies.mean_parameters(config, laps)
    tables = [policies.single_car_table(mean)[0], policies.single_car_table(mean, knows=(0, 1, 2))[0]]
    tables = [t[..., g] for t in tables for g in range(t.shape[-1])]
    tables += list(policies.rival_tables(config, laps))
    shape = tables[0].shape[1:4]
    two = np.broadcast_to(np.arange(2) == 1, shape)
    past = np.zeros(shape, bool)
    past[np.arange(3), mean.oldest_tyre + 1] = True
    for table in tables:
        assert always(table, laps, two).all()
        assert always(table, laps, np.ones(shape, bool), past).all()


# Rivals


def test_the_tables_of_the_rivals_are_different_draws():
    config, laps = files.load_config("2026_hungaroring"), 70
    tables = policies.rival_tables(config, laps)
    assert len({table.tobytes() for table in tables}) == policies.RIVAL_TABLES
    np.testing.assert_array_equal(tables, policies.rival_tables(config, laps))  # always the same
    # Without errors in the file, there is nothing to draw: all of them are the mean table.
    mean = policies.single_car_table(policies.mean_parameters(config, laps))[0][..., 0]
    exact = policies.rival_tables(policies._without_errors(config), laps)
    assert (exact == mean).all()


def test_the_mean_parameters_are_the_values_of_the_file():
    config = files.load_config("2026_spielberg")
    p = policies.mean_parameters(config, 71)
    lap = config["lap_time"]
    assert p.fuel[0, 0] == lap["fuel"]["value"] and p.wear[0, HARD] == lap["wear"]["HARD"]["value"]
    assert p.typical_loss[0, SAFETY_CAR] == config["pit_stop"]["typical_loss"]["safety_car"]["value"]
    assert p.overtake_spread[0] == pytest.approx(config["overtaking"]["spread"]["value"])
    assert config == files.load_config("2026_spielberg")  # the original is not touched


def test_a_larger_pit_loss_gives_fewer_stops():
    stops = []
    for loss in (5.0, 20.0, 60.0):
        p = parameters(laps=50, wear=np.full(3, 0.1), typical_loss=np.full(3, loss))
        marks = np.zeros((1, 1, 51), np.int8)
        simulate(alone(), table_of(p)[0], p, SEED, [0], stops=marks)
        stops.append(marks.sum())
    assert stops[0] > stops[1] > stops[2] == 1


def test_an_unknown_pit_loss_is_an_error():
    with pytest.raises(ValueError, match="pit loss"):
        policies.single_car_table(parameters(typical_loss=np.array([20, 12, np.nan])))

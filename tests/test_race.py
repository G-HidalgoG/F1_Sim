"""A race with rivals: R1 to R7, and E1 to E4 with every random draw of the core."""

import io
import itertools
from dataclasses import asdict, replace

import numpy as np
import pandas as pd
import pytest

from pitwall import calibration, track
from pitwall.core import advance_lap, simulate
from pitwall.io import files
from pitwall.rng import OVERTAKING, RETIREMENT, uniform
from pitwall.state import (
    CONTINUE,
    GREEN,
    MEDIUM,
    PIT_HARD,
    PIT_MEDIUM,
    SAFETY_CAR,
    VSC,
    Parameters,
    State,
    repeat_state,
)

SEED = 7
CIRCUITS = ("2026_hungaroring", "2026_spielberg")
SEPARATION = 0.5
STAYS = np.broadcast_to(np.eye(3)[:, None], (3, 2, 3))


def start(H, age=0, status=GREEN, n=1):
    """Cars on mediums of the same age at the times `H`."""
    H = np.array(H, dtype=float)[None]
    ones = np.ones(H.shape, dtype=np.int8)
    state = State(
        H=H,
        c=ones * np.int8(MEDIUM),
        e=np.full(H.shape, age, dtype=np.int16),
        u=ones * np.int8(0),
        alive=ones,
        z=np.array([status], dtype=np.int8),
        z_age=np.zeros(1, dtype=np.int16),
        t=1,
    )
    return repeat_state(state, n)


def parameters(**changes):
    """Invented values, with equal cars and without noise or retirements."""
    values = {
        "laps": 20,
        "base": 90.0,
        "fuel": 0.0,
        "compound_pace": np.zeros(3),
        "wear": np.full(3, 0.08),
        "noise_persistence": 0.5,
        "noise_deviation": 0.0,
        "typical_loss": np.array([20.0, 12.0, 11.0]),
        "delay_median": 0.0,
        "delay_spread": 0.3,
        "oldest_tyre": np.full(3, 100),
        "traffic_loss": 0.4,
        "traffic_reach": 2.5,
        "separation": SEPARATION,
        "overtake_midpoint": 0.8,
        "overtake_spread": 0.3,
        "status_changes": STAYS,
        "neutral_lap": np.array([90.0, 120.0, 135.0]),
        "safety_car_gap": 1.0,
        "safety_car_kept": 0.3,
    }
    return Parameters(**(values | changes))


def everything(**changes):
    """Every source of randomness at the same time, often enough to appear in 20 laps."""
    rates = {
        "green_to_vsc": 0.1,
        "green_to_safety_car": {"first_lap": 0.2, "later": 0.1},
        "vsc_to_green": {"after_1_lap": 0.6, "later": 0.9},
        "vsc_to_safety_car": 0.1,
        "safety_car_to_green": {f"after_{i}_laps": 0.3 for i in (1, 2, 3)} | {"later": 0.6},
    }
    values = {
        "noise_deviation": 0.5,
        "delay_median": 0.9,
        "status_changes": calibration.status_changes(rates),
        "retirement": 0.01,
    }
    return parameters(**(values | changes))


def stay_out(state):
    return np.full(state.H.shape, CONTINUE)


def stops_at(laps, action=PIT_HARD):
    """Each car stops on its lap; 0 is never."""

    def policy(state):
        stops = np.broadcast_to(np.asarray(laps) == state.t, state.H.shape)
        return np.where(stops, action, CONTINUE)

    return policy


def run_laps(state, policy, p, scenarios):
    """State after each lap, with the starting one first."""
    states = [state]
    while states[-1].t <= p.laps:
        last = states[-1]
        states.append(advance_lap(last, policy(last), p, SEED, scenarios))
    return states


def assert_same(a, b):
    for name, value in asdict(a).items():
        np.testing.assert_array_equal(value, getattr(b, name), err_msg=name)


# One lap by hand


def test_a_car_held_up_ends_behind_at_the_separation():
    """The car behind is 2 s faster, but it can only pass with the draw of that rival, car 1."""
    p = parameters(wear=np.zeros(3), traffic_loss=0.0, base=np.array([88.0, 90.0]))
    n = 400
    after = advance_lap(start([1, 0], n=n), stay_out(start([1, 0], n=n)), p, SEED, np.arange(n))
    draws = np.array([uniform(SEED, i, 0, 1, OVERTAKING, 1) for i in range(n)])
    passes = draws < track.overtake_probability(1.0, 0.8, 0.3)
    assert 0 < passes.sum() < n
    np.testing.assert_allclose(after.H[passes], np.broadcast_to([89.0, 90.0], (passes.sum(), 2)))
    np.testing.assert_allclose(after.H[~passes], np.broadcast_to([90.5, 90], ((~passes).sum(), 2)))


def test_traffic_counts_the_nearest_car_that_does_not_stop():
    p = parameters(wear=np.zeros(3))
    after = advance_lap(start([0, 1, 2]), np.array([[CONTINUE, PIT_HARD, CONTINUE]]), p, SEED, [0])
    # The last car sees the first one at 2 s, and the one that stops has only its loss.
    np.testing.assert_allclose(after.H, [[90, 111, 92 + 0.4 * (1 - 2 / 2.5) ** 2]])


def test_a_car_does_not_pass_for_free_the_one_that_was_just_passed():
    """Car 1 always passes car 0. Car 2 is right behind car 1 and also faster than car 0, but it
    never passes on its own: it must stay behind car 0."""
    p = parameters(wear=np.zeros(3), traffic_loss=0.0, base=np.array([92.0, 88.0, 89.0]))
    # The margins over car 0 are 3.6 and 2.2 s, so nearly only the first one is enough.
    p = replace(p, overtake_midpoint=2.9, overtake_spread=0.02)
    after = advance_lap(start([0, 0.4, 0.8]), stay_out(start([0, 0, 0])), p, SEED, [0])
    np.testing.assert_allclose(after.H, [[92, 88.4, 92.5]])


def test_a_pass_counts_when_both_cars_are_held_by_a_third_one():
    """Car 1 is held by car 0 at 90.5. Car 2 meets it first, passes it with a margin of 0.4 s, and is
    held by car 0 too. Margins over 0.3 s pass, and the others do not."""
    p = parameters(wear=np.zeros(3), traffic_loss=0.0, base=np.array([90.0, 89.2, 88.9]))
    p = replace(p, overtake_midpoint=0.3, overtake_spread=0.001)
    after = advance_lap(start([0, 0.6, 1.2]), stay_out(start([0, 0, 0])), p, SEED, [0])
    np.testing.assert_allclose(after.H, [[90, 91, 90.5]])


def test_a_car_that_stops_is_not_in_the_way():
    """The second car is much faster and never passes on its own."""
    p = parameters(base=np.array([90.0, 85.0]), wear=np.zeros(3), overtake_midpoint=np.inf)
    after = advance_lap(start([0, 0.6]), np.array([[PIT_HARD, CONTINUE]]), p, SEED, [0])
    np.testing.assert_allclose(after.H, [[110, 85.6]])


def test_nobody_passes_under_a_neutralization():
    """All the lap times are equal then, so a negative pit loss makes the second car arrive first. With
    a pass that always succeeds, it only stays behind if passing is not allowed."""
    p = parameters(typical_loss=np.full(3, -5.0), overtake_midpoint=-np.inf)
    for status, last in ((GREEN, 86.0), (VSC, 120.5), (SAFETY_CAR, 135.5)):
        grid = start([0, 1], status=status)
        after = advance_lap(grid, np.array([[CONTINUE, PIT_HARD]]), p, SEED, [0])
        assert after.H[0, 1] == pytest.approx(last)


@pytest.mark.parametrize(
    ("before", "new", "expected"), [(GREEN, SAFETY_CAR, [135, 135.5]), (SAFETY_CAR, GREEN, [90, 86])]
)
def test_a_lap_has_the_status_it_changes_to(before, new, expected):
    """Its times, its pit loss, and whether cars can pass. The second car stops with a negative loss
    in the new status only, so it arrives first; passing always succeeds if it is allowed."""
    changes = np.broadcast_to(np.eye(3)[new], (3, 2, 3))
    loss = np.where(np.arange(3) == new, -5.0, 20.0)
    p = parameters(typical_loss=loss, overtake_midpoint=-np.inf, status_changes=changes)
    actions = np.array([[CONTINUE, PIT_HARD]])
    after = advance_lap(start([0, 1], status=before), actions, p, SEED, [0])
    assert after.z[0] == new
    np.testing.assert_allclose(after.H, [expected])


def test_a_car_far_behind_catches_the_safety_car_with_green_laps():
    """It regains 45 s per lap, the difference between both lap times, and not all of it at once."""
    p = parameters(laps=8)
    states = run_laps(start([0, 5, 200], status=SAFETY_CAR), stay_out, p, [0])
    H = np.array([state.H[0] for state in states])
    assert np.diff(H, axis=0).min() == pytest.approx(90)
    np.testing.assert_allclose(H[1:4, 2] - H[1:4, 0], [155, 110, 65])
    assert (np.diff(H, axis=1) > 0).all() and H[-1, 2] - H[-1, 0] < 5


def test_the_age_of_the_status_starts_again_when_it_changes():
    """The track changes on every lap that starts with one lap of age, and stays with two."""
    changes = np.tile(np.eye(3)[:, None], (1, 3, 1))
    changes[GREEN, 1], changes[VSC, 1] = np.eye(3)[VSC], np.eye(3)[GREEN]
    states = run_laps(start([0, 5]), stay_out, parameters(laps=4, status_changes=changes), [0])
    assert [int(state.z[0]) for state in states] == [GREEN, GREEN, VSC, GREEN, VSC]
    assert [int(state.z_age[0]) for state in states] == [0, 1, 1, 1, 1]


def test_a_stop_without_a_known_loss_is_an_error():
    p = parameters(typical_loss=np.array([20, 12, np.nan]))
    state = start([0, 5], status=SAFETY_CAR)
    with pytest.raises(ValueError, match="no pit loss"):
        advance_lap(state, np.array([[CONTINUE, PIT_HARD]]), p, SEED, [0])


def test_a_retired_car_is_not_in_the_way_and_does_not_come_back():
    p = parameters(retirement=1.0)
    state = advance_lap(start([0, 1]), stay_out(start([0, 1])), p, SEED, [0])
    assert not state.alive.any()
    # It completes the lap on which it retires.
    np.testing.assert_allclose(state.H, [[90, 91 + 0.4 * (1 - 1 / 2.5) ** 2]])
    again = advance_lap(state, stay_out(state), p, SEED, [0])
    np.testing.assert_array_equal(again.H, state.H)
    # A faster car goes through where a retired one stopped.
    state = start([0, 0.6])
    state.alive[0, 0] = 0
    p = parameters(base=np.array([90.0, 85.0]), overtake_midpoint=np.inf)
    assert advance_lap(state, stay_out(state), p, SEED, [0]).H[0, 1] == pytest.approx(85.6)


def test_retirements_follow_their_own_draw():
    n = 400
    grid = start([0, 5], n=n)
    after = advance_lap(grid, stay_out(grid), parameters(retirement=0.3), SEED, np.arange(n))
    draws = np.array([[uniform(SEED, k, i, 1, RETIREMENT) for i in range(2)] for k in range(n)])
    np.testing.assert_array_equal(after.alive == 0, draws < 0.3)


# R1 to R7


def test_r1_a_larger_pit_loss_worsens_the_position():
    """Only car 2 stops, so the loss is only its own. The draws are the same, so the differences are
    paired: 4 errors of their mean."""
    n = 300
    grid = start(0.8 * np.arange(8), age=10)
    positions = []
    for loss in (0.0, 5.0, 20.0):
        p = everything(typical_loss=np.full(3, loss), retirement=0.0)
        policy = stops_at([0, 0, 8, 0, 0, 0, 0, 0], PIT_MEDIUM)
        positions.append(simulate(grid, policy, p, SEED, np.arange(n)).position[:, 2])
    for less, more in itertools.pairwise(positions):
        worse = more.astype(float) - less
        assert worse.mean() > 4 * worse.std() / np.sqrt(n) > 0


def test_r2_only_cars_within_reach_lose_time():
    grid = start([0, 1.0, 3.6, 10])
    p = parameters(wear=np.zeros(3))
    loss = (advance_lap(grid, stay_out(grid), p, SEED, [0]).H - grid.H - 90)[0]
    np.testing.assert_allclose(loss, [0, 0.4 * 0.6**2, 0, 0], atol=1e-9)


@pytest.mark.parametrize("status", [GREEN, VSC, SAFETY_CAR])
def test_r3_equal_cars_keep_their_order(status):
    grid = start(0.6 * np.arange(6), status=status)
    result = simulate(grid, stay_out, parameters(), SEED, np.arange(5))
    np.testing.assert_array_equal(result.position, np.broadcast_to(np.arange(1, 7), (5, 6)))


def test_r4_gaps_under_neutralizations():
    """Also with noise and different cars, which do not matter then."""
    H = np.array([0, 0.7, 5, 30])
    for status, lap in ((VSC, 120), (SAFETY_CAR, 135)):
        p = parameters(base=np.array([90, 88, 91, 85.0]), noise_deviation=0.5)
        grid = start(H, status=status)
        after = advance_lap(grid, stay_out(grid), p, SEED, [0])
        assert after.H[0, 0] == lap
        gaps = np.diff(after.H[0])
        if status == VSC:
            np.testing.assert_allclose(gaps, np.diff(H))
        else:
            np.testing.assert_allclose(gaps, [0.7, 1 + 0.3 * 3.3, 1 + 0.3 * 24])
            later = advance_lap(after, stay_out(after), p, SEED, [0])
            np.testing.assert_allclose(np.diff(later.H[0]), [0.7, 1.297, 3.16])
    # A car that stops also closes its gap, from 20 to 6.7 s, and then loses the 11 s of the stop.
    grid = start([0, 20], status=SAFETY_CAR)
    after = advance_lap(grid, np.array([[CONTINUE, PIT_HARD]]), parameters(), SEED, [0])
    np.testing.assert_allclose(after.H, [[135, 135 + 6.7 + 11]])


def test_r5_undercut():
    """How much more often the car behind gets ahead by stopping one lap before the other than on the
    same lap, with worn and with fresh tyres. Margin: 4 errors of the paired difference."""
    n = 1500
    gains = {}
    for age in (25, 2):
        ahead = []
        for own in (3, 4):
            p = parameters(laps=6, noise_deviation=0.3, delay_median=0.5)
            result = simulate(start([0, 1.2], age), stops_at([4, own]), p, SEED, np.arange(n))
            ahead.append(result.position[:, 1] == 1)
        gains[age] = ahead[0].astype(float) - ahead[1]
    worn, fresh = gains[25], gains[2]
    assert worn.mean() > 4 * worn.std() / np.sqrt(n)
    assert worn.mean() > 3 * max(fresh.mean(), 0), (worn.mean(), fresh.mean())


def gaps_on_track(state):
    H = np.sort(np.where(state.alive == 1, state.H, np.nan), axis=1)
    return np.diff(H, axis=1)


def test_r7_cars_are_never_closer_than_the_separation():
    """In a race with everything, and stops that leave cars in the middle of others."""
    scenarios = np.arange(60)
    grid = start(0.1 * np.arange(12), n=len(scenarios))
    policy = stops_at([5, 6, 7, 5, 6, 7, 5, 9, 9, 12, 12, 0], PIT_MEDIUM)
    p = everything(base=90 + 0.15 * np.arange(12)[::-1])
    states = run_laps(grid, policy, p, scenarios)
    seen = np.concatenate([state.z for state in states])
    assert set(seen) == {GREEN, VSC, SAFETY_CAR} and (states[-1].alive == 0).any()
    for state in states[1:]:
        gaps = gaps_on_track(state)
        assert np.nanmin(gaps) > SEPARATION - 1e-9


# Effects in a full race


def total(field, **changes):
    grid = start(0.8 * np.arange(8), age=5)
    p = everything(base=90 + 0.1 * np.arange(8)[::-1], **changes)
    return getattr(simulate(grid, stay_out, p, SEED, np.arange(100)), field)


def test_each_effect_moves_the_race_in_its_direction():
    """Same draws on both sides, so only the direction is checked."""
    calm = {"status_changes": STAYS, "retirement": 0.0}
    assert total("H", traffic_loss=1.0, **calm).mean() > total("H", traffic_loss=0.0, **calm).mean()
    # The fastest cars start last: with harder overtaking, they end further back.
    easy, hard = (total("position", overtake_midpoint=m, **calm)[:, -1] for m in (0.2, 2.0))
    assert hard.mean() > easy.mean()
    assert total("finished", retirement=0.02).mean() < total("finished", retirement=0.005).mean()
    slow = np.array([90.0, 130.0, 145.0])
    assert total("H", neutral_lap=slow).mean() > total("H").mean()
    closed, open_ = (total("H", safety_car_kept=k, retirement=0.0) for k in (0.1, 0.9))
    assert np.ptp(closed, axis=1).mean() < np.ptp(open_, axis=1).mean()


# E1 to E4 with every draw


SCENARIOS = np.arange(6)
GRID = start(0.6 * np.arange(6), age=8)
PLAN = stops_at([6, 7, 8, 9, 10, 11])


def test_e1_same_input_same_result():
    first = simulate(GRID, PLAN, everything(), SEED, SCENARIOS)
    assert_same(first, simulate(GRID, PLAN, everything(), SEED, SCENARIOS))
    assert not first.finished.all()
    assert len(np.unique(first.H[:, 0])) == len(SCENARIOS)


def test_e2_stop_save_and_resume():
    complete = simulate(GRID, PLAN, everything(), SEED, SCENARIOS)
    states = run_laps(repeat_state(GRID, len(SCENARIOS)), PLAN, everything(), SCENARIOS)
    assert len(set(np.concatenate([state.z for state in states]))) == 3
    for state in states:
        file = io.BytesIO()
        np.savez(file, **asdict(state))
        file.seek(0)
        saved = dict(np.load(file))
        saved = State(**{**saved, "t": int(saved["t"])})
        assert_same(simulate(saved, PLAN, everything(), SEED, SCENARIOS), complete)


def test_e3_more_scenarios_do_not_change_the_others():
    whole = simulate(GRID, PLAN, everything(), SEED, SCENARIOS)
    part = simulate(GRID, PLAN, everything(), SEED, SCENARIOS[[4, 1]])
    for name in ("position", "H", "finished"):
        np.testing.assert_array_equal(getattr(part, name), getattr(whole, name)[[4, 1]])


def test_e4_one_action_does_not_change_the_draws_of_the_others():
    """Their times may change, because they meet that car, but not their noise, nor who retires, nor
    the track."""
    grid = repeat_state(GRID, len(SCENARIOS))
    one = run_laps(grid, stops_at([0, 0, 5, 0, 0, 0]), everything(), SCENARIOS)
    other = run_laps(grid, stay_out, everything(), SCENARIOS)
    assert (one[-1].H[:, 3:] != other[-1].H[:, 3:]).any()
    for a, b in zip(one, other, strict=True):
        for name in ("r", "alive", "z", "z_age"):
            np.testing.assert_array_equal(getattr(a, name), getattr(b, name), err_msg=name)


def test_r9_a_larger_multiplier_gives_more_safety_cars():
    """Full races with the file of a circuit. Margin: the difference is above 4 of its standard
    errors, and close to the threefold rate, less what the longer neutralizations take up."""
    config, n = files.load_config(CIRCUITS[0]), 200
    seen = []
    for value in (1.0, 3.0):
        times = {"safety_car": {"value": value, "error": 0.0}}
        config["neutralizations"]["circuit_multiplier"] = times
        p = calibration.race_parameters(config, 70, SEED, np.arange(n))
        # Only the track matters here, so there is one car, and it does not retire.
        p = replace(p, base=p.base[:, :1], noise_deviation=p.noise_deviation[:1], retirement=0.0)
        p = replace(p, oldest_tyre=np.full(3, 100))
        states = run_laps(start([0.0], n=n), stay_out, p, np.arange(n))
        z = np.array([state.z for state in states])
        seen.append(((z[1:] == SAFETY_CAR) & (z[:-1] != SAFETY_CAR)).sum(axis=0))
    few, many = seen
    error = np.sqrt((few.var() + many.var()) / n)
    assert many.mean() - few.mean() > 4 * error
    assert 2 < many.mean() / few.mean() < 3.5


# R6


def held_out_counts(seasons, fold):
    """Neutralizations, laps under them, and retirements of half of the dry races of the last season,
    and the same in races simulated with the rates of all the others."""
    last = seasons["year"].max()
    races = seasons.loc[seasons["year"] == last, "race"].unique()[fold::2]
    out = seasons["race"].isin(races)
    fit, real = seasons[~out], seasons[out]
    rates = calibration.season_rates(fit, fit[fit["year"] == last])
    changes = {name: rate for name, rate in rates.items() if name != "retirement"}
    values = {
        name: rate["value"] if "value" in rate else {k: v["value"] for k, v in rate.items()}
        for name, rate in changes.items()
    }
    scenarios, counts = np.arange(40), np.zeros((40, 4))
    for i, (_, race) in enumerate(real.groupby("race")):
        p = parameters(
            laps=int(race["lap"].max()),
            wear=np.zeros(3),
            status_changes=calibration.status_changes(values),
            retirement=rates["retirement"]["value"],
        )
        grid = start(3.0 * np.arange(race["running"].iloc[0]), n=len(scenarios))
        states = run_laps(grid, stay_out, p, scenarios + 1000 * (i + 1))
        z = np.array([state.z for state in states])
        for column, status in enumerate((VSC, SAFETY_CAR)):
            counts[:, column] += ((z[1:] == status) & (z[:-1] != status)).sum(axis=0)
        counts[:, 2] += (z[1:] != GREEN).sum(axis=0)
        counts[:, 3] += (states[-1].alive == 0).sum(axis=1)
    began = real[real["status"] != real["before"]]
    seen = [(began["status"] == status).sum() for status in (VSC, SAFETY_CAR)]
    return [*seen, (real["status"] != GREEN).sum(), real["retired"].sum()], counts, rates


@pytest.mark.parametrize("fold", [0, 1])
def test_r6_neutralizations_and_retirements_of_races_out_of_the_fit(fold):
    """The rates of one half of the season predict the totals of the other one. Margin: 3 deviations,
    for eight comparisons, with those of the simulated totals and of the rates added. A deviation of
    40 samples is known within 11%."""
    if not files.has_history():
        pytest.skip("no stored seasons: run `python main.py data --seasons`")
    real, simulated, rates = held_out_counts(calibration.season_laps(files.load_history()), fold)
    mean, spread = simulated.mean(axis=0), simulated.std(axis=0)
    # Relative error of the rate behind each count; the laps have that of the safety cars.
    names = [rates["green_to_vsc"], rates["green_to_safety_car"]["later"]]
    names += [rates["green_to_safety_car"]["later"], rates["retirement"]]
    of_rates = mean * [rate["error"] / rate["value"] for rate in names]
    assert (np.abs(real - mean) < 3 * np.hypot(spread, of_rates)).all(), (real, mean, spread)


def passes(before, after, usable):
    """Pairs of cars that change their order on a lap, both running it normally."""
    before, after = before[usable], after[usable]
    return int(((before[:, None] < before) & (after[:, None] > after)).sum())


def real_race(race):
    """Overtakes on green laps and stops per car of a stored race."""
    table = files.load_lap_table(race).sort_values(["car", "lap"])
    table["before"] = table.groupby("car")["H"].shift(1)
    normal = (table["track_status"] == "green") & ~table["pit_entry"] & ~table["pit_exit"]
    laps = table[normal & table["before"].notna() & table["H"].notna()].groupby("lap")
    count = sum(
        passes(lap["before"].to_numpy(), lap["H"].to_numpy(), np.full(len(lap), True))
        for _, lap in laps
    )
    return count, table["pit_entry"].sum() / table["car"].nunique()


def simulated_race(race, scenarios):
    """The same, from the real gaps after the first lap. Until there is a policy (Block 8), the cars
    split the race into the number of equal stints that is fastest with the wear and the pit loss of
    the circuit, up to a quarter earlier or later, and stop sooner under a neutralization. Like the
    pit entry and exit laps of the real race, the lap of a stop and the next one do not count."""
    config = files.load_config(race)
    table = files.load_lap_table(race)
    cars = list(config["lap_time"]["base"]["cars"])
    laps = int(table["lap"].max())
    p = calibration.race_parameters(config, laps, SEED, scenarios)
    grid = start(table[table["lap"] == 1].set_index("car")["H"].loc[cars], 1, n=len(scenarios))
    grid.t, grid.z_age[:] = 2, 1

    wear = config["lap_time"]["wear"]["HARD"]["value"]
    loss = config["pit_stop"]["typical_loss"]["green"]["value"]
    stints = min(range(1, 6), key=lambda k: wear * laps**2 / (2 * k) + (k - 1) * loss)
    order = np.random.default_rng(SEED).permutation(len(cars))
    life = laps / stints * np.linspace(0.75, 1.25, len(cars))[order]

    def policy(state):
        wanted = np.where(state.z[:, None] == GREEN, life, 0.6 * life)
        stops = (state.e >= wanted) & (laps - state.t > 8) & (state.alive == 1)
        return np.where(stops, PIT_HARD, CONTINUE)

    overtakes, stopped = np.zeros(len(scenarios)), np.zeros(len(scenarios))
    just_stopped = np.zeros((len(scenarios), len(cars)), dtype=bool)
    for before, after in itertools.pairwise(run_laps(grid, policy, p, scenarios)):
        stops = policy(before) != CONTINUE
        stopped += stops.sum(axis=1)
        for n in np.flatnonzero(after.z == GREEN):
            usable = (after.alive[n] == 1) & ~stops[n] & ~just_stopped[n]
            overtakes[n] += passes(before.H[n], after.H[n], usable)
        just_stopped = stops
    return overtakes, stopped / len(cars)


@pytest.mark.filterwarnings("ignore:tyres older")
@pytest.mark.parametrize("race", CIRCUITS)
def test_r6_overtakes_and_stops(race):
    """Overtakes: the real count is inside 95% of the simulated ones. It is the race of the fit,
    because there is only one per circuit in 2026, but the fit looks at single laps and not at the total.
    Stops: within half a stop per car, or the usual number of stops would be another one."""
    if race not in files.stored_races():
        pytest.skip("race not stored: run `python main.py data`")
    overtakes, stops = simulated_race(race, np.arange(60))
    real_overtakes, real_stops = real_race(race)
    low, high = np.quantile(overtakes, [0.025, 0.975])
    assert low <= real_overtakes <= high, (low, real_overtakes, high)
    assert abs(stops.mean() - real_stops) < 0.5, (stops.mean(), real_stops)


@pytest.mark.parametrize("race", CIRCUITS)
def test_r6_passes_on_laps_out_of_the_fit(race):
    """Fitting on the odd laps predicts how many passes there are on the even ones, and the other way
    round. Margin: 3 deviations of a count, with the error of the midpoint as part of it."""
    if race not in files.stored_races():
        pytest.skip("race not stored: run `python main.py data`")
    table, raw = files.load_lap_table(race), files.load_raw(race)
    pairs = calibration.close_pairs(table, raw["results"], calibration.fit_pace(table))
    for odd in (0, 1):
        out = pairs["lap"] % 2 == odd
        found, covariance = calibration.fit_encounters(pairs[~out])
        error = np.sqrt(covariance.loc["midpoint", "midpoint"])
        shifts = (0, -error, error)
        mean, more, fewer = (expected_passes(pairs[out], found, shift) for shift in shifts)
        real = (pairs.loc[out, "margin"] > 0).sum()
        assert abs(real - mean) < 3 * np.hypot(np.sqrt(mean), (more - fewer) / 2), (real, mean)


def expected_passes(pairs: pd.DataFrame, found, shift):
    normal = np.linspace(-4, 4, 161)
    weight = np.exp(-(normal**2) / 2)
    near = np.clip(1 - pairs["distance"] / calibration.TRAFFIC_REACH_S, 0, None) ** 2
    alone = (pairs["expected"] - found["loss"] * near).to_numpy()
    margin = alone[:, None] - np.exp(found["log_noise"]) * normal
    odds = np.exp(-(margin - found["midpoint"] - shift) / np.exp(found["log_spread"]))
    return float(((margin > 0) / (1 + odds) @ (weight / weight.sum())).sum())

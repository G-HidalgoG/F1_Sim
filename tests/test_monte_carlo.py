"""Full races: the start, the counts, and the validation. M1 to M3."""

import importlib.util
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from test_race import everything, start

from pitwall import calibration, monte_carlo, policies
from pitwall.car import normal_quantile
from pitwall.core import advance_lap
from pitwall.core_numba import ActionTable, simulate
from pitwall.io import files
from pitwall.rng import PACE, PIT_STOP, uniform
from pitwall.state import GREEN, HARD, MEDIUM, PIT_HARD, SAFETY_CAR, SOFT, VSC, Result

pytestmark = pytest.mark.filterwarnings("ignore:tyres older")
SEED = 5
CIRCUITS = ("2026_hungaroring", "2026_spielberg", "2026_austin", "2026_catalunya")
START = {"deviation": 2.5, "gaps": np.arange(22) * 0.6, "leader": 1.04}


def load_main():
    """The entry point is not part of the installed package."""
    path = Path(__file__).resolve().parents[1] / "main.py"
    spec = importlib.util.spec_from_file_location("main", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def calibrated(name=CIRCUITS[0], places=None, **start_changes):
    config = files.load_config(name)
    cars = list(config["lap_time"]["base"]["cars"])
    places = pd.Series(np.arange(1, len(cars) + 1) if places is None else places, cars)
    tyres = pd.DataFrame({"compound": MEDIUM, "age": 0}, cars)
    return monte_carlo.Race(config, 70, places, START | start_changes, tyres)


def short_races(scenarios, stop=True):
    """20 laps with every source of randomness, and a stop on lap 8 or 12."""
    actions = np.zeros((2, 21, 3, 21, 2, 3, 1), np.int8)
    if stop:
        actions[[0, 1], [8, 12]] = PIT_HARD
    policy = ActionTable(actions, np.arange(8)[None] % 2)
    p = everything(base=90 + 0.1 * np.arange(8))
    return monte_carlo.count(start(0.8 * np.arange(8)), policy, p, SEED, scenarios)


# Start


def test_the_first_lap_gives_the_gaps_by_the_position_reached():
    race, scenarios = calibrated(deviation=0.0), np.arange(400)
    race.places = race.places.sample(frac=1, random_state=1)
    race.tyres.iloc[[0, 3]] = [[SOFT, 0], [HARD, 4]]
    race.tyres = race.tyres.sample(frac=1, random_state=2)  # by car, not by order
    p = calibration.race_parameters(race.config, race.laps, SEED, scenarios)
    state = monte_carlo.first_lap(race, p, SEED, scenarios)
    cars = list(race.config["lap_time"]["base"]["cars"])
    leader = 1.04 * race.config["neutralized_laps"]["green_lap"]["value"]
    expected = leader + 0.6 * (race.places.loc[cars].to_numpy() - 1)
    np.testing.assert_allclose(state.H, np.broadcast_to(expected, state.H.shape))
    assert state.t == 2 and not state.u.any()
    assert (state.c[:, [0, 1, 3]] == [SOFT, MEDIUM, HARD]).all()
    assert (state.e[:, [0, 1, 3]] == [1, 1, 5]).all()
    # Lap 1 is green, and the status of lap 2 is what the core gives at the end of it.
    new = {"t": 1, "z": np.zeros(400, np.int8), "z_age": np.zeros(400, np.int16)}
    after = advance_lap(replace(state, **new), np.zeros(state.H.shape, int), p, SEED, scenarios)
    np.testing.assert_array_equal(state.z, after.z, strict=True)
    np.testing.assert_array_equal(state.z_age, after.z_age, strict=True)
    chance = p.status_changes[:, GREEN, 1].mean(axis=0)
    share = np.bincount(state.z, minlength=3) / 400
    np.testing.assert_array_less(np.abs(share - chance), 4 * np.sqrt(chance * (1 - chance) / 400))
    assert (state.alive == 0).mean() == pytest.approx(0.003, abs=0.003)  # 4 errors
    race.start["deviation"] = 2.5
    varied = monte_carlo.first_lap(race, p, SEED, scenarios)
    assert (varied.H != state.H).any()
    np.testing.assert_allclose(np.sort(varied.H), np.sort(state.H))  # the same gaps, other cars
    # The variation is the pace draw of lap 1, which the core does not use.
    draws = [normal_quantile(uniform(SEED, 7, i, 1, PACE)) for i in range(len(cars))]
    reached = race.places.loc[cars].to_numpy() + 2.5 * np.array(draws)
    np.testing.assert_array_equal(np.argsort(varied.H[7]), np.argsort(reached))


def test_the_fit_of_the_start_recovers_the_deviation():
    """40 generated races. Margin: 4 of its own errors, which also have to be the right size: about
    2.5 / sqrt(2 * 40 * 22), and more because places are whole numbers."""
    random, races = np.random.default_rng(3), {}
    for i in range(40):
        place = np.arange(1, 23)
        reached = np.argsort(np.argsort(place + 2.5 * random.standard_normal(22)))
        leader = 100 + [-4, 0, 0, 4][i % 4]  # the usual one is 100
        cars = pd.DataFrame({"place": place, "H": leader + 0.7 * reached})
        cars.loc[21, "H"] = np.nan if i % 2 else cars.loc[21, "H"]  # did not finish the lap
        races[i] = (cars, 80.0)
    found = calibration.fit_start(races, draws=100)
    assert abs(found["deviation"] - 2.5) < 4 * found["error"] < 1
    assert found["leader"] == pytest.approx(1.25, abs=0.01) and found["races"] == 40
    np.testing.assert_allclose(found["gaps"][:20], 0.7 * np.arange(20), atol=0.71)
    assert (np.diff(found["gaps"]) >= 0).all() and len(found["gaps"]) == 22


def test_places_on_the_grid():
    """From the pit lane, last. Those that did not start leave no hole."""
    results = pd.DataFrame(
        {
            "driver_number": [4, 7, 9, 11],
            "grid": [3, 0, 1, 2],
            "position_text": ["1", "2", "R", "W"],
        }
    )
    assert calibration.starting_places(results).to_dict() == {9: 1, 4: 2, 7: 3}


# Strategy


def test_every_car_draws_one_of_the_tables_of_the_rivals():
    """Margin: 5 errors of the number of cars on each table."""
    race, scenarios = calibrated(), np.arange(400)
    _, policy, _ = monte_carlo.set_up(race, SEED, scenarios)
    assert policy.actions is race.tables and len(race.tables) == policies.RIVAL_TABLES
    share, cars = 1 / policies.RIVAL_TABLES, policy.plan.size
    used = np.bincount(policy.plan.ravel(), minlength=policies.RIVAL_TABLES) / cars
    np.testing.assert_allclose(used, share, atol=5 * np.sqrt(share * (1 - share) / cars))
    # The draw is that of its scenario, not of its row, and is the pit stop draw of lap 0.
    part = monte_carlo.follow(race.tables, SEED, scenarios[[30, 4]], policy.plan.shape[1])
    np.testing.assert_array_equal(part.plan, policy.plan[[30, 4]])
    assert part.plan[1, 2] == int(uniform(SEED, 4, 2, 0, PIT_STOP) * policies.RIVAL_TABLES)


def test_starting_tyres_come_from_the_first_stint():
    stints = pd.DataFrame(
        {
            "driver_number": [7, 4, 7],
            "lap_start": [1, 1, 20],
            "compound": ["SOFT", "HARD", "MEDIUM"],
            "tyre_age_at_start": [3, 0, 1],
        }
    )
    found = monte_carlo.starting_tyres(stints)
    assert found.loc[7].tolist() == [SOFT, 3] and found.loc[4].tolist() == [HARD, 0]
    stints.loc[2, "compound"] = "INTERMEDIATE"  # only the first stint matters
    assert monte_carlo.starting_tyres(stints).equals(found)
    for other in ("INTERMEDIATE", None):
        stints.loc[1, "compound"] = other
        with pytest.raises(ValueError, match="starting compounds.*4"):
            monte_carlo.starting_tyres(stints)


# P4


def test_real_stops_and_the_status_when_entering():
    """The first stop enters before the VSC and leaves during it; the last car never runs again."""
    at = "2026-01-01T00:0{}:00+00:00".format
    raw = {
        "pit_stops": pd.DataFrame(
            {
                "date": [at(2), at(3), at(5), at(6)],
                "driver_number": [1, 2, 1, 3],
                "lap_number": [5, 5, 8, 9],
                "lane_duration": [70.0, 20, 20, 20],
            }
        ),
        "race_control": None,
    }
    during = pd.DataFrame(
        {
            "status": ["vsc", "yellow"],
            "start": pd.to_datetime([at(1), at(5)], utc=True),
            "end": pd.to_datetime([at(4), None], utc=True),
        }
    )
    ran = pd.DataFrame([(car, lap) for car in (1, 2, 3) for lap in range(1, 10)], columns=["car", "lap"])
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(calibration, "track_intervals", lambda _: during)
        found = monte_carlo.real_stops(ran, raw)
    assert found.to_numpy().tolist() == [[1, 6, True], [2, 6, False], [1, 9, True]]


def test_share_together_by_hand():
    """Three pairs on softs, one of them together, and one on mediums. Car 6 did not stop on green."""
    first = pd.DataFrame(
        {
            "car": [1, 2, 3, 4, 5, 6],
            "lap": [10, 10, 12, 10, 11, 10],
            "green": [True, True, True, True, True, False],
        }
    )
    compound = pd.Series([SOFT, SOFT, SOFT, MEDIUM, MEDIUM, SOFT, HARD], range(1, 8))
    assert monte_carlo.share_together(first, compound) == pytest.approx(1 / 4)
    assert np.isnan(monte_carlo.share_together(first.iloc[[0]], compound))


def test_p4_with_known_answers(monkeypatch):
    """Four cars on the same compound. The stops of the simulated races depend only on the number of
    tables, and each of the two races has its own neutralized lap."""
    race = calibrated()
    a, b, c, d = cars = list(race.config["lap_time"]["base"]["cars"])[:4]
    real = [(a, 30, False), (b, 31, True), (a, 10, True), (b, 10, True), (c, 12, True), (999, 12, True)]
    real = pd.DataFrame(real, columns=["car", "lap", "green"])  # car 999 is not in the file
    made = {
        1: [(a, 10), (b, 10), (c, 10), (d, 30), (a, 40)],
        policies.RIVAL_TABLES: [(a, 10), (b, 10), (c, 12), (a, 30)],
    }
    status = np.zeros((2, race.laps + 1), np.int8)
    status[0, 30], status[1, 12] = VSC, SAFETY_CAR

    def simulated(state, policy, parameters, seed, scenarios, stops):
        for car, lap in made[len(policy.actions)]:
            stops[:, cars.index(car), lap] = 1

    monkeypatch.setattr(monte_carlo, "real_stops", lambda table, raw: real)
    monkeypatch.setattr(monte_carlo, "simulate", simulated)
    monkeypatch.setattr(monte_carlo, "track_statuses", lambda *_: status)
    first_lap = pd.DataFrame({"car": race.places.index, "lap": 1, "H": 100.0})
    found, options = monte_carlo.compare_stops(race, first_lap, {}, SEED, 2)
    size = len(race.places)
    assert found == pytest.approx({"together": 1 / 3, "neutralized": 1 / 5, "per_car": 5 / size})
    one, several = options["one table"], options["several tables"]
    np.testing.assert_allclose(one, [[1, 1 / 5, 5 / size], [1 / 2, 0, 5 / size]])
    np.testing.assert_allclose(several, [[1 / 3, 1 / 4, 4 / size], [1, 1 / 4, 4 / size]])


def test_the_state_after_the_real_first_lap():
    race = calibrated()
    cars = list(race.places.index)
    race.tyres.iloc[[0, 3]] = [[SOFT, 2], [HARD, 4]]
    race.tyres = race.tyres.sample(frac=1, random_state=2)  # by car, not by order
    H = 100 + np.arange(len(cars)) * 0.7
    table = pd.concat([pd.DataFrame({"car": cars, "lap": lap, "H": H * lap}) for lap in (2, 1)])
    state = monte_carlo.after_first_lap(race, table.sample(frac=1, random_state=3))
    np.testing.assert_array_equal(state.H, H[None])
    assert state.c[0, :4].tolist() == [SOFT, MEDIUM, MEDIUM, HARD]
    assert state.e[0, :4].tolist() == [3, 1, 1, 5]  # the starting age plus the lap already run
    assert state.t == 2 and not state.u.any() and state.alive.all()
    assert state.z.tolist() == [GREEN] and state.z_age.tolist() == [1]


def test_the_status_known_beforehand_is_that_of_the_race():
    race, scenarios = calibrated(), np.arange(100, 140)
    state, _, parameters = monte_carlo.set_up(race, SEED, scenarios)
    known = monte_carlo.track_statuses(state, parameters, SEED, scenarios)
    seen = np.zeros_like(known)
    while state.t <= race.laps:
        seen[:, state.t] = state.z
        state = advance_lap(state, np.zeros(state.H.shape, int), parameters, SEED, scenarios)
    np.testing.assert_array_equal(known, seen)
    assert set(known.ravel()) == {0, 1, 2} and known[:, 2].any()  # also on the first one


# M1 and M2


def test_m1_the_frequencies_add_up():
    counts = short_races(np.arange(700))
    assert counts.n == 700
    for tally in (counts.position, counts.position.T, counts.stops):
        np.testing.assert_array_equal(tally.sum(axis=1), 700)
    of_stops = counts.stops @ np.arange(counts.stops.shape[1])
    np.testing.assert_array_equal(counts.stop_lap.sum(axis=1), of_stops)
    assert set(np.flatnonzero(counts.stop_lap.sum(axis=0))) == {8, 12}
    none = short_races(np.arange(50), stop=False)
    assert (none.stops[:, 0] == 50).all() and not none.stop_lap.any()


@pytest.mark.parametrize("name", CIRCUITS)
def test_m1_full_races_do_not_depend_on_the_batches(name, monkeypatch):
    race = calibrated(name)
    whole = monte_carlo.count_races(race, SEED, 250)
    np.testing.assert_array_equal(whole.position.sum(axis=1), 250)
    monkeypatch.setattr(monte_carlo, "BATCH", 100)
    parts = monte_carlo.count_races(race, SEED, 250)
    for field in ("n", "position", "finished", "stop_lap", "stops"):
        np.testing.assert_array_equal(getattr(parts, field), getattr(whole, field))


def test_m2_four_times_the_races_halve_the_error():
    """Real spread of the means over 200 groups of races, and the error that the summary gives. Each
    spread is known within 5%, so the margin is 4 times that, and 4 times 7% for their ratio."""
    spreads = {}
    for size, first in ((100, 0), (400, 100_000)):
        groups = [short_races(first + size * i + np.arange(size)) for i in range(200)]
        tables = [monte_carlo.summary(group, range(8)) for group in groups]
        for name in ("position", "points"):
            means = np.array([table[name] for table in tables])
            spread = np.sqrt(means.var(axis=0, ddof=1).mean())
            told = np.sqrt(np.mean([table[f"{name}_error"] ** 2 for table in tables]))
            assert spread == pytest.approx(told, rel=0.2)
            spreads[name, size] = spread
    for name in ("position", "points"):
        assert spreads[name, 100] / spreads[name, 400] == pytest.approx(2, rel=0.28)


def test_the_summary_by_hand():
    position = np.array([[3, 1, 0, 0], [1, 2, 1, 0], [0, 1, 2, 1], [0, 0, 1, 3]])
    stops = np.tile([0, 4, 0], (4, 1))
    counts = monte_carlo.Counts(4, position, np.array([4, 4, 4, 0]), stops, stops)
    table = monte_carlo.summary(counts, [10, 20, 30, 40])
    assert table["position"].tolist() == [1.25, 2, 3, 3.75]
    assert table["points"].tolist() == [23.25, 19, 15.0, 12.75]
    assert table.loc[10, "position_error"] == pytest.approx(np.sqrt(0.1875 / 4))
    assert (table["win_low"] < table["win"] + 1e-12).all() and (table["win_high"] > table["win"]).all()
    assert table["win"].tolist() == [0.75, 0.25, 0, 0] and table["podium"].tolist() == [1, 1, 0.75, 0.25]
    assert (table["stops"] == 1).all() and (table["stops_error"] == 0).all()
    assert table["finish"].tolist() == [1, 1, 1, 0]
    # Known values of the Wilson interval, also with no cases.
    np.testing.assert_allclose(monte_carlo.proportion_interval(5, 10), [0.2366, 0.7634], atol=1e-4)
    np.testing.assert_allclose(monte_carlo.proportion_interval(0, 10), [0, 0.2775], atol=1e-4)


def test_the_grid_and_the_first_lap_matter_in_a_full_race():
    """Same draws on both sides. The fastest car wins less if it starts last, and the pole is worth
    less if the first lap changes the order more."""
    size = len(calibrated().places)
    first, last = np.arange(1, size + 1), np.arange(size, 0, -1)
    wins = [monte_carlo.count_races(calibrated(places=p), SEED, 300).position[0, 0] for p in (first, last)]
    assert wins[0] > wins[1]
    means = [
        monte_carlo.summary(monte_carlo.count_races(calibrated(deviation=d), SEED, 300), first)
        for d in (0.0, 8.0)
    ]
    assert means[0].loc[1, "position"] < means[1].loc[1, "position"]


def test_one_race_is_the_same_as_among_many():
    race = calibrated()
    detail = monte_carlo.one_race(race, SEED, 17)
    many = simulate(*monte_carlo.set_up(race, SEED, np.arange(30)), SEED, np.arange(30))
    end = detail.groupby("car").last()
    assert end.index.tolist() == race.places.index.tolist()
    np.testing.assert_allclose(end["H"], many.H[17], rtol=0, atol=1e-6)
    np.testing.assert_array_equal(~end["retires"], many.finished[17])
    last = detail[detail["lap"] == race.laps].set_index("car").sort_index()
    np.testing.assert_array_equal(last["position"], many.position[17][many.finished[17]])
    began = detail[detail["lap"] == 1]
    assert (began["age"] == 0).all() and not began["stops"].any()
    assert (detail.loc[detail["stops"], "age"] == 0).all() and detail["stops"].any()
    # The status of each row is that of its lap, not that of the next one.
    state, _, p = monte_carlo.set_up(race, SEED, np.array([17]))
    known = monte_carlo.track_statuses(state, p, SEED, np.array([17]))[0]
    np.testing.assert_array_equal(detail["track"], known[detail["lap"]])
    assert detail["track"].any()


# M3


def test_scores_by_hand():
    """Without doubt, the distance to the real position. Shared between two, half of it at each end."""
    np.testing.assert_allclose(
        monte_carlo.position_scores(np.eye(4)), np.abs(np.subtract.outer(range(4), range(4)))
    )
    scores = monte_carlo.position_scores(np.array([[0.5, 0, 0.5]]))
    np.testing.assert_allclose(scores, [[0.5, 0.5, 0.5]])
    # On average, nothing beats the real probabilities.
    real = np.array([0.5, 0.3, 0.2])
    for other in ([0.6, 0.2, 0.2], [0.4, 0.3, 0.3], [1, 0, 0]):
        both = monte_carlo.position_scores(np.array([real, other])) @ real
        assert both[0] < both[1]


def test_frequencies_by_place_on_the_grid():
    results = pd.DataFrame(
        {
            "date": ["a"] * 3 + ["b"] * 2,
            "driver_number": [1, 2, 3, 1, 2],
            "grid": [1, 2, 3, 2, 1],
            "position": [2, 1, 3, 2, 1],
            "position_text": ["2", "1", "R", "2", "1"],
        }
    )
    tally = monte_carlo.grid_frequencies(results, 3)
    np.testing.assert_array_equal(tally, [[1, 1, 0], [1, 1, 0], [0, 0, 1]])
    given = monte_carlo.probabilities(tally)
    np.testing.assert_allclose(given.sum(axis=1), 1)
    np.testing.assert_allclose(given[2], [1 / 6, 1 / 6, 2 / 3])


def test_the_comparison_with_known_answers(monkeypatch):
    """Three cars and four simulated races. The scores are added up here from their definition."""
    simulated = np.array([[1, 2, 3], [1, 2, 3], [1, 3, 2], [2, 1, 3]])
    monkeypatch.setattr(monte_carlo, "set_up", lambda race, seed, scenarios: ())
    monkeypatch.setattr(monte_carlo, "simulate", lambda *_: Result(simulated, None, None))
    cars = [7, 4, 9]
    config = {"lap_time": {"base": {"cars": dict.fromkeys(cars)}}}
    race = monte_carlo.Race(config, 70, pd.Series({4: 1, 7: 2, 9: 3}), {}, None)
    others = pd.DataFrame(
        {"date": "a", "driver_number": cars, "grid": [1, 2, 3], "position": [1, 3, 2]}
    ).assign(position_text="1")
    by_car, scores = monte_carlo.validate(race, pd.Series({9: 2, 7: 1, 4: 3}), others, SEED, 4)
    assert by_car[["place", "real"]].to_numpy().tolist() == [[2, 1], [1, 3], [3, 2]]
    assert by_car[["low", "high"]].to_numpy().tolist() == [[1, 2], [1, 3], [2, 3]]
    given = {
        "simulator": np.array([[10, 4, 1], [4, 7, 4], [1, 4, 10]]) / 15,
        "grid": np.eye(3)[[1, 0, 2]],
        "history": np.array([[1, 1, 4], [4, 1, 1], [1, 4, 1]]) / 6,
    }

    def score(name, positions):
        each = [
            sum((given[name][i, :k].sum() - (position <= k)) ** 2 for k in (1, 2))
            for i, position in enumerate(positions)
        ]
        return np.mean(each)

    assert score("grid", [1, 3, 2]) == pytest.approx(4 / 3)
    for name in ("grid", "history"):
        by_race = [score("simulator", one) - score(name, one) for one in simulated]
        mine, reference = score("simulator", [1, 3, 2]), score(name, [1, 3, 2])
        assert scores.loc[name].to_dict() == pytest.approx(
            {
                "simulator": mine,
                "reference": reference,
                "difference": mine - reference,
                "error": np.std(by_race),
                "expected": np.mean(by_race),
            }
        )


def test_the_pace_comes_from_the_other_races(monkeypatch):
    """Three races without noise, where the gaps to the fastest car are known."""
    gaps = {"a": [0, 0.5, 2], "b": [0, 0.7, 2], "c": [0.2, 0, np.nan]}

    def fit(table, compounds):
        found = pd.DataFrame({"value": 90 + table.attrs["gaps"], "laps": [30, 30, 30]})
        found.index = ["base_1", "base_2", "base_3"]
        found.loc["base_3", "laps"] = table.attrs["laps"]
        return type("Fit", (), {"parameters": found.dropna()})

    tables = {}
    for race, values in gaps.items():
        tables[race] = pd.DataFrame({"clean": [True], "compound": ["SOFT"]})
        tables[race].attrs = {"gaps": np.array(values), "laps": 5 if race == "b" else 30}
    monkeypatch.setattr(calibration, "fit_pace", fit)
    pace = calibration.pace_in_races(tables)
    np.testing.assert_allclose(pace["gap_s"], [0.2 / 3, 0.4, 2])
    assert pace["races"].tolist() == [3, 3, 1]  # with 5 clean laps, race b does not count for car 3
    squares = 2 * 0.0667**2 + 0.1333**2 + 0.1**2 + 0.3**2 + 0.4**2
    np.testing.assert_allclose(
        pace["error"], np.sqrt(squares / 4) * np.sqrt([4 / 3, 4 / 3, 2]), rtol=1e-3
    )


def test_only_the_circuit_stays_when_the_pace_is_another_one():
    config = files.load_config(CIRCUITS[0])
    pace = pd.DataFrame({"gap_s": [0.0, 1.0], "error": 0.3, "races": 5}, index=[11, 1])
    changed = calibration.with_other_pace(config, pace)
    lap, old = changed["lap_time"], config["lap_time"]
    fastest = min(entry["value"] for entry in old["base"]["cars"].values())
    assert {car: entry["value"] for car, entry in lap["base"]["cars"].items()} == {
        11: fastest,
        1: fastest + 1,
    }
    laps = [entry["laps"] for entry in old["base"]["cars"].values()]
    squares = [entry["value"] ** 2 for entry in old["noise"]["cars"].values()]
    common = np.sqrt(np.dot(laps, squares) / np.sum(laps))
    for entry in lap["noise"]["cars"].values():
        assert entry["value"] == pytest.approx(common)
    assert {k: v for k, v in changed.items() if k != "lap_time"} == {
        k: v for k, v in config.items() if k != "lap_time"
    }
    assert config == files.load_config(CIRCUITS[0])  # the original is not touched
    n = np.arange(4_000)
    p, q = (calibration.race_parameters(c, 70, SEED, n) for c in (changed, config))
    # Margin: 4 errors with 4,000 scenarios, as in the test of the draws of the files.
    np.testing.assert_allclose(p.base.std(axis=0), 0.3, rtol=0.05)
    assert abs(np.corrcoef(p.base.T)[0, 1]) < 0.065
    np.testing.assert_allclose(np.corrcoef(p.wear.T), np.corrcoef(q.wear.T), atol=0.09)
    np.testing.assert_allclose(p.wear.std(axis=0), q.wear.std(axis=0), rtol=0.09)


@pytest.mark.parametrize("option", ["--seed", "--scenario"])
def test_negative_seeds_and_scenarios_are_an_error(option, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["main.py", "race", "--circuit", "spielberg", option, "-1"])
    with pytest.raises(SystemExit):
        load_main().main()
    assert "cannot be negative" in capsys.readouterr().err


@pytest.mark.parametrize("circuit, laps", [("hungaroring", 70), ("spielberg", 71), ("austin", 56), ("catalunya", 66)])
def test_m3_the_race_that_is_predicted_does_not_give_the_pace(circuit, laps, monkeypatch, capsys):
    """Its lap table is never read, and its result is not in the frequencies. What the comparison says
    is in `reports/validation.md`: the simulator does not have to win for this to pass."""
    race = f"2026_{circuit}"
    if race not in files.stored_races() or not files.has_history():
        pytest.skip("no stored data: run `python main.py data`")
    main, read, load = load_main(), [], files.load_lap_table
    monkeypatch.setattr(files, "load_lap_table", lambda name: read.append(name) or load(name))
    seen = {}

    def watch(module, name):
        original = getattr(module, name)

        def spy(*given):
            seen[name] = given, original(*given)
            return seen[name][1]

        monkeypatch.setattr(module, name, spy)

    watch(monte_carlo, "validate")
    watch(calibration, "pace_in_races")
    main.run_validation(circuit, SEED, 300)
    assert read and race not in read and set(read) == set(files.stored_races()) - {race}
    told = capsys.readouterr().out
    assert "grid" in told and "history" in told
    mine, others = main.load_grid(circuit)
    assert len(mine) == 22 and mine["date"].nunique() == 1
    assert mine["date"].iloc[0] not in set(others["date"])
    # What is compared: the real grid, length, and result, and the pace of each car.
    (simulated, final, history, *_), _ = seen["validate"]
    by_car = mine.set_index("driver_number")
    assert simulated.laps == laps and history.equals(others)
    assert simulated.places.to_dict() == calibration.starting_places(mine).to_dict()
    assert final.to_dict() == by_car["position"].to_dict() != by_car["grid"].to_dict()
    base = pd.Series(
        {car: x["value"] for car, x in simulated.config["lap_time"]["base"]["cars"].items()}
    )
    gaps = seen["pace_in_races"][1]["gap_s"].loc[base.index]
    np.testing.assert_allclose(base - base.min(), gaps - gaps.min())
    assert gaps.nunique() > 15


@pytest.mark.parametrize("loss, warned", [(-0.1, True), (0.0, True), (0.1, False)])
def test_a_circuit_without_traffic_loss_is_told_on_screen(loss, warned, capsys):
    load_main().warn_easy_traffic({"traffic": {"loss": {"value": loss, "error": 0.2}}})
    assert ("M2" in capsys.readouterr().out) == warned


@pytest.mark.parametrize("command", ["calibrate", "race", "compare", "pitwall"])
@pytest.mark.parametrize("race", CIRCUITS)
def test_the_known_limits_of_a_circuit_are_told_on_screen(command, race, monkeypatch, capsys):
    """Only the work that comes after, or that writes a file, is replaced."""
    if race not in files.stored_races() or not files.has_history():
        pytest.skip("no stored data: run `python main.py data`")
    main, circuit = load_main(), race.removeprefix("2026_")

    def nothing(*_):
        return pd.DataFrame()

    monkeypatch.setattr(main, "show_comparison", nothing)
    monkeypatch.setattr(main, "follow_race", nothing)
    monkeypatch.setattr(monte_carlo, "one_race", nothing)
    if command == "calibrate":
        stops, fit = pd.DataFrame({"green": [True]}), calibration.fit_pace(files.load_lap_table(race))
        found = files.load_config(race), fit, stops, stops
        monkeypatch.setattr(calibration, "safety_car_effect", lambda _: {})
        monkeypatch.setattr(calibration, "loss_ratios", nothing)
        monkeypatch.setattr(calibration, "calibrate", lambda *_: found)
        monkeypatch.setattr(files, "save_config", nothing)
    options = {"race": ["--scenario", "0"], "pitwall": ["--car", "63"]}.get(command, [])
    where = "--race" if command == "pitwall" else "--circuit"
    monkeypatch.setattr("sys.argv", ["main.py", command, where, circuit, *options])
    main.main()
    told = capsys.readouterr().out
    assert ("less reliable" in told and "2.18" in told) == (circuit == "catalunya")
    assert ("not shown to beat the base policy" in told) == (circuit == "austin")

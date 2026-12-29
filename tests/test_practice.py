"""Study of the practice sessions: long runs made by hand, and models recovered from known values."""

import numpy as np
import pandas as pd
import pytest

from pitwall import calibration
from pitwall.io import files
from studies import practice

TEAMS = pd.Series({car: f"team{(car - 1) // 2}" for car in range(1, 23)})


def session(times, outs=(1,), flags=()):
    """One car that starts a lap every 100 s, and another that sets the best lap, 80 s."""
    n = len(times)
    start = pd.Timestamp("2026-01-01T10:00:00Z")
    rows = {
        "driver_number": 1,
        "lap_number": range(1, n + 1),
        "date_start": [(start + pd.Timedelta(seconds=100 * i)).isoformat() for i in range(n)],
        "lap_duration": times,
        "is_pit_out_lap": [lap in outs for lap in range(1, n + 1)],
    }
    best = {"driver_number": 2, "lap_number": 1, "date_start": start.isoformat()}
    laps = [pd.DataFrame(rows), pd.DataFrame([best | {"lap_duration": 80.0, "is_pit_out_lap": False}])]
    stints = pd.DataFrame(
        {"driver_number": [1], "lap_start": 1, "lap_end": n, "compound": "HARD", "tyre_age_at_start": 3}
    )
    columns = ["date", "lap_number", "driver_number", "category", "flag", "scope", "sector", "message"]
    control = pd.DataFrame(
        [
            ((start + pd.Timedelta(seconds=s)).isoformat(), None, None, "Flag", flag, "Sector", 1, "")
            for s, flag in flags
        ],
        columns=columns,
    )
    laps = pd.concat(laps, ignore_index=True)
    laps[[f"duration_sector_{i}" for i in (1, 2, 3)]] = np.nan
    return laps, stints, control


def test_a_long_run_leaves_out_the_out_lap_and_the_in_lap():
    found = practice.long_runs(*session([100, 84, 84.1, 84.2, 84.1, 84.3, 88, 100, 84], outs=(1, 8)))
    assert list(found["lap"]) == [2, 3, 4, 5, 6]
    assert list(found["age"]) == [4, 5, 6, 7, 8]


@pytest.mark.parametrize("slow", [80.5, 95.0, 86.0, np.nan])
def test_a_push_slow_or_missing_lap_breaks_the_run(slow):
    times = [100, 84, 84, 84, 84, slow, 84, 84, 84, 84, 84, 84]
    assert list(practice.long_runs(*session(times))["lap"]) == [7, 8, 9, 10, 11]


def test_a_yellow_flag_breaks_the_run():
    flags = ((450, "YELLOW"), (460, "CLEAR"))
    found = practice.long_runs(*session([100] + [84] * 11, flags=flags))
    assert list(found["lap"]) == [6, 7, 8, 9, 10, 11]


def test_a_flag_that_is_never_cleared_lasts_until_the_end():
    found = practice.long_runs(*session([100] + [84] * 11, flags=((750, "YELLOW"),)))
    assert list(found["lap"]) == [2, 3, 4, 5, 6, 7]


def test_a_time_that_is_not_the_sum_of_its_sectors_is_missing():
    laps, stints, control = session([100] + [84] * 11)
    laps.loc[laps["driver_number"] == 2, "lap_duration"] = 60.0
    assert practice.long_runs(laps, stints, control).empty
    laps.loc[laps["driver_number"] == 2, [f"duration_sector_{i}" for i in (1, 2, 3)]] = 30.0
    laps.loc[laps["lap_number"] == 7, "lap_duration"] = 81.0  # now the best lap, which breaks the run
    assert list(practice.long_runs(laps, stints, control)["lap"]) == [2, 3, 4, 5, 6]


def test_the_pace_is_corrected_for_compound_and_wear():
    rng = np.random.default_rng(1)
    pace = {car: 80 + 0.1 * car for car in range(1, 13)}
    rows = []
    for car, own in pace.items():
        for name in ("FP1", "FP2"):
            for compound, extra, first in (("MEDIUM", 0.0, 2 + car % 5), ("HARD", 0.4, 1 + car % 7)):
                for age in range(first, first + 10):
                    time = own + extra + 0.08 * age + (name == "FP2") + rng.normal(0, 0.1)
                    rows.append((car, name, compound, float(age), time))
    runs = pd.DataFrame(rows, columns=["car", "session", "compound", "age", "lap_time_s"])
    found, left = practice.practice_pace(runs)
    real = pd.Series(pace)
    for name in found:
        gap = found[name] - found[name].mean() - (real - real.mean())
        assert gap.abs().max() < 0.12  # 3 times the error of a mean of 20 laps, plus the wear
    assert left.std() == pytest.approx(0.1, abs=0.015)


def made_up(races, seed, common=0.3, own=(0.6, 0.2, 0.4), team=None, stable=0.15):
    """Weekends with a known shift. `team`: mean shift of each one."""
    rng = np.random.default_rng(seed)
    cars = TEAMS.index
    level = rng.normal(0, 0.8, len(cars))
    shift = TEAMS.map(team if team is not None else dict.fromkeys(TEAMS.unique(), 0.0)).to_numpy()
    out = []
    for race in range(races):
        pace = level + rng.normal(0, stable, len(cars)) + 80
        hidden = shift + rng.normal(0, common, len(cars))
        sessions = {
            s: pace - hidden - rng.normal(0, sd, len(cars)) + rng.normal(0, 1)
            for s, sd in zip(practice.SESSIONS, own, strict=True)
        }
        noise = pd.Series(np.exp(rng.normal(-1, 0.1, len(cars))), cars)
        residuals = pd.DataFrame({"car": cars, "residual": 0.0})
        table = pd.DataFrame(sessions, cars)
        real = pd.Series(pace, cars)
        out.append(practice.Weekend(f"r{race}", TEAMS, table, noise, real, noise, residuals))
    return out


def test_the_variances_of_the_shift_are_recovered():
    weekends = made_up(60, 2)
    found = practice.shift_variances([practice.source_errors(weekends, i) for i in range(60)])
    # 60 races of 22 cars: the error of a variance is about 4%, and more for the parts taken away.
    assert found["common"] == pytest.approx(0.09, rel=0.2)
    assert found["session"]["FP1"] == pytest.approx(0.36, rel=0.2)
    assert found["session"]["FP2"] == pytest.approx(0.04, rel=0.5)
    assert found["session"]["FP3"] == pytest.approx(0.16, rel=0.2)


def test_the_best_weights_give_the_least_error_and_the_error_is_right():
    weekends = made_up(60, 3)
    rows = practice.test_paces(weekends, first=20)
    miss = rows.groupby("method")["miss"].mean()
    assert miss["b"] < miss["b20"] and miss["c"] < miss["a"] and miss["c"] < miss["b"]
    inside = rows.groupby("method")["inside"].mean()
    assert inside[["b", "b20"]].between(0.86, 0.94).all()  # 40 races of 22 cars: 1% of error, and the variances
    # The error used now also holds the noise of the fastest car, common to all, so it is too wide here.
    assert (inside[["a", "c", "d"]] > 0.94).all()
    gaps = pd.DataFrame({w.race: w.pace - w.pace.mean() for w in weekends})
    alone = np.sqrt(gaps.var(axis=1).mean())  # without that noise
    assert alone < practice.pace_now(weekends)["error"].mean() / 1.1


def test_the_shift_of_a_team_is_recovered_and_pulled_with_few_races():
    team = {name: 0.0 for name in TEAMS.unique()} | {"team0": 0.8, "team1": -0.8}
    weekends = made_up(40, 4, team=team)
    tables = [practice.source_errors(weekends, i) for i in range(40)]
    many = practice.team_shifts(weekends, practice.shift_variances(tables))
    few = practice.team_shifts(weekends[:3], practice.shift_variances(tables[:3]))
    assert many.loc["team0", "mean"] == pytest.approx(0.8, abs=0.2)
    assert many.loc["team1", "mean"] == pytest.approx(-0.8, abs=0.2)
    assert (few["mean"].abs() <= few["raw"].abs()).all() and (few["kept"] < many["kept"]).all()
    rows = practice.test_paces(weekends, first=10)
    assert practice.difference(rows, "d", "c")[1] < 0


def test_nothing_known_after_a_race_changes_its_prediction():
    weekends = made_up(8, 5)
    other = weekends[:5] + made_up(8, 6)[5:]
    other[5].practice = weekends[5].practice
    cars = list(TEAMS.index)
    one, two = practice.predict(weekends, 5, cars), practice.predict(other, 5, cars)
    for method in one:
        pd.testing.assert_frame_equal(one[method], two[method])


def test_groups_without_differences_are_pulled_to_zero():
    rng = np.random.default_rng(7)
    values = pd.DataFrame({"group": np.repeat(range(20), 10), "value": rng.normal(0, 1, 200)})
    assert (practice.shrunk_means(values)["kept"] < 0.5).all()


def test_sessions_without_a_common_car_are_an_error():
    table = pd.DataFrame({"FP1": [1.0, 2.0, np.nan, np.nan], "FP2": [np.nan, np.nan, 1.0, 2.0]})
    with pytest.raises(ValueError, match="share no car"):
        practice.combine(table, dict.fromkeys(table.index, np.eye(2)))
    table.loc[4] = [np.nan, 3.0]
    assert list(practice.linked(table).index) == [2, 3, 4]


def test_the_pace_used_now_is_that_of_the_simulator():
    races = ["2026_hungaroring", "2026_spielberg", "2026_austin"]
    if not set(races) <= set(files.stored_races()):
        pytest.skip("the races are not stored")
    tables = {race: files.load_lap_table(race) for race in races}
    expected = calibration.pace_in_races(tables)
    runs = pd.DataFrame({"car": 1, "session": "FP1", "compound": "HARD", "age": 1.0}, index=range(12))
    runs["lap_time_s"] = 80.0
    weekends = [practice.weekend(race, runs, table, TEAMS) for race, table in tables.items()]
    found = practice.pace_now(weekends)
    pd.testing.assert_frame_equal(found, expected[["gap_s", "error"]], check_names=False)

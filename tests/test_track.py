"""Traffic, overtaking, and track status of a single car, and the fits they come from."""

import numpy as np
import pandas as pd
import pytest

from pitwall import calibration, track
from pitwall.state import GREEN, SAFETY_CAR, VSC


def test_r2_traffic_disappears_at_its_reach():
    assert track.traffic(np.inf, 0.5, 2.0) == 0  # the first car
    assert track.traffic(2.0, 0.5, 2.0) == 0
    assert track.traffic(5.0, 0.5, 2.0) == 0
    assert track.traffic(0.0, 0.5, 2.0) == 0.5
    assert track.traffic(1.0, 0.5, 2.0) == 0.125
    assert track.traffic(2.0 - 1e-6, 0.5, 2.0) < 1e-12  # continuous


def test_overtaking_is_easier_with_more_margin():
    assert track.overtake_probability(1.2, 1.2, 0.3) == 0.5
    assert track.overtake_probability(1.5, 1.2, 0.3) == pytest.approx(1 / (1 + np.exp(-1)))
    assert track.overtake_probability(0.0, -np.inf, 1.0) == 1


def test_gaps_shrink_behind_the_safety_car_but_never_grow():
    assert track.gap_behind_safety_car(21.0, 1.0, 0.25) == 6.0
    assert track.gap_behind_safety_car(0.6, 1.0, 0.25) == 0.6


def test_next_status_follows_its_row_and_the_last_age_holds():
    changes = np.zeros((3, 2, 3))
    changes[:, 0] = np.eye(3)
    changes[:, 1] = [0.5, 0.3, 0.2]
    for age in (1, 7):
        found = [track.next_status(w, VSC, age, changes) for w in (0.49, 0.51, 0.79, 0.81)]
        assert found == [GREEN, VSC, VSC, SAFETY_CAR]
    assert track.next_status(0.99, GREEN, 0, changes) == GREEN


def rates(**changes):
    values = {
        "green_to_vsc": 0.02,
        "green_to_safety_car": {"first_lap": 0.1, "later": 0.01},
        "vsc_to_green": {"after_1_lap": 0.7, "later": 1.0},
        "vsc_to_safety_car": 0.03,
        "safety_car_to_green": {
            "after_1_laps": 0.0,
            "after_2_laps": 0.3,
            "after_3_laps": 0.5,
            "later": 0.6,
        },
    }
    return values | changes


def test_table_of_track_changes():
    table = calibration.status_changes(rates())
    np.testing.assert_allclose(table.sum(axis=-1), 1)
    np.testing.assert_array_equal(table[:, 0], np.eye(3))  # nothing changes before the start
    np.testing.assert_allclose(table[GREEN, 1], [0.88, 0.02, 0.1])
    np.testing.assert_allclose(table[GREEN, 4], [0.97, 0.02, 0.01])
    np.testing.assert_allclose(table[SAFETY_CAR, 1:, GREEN], [0, 0.3, 0.5, 0.6])
    # Leaving is more than certain here, so it is shared out and nothing is left.
    np.testing.assert_allclose(table[VSC, 2], [1 / 1.03, 0, 0.03 / 1.03])
    several = calibration.status_changes(
        rates(green_to_vsc=np.array([0.02, 0.05])),
    )
    np.testing.assert_allclose(several[0], table)
    assert several[1, GREEN, 3, VSC] == 0.05


@pytest.fixture
def history():
    """A dry race of 10 laps with a VSC that becomes a safety car, and another one that is wet."""
    messages = [
        (1, "VSC DEPLOYED", 3),
        (2, "SAFETY CAR DEPLOYED", 4),
        (3, "SAFETY CAR IN THIS LAP", 7),
        (4, "VIRTUAL SAFETY CAR DEPLOYED", 9),
        (5, "VIRTUAL SAFETY CAR ENDING", 9),
    ]
    neutral = pd.DataFrame(messages, columns=["order", "message", "lap_number"])
    neutral["date"] = [f"2026-05-03T14:0{i}:00+00:00" for i in neutral["order"]]
    dates = ["2026-05-03", "2026-05-17"]
    return {
        "sessions": pd.DataFrame(
            {
                "year": 2026,
                "session_key": [1, 2],
                "date_start": [f"{date}T14:00:00+00:00" for date in dates],
                "red_flag": False,
                "wet": [False, True],
            }
        ),
        "neutralizations": neutral.assign(session_key=1),
        "results": pd.DataFrame(
            {
                "date": [dates[0]] * 4 + [dates[1]],
                "laps": [10, 9, 4, 0, 10],  # the second car was lapped
                "position_text": ["1", "2", "R", "W", "1"],
            }
        ),
    }


@pytest.mark.filterwarnings("ignore:invalid value")  # so short a race does not have every case
def test_status_of_each_lap_of_a_season(history):
    laps = calibration.season_laps(history)
    assert laps["lap"].tolist() == list(range(1, 11))  # only the dry race
    # Laps 5 to 7 start under the safety car. The last VSC does not cover the start of any lap.
    assert laps["status"].tolist() == [0, 0, 0, 1, 2, 2, 2, 0, 0, 0]
    assert laps["age"].tolist() == [0, 1, 2, 3, 1, 1, 2, 3, 1, 2]
    assert laps["running"].tolist() == [3] * 5 + [2] * 4 + [1]  # the car out starts lap 5
    assert laps["retired"].tolist() == [0] * 4 + [1] + [0] * 5
    found = calibration.season_rates(laps, laps)
    assert found["green_to_vsc"]["value"] == 0.2  # laps 2, 3, 4, 9, and 10 come after a green one
    assert found["vsc_to_safety_car"]["value"] == 1
    assert found["safety_car_to_green"]["after_3_laps"]["value"] == 1
    assert found["retirement"]["value"] == pytest.approx(1 / 24, abs=1e-5)


@pytest.mark.filterwarnings("ignore:invalid value")
def test_only_vscs_and_retirements_come_from_the_last_season(history):
    """A quiet season next to the one of the test: 3 cars on 10 green laps."""
    laps = calibration.season_laps(history)
    quiet = laps.assign(status=0, before=0, age=np.arange(10), running=3, retired=0)
    found = calibration.season_rates(pd.concat([quiet, laps]), laps)
    assert found["green_to_vsc"]["value"] == 0.2  # with both seasons it would be 1 of 14
    assert found["retirement"]["value"] == pytest.approx(1 / 24, abs=1e-5)
    other = calibration.season_rates(pd.concat([quiet, laps]), quiet)
    assert other["green_to_vsc"]["value"] == other["retirement"]["value"] == 0
    assert other["vsc_to_safety_car"]["value"] == 1


def test_close_pairs_by_hand():
    """Without fuel or wear, car 1 takes 90 s and car 2, 89. It starts lap 2 at 1 s and is held at
    0.4 s, loses 1 s more on lap 3, and passes on lap 4. On lap 5 the first one stops."""
    H = {1: [90, 180, 270, 360, 470], 2: [91, 180.4, 270.8, 359.7, 448.7]}
    table = pd.DataFrame(
        [
            {"car": car, "lap": lap, "H": H[car][lap - 1], "pit_entry": car == 1 and lap == 5}
            for car in H
            for lap in range(1, 6)
        ]
    ).assign(track_status="green", pit_exit=False, tyre_doubtful=False, compound="HARD")
    table = table.assign(tyre_age=table["lap"], valid_for_gaps=True)
    results = pd.DataFrame({"driver_number": [1, 2], "laps": 5, "status": "Finished"})
    value = pd.Series({"base_1": 90.0, "base_2": 89.0, "fuel": 0.0, "wear_HARD": 0.0})
    fit = calibration.PaceFit(value.to_frame("value"), None, None, 0.0, 0.0, 0)
    pairs = calibration.close_pairs(table, results, fit)
    assert pairs["car"].tolist() == [2, 2, 2] and pairs["lap"].tolist() == [2, 3, 4]
    np.testing.assert_allclose(pairs["distance"], [1, 0.4, 0.8])
    np.testing.assert_allclose(pairs["margin"], [-0.4, -0.8, 0.3])
    np.testing.assert_allclose(pairs["expected"], [0, 0.6, 0.2])


def test_closing_and_vsc_ratio_recover_known_values():
    random = np.random.default_rng(2026)
    gaps = pd.DataFrame({"gap_before": random.uniform(0.3, 20, 300), "race": np.arange(300) % 5})
    gaps["gap_after"] = [track.gap_behind_safety_car(gap, 1.4, 0.2) for gap in gaps["gap_before"]]
    np.testing.assert_allclose(calibration.fit_closing(gaps)["value"], [1.4, 0.2], atol=1e-3)
    # At 1.4 times the green lap, 140 s of VSC cover what takes 100 s, so they cost 40 s.
    slowed = pd.DataFrame({"duration_s": [140.0, 70.0], "excess_s": [40.0, 20.0]})
    np.testing.assert_allclose(calibration.vsc_lap_ratio(slowed), [1.4, 0], atol=1e-12)


def generated_pairs(n, loss, midpoint, spread, noise, seed):
    """Pairs of cars drawn from the model itself, each lap apart from the others."""
    random = np.random.default_rng(seed)
    distance = random.uniform(0.3, 4, n)
    slower = loss * np.clip(1 - distance / calibration.TRAFFIC_REACH_S, 0, None) ** 2
    expected = random.normal(0.3, 0.8, n) - distance + 0.5
    margin = expected - slower - random.normal(0, noise, n)
    chance = 1 / (1 + np.exp(-(margin - midpoint) / spread))
    held = (margin > -0.5) & ~((margin > 0) & (random.uniform(size=n) < chance))
    margin = np.where(held, -0.5, margin)
    columns = {"car": np.arange(n) % 40, "distance": distance, "margin": margin}
    return pd.DataFrame(columns | {"expected": expected})


def test_encounters_recover_known_values_within_their_error():
    """Margin: 4 errors, for four values. The separation of 0.5 s is inside the 1 s that the fit takes
    as held up."""
    truth = np.array([0.5, 0.8, np.log(0.3), np.log(0.5)])
    pairs = generated_pairs(20_000, 0.5, 0.8, 0.3, 0.5, seed=1)
    found, covariance = calibration.fit_encounters(pairs)
    error = np.sqrt(np.diag(covariance))
    assert (error < 0.15).all(), error
    assert (np.abs(found - truth) < 4 * error).all(), (found, error)

"""One race told in order: Q15 and Q16, and the words."""

import re

import numpy as np
import pandas as pd
import pytest
from test_monte_carlo import CIRCUITS, calibrated

from pitwall import calibration, explain, monte_carlo, story
from pitwall.core_numba import simulate

pytestmark = pytest.mark.filterwarnings("ignore:tyres older")
SEED = 4


def with_pace(circuit, pace):
    """`before` is what `main.load_question` does with the pace, here with invented values."""
    race = calibrated(circuit)
    if pace == "before":
        cars = list(race.config["lap_time"]["base"]["cars"])
        other = pd.DataFrame({"gap_s": 0.05 * np.arange(len(cars)), "error": 0.5}, cars)
        race.config = calibration.with_other_pace(race.config, other)
    return race


@pytest.mark.parametrize("pace", ["race", "before"])
@pytest.mark.parametrize("circuit", CIRCUITS[2:])
def test_q15_the_race_told_is_the_one_that_was_counted(circuit, pace):
    """The counts come from the compiled core in a batch; the story, from the reference, alone."""
    race, first = with_pace(circuit, pace), 9_990
    scenarios = np.arange(first, first + 20)  # as in a batch in the middle of a run
    state, policy, parameters = monte_carlo.set_up(race, SEED, scenarios)
    marks = np.zeros((*state.H.shape, race.laps + 1), np.int8)
    result = simulate(state, policy, parameters, SEED, scenarios, stops=marks)
    status = monte_carlo.track_statuses(state, parameters, SEED, scenarios)
    cars = list(race.config["lap_time"]["base"]["cars"])
    _, fitted = explain.follow_track(state, policy, parameters, SEED, scenarios, 3)
    for n in range(len(scenarios)):
        told = story.picture(monte_carlo.one_race(race, SEED, first + n), race.places)
        assert told["track"][1:] == status[n, 2:].tolist()
        for i, car in enumerate(cars):
            assert (car in told["retired"]) == (not result.finished[n, i])
            assert told["stops"][car] == np.flatnonzero(marks[n, i]).tolist()
            if car not in told["retired"]:
                assert told["position"][car][-1] == result.position[n, i]
        compounds = [
            calibration.COMPOUNDS.index(told["compound"][cars[3]][lap - 1])
            for lap in told["stops"][cars[3]]
        ]
        assert compounds == fitted[n, told["stops"][cars[3]]].tolist()


@pytest.mark.parametrize("everything", [False, True])
def test_q16_the_positions_told_are_those_of_the_race(everything):
    """After each moment, the position is that of the table, and between two of them it does not change.
    Its own changes, one by one, add up to the change of position."""
    race = calibrated(CIRCUITS[2])
    for number in range(12):
        table = monte_carlo.one_race(race, SEED, number)
        told = story.picture(table, race.places)
        for car in (*list(told["grid"])[:3], *list(told["retired"])[:1]):
            real = table[table["car"] == car].set_index("lap")["position"]
            moments = story.tell(told, car, everything)
            assert [m["lap"] for m in moments] == sorted(m["lap"] for m in moments)
            position, by_lap = race.places[car], {}
            for moment in moments:
                if moment["car"] is None:
                    continue
                assert moment["position"] == told["position"][moment["car"]][moment["lap"] - 1]
                if moment["car"] == car and moment["kind"] != "retirement":
                    gained = sum(1 if swap["gained"] else -1 for swap in moment["changes"])
                    assert position - gained == moment["position"]
                    position = by_lap[moment["lap"]] = moment["position"]
                    said = re.findall(r"(\d+)(?:st|nd|rd|th)", moment["text"])
                    assert int(said[-1]) == position
            now = None
            running = real.iloc[:-1] if car in told["retired"] else real
            for lap, place in running.items():
                now = by_lap.get(lap, now)
                assert place == now
            ends = [m for m in moments if m["kind"] in ("finish", "retirement") and m["car"] == car]
            assert len(ends) == 1
            assert ends[0]["kind"] == ("retirement" if car in told["retired"] else "finish")


def invented():
    """Five laps and four cars. Car 1 starts 3rd; 2 retires on lap 3; 3 stops on lap 4; 1, on lap 5."""
    orders = {1: [2, 3, 1, 4], 2: [2, 1, 3, 4], 3: [1, 3, 4, 2], 4: [1, 4, 3], 5: [4, 1, 3]}
    stops, track = {(4, 3), (5, 1)}, {4: 2, 5: 2}
    rows = [
        {
            "lap": lap, "car": car, "position": place, "compound": "HARD" if lap == 5 else "SOFT",
            "stops": (lap, car) in stops, "track": track.get(lap, 0), "retires": (lap, car) == (3, 2),
        }
        for lap, order in orders.items()
        for place, car in enumerate(order, 1)
    ]  # fmt: skip
    return story.picture(pd.DataFrame(rows), pd.Series({1: 3, 2: 2, 3: 1, 4: 4}))


def test_the_sentences_of_an_invented_race():
    assert [moment["text"] for moment in story.tell(invented(), 1)] == [
        "Starts 3rd on soft tyres. It is still 3rd after lap 1.",
        "Lap 2: passes car 3. From 3rd to 2nd.",
        "Lap 3: gains the place of car 2 (retired). From 2nd to 1st.",
        "Laps 4 to 5: safety car.",
        "Lap 4: car 3 stops for soft tyres. From 2nd to 3rd.",
        "Lap 5: stops for hard tyres; falls behind car 4. From 1st to 2nd.",
        "Finishes 2nd after 5 laps, with 1 stop.",
    ]
    whole = [moment["text"] for moment in story.tell(invented(), 1, everything=True)]
    assert "Lap 3: car 2 retires, when it was 1st." in whole
    assert story.tell(invented(), 2)[-1]["text"] == "Lap 3: retires, when it was 1st."
    names = {1: "Ann", 2: "Bob", 3: "Cat", 4: "Dan"}
    assert "passes Cat" in story.tell(invented(), 1, names=names)[1]["text"]


def test_only_the_rivals_within_two_places_are_close():
    rows = [
        {
            "lap": lap, "car": car, "position": car, "compound": "HARD", "stops": False, "track": 0,
            "retires": lap == 2 and car > 2,
        }
        for lap in (1, 2)
        for car in (1, 2, 3, 4)
    ]  # fmt: skip
    race = story.picture(pd.DataFrame(rows), pd.Series({car: car for car in (1, 2, 3, 4)}))
    named = [m["car"] for m in story.tell(race, 1) if m["kind"] == "rival retirement"]
    assert named == [3]


def made(laps, cars=5, **more):
    """A race where nothing changes, except for `more`."""
    each = range(1, cars + 1)
    race = {
        "laps": laps, "grid": {car: car for car in each}, "position": {car: [car] * laps for car in each},
        "compound": {car: ["SOFT"] * laps for car in each}, "stops": {car: [] for car in each},
        "retired": {}, "track": [0] * laps,
    }  # fmt: skip
    return race | more


def test_a_retirement_on_lap_1_of_a_car_behind_is_told():
    """Car 3 is close to car 1, and car 5 is not."""
    race = made(2, retired={3: 1, 5: 1})
    race["position"] |= {3: [4], 5: [5], 4: [3, 3]}
    three, five = "Lap 1: car 3 retires.", "Lap 1: car 5 retires."
    for everything, expected in ((False, [three]), (True, [three, five])):
        moments = story.tell(race, 1, everything)
        assert [m["text"] for m in moments if m["kind"] == "rival retirement"] == expected


def test_a_stop_on_the_lap_of_the_retirement_is_told():
    race = made(3, retired={1: 2})
    race["stops"][1] = [2]
    race["position"] |= {1: [1, 5], 2: [2, 1, 1], 3: [3, 2, 2], 4: [4, 3, 3], 5: [5, 4, 4]}
    race["compound"][1] = ["SOFT", "HARD"]
    text = "stops for hard tyres and retires, when it was 1st."
    assert story.tell(race, 1)[-1]["text"] == f"Lap 2: {text}"
    assert f"Lap 2: car 1 {text}" in [m["text"] for m in story.tell(race, 5, everything=True)]


def test_a_rival_is_close_by_its_place_before_the_lap():
    """Car 5 stops 2 places behind car 3, and comes out next to car 8, which it was far from."""
    race = made(2, cars=9)
    race["position"] |= {5: [5, 8], 6: [6, 5], 7: [7, 6], 8: [8, 7]}
    race["stops"][5] = [2]
    told = {
        car: [m["car"] for m in story.tell(race, car) if m["kind"] == "rival stop"]
        for car in (3, 9)
    }
    assert told == {3: [5], 9: []}


def test_why_each_place_changes():
    race = invented()
    assert story.changes(race, 1, 5) == [{"car": 4, "gained": False, "why": "own stop"}]
    assert story.changes(race, 4, 4) == [{"car": 3, "gained": True, "why": "rival stop"}]
    assert story.changes(race, 4, 3) == [{"car": 2, "gained": True, "why": "retirement"}]
    assert story.changes(race, 2, 1) == [{"car": 3, "gained": True, "why": "start"}]


def test_ordinals():
    assert [story.ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 22)] == [
        "1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd",
    ]  # fmt: skip

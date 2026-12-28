"""What has to happen for a car to reach a target: Q1 to Q6 and Q17."""

import json
import tracemalloc

import numpy as np
import pandas as pd
import pytest
from test_monte_carlo import CIRCUITS, calibrated, load_main

from pitwall import explain, monte_carlo, story
from pitwall.explain import DECISIONS, Event, Tally
from pitwall.io import files

pytestmark = pytest.mark.filterwarnings("ignore:tyres older")
SEED = 4


def by_hand(told, car, limits, relative, cars, laps):
    """The events of one race from its picture, one by one."""
    found = {f"{story.ordinal(told['position'][car][0])} after lap 1"}
    track = [0, *told["track"]]
    for name, status in (("safety car", 2), ("VSC", 1)):
        for third in range(3):
            numbers = [t for t in range(1, laps + 1) if (t - 1) * 3 // laps == third]
            if any(track[t] == status and track[t - 1] != status for t in numbers):
                found.add(f"{name} starts on laps {numbers[0]} to {numbers[-1]}")
    if not any(track):
        found.add("no safety car and no VSC")
    found |= {f"car {other} retires" for other in told["retired"] if other != car}
    for i, other in enumerate(cars):
        if relative[i] <= limits[0, i]:
            found.add(f"car {other} in the fastest third of its pace")
        if relative[i] >= limits[1, i]:
            found.add(f"car {other} in the slowest third of its pace")
    stops = told["stops"][car]
    found.add(f"{len(stops)} stop{'' if len(stops) == 1 else 's'}")
    for k, lap in enumerate(stops, 1):
        first = lap // 5 * 5
        found.add(f"{story.ordinal(k)} stop on laps {max(first, 1)} to {first + 4}")
        found.add(f"{story.ordinal(k)} stop for {told['compound'][car][lap - 1].lower()}s")
    return found


def test_q1_the_counts_are_those_of_the_races_one_by_one():
    race, n = calibrated(CIRCUITS[2]), 60
    cars = list(race.config["lap_time"]["base"]["cars"])
    car = cars[1]  # it starts second
    limits = explain.pace_limits(race, SEED, n)
    base = monte_carlo.set_up(race, SEED, np.arange(n))[2].base
    relative = base - base.mean(axis=1, keepdims=True)
    np.testing.assert_allclose((relative <= limits[0]).mean(axis=0), 1 / 3, atol=1 / n)
    seen, reach, finish, ahead = [], [], [], dict.fromkeys(cars, 0)
    for number in range(n):
        table = monte_carlo.one_race(race, SEED, number)
        told = story.picture(table, race.places)
        seen.append(by_hand(told, car, limits, relative[number], cars, race.laps))
        out = sorted(told["retired"], key=lambda c: told["retired"][c], reverse=True)
        end = {c: told["position"][c][-1] for c in cars if c not in out}
        last = table.sort_values("lap").drop_duplicates("car", keep="last").set_index("car")["H"]
        end |= {c: len(end) + 1 + i for i, c in enumerate(sorted(out, key=lambda c: -last[c]))}
        reach.append(end[car] <= 3)
        finish.append(car not in told["retired"])
        for other in cars:
            ahead[other] += end[other] < end[car]
    found = explain.explain(race, car, "podium", n, SEED)
    reach, finish = np.array(reach), np.array(finish)
    assert found["reached"] == reach.sum() and found["finished"] == finish.sum()
    assert found["scenarios"].tolist() == np.flatnonzero(reach).tolist()
    assert {c: round(share * n) for c, share in found["ahead"].items()} == {
        c: times for c, times in ahead.items() if c != car
    }
    expected = sorted((c for c in cars if c != car), key=lambda c: -ahead[c])[:8]
    assert found["rivals"] == expected
    for row in found["events"].itertuples():
        group = finish if row.decision else np.ones(n, bool)
        has = np.array([row.event in events for events in seen])
        assert row.races == (has & reach & group).sum(), row.event
        assert row.in_general == pytest.approx(has[group].mean()), row.event
    assert set.union(*seen) <= set(found["events"]["event"])


def test_q1_and_q17_the_size_of_the_batch_changes_nothing():
    race = calibrated(CIRCUITS[2])
    car = next(iter(race.config["lap_time"]["base"]["cars"]))
    one, other = (explain.explain(race, car, "win", 900, SEED, batch=size) for size in (900, 250))
    for name in ("events", "pairs", "stop_laps"):
        pd.testing.assert_frame_equal(one[name], other[name])
    np.testing.assert_array_equal(one["scenarios"], other["scenarios"])
    assert one["races"] == other["races"] and len(one["races"]) == 5
    assert one["rivals"] == other["rivals"]


def test_the_main_rivals_of_a_car_that_starts_first_are_not_chosen_by_the_grid():
    race = calibrated(CIRCUITS[2])
    cars = list(race.config["lap_time"]["base"]["cars"])
    result = monte_carlo.simulate(
        *monte_carlo.set_up(race, SEED, np.arange(500)), SEED, np.arange(500)
    )
    times = (result.position < result.position[:, [0]]).sum(axis=0)
    found = explain.explain(race, cars[0], "win", 500, SEED)["rivals"]
    assert found == [cars[i] for i in np.argsort(-times, kind="stable") if i][:8]


@pytest.mark.parametrize("circuit", CIRCUITS)
def test_q2_the_compiled_track_status_is_that_of_monte_carlo(circuit):
    race, scenarios = calibrated(circuit), np.arange(300, 900)
    state, policy, parameters = monte_carlo.set_up(race, SEED, scenarios)
    found, _ = explain.follow_track(state, policy, parameters, SEED, scenarios, 0)
    expected = monte_carlo.track_statuses(state, parameters, SEED, scenarios)
    np.testing.assert_array_equal(found, expected)
    assert set(np.unique(found)) == {0, 1, 2}


def counts(random, repetitions, n, target, general, ratio):
    """Invented races where an event happens `ratio` times more often with the target."""
    reach = random.binomial(n, target, repetitions)
    both = random.binomial(reach, general * ratio)
    rest = (general - target * general * ratio) / (1 - target)  # without the target
    return both, both + random.binomial(n - reach, rest), reach


@pytest.mark.parametrize("ratio", [1.0, 2.0])
def test_q3_the_interval_holds_the_true_ratio(ratio):
    """In 95% of 1,000 repetitions, ± 2.1 points: 3 deviations of that proportion."""
    both, event, reach = counts(np.random.default_rng(1), 1000, 20_000, 0.1, 0.2, ratio)
    found = explain.compare(both, event, reach, 20_000)
    inside = found["low"].le(ratio) & found["high"].ge(ratio)
    assert inside.mean() == pytest.approx(0.95, abs=0.021)


def test_q4_events_without_relation_are_marked():
    """At least one of 100 is left unmarked in 5% of 1,000 repetitions at most, plus 3 deviations."""
    random, wrong, planted = np.random.default_rng(2), 0, 0
    for _ in range(1000):
        reach = random.binomial(20_000, 0.1)
        general = random.uniform(0.05, 0.6, 100)
        both = random.binomial(reach, general)
        event = both + random.binomial(20_000 - reach, general)
        both[0], event[0] = random.binomial(reach, 0.4), random.binomial(20_000, 0.3)
        clear = explain.compare(both, event, reach, 20_000)["clear"]
        planted += clear[0]
        wrong += clear[1:].any()
    assert wrong / 1000 <= 0.05 + 3 * np.sqrt(0.05 * 0.95 / 1000)
    assert planted > 990


def test_an_event_that_is_rare_or_never_comes_with_the_target():
    found = explain.compare([0, 1, 0, 500], [3000, 40, 0, 10_000], 500, 10_000)
    assert found["enough"].tolist() == [True, False, False, True]
    assert found["clear"].tolist() == [True, False, False, False]  # the last one always happens
    assert found["ratio"][0] == 0 and found["low"][0] == 0 and 0 < found["high"][0] < 0.1


def test_an_event_that_never_comes_with_the_target_is_not_less_clear_than_one_that_comes_once():
    found = explain.compare([0, 1], [4000, 4000], 1000, 100_000, looked=100)
    assert found["clear"].tolist() == [True, True]
    # With 10 expected, none is seen by chance once in 22,000 times: not enough for 5,000 events.
    assert not explain.compare(0, [1000], 1000, 100_000, looked=5000)["clear"][0]


def test_the_importance_has_no_sign():
    found = explain.compare([10, 90], [5000, 5000], 100, 10_000)
    np.testing.assert_allclose(found["importance"], [40, 40])


def test_the_decisions_are_only_compared_among_the_races_that_finish():
    events = [Event("track", None, "a", None), Event(DECISIONS, 1, "b", "stops")]
    tally, ones = Tally(), np.ones((2, 2), int)
    tally.counts = {"all": 1000, "target": 100, "finish": 800, "both": 80}
    tally.pairs = {"all": 500 * ones, "target": 50 * ones, "finish": 400 * ones, "both": 60 * ones}
    table = explain.event_table(events, tally)
    assert table["with_target"].tolist() == [0.5, 0.75] and table["in_general"].tolist() == [
        0.5,
        0.5,
    ]


def test_q5_the_warning_and_the_races_needed():
    assert explain.races_needed(1000, 5000) is None
    few = explain.races_needed(100, 10_000)
    assert few["value"] == 100_000 and few["least"] < 100_000 < few["most"]
    none = explain.races_needed(0, 10_000)
    high = monte_carlo.proportion_interval(0, 10_000)[1]
    assert none == {"least": int(np.ceil(1000 / high))}


def test_q5_no_race_reaches_the_target():
    race = calibrated(CIRCUITS[2])
    slowest = list(race.config["lap_time"]["base"]["cars"])[-1]
    found = explain.explain(race, slowest, "win", 200, SEED)
    assert found["reached"] == 0 and found["races"] == [] and len(found["pairs"]) == 0
    assert set(found["races_needed"]) == {"least"}
    files.json_ready(found)


def test_q5_pairs():
    """Only between events that say different things, both more frequent, and with enough races."""
    events = [
        Event("track", None, "a", None),
        Event("track", None, "b", None),
        Event("pace", 1, "c", None),
        Event("pace", 2, "d", None),
        Event("pace", 3, "e", None),
    ]
    table = pd.DataFrame({"shown": True, "clear": [True] * 4 + [False], "ratio": [2, 2, 2, 0.5, 2]})
    tally = Tally()
    tally.counts = {"all": 10_000, "target": 1000, "finish": 9000, "both": 900}
    tally.pairs = {"all": np.full((5, 5), 1500), "target": np.full((5, 5), 300)}
    tally.pairs["target"][1, 2] = 99
    found = explain.pair_table(events, table, tally)
    assert found[["event", "and"]].to_numpy().tolist() == [["a", "c"]]
    assert found["ratio"][0] == pytest.approx(2)
    # With a decision, only the races where the car finishes count.
    events[2] = Event(DECISIONS, 1, "c", "stops")
    tally.pairs |= {"both": np.full((5, 5), 200), "finish": np.full((5, 5), 1000)}
    pair = explain.pair_table(events, table, tally).iloc[0]
    assert (pair["races"], pair["with_target"], pair["in_general"]) == (200, 200 / 900, 1000 / 9000)
    tally.counts["target"] = 999
    assert len(explain.pair_table(events, table, tally)) == 0


def test_q6_the_memory_does_not_grow_with_the_races(monkeypatch):
    """At its peak, with 2 batches and with 6, apart from the numbers saved. Margin: 2%, for the small
    objects of Python; one more batch would be over 100%. What is bounded by 10,000 races is bounded
    here by fewer, to reach the limit in both."""
    monkeypatch.setattr(explain, "BATCH", 500)
    monkeypatch.setattr(explain, "CANDIDATES", 50)
    race = calibrated(CIRCUITS[2])
    car = next(iter(race.config["lap_time"]["base"]["cars"]))
    explain.explain(race, car, "win", 500, SEED, batch=500)  # to compile
    peak = []
    for batches in (2, 6):
        tracemalloc.start()
        found = explain.explain(race, car, "win", 500 * batches, SEED, batch=500)
        peak.append(tracemalloc.get_traced_memory()[1] - found["scenarios"].nbytes)
        tracemalloc.stop()
    assert peak[1] == pytest.approx(peak[0], rel=0.02)


def test_q17_the_most_typical_races_by_hand():
    """Two groups: `x`, with one question of two events, and `y`, with one of one event."""
    events = [
        Event("x", None, "a", "first"),
        Event("x", None, "b", "first"),
        Event("y", None, "c", "second"),
        Event("y", None, "d", None),  # it answers nothing
    ]
    happened = np.array([[1, 0, 0, 1], [1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 1]], bool)
    # a: 2 of 4, b: 1, none: 1. c: 1 of 4, not c: 3.
    expected = [(0.5 + 0.75) / 2, (0.5 + 0.75) / 2, (0.25 + 0.75) / 2, (0.25 + 0.25) / 2]
    np.testing.assert_allclose(explain.typical_scores(events, happened), expected)


def test_q17_if_level_the_lowest_number_goes_first():
    score, numbers = np.array([0.5, 0.7, 0.7 + 1e-15, 0.7, 0.9]), np.array([1, 9, 8, 3, 20])
    assert numbers[explain.most_typical(score, numbers)].tolist() == [20, 3, 8]


def test_a_safety_car_after_a_vsc_also_starts():
    """Nine laps, after an empty lap 0. The columns are the thirds of the safety car, and of the VSC."""
    status = np.array([[0, 0, 1, 2, 2, 0, 0, 0, 1, 1], [0, 0, 0, 0, 2, 1, 1, 2, 0, 0]])
    expected = [[1, 0, 0, 1, 0, 1], [0, 1, 1, 0, 1, 0]]
    np.testing.assert_array_equal(explain.track_starts(status), np.array(expected, bool))


def test_q17_the_races_shown_follow_the_rule():
    race = calibrated(CIRCUITS[2])
    cars = list(race.config["lap_time"]["base"]["cars"])
    found = explain.explain(race, cars[0], "podium", 400, SEED)
    events = explain.event_list(cars, cars[0], race.laps)
    limits = explain.pace_limits(race, SEED, 400)
    reached = found["scenarios"]
    happened = explain.observe(race, cars[0], events, limits, SEED, reached).happened
    used = [i for i, e in enumerate(events) if e.car in (None, cars[0], *found["rivals"])]
    score = explain.typical_scores([events[i] for i in used], happened[:, used])
    best = sorted(zip(-score.round(12), reached))[:3]
    shown = [one["scenario"] for one in found["races"]]
    assert shown[:3] == [number for _, number in best]
    assert len(set(shown)) == 5 and set(shown) <= set(reached)
    assert [one["why"].split(",")[0] for one in found["races"]] == ["typical"] * 3 + [
        "at random"
    ] * 2


def test_q17_with_five_races_all_of_them_are_shown_once():
    race = calibrated(CIRCUITS[2])
    cars = list(race.config["lap_time"]["base"]["cars"])
    events, reached = explain.event_list(cars, cars[0], race.laps), np.array([3, 8, 20, 21, 40])
    limits, share = explain.pace_limits(race, SEED, 100), np.zeros(len(events))
    for seed in range(5):
        found = explain.races_to_show(
            race, cars[0], events, limits, seed, reached, cars[1:9], share
        )
        assert sorted(one["scenario"] for one in found) == reached.tolist()


def test_the_command_with_very_few_races_that_reach_the_target(tmp_path, monkeypatch, capsys):
    """No event can be judged, but the races are shown and saved."""
    main, race = load_main(), calibrated(CIRCUITS[2])
    car = next(iter(race.config["lap_time"]["base"]["cars"]))
    monkeypatch.setattr(main, "load_question", lambda circuit, pace: (race, [87]))
    monkeypatch.setattr(files, "ANSWERS_DIR", tmp_path / "results" / "questions")
    command = ["main.py", "explain", "--circuit", "austin", "--car", str(car), "--target", "win"]
    monkeypatch.setattr("sys.argv", [*command, "-N", "25"])
    main.main()
    screen = capsys.readouterr().out
    saved = files.load_answer(f"explain_austin_car{car}_win_race_N25_seed0")
    assert 0 < saved["reached"] < 10 and len(saved["races"]) == min(5, saved["reached"])
    assert "too few races to tell" in screen and f"Race {saved['races'][0]['scenario']}," in screen
    assert saved["warnings"]["left_out"] == [87] and "same race" in saved["warnings"]["parameters"]


@pytest.mark.parametrize("pace", ["race", "before"])
def test_the_commands_use_the_pace_that_was_asked_for(pace, tmp_path, monkeypatch, capsys):
    """With the real data, the race told is the one that was counted, with the cars of that pace."""
    if "2026_austin" not in files.stored_races() or not files.has_history():
        pytest.skip("no stored data: run `python main.py data`")
    monkeypatch.setattr(files, "ANSWERS_DIR", tmp_path / "results" / "questions")
    main, options = load_main(), ["--circuit", "austin", "--car", "1", "--pace", pace]
    race, left_out = main.load_question("austin", pace)
    used, written = (
        config["lap_time"]["base"]["cars"][1]["value"]
        for config in (race.config, files.load_config("2026_austin"))
    )
    assert (used == written) == (pace == "race")
    assert left_out == ([87] if pace == "race" else [])
    command = ["main.py", "explain", *options, "--target", "podium", "-N", "200"]
    monkeypatch.setattr("sys.argv", command)
    main.main()
    one = files.load_answer(f"explain_austin_car1_podium_{pace}_N200_seed0")["races"][0]
    number = one["scenario"]
    monkeypatch.setattr("sys.argv", ["main.py", "story", *options, "--scenario", str(number)])
    main.main()
    told = files.load_answer(f"story_austin_car1_race{number}_{pace}_seed0")
    assert told["race"] == one["race"] and told["pace"] == pace and told["all"] is False
    assert len(told["race"]["grid"]) == (21 if pace == "race" else 22)
    assert "M2" in told["warnings"]["known_limits"]


def test_the_targets():
    assert [explain.target_position(t) for t in ("win", "podium", "points", "6", 1)] == [
        1,
        3,
        10,
        6,
        1,
    ]
    for wrong in ("0", "-1", "first", "2.5"):
        with pytest.raises(ValueError):
            explain.target_position(wrong)


def test_the_commands_save_what_they_show(tmp_path, monkeypatch, capsys):
    main, race = load_main(), calibrated(CIRCUITS[2])
    car = next(iter(race.config["lap_time"]["base"]["cars"]))
    monkeypatch.setattr(main, "load_question", lambda circuit, pace: (race, []))
    monkeypatch.setattr(files, "ANSWERS_DIR", tmp_path / "results" / "questions")
    options = ["--circuit", "austin", "--car", str(car), "--seed", "4"]
    monkeypatch.setattr(
        "sys.argv", ["main.py", "explain", *options, "--target", "win", "-N", "300"]
    )
    main.main()
    screen = capsys.readouterr().out
    assert "not what causes it" in screen and "WARNING: fewer than 1000" in screen
    assert "not a prediction" in screen
    saved = files.load_answer(f"explain_austin_car{car}_win_race_N300_seed4")
    direct = explain.explain(race, car, "win", 300, 4)
    assert saved["scenarios"] == direct["scenarios"].tolist()
    assert saved["events"] == json.loads(json.dumps(files.json_ready(direct["events"])))
    one = saved["races"][0]
    assert f"--scenario {one['scenario']} " in screen
    number = str(one["scenario"])
    monkeypatch.setattr("sys.argv", ["main.py", "story", *options, "--scenario", number])
    main.main()
    screen = capsys.readouterr().out
    assert "This is a simulated race, not a real one." in screen
    told = files.load_answer(f"story_austin_car{car}_race{number}_race_seed4")
    assert told["race"] == one["race"] and told["moments"] == one["moments"]
    assert all(moment["text"] in screen for moment in told["moments"])
    assert told["race"]["position"][str(car)][-1] == 1

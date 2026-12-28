"""Following a real race: W1 to W4, the pace corrected during the race, and what is told."""

import argparse
from dataclasses import fields

import numpy as np
import pandas as pd
import pytest
from test_monte_carlo import calibrated, load_main

from pitwall import calibration, policies, tracking
from pitwall.engines import compare, rollout
from pitwall.io import files
from pitwall.state import (
    CONTINUE,
    GREEN,
    HARD,
    PIT_HARD,
    PIT_MEDIUM,
    PIT_SOFT,
    SAFETY_CAR,
    VSC,
    State,
)

RACES = ("2026_hungaroring", "2026_spielberg", "2026_austin", "2026_catalunya")
SECTORS = ["duration_sector_1", "duration_sector_2", "duration_sector_3"]
SEED = compare.seed_of_engine(0, 0)


def dates(text):
    return pd.to_datetime(text, format="ISO8601", utc=True)


class Followed:
    """A stored race, followed with the functions of `main.py pitwall`."""

    def __init__(self, race):
        if race not in files.stored_races() or not files.has_raw(race):
            pytest.skip("no stored data: run `python main.py data`")
        self.race, self.raw = race, files.load_raw(race)
        self.table = files.load_lap_table(race)
        self.config = files.load_config(race)
        self.laps = int(self.raw["results"]["laps"].max())
        self.cars = sorted(self.raw["results"]["driver_number"])
        self.mean = policies.mean_parameters(self.config, self.laps)

    def at(self, car, lap, raw=None, moment=None):
        """What is known and the state when `car` decides `lap`, or at another moment."""
        raw = self.raw if raw is None else raw
        moments = tracking.decision_moments(raw, car)
        if moment is not None:
            moments[lap] = moment
        known = tracking.known_at(raw, moments[lap])
        table = calibration.build_lap_table(self.race, known)
        return table, tracking.track(known, table, self.cars, car, lap, moments, self.mean)


@pytest.fixture(scope="module", params=RACES)
def followed(request):
    return Followed(request.param)


@pytest.fixture(scope="module")
def hungary():
    return Followed(RACES[0])


def without_future(raw, moment):
    """The tables of a race with all that happened after `moment` deleted, and a false result. It is
    written apart from `known_at`, from the clock of each row."""
    laps = raw["laps"].copy()
    start = dates(laps["date_start"])
    lap_end = start + pd.to_timedelta(laps["lap_duration"], unit="s")
    times = laps[SECTORS].copy()
    for name in SECTORS:  # a lost sector does not hide when the others ended
        rest = times.drop(columns=name).sum(axis=1, skipna=False)
        times[name] = times[name].fillna(laps["lap_duration"] - rest)
    for i, name in enumerate(SECTORS):
        end = start + pd.to_timedelta(times[SECTORS[: i + 1]].sum(axis=1, skipna=False), unit="s")
        # Without two sectors, the other cannot be placed, but it is known once the lap is over.
        laps.loc[~((end <= moment) | (lap_end <= moment)), name] = np.nan
    laps.loc[~(lap_end <= moment), "lap_duration"] = np.nan
    laps = laps[start <= moment]
    cars = raw["results"][["driver_id", "driver_number"]]
    starts = raw["laps"].assign(start=start)[["driver_number", "lap_number", "start"]]
    official = raw["jolpica_laps"].merge(cars, on="driver_id").merge(starts, how="left")
    after = official["start"] + pd.to_timedelta(official["lap_time_s"], unit="s") > moment
    official = raw["jolpica_laps"][~after.to_numpy()]
    stops = raw["pit_stops"]
    entered = dates(stops["date"]) - pd.to_timedelta(stops["lane_duration"], unit="s")
    control = raw["race_control"]
    # The last tyres seen of each car, on laps that it has started and out of the pits, have no end yet.
    inside = stops[(entered <= moment) & (dates(stops["date"]) > moment)]
    unseen = set(zip(inside["driver_number"], inside["lap_number"] + 1))
    begun = set(zip(laps["driver_number"], laps["lap_number"])) - unseen
    stints = raw["stints"].sort_values("lap_start")
    stints = stints[[key in begun for key in zip(stints["driver_number"], stints["lap_start"])]].copy()
    current = stints["driver_number"].map(laps.groupby("driver_number")["lap_number"].max())
    stints.loc[stints["lap_end"] >= current, "lap_end"] = 99
    results = raw["results"].assign(
        position=raw["results"]["position"].to_numpy()[::-1], laps=1, status="Retired", race_time_s=1.0
    )
    return raw | {
        "laps": laps,
        "jolpica_laps": official,
        "pit_stops": stops[entered <= moment],
        "stints": stints,
        "race_control": control[dates(control["date"]) <= moment],
        "gaps": raw["gaps"].iloc[:0],
        "results": results,
    }


def same_state(one, other):
    return all(np.array_equal(getattr(one, f.name), getattr(other, f.name)) for f in fields(State))


# W1


@pytest.mark.parametrize("car", [1, 63, 87])
def test_w1_the_state_and_the_pace_do_not_use_the_future(followed, car):
    """Every seventh lap, and those around the stops of the car: the future is deleted, and the results
    are false."""
    moments = tracking.decision_moments(followed.raw, car)
    mine = followed.table[(followed.table["car"] == car) & followed.table["pit_exit"]]["lap"]
    some = {*moments.index[::7], *mine, *(mine + 1)} & set(moments.index)
    config = calibrated(followed.race).config
    for lap in sorted(some):
        table, tracked = followed.at(car, lap)
        cut = without_future(followed.raw, moments[lap])
        cut_table, cut_tracked = followed.at(car, lap, cut, moments[lap])
        assert same_state(tracked.state, cut_tracked.state), lap
        assert tracked.missing == cut_tracked.missing
        pace, cut_pace = (tracking.correct_pace(config, t[t["clean"]]) for t in (table, cut_table))
        assert pace == cut_pace


def test_deleting_the_future_keeps_the_laps_that_were_over(hungary):
    """The source may lose two sectors of a lap, as on three laps of Spa. The other one cannot be placed,
    but it is known once the lap is over, so the state has to be the same with and without the future."""
    laps = hungary.raw["laps"].copy()
    lost = (laps["driver_number"] == 41) & (laps["lap_number"] == 19)
    assert laps.loc[lost, ["lap_duration", *SECTORS]].notna().all(axis=None)
    laps.loc[lost, SECTORS[:2]] = np.nan
    raw, checked = hungary.raw | {"laps": laps}, 0
    end = dates(laps.loc[lost, "date_start"]) + pd.to_timedelta(laps.loc[lost, "lap_duration"], unit="s")
    moments = tracking.decision_moments(raw, 1)
    for lap in range(18, 25):
        cut = without_future(raw, moments[lap])
        kept = cut["laps"].loc[lost.reindex(cut["laps"].index), SECTORS[2]].notna()
        assert kept.any() == (end.iloc[0] <= moments[lap])
        checked += kept.any()
        whole, without = (hungary.at(1, lap, r, moments[lap])[1] for r in (raw, cut))
        assert same_state(whole.state, without.state), lap
    assert checked >= 3


def test_w1_the_recommendation_does_not_use_the_future(hungary):
    """The lap when car 63 stops, to the last digit."""
    lap, car = 28, hungary.cars.index(63)
    config = calibrated(hungary.race).config
    config = calibration.with_other_pace(
        config, pd.DataFrame({"gap_s": 1.0, "error": 0.5}, hungary.cars)
    )
    moment = tracking.decision_moments(hungary.raw, 63)[lap]
    tables, told = rollout.believed_tables(config, hungary.laps), []
    for raw in (hungary.raw, without_future(hungary.raw, moment)):
        table, tracked = hungary.at(63, lap, raw, moment)
        now = tracking.correct_pace(config, table[table["clean"]])
        model = rollout.Model(now, hungary.laps, car, tables)
        advice = tracking.advise(tracked.state, car, model, 0.0, SEED)
        told.append(tracking.pack(tracked.state, now, advice, {}, tracked.missing))
    assert repr(told[0]) == repr(told[1])


@pytest.mark.parametrize("race, number", [(RACES[0], 41), (RACES[1], 10)])
def test_w1_the_command_gives_the_engine_only_what_is_known(race, number, tmp_path, monkeypatch, capsys):
    """`follow_race`, as `main.py pitwall` runs it, on the first laps of a race and with a false engine
    that notes what it receives. It has to be the same as from the data with the future deleted, for the
    right car, and each answer has to go in its place."""
    followed, main = Followed(race), load_main()
    car, config = followed.cars.index(number), calibrated(race).config
    config = calibration.with_other_pace(
        config, pd.DataFrame({"gap_s": 1.0, "error": 0.5}, followed.cars)
    )
    moments = tracking.decision_moments(followed.raw, number)
    raw = without_future(followed.raw, moments[16]) | {"results": followed.raw["results"]}
    asked, rows, predicted = [], [], []

    def advise(state, car, model, time_limit, seed):
        asked.append((state, car, model, time_limit, seed))
        stops = told(PIT_HARD, [0, 1, 2, 3], [0, 0.1, 0.1, 0.1])
        stops.enough = state.t % 2 == 0
        return tracking.Advice(stops, told(PIT_SOFT, [0, 3, 2, 1], [0, 0.1, 0.1, 0.1]))

    def predict(state, model, seed):
        predicted.append((state, model, seed))
        return pd.DataFrame({"low": 1, "high": 22, "said": 1.0}, range(len(followed.cars)))

    monkeypatch.setattr(tracking, "advise", advise)
    monkeypatch.setattr(tracking, "predict", predict)
    monkeypatch.setattr(main, "print_row", lambda row, header: rows.append(row))
    monkeypatch.setattr(files, "DECISIONS_DIR", tmp_path / "results" / "pitwall")
    args = argparse.Namespace(race=race.split("_")[1], car=number, seed=3, time=5.0)
    main.follow_race(race, raw, config, car, args)
    saved = files.load_decisions(f"{race}_car{number}_seed3")["decisions"]

    asked, laps = asked[1:], list(range(2, 16))  # the first one is only to compile
    assert [state.t for state, *_ in asked] == laps == [row["lap"] for row in rows]
    assert [decision["lap"] for decision in saved] == laps
    corrected = 0
    for lap, (state, its_car, model, limit, seed), row, decision in zip(laps, asked, rows, saved):
        cut = without_future(followed.raw, moments[lap])
        table, tracked = followed.at(number, lap, cut, moments[lap])
        pace = tracking.correct_pace(config, table[table["clean"]])
        corrected += pace != config
        assert same_state(state, tracked.state) and model.config == pace, lap
        assert its_car == model.car == car and model.laps == followed.laps
        assert seed == compare.seed_of_engine(3, 0) and 0 < limit < 5.0
        assert predicted[lap - 2][0] is state and predicted[lap - 2][1] is model
        # What is shown and what is saved
        assert (row["RECOMMENDED"], row["easy traffic"]) == ("pit hard", "pit soft")
        assert (decision["calibrated"]["action"], decision["easy"]["action"]) == (PIT_HARD, PIT_SOFT)
        real = followed.table.query("car == @number and lap == @lap")["pit_exit"].item()
        assert (row["team did"] != "continue") == real
        assert same_state(tracking.unpack(decision, config)[0], tracked.state)
        assert tracking.unpack(decision, config)[1] == pace
        assert decision["doubtful"] == tracked.missing
        assert row["doubtful"] == (", ".join(map(str, tracked.missing)) or "-")
        # Where the car would come out: counted by hand from the gaps and the loss
        loss = followed.mean.typical_loss[0, state.z[0]]
        gaps = pd.Series(state.H[0] - state.H[0, car] - loss, followed.cars)[state.alive[0] == 1]
        gaps = gaps.drop(number)
        ahead, behind = gaps[gaps < 0], gaps[gaps > 0]
        out = decision["after_pitting"]
        assert out["position"] == len(ahead) + 1
        assert out["ahead"] == (ahead.idxmax() if len(ahead) else None)
        assert out["behind"] == (behind.idxmin() if len(behind) else None)
        assert row["if it pits"].startswith(f"{out['position']} (")
    assert corrected > 5
    assert "more scenarios than it could use: 7 of 14" in capsys.readouterr().out


def test_an_empty_lap_after_the_end_of_the_race_is_not_decided(hungary, tmp_path, monkeypatch, capsys):
    """The source may have a lap after the last one, with a start and nothing else, as for the winner in
    Spa. `follow_race` with a false engine that, like M2, starts by asking for the plan of the base."""
    main, number = load_main(), 1
    laps = hungary.raw["laps"]
    last = laps[(laps["driver_number"] == number) & (laps["lap_number"] == hungary.laps)]
    end = dates(last["date_start"]) + pd.to_timedelta(last["lap_duration"], unit="s")
    empty = last.assign(lap_number=hungary.laps + 1, date_start=end.iloc[0].isoformat())
    empty[["lap_duration", *SECTORS]] = np.nan
    raw = hungary.raw | {"laps": pd.concat([laps, empty], ignore_index=True)}
    table, asked = calibration.build_lap_table(hungary.race, raw), []
    assert table[table["car"] == number]["lap"].max() == hungary.laps + 1

    def advise(state, car, model, time_limit, seed):
        base = int(model(seed, np.arange(1))[1](state)[0, car])
        asked.append(state.t)
        answer = told(base, [3, 2, 1, 0], [0, 0.1, 0.1, 0.1], base)
        return tracking.Advice(answer, answer)

    found = pd.DataFrame({"low": 1, "high": 22, "said": 1.0}, range(len(hungary.cars)))
    monkeypatch.setattr(tracking, "advise", advise)
    monkeypatch.setattr(tracking, "predict", lambda *_: found)
    monkeypatch.setattr(rollout, "MOST", 0)  # draws no scenarios for M2, which does not run here
    monkeypatch.setattr(files, "load_lap_table", lambda race: table)
    monkeypatch.setattr(files, "DECISIONS_DIR", tmp_path / "results" / "pitwall")
    pace = pd.DataFrame({"gap_s": 1.0, "error": 0.5}, hungary.cars)
    config = calibration.with_other_pace(hungary.config, pace)
    args = argparse.Namespace(race="hungaroring", car=number, seed=0, time=5.0)
    main.follow_race(hungary.race, raw, config, hungary.cars.index(number), args)
    assert asked[1:] == list(range(2, hungary.laps + 1))  # the first one is only to compile
    saved = files.load_decisions(f"{hungary.race}_car{number}_seed0")["decisions"]
    assert [decision["lap"] for decision in saved] == asked[1:]


def test_w1_nothing_known_is_from_after_the_moment(followed):
    moment = tracking.decision_moments(followed.raw, 1)[30]
    known = tracking.known_at(followed.raw, moment)
    laps = known["laps"]
    ends = dates(laps["date_start"]) + pd.to_timedelta(laps[SECTORS].sum(axis=1), unit="s")
    assert (ends <= moment).all() and laps[SECTORS].isna().any(axis=None)
    for name in ("race_control", "gaps"):
        assert (dates(known[name]["date"]) <= moment).all() and len(known[name])
    assert not {"position", "race_time_s"} & set(known["results"])
    assert (known["results"]["status"] == "").all() and known["results"]["laps"].max() <= 30


def test_w1_a_stop_and_its_tyres_are_not_known_before_they_happen(followed):
    """Around each stop: just before the pit entry, inside the pits, and just after leaving them."""
    second = pd.Timedelta(seconds=1)
    for stop in followed.raw["pit_stops"].itertuples():
        new, left = stop.lap_number + 1, dates(stop.date)
        entered = left - pd.Timedelta(seconds=stop.lane_duration)
        stints = followed.raw["stints"]
        fitted = (stints["driver_number"] == stop.driver_number) & (stints["lap_start"] == new)
        for moment, seen, out in (
            (entered - second, False, False),
            (entered + second, True, False),
            (left + second, True, True),
        ):
            known = tracking.known_at(followed.raw, moment)
            assert not (dates(known["pit_stops"]["date"]) > moment).any()
            stops = known["pit_stops"][known["pit_stops"]["driver_number"] == stop.driver_number]
            stops = stops[stops["lap_number"] == stop.lap_number]
            assert len(stops) == seen and stops["date"].notna().sum() == out
            tyres = known["stints"][known["stints"]["driver_number"] == stop.driver_number]
            assert (tyres["lap_start"] == new).any() == (out and fitted.any())
            assert tyres["lap_end"].max() <= new


def test_w1_a_stop_is_not_seen_in_the_decision_that_it_answers(followed):
    """At the line, the car has already lost some time in the pit entry: 2.7 s on average in Hungary, 4.5 in
    Spielberg, and 3.6 in Catalunya, but only 0.7 in Austin, whose pit lane is almost all after the line.
    The state must not show it."""
    least = 0.0 if followed.race == "2026_austin" else 1.0
    stops = followed.table[followed.table["pit_exit"]].set_index("car")["lap"]
    for car in (1, 63):
        for lap in stops[[car]]:
            _, tracked = followed.at(car, lap)
            i = followed.cars.index(car)
            before = followed.table.query("car == @car and lap == @lap - 1").iloc[0]
            assert tracked.state.H[0, i] < before["H"] - least
            assert tracked.state.e[0, i] == before["tyre_age"] + 1


def test_a_rival_that_has_just_stopped_has_new_tyres_and_the_whole_loss(followed):
    """Seen from the last car that finishes, when the rival is already out of the pits. Its state plus a
    lap on the new tyres is when it really ends that lap; the next one tells how long it takes. Mean of
    the stops: the loss of a single one varies by some seconds."""
    finished = followed.raw["results"].query("status != 'Retired'").sort_values("position")
    last, by_lap, off = finished["driver_number"].iloc[-1], followed.table.set_index(["car", "lap"]), []
    left = followed.raw["pit_stops"].set_index(["driver_number", "lap_number"])["date"]
    moments = tracking.decision_moments(followed.raw, last)
    for (car, lap), row in by_lap[by_lap["pit_exit"]].iterrows():
        if lap > 60 or (last, lap) not in by_lap.index or (car, lap + 1) not in by_lap.index:
            continue
        after = by_lap.loc[(car, lap + 1)]
        steady = row["track_status"] == after["track_status"] == "green" and not after["pit_entry"]
        far = by_lap.loc[(last, lap - 1), "H"] - by_lap.loc[(car, lap - 1), "H"]
        if not steady or far < 50 or row["tyre_doubtful"]:  # half a minute after the line
            continue
        if dates(left[[(car, lap - 1)]]).iloc[0] > moments[lap]:  # still inside, as often in Austin
            continue
        state, i = followed.at(last, lap)[1].state, followed.cars.index(car)
        assert calibration.COMPOUNDS[state.c[0, i]] == row["compound"]
        assert state.e[0, i] == row["tyre_age"]
        off.append(state.H[0, i] + after["lap_time_s"] - row["H"])
    assert len(off) >= 5 and abs(np.mean(off)) < 1.5


def test_a_lapped_rival_in_the_pits_before_the_line_has_the_loss_of_its_stop():
    """When car 63 decides lap 20 in Spielberg, car 23 is in the pits, at the end of its lap 18."""
    followed = Followed(RACES[1])
    table, tracked = followed.at(63, 20)
    rival = table[table["car"] == 23].iloc[-1]
    assert rival["lap"] == 18 and rival["pit_entry"] and np.isnan(rival["H"])
    line = followed.table.query("car == 23 and lap == 19")["H"].item()
    assert tracked.state.H[0, followed.cars.index(23)] == pytest.approx(line, abs=3)


def test_w1_the_pace_before_the_start_comes_only_from_earlier_races(hungary, monkeypatch):
    read, load = [], files.load_lap_table
    monkeypatch.setattr(files, "load_lap_table", lambda name: read.append(name) or load(name))
    _, config, earlier = load_main().load_before_race(hungary.race)
    assert sorted(read) == sorted(earlier) and earlier
    start = hungary.raw["laps"]["date_start"].min()
    for race in earlier:
        assert files.load_raw(race)["laps"]["date_start"].max() < start
    later = set(files.stored_races()) - {*earlier, hungary.race}
    assert "2026_baku" in later or "2026_baku" not in files.stored_races()
    assert list(config["lap_time"]["base"]["cars"]) == hungary.cars


# W2


def test_w2_the_order_is_the_published_one_once_the_cars_have_crossed_the_line(followed):
    """Every lap, half a minute before the leader ends the next one. Cars that stopped there are left
    out, because the state places them as if they had not, and so are the ones that have not crossed."""
    official = followed.raw["jolpica_laps"].merge(followed.raw["results"][["driver_id", "driver_number"]])
    leader = followed.raw["results"].sort_values("position")["driver_number"].iloc[0]
    moments, checked = tracking.decision_moments(followed.raw, leader), 0
    for lap in moments.index[::3]:
        table, tracked = followed.at(leader, lap, moment=moments[lap] + pd.Timedelta(seconds=70))
        crossed = table[(table["lap"] == lap - 1) & table["H"].notna() & ~table["pit_entry"]]
        place = official[official["lap_number"] == lap - 1].set_index("driver_number")["position"]
        H = pd.Series(tracked.state.H[0], followed.cars)[crossed["car"]]
        assert list(H.sort_values().index) == list(place[crossed["car"]].sort_values().index), lap
        checked += len(crossed)
    assert checked > 200 * followed.laps / 70


def test_w2_the_estimated_position_of_our_car_is_almost_always_the_published_one(followed):
    """When deciding, the last sector is an estimate. Out of the laps when the car stops, whose time at
    the line already has part of the stop. Margin: set after a first look at other cars of both races
    (88% at worst, in groups of cars that are side by side). On lap 2 the usual sectors are not known
    yet: car 41 in Austin, with five cars within 2.3 s, is estimated 4 places back."""
    right, known_limit = [], {("2026_austin", 41, 2): 4}
    for car in (3, 41):
        i = followed.cars.index(car)
        for lap in tracking.decision_moments(followed.raw, car).index[::4]:
            line = followed.table[followed.table["lap"] == lap - 1].set_index("car")
            if line.loc[car, "pit_entry"]:
                continue
            state = followed.at(car, lap)[1].state
            ours = tracking.positions(state.H, state.alive)[0, i]
            off = abs(ours - (line["H"] <= line.loc[car, "H"]).sum())
            if (followed.race, car, lap) in known_limit:
                assert off == known_limit[followed.race, car, lap]
                continue
            right.append(off)
    assert np.mean(np.array(right) == 0) > 0.75 and max(right) <= 2


def test_the_tyres_and_the_cars_in_the_race_are_the_real_ones(followed):
    """On the laps of the cars near ours. Those far behind may stop between now and the start of `lap`. A
    car that is long in the pits counts as out until it leaves them: car 23 in Catalunya, 13 minutes."""
    stops, moments = followed.raw["pit_stops"], tracking.decision_moments(followed.raw, 1)
    for lap in (10, 30, 45, min(60, followed.laps)):
        state = followed.at(1, lap)[1].state
        inside = (moments[lap] - dates(stops["date"])).dt.total_seconds() + stops["lane_duration"]
        inside = inside.between(tracking.SILENCE_S, stops["lane_duration"])
        repaired = set(stops.loc[inside, "driver_number"])
        real = followed.table[followed.table["lap"] == lap].set_index("car")
        H = state.H[0]
        near = np.abs(H - H[followed.cars.index(1)]) < 20
        for i, car in enumerate(followed.cars):
            if car not in real.index:
                continue
            assert state.alive[0, i] == (car not in repaired)
            row = real.loc[car]
            if near[i] and not row["pit_exit"] and not row["tyre_doubtful"]:
                assert calibration.COMPOUNDS[state.c[0, i]] == row["compound"]
                assert state.e[0, i] == row["tyre_age"]
    retired = followed.raw["results"].query("status == 'Retired' and laps < 50")["driver_number"]
    assert len(retired) and not state.alive[0, [followed.cars.index(car) for car in retired]].any()


# Track status


def control(*rows):
    start = pd.Timestamp("2026-01-01T12:00:00Z")
    columns = ["seconds", "category", "flag", "scope", "message"]
    table = pd.DataFrame(rows, columns=columns)
    dates = [(start + pd.Timedelta(seconds=s)).isoformat() for s in table["seconds"]]
    return start, table.assign(date=dates)


def test_a_neutralization_lasts_until_the_message_that_ends_it():
    start, messages = control(
        (150, "SafetyCar", None, None, "VSC DEPLOYED"),
        (250, "SafetyCar", None, None, "VSC ENDING"),
        (260, "Flag", "CLEAR", "Track", "TRACK CLEAR"),
        (350, "SafetyCar", None, None, "SAFETY CAR DEPLOYED"),
        (355, "Flag", "CLEAR", "Sector", "CLEAR IN TRACK SECTOR 6"),
        (650, "SafetyCar", None, None, "SAFETY CAR IN THIS LAP"),
    )
    moments = pd.Series({lap: start + pd.Timedelta(seconds=(lap - 1) * 100) for lap in range(2, 10)})
    found = [tracking.track_status(messages, lap, moments) for lap in range(2, 10)]
    assert found == [
        (GREEN, 1), (VSC, 0), (GREEN, 0), (SAFETY_CAR, 0), (SAFETY_CAR, 1), (SAFETY_CAR, 2), (GREEN, 0),
        (GREEN, 1),
    ]  # fmt: skip


# Pace


def clean_laps(config, truth, laps, cars, seed=0):
    """Laps at the pace of `truth`, with the noise of the file, on hard tyres."""
    random, rows = np.random.default_rng(seed), []
    lap = config["lap_time"]
    kept = lap["noise_persistence"]["value"]
    for car in cars:
        deviation, noise = lap["noise"]["cars"][car]["value"], 0.0
        noise = random.normal(0, deviation)
        for number in laps:
            expected = truth[car] - lap["fuel"]["value"] * number
            expected += lap["compound_pace"]["HARD"]["value"] + lap["wear"]["HARD"]["value"] * number
            rows.append((car, number, expected + noise, "HARD", number))
            noise = kept * noise + random.normal(0, deviation * np.sqrt(1 - kept**2))
    return pd.DataFrame(rows, columns=["car", "lap", "lap_time_s", "compound", "tyre_age"])


@pytest.fixture(scope="module")
def before():
    """The file of Hungary with a pace of the cars that comes from other races."""
    config = calibrated().config
    cars = list(config["lap_time"]["base"]["cars"])
    pace = pd.DataFrame({"gap_s": np.linspace(0, 3, len(cars)), "error": 0.5}, cars)
    return calibration.with_other_pace(config, pace)


def test_the_pace_moves_to_that_of_the_laps_as_they_accumulate(before):
    """Without errors in the circuit, a car 1 s faster than believed. Mean of 40 sets of laps. Margin: 3
    errors of the mean."""
    exact = before | {"lap_time": policies._without_errors(before["lap_time"])}
    base = {c: v | {"error": 0.5} for c, v in exact["lap_time"]["base"]["cars"].items()}
    exact["lap_time"] = exact["lap_time"] | {"base": {"cars": base}}
    truth = {car: entry["value"] - 1.0 for car, entry in base.items()}
    moved, errors = [], []
    for number in (2, 8, 30):
        found = [
            tracking.correct_pace(exact, clean_laps(exact, truth, range(2, 2 + number), [1], seed))
            for seed in range(40)
        ]
        found = [f["lap_time"]["base"]["cars"] for f in found]
        assert all(f[3] == pytest.approx(base[3]) for f in found)  # a car without laps
        moved.append(np.mean([base[1]["value"] - f[1]["value"] for f in found]))
        errors.append(found[0][1]["error"])
        # The weight of the laps is what the errors say.
        weight = 1 - errors[-1] ** 2 / 0.5**2
        spread = np.std([f[1]["value"] for f in found]) / np.sqrt(40)
        assert moved[-1] == pytest.approx(weight, abs=3 * spread)
    assert moved == sorted(moved) and errors == sorted(errors, reverse=True)
    assert moved[-1] > 0.8 and errors[-1] < 0.25


def test_the_circuit_does_not_change_with_the_laps(before):
    """Its values come from this race: its laps cannot count twice."""
    lap = before["lap_time"]
    truth = {car: entry["value"] + 0.7 for car, entry in lap["base"]["cars"].items()}
    now = tracking.correct_pace(before, clean_laps(before, truth, range(2, 40), [1, 3, 5]))
    for name in ("fuel", "compound_pace", "wear", "noise", "noise_persistence", "oldest_tyre"):
        assert now["lap_time"][name] == lap[name]
    assert {k: v for k, v in now.items() if k != "lap_time"} == {
        k: v for k, v in before.items() if k != "lap_time"
    }
    one = calibration.race_parameters(before, 70, 3, np.arange(3000))
    other = calibration.race_parameters(now, 70, 3, np.arange(3000))
    for name in ("fuel", "wear", "compound_pace"):
        assert np.allclose(getattr(one, name).std(axis=0), getattr(other, name).std(axis=0), rtol=0.1)
    hard = other.base[:, 0] + other.wear[:, HARD] * 20 + other.compound_pace[:, HARD]
    alone = np.sqrt(other.base[:, 0].var() + (other.wear[:, HARD] * 20 + other.compound_pace[:, HARD]).var())
    assert hard.std() < 0.8 * alone  # the laps tell their sum better than each part


def test_the_pace_stays_tied_to_what_is_not_known_of_the_circuit(before):
    """One lap, and an error only in the pace and in the fuel: it can be worked out by hand. The fuel
    keeps its error."""
    lap, fuel, own = 50, 0.02, 0.5
    config = before | {"lap_time": policies._without_errors(before["lap_time"])}
    config["lap_time"]["fuel"]["error"] = fuel
    config["lap_time"]["base"]["cars"][1]["error"] = own
    noise = config["lap_time"]["noise"]["cars"][1]["value"]
    now = tracking.correct_pace(config, clean_laps(config, {1: 85.0}, [lap], [1]))["lap_time"]
    weight = own**2 / (own**2 + (lap * fuel) ** 2 + noise**2)
    error = own * np.sqrt(1 - weight)
    names, triangle = now["correlations"]["names"], now["correlations"]["lower_triangle"]
    assert now["base"]["cars"][1]["error"] == pytest.approx(error)
    tied = triangle[names.index("fuel")][names.index("base_1")]
    assert tied == pytest.approx(weight * lap * fuel / error)


def test_the_errors_of_the_corrected_pace_are_right(before):
    """The world is drawn from the file, circuit included: the pace found is as far from the real one
    as its error says. 300 worlds; margin: 3 errors of a mean of squares."""
    drawn = calibration.race_parameters(before, 70, 9, np.arange(300))
    cars, far = list(before["lap_time"]["base"]["cars"]), []
    lap = before["lap_time"]
    for n in range(300):
        truth = {car: drawn.base[n, i] for i, car in enumerate(cars)}
        world = lap | {"fuel": {"value": drawn.fuel[n, 0]}}
        world |= {"compound_pace": {"HARD": {"value": drawn.compound_pace[n, HARD]}}}
        world |= {"wear": {"HARD": {"value": drawn.wear[n, HARD]}}}
        laps = clean_laps({"lap_time": world}, truth, range(2, 22), cars[:3], n)
        found = tracking.correct_pace(before, laps)["lap_time"]["base"]["cars"][cars[1]]
        far.append((found["value"] - truth[cars[1]]) / found["error"])
    assert np.mean(np.square(far)) == pytest.approx(1, abs=3 * np.sqrt(2 / 300))


# W3 and W4


@pytest.fixture(scope="module")
def decision(before):
    """A decision in the middle of a race, with the cars two seconds apart."""
    cars = len(before["lap_time"]["base"]["cars"])
    state = State(
        H=2600.0 + 2.0 * np.arange(cars)[None],
        c=np.full((1, cars), HARD, np.int8),
        e=np.full((1, cars), 20, np.int16),
        u=np.ones((1, cars), np.int8),
        alive=np.ones((1, cars), np.int8),
        z=np.zeros(1, np.int8),
        z_age=np.full(1, 20, np.int16),
        t=30,
    )
    laps = clean_laps(before, {1: 85.123456789}, range(2, 22), [1])
    now = tracking.correct_pace(before, laps)
    tables = rollout.believed_tables(before, 70)
    model = rollout.Model(now, 70, 5, tables)
    model.prepare(SEED)
    return state, now, model, tables


@pytest.mark.parametrize("limit", [0.0, 1e9])
def test_w4_a_saved_decision_gives_the_same_when_repeated(
    decision, before, limit, tmp_path, monkeypatch
):
    """Through the file, with a new model, both when the time stopped M2 and when it did not."""
    state, now, model, tables = decision
    advice = tracking.advise(state, 5, model, limit, SEED)
    monkeypatch.setattr(files, "DECISIONS_DIR", tmp_path / "pitwall")
    out = tracking.after_pitting(state, 5, 21.0, range(1, state.H.shape[1] + 1))
    decision = tracking.pack(state, now, advice, out, [4])
    saved = {"laps": 70, "config": before, "decisions": [decision]}
    files.save_decisions("some", saved)
    read = files.load_decisions("some")
    assert (read["decisions"][0]["after_pitting"], read["decisions"][0]["doubtful"]) == (out, [4])
    again, config = tracking.unpack(read["decisions"][0], read["config"])
    assert same_state(state, again) and config == now
    fresh = rollout.Model(config, read["laps"], 5, tables)
    told, same = tracking.repeat(read["decisions"][0], 5, fresh, SEED)
    assert same and told.calibrated.action == advice.calibrated.action
    read["decisions"][0]["easy"]["values"][0] += 1e-12
    assert not tracking.repeat(read["decisions"][0], 5, fresh, SEED)[1]


def test_m2_is_asked_with_both_models_of_traffic_and_the_same_numbers(decision, monkeypatch):
    state, _, model, _ = decision
    asked = []

    def two_stages(state, car, model, time_limit, seed):
        asked.append((model(seed, np.arange(50)), time_limit, seed))
        return f"answer {len(asked)}"

    monkeypatch.setattr(rollout, "two_stages", two_stages)
    advice = tracking.advise(state, 5, model, 4.0, SEED)
    assert (advice.calibrated, advice.easy) == ("answer 1", "answer 2")
    (usual, policy), (easy, same_policy) = asked[0][0], asked[1][0]
    assert usual.traffic_loss.max() > 0 and (easy.traffic_loss == 0).all()
    lower = 2 * model.config["overtaking"]["midpoint"]["error"]
    assert np.allclose(easy.overtake_midpoint, usual.overtake_midpoint - lower)
    assert np.array_equal(easy.base, usual.base) and policy is same_policy
    assert asked[0][1] == 2.0 and 2.0 <= asked[1][1] <= 4.0 and asked[0][2] == asked[1][2]


@pytest.mark.slow
def test_w3_the_time_per_decision_is_within_the_limit(hungary, before):
    """From the raw data to both answers, on 20 laps. Only on a machine with nothing else running."""
    import time

    car, seconds = hungary.cars.index(63), []
    config = calibration.with_other_pace(
        hungary.config, pd.DataFrame({"gap_s": 1.0, "error": 0.5}, hungary.cars)
    )
    tables = rollout.believed_tables(config, hungary.laps)
    for lap in range(2, 23):
        started = time.perf_counter()
        table, tracked = hungary.at(63, lap)
        now = tracking.correct_pace(config, table[table["clean"]])
        model = rollout.Model(now, hungary.laps, car, tables)
        model.prepare(SEED)
        tracking.advise(tracked.state, car, model, 5.0, SEED)
        seconds.append(time.perf_counter() - started)
    assert np.quantile(seconds[1:], 0.95) < 5.0  # the first one compiles


# What is told


def told(action, values, errors, base=CONTINUE):
    values, errors = np.array(values, float), np.array(errors, float)
    gain = values[action] - values[base]
    return rollout.Recommendation(action, base, gain, errors[action], values, errors, 40, True, False, 0)


def test_the_advantage_is_over_the_best_of_the_other_actions():
    one = told(CONTINUE, [5, 4.5, 4.8, 4], [0, 0.1, 0.05, 0.1])
    assert tracking.second_option(one) == (PIT_MEDIUM, pytest.approx(0.2), pytest.approx(0.05))
    two = told(PIT_SOFT, [5, 5.5, 4, 5.4], [0, 0.03, 0.1, 0.04])
    assert tracking.second_option(two) == (PIT_HARD, pytest.approx(0.1), pytest.approx(0.05))
    alone = told(PIT_HARD, [np.nan, np.nan, np.nan, 3], [np.nan, np.nan, np.nan, 0], PIT_HARD)
    assert tracking.second_option(alone)[0] is None


def test_the_row_says_whether_both_answers_agree(decision):
    state = decision[0]
    stay = told(CONTINUE, [5, 4.5, 4.8, 4], [0, 0.1, 0.05, 0.1])
    keep = told(CONTINUE, [5, 4.5, 5.2, 4], [0, 0.1, 0.15, 0.1])  # M2 did not trust the medium
    soft = told(PIT_SOFT, [5, 5.5, 4, 5.4], [0, 0.03, 0.1, 0.04])
    hard = told(PIT_HARD, [5, 5.5, 4, 5.6], [0, 0.03, 0.1, 0.04])
    out = {"position": 16, "ahead": 44, "behind": None}
    row = tracking.describe(state, 5, tracking.Advice(stay, soft), out, [3, 77], PIT_HARD)
    assert row["if it pits"] == "16 (44, -)" and row["doubtful"] == "3, 77"
    assert row["RECOMMENDED"] == "continue" and row["easy traffic"] == "pit soft"
    assert row["agree"] == "NO" and row["team did"] == "pit hard"
    assert (row["pos"], row["ahead"], row["behind"]) == (6, "2.0", "2.0")
    assert (row["tyre"], row["track"], row["second"]) == ("hard 20", "green", "pit medium")
    assert row["advantage"].strip() == "+0.20 ± 0.05"
    row = tracking.describe(state, 0, tracking.Advice(keep, stay), out, [], CONTINUE)
    assert row["ahead"] == "-" and row["agree"] == "yes"
    assert row["advantage"] == "-0.20 ± 0.15 ~"
    assert tracking.agreement(tracking.Advice(hard, soft)) == "tyre"


def test_the_position_after_pitting_comes_from_the_gaps_and_the_loss():
    """Six cars, the fourth one out of the race. The first one is 5, 12, 20, and 30 s ahead."""
    state = State(
        H=np.array([[100.0, 105.0, 112.0, 113.0, 120.0, 130.0]]),
        c=np.zeros((1, 6), np.int8),
        e=np.zeros((1, 6), np.int16),
        u=np.zeros((1, 6), np.int8),
        alive=np.array([[1, 1, 1, 0, 1, 1]], np.int8),
        z=np.zeros(1, np.int8),
        z_age=np.zeros(1, np.int16),
        t=10,
    )
    cars = [1, 3, 44, 5, 63, 7]
    found = tracking.after_pitting(state, 0, 15.0, cars)
    assert found == {"position": 3, "ahead": 44, "behind": 63}
    assert tracking.after_pitting(state, 0, 2.0, cars) == {"position": 1, "ahead": None, "behind": 3}
    assert tracking.after_pitting(state, 1, 40.0, cars) == {"position": 5, "ahead": 7, "behind": None}
    assert state.H[0, 0] == 100.0  # the state does not change


def test_repeating_without_a_saved_race_is_an_error_of_the_command(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(files, "DECISIONS_DIR", tmp_path)
    command = ["main.py", "pitwall", "--race", "hungaroring", "--car", "63", "--repeat", "20"]
    monkeypatch.setattr("sys.argv", command)
    with pytest.raises(SystemExit) as stopped:
        load_main().main()
    assert stopped.value.code == 2 and "no decisions are saved" in capsys.readouterr().err


def test_what_the_team_did_is_the_first_lap_on_the_new_tyres(hungary):
    done = [tracking.real_action(hungary.table, 63, lap) for lap in range(2, 71)]
    assert {lap + 2: a for lap, a in enumerate(done) if a != CONTINUE} == {28: PIT_HARD, 55: PIT_HARD}

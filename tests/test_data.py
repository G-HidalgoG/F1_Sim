"""Lap table: D1 to D3 on the stored races, and small cases made by hand."""

import numpy as np
import pandas as pd
import pytest

from pitwall import calibration
from pitwall.io import files

RACES = files.stored_races()
# Seconds added by the stewards after the race, which its messages do not tell. From the news of
# formula1.com, planetf1.com, and espn.com about each decision, not from the differences.
DECIDED_LATER = {
    ("2026_baku", 5): 10,
    ("2026_catalunya", 12): 5,
    ("2026_catalunya", 43): 10,
    ("2026_las_vegas", 6): 10,
    ("2026_miami", 3): 5,
    ("2026_miami", 16): 20,
}
# Classified one lap down by a penalty of a lap, but its official time is that of every lap.
PENALTY_LAPS = {("2026_silverstone", 55): 1}


@pytest.fixture(params=RACES or [None])
def stored(request):
    """Raw tables of a stored race, and its lap table built again with the current code."""
    if request.param is None:
        pytest.skip("no stored races: run `python main.py data --circuit hungaroring`")
    raw = files.load_raw(request.param)
    return raw, calibration.build_lap_table(request.param, raw)


def test_d1_laps_add_up_to_the_official_time(stored):
    raw, table = stored
    race = table["race"].iloc[0]
    results = raw["results"].copy()
    cars = results["driver_number"]
    results["race_time_s"] -= [DECIDED_LATER.get((race, car), 0) for car in cars]
    results["laps"] += [PENALTY_LAPS.get((race, car), 0) for car in cars]
    check = calibration.check_official_times(table, results, raw["race_control"])
    timed = check[check["official_s"].notna()]
    assert len(timed) > 0
    # Both sources publish milliseconds; 0.002 s is the margin set by the spec.
    assert (timed["difference_s"].abs() <= 0.002).all(), check.to_string()


def test_d2_order_matches_jolpica(stored):
    raw, table = stored
    differences = calibration.check_positions(table, raw["jolpica_laps"], raw["results"])
    assert differences.empty, differences.to_string()


def test_d3_no_clean_lap_has_a_flag(stored):
    """Follows the messages one by one, without using the intervals of the code."""
    raw, table = stored
    messages = raw["race_control"].assign(date=lambda m: pd.to_datetime(m["date"], format="ISO8601"))
    laps = raw["laps"].rename(columns={"driver_number": "car", "lap_number": "lap"})
    laps = laps.merge(table[["car", "lap", "lap_time_s", "clean"]], on=["car", "lap"])
    start = pd.to_datetime(laps["date_start"], format="ISO8601")
    end = start + pd.to_timedelta(laps["lap_time_s"], unit="s")

    active, last, affected = set(), None, pd.Series(False, laps.index)
    for message in messages.sort_values("date").itertuples():
        if active:
            affected |= (start < message.date) & (end > last)
        last = message.date
        if message.category == "SafetyCar" and "DEPLOYED" in message.message:
            active.add("neutralization")
        elif message.flag in ("YELLOW", "DOUBLE YELLOW"):
            active.add(message.sector)
        elif message.flag == "CLEAR" and message.scope == "Track":
            active.clear()
        elif message.flag == "CLEAR":
            active.discard(message.sector)
    assert affected.any() and laps["clean"].any()
    assert not (affected & laps["clean"]).any()


def test_every_source_lap_is_in_the_table_once(stored):
    raw, table = stored
    assert not table.duplicated(["car", "lap"]).any()
    rows = set(zip(table["car"], table["lap"], strict=True))
    assert set(zip(raw["laps"]["driver_number"], raw["laps"]["lap_number"], strict=True)) <= rows


def test_no_clean_lap_just_before_a_retirement(stored):
    raw, table = stored
    retired = raw["results"].query("status == 'Retired'")
    assert len(retired) > 0
    for car, last in zip(retired["driver_number"], retired["laps"], strict=True):
        late = table[(table["car"] == car) & (table["lap"] > last - 5)]
        assert len(late) > 0 and not late["clean"].any()


def race_control(*rows):
    """Messages as (seconds, category, flag, scope, sector, message)."""
    columns = ["seconds", "category", "flag", "scope", "sector", "message"]
    messages = pd.DataFrame(rows, columns=columns)
    return messages.assign(date=[date(seconds) for seconds in messages["seconds"]])


def date(seconds):
    return (pd.Timestamp("2026-01-01T13:00:00Z") + pd.Timedelta(seconds=seconds)).isoformat()


def small_race():
    """Two cars, five laps of 100 s, the second car 5 s behind and with a stop on lap 3."""
    cars, laps = np.repeat([1, 2], 5), np.tile(np.arange(1, 6), 2)
    times = np.full(10, 100.0)
    times[5] = 105.0
    starts = np.where(cars == 1, (laps - 1) * 100.0, np.where(laps == 1, 0, laps * 100.0 - 95))
    openf1 = pd.DataFrame(
        {
            "driver_number": cars,
            "lap_number": laps,
            "date_start": [date(s) for s in starts],
            "lap_duration": times + np.where(laps == 1, 0.3, 0),
            "is_pit_out_lap": (cars == 2) & (laps == 4),
        }
    ).assign(duration_sector_1=30.0, duration_sector_2=30.0, duration_sector_3=40.0)
    names = np.where(cars == 1, "a", "b")
    jolpica = {"driver_id": names, "lap_number": laps, "position": cars, "lap_time_s": times}
    stints = [(1, 1, 5, "HARD", 0), (2, 1, 3, "SOFT", 2), (2, 4, 5, "MEDIUM", 0)]
    stint_columns = ["driver_number", "lap_start", "lap_end", "compound", "tyre_age_at_start"]
    return {
        "laps": openf1,
        "stints": pd.DataFrame(stints, columns=stint_columns),
        "pit_stops": pd.DataFrame({"driver_number": [2], "lap_number": [3]}),
        "race_control": race_control((0, "Flag", "GREEN", "Track", None, "GREEN LIGHT")),
        "results": pd.DataFrame({"driver_id": ["a", "b"], "driver_number": [1, 2], "laps": 5}).assign(
            status="Finished"
        ),
        "jolpica_laps": pd.DataFrame(jolpica),
    }


def build(raw):
    return calibration.build_lap_table("test", raw).set_index(["car", "lap"])


def test_small_race():
    table = build(small_race())
    assert table.loc[(1, 5), "H"] == 500 and table.loc[(2, 5), "H"] == 505
    assert table.loc[(2, 5), "gap_ahead_s"] == 5 and pd.isna(table.loc[(1, 5), "gap_ahead_s"])
    assert table.loc[(1, 1), "lap_time_source"] == "jolpica"
    assert table.loc[(1, 2), "lap_time_source"] == "openf1"
    assert list(table.loc[2, "tyre_age"]) == [2, 3, 4, 0, 1]
    assert list(table.loc[1, "clean"]) == [False, True, True, True, True]
    assert list(table.loc[2, "clean"]) == [False, True, False, False, True]


def test_close_car_is_not_clean():
    raw = small_race()
    raw["jolpica_laps"].loc[5, "lap_time_s"] = 102.0
    assert not build(raw).loc[2, "clean"].any()


@pytest.mark.parametrize(
    "times",
    [
        pytest.param([102.0, 103.0, 100.0], id="only at the start"),
        pytest.param([105.0, 97.0, 103.0], id="only at the end"),
    ],
)
def test_close_car_at_one_end_of_the_lap_is_not_clean(times):
    """The second car is 2 s behind at one end of lap 2, and 5 s behind at the other."""
    raw = small_race()
    raw["jolpica_laps"].loc[5, "lap_time_s"] = times[0]
    raw["laps"].loc[[6, 7], "lap_duration"] = times[1:]
    assert list(build(raw).loc[2, "clean"]) == [False, False, False, False, True]


def test_time_missing_in_one_source_is_filled():
    raw = small_race()
    raw["laps"].loc[2, "lap_duration"] = np.nan
    table = build(raw)
    assert table.loc[(1, 3), "lap_time_source"] == "jolpica" and table.loc[(1, 5), "H"] == 500


def test_time_missing_in_both_sources_is_not_valid_from_there():
    raw = small_race()
    raw["laps"] = raw["laps"].drop(index=2)
    raw["jolpica_laps"] = raw["jolpica_laps"].drop(index=2)
    table = build(raw)
    assert list(table.loc[1, "valid_for_gaps"]) == [True, True, False, False, False]
    assert table.loc[1, "H"].isna().sum() == 3
    assert not table.loc[1, "clean"][3:].any()


def second_car_without_stop(raw, times):
    """The second car runs the whole race on one set of tyres, with these lap times."""
    raw["pit_stops"] = raw["pit_stops"].iloc[:0]
    raw["stints"] = raw["stints"].drop(index=2)
    raw["stints"].loc[1, "lap_end"] = 5
    raw["laps"]["is_pit_out_lap"] = False
    raw["laps"].loc[5:, "lap_duration"] = times
    raw["jolpica_laps"].loc[5:, "lap_time_s"] = times


def test_lap_in_which_the_car_is_lapped_is_not_clean():
    """The leader passes it on lap 3. On lap 4 it is still one lap down, but nobody passes it."""
    raw = small_race()
    second_car_without_stop(raw, [105.0, 100.0, 230.0, 90.0, 100.0])
    table = build(raw)
    assert list(table.loc[2, "clean"]) == [False, True, False, True, True]
    assert list(table.loc[1, "clean"]) == [False, True, True, True, True]


def test_losing_a_position_is_not_being_lapped():
    raw = small_race()
    raw["laps"].loc[2, "lap_duration"] = 130.0
    table = build(raw)
    assert table.loc[(1, 3), "H"] > table.loc[(2, 3), "H"] and table.loc[(1, 3), "clean"]


def test_lap_is_not_clean_if_it_is_not_known_whether_the_car_is_lapped():
    """The leader keeps running without a time from lap 4, and may lap the other on its lap 3."""
    raw = small_race()
    second_car_without_stop(raw, [105.0, 100.0, 230.0, 90.0, 100.0])
    remove_leader_time(raw, 4)
    assert list(build(raw).loc[2, "clean"]) == [False, True, False, False, False]


def test_last_laps_before_a_retirement_are_not_clean(monkeypatch):
    monkeypatch.setattr(calibration, "LAPS_BEFORE_RETIREMENT", 2)
    raw = small_race()
    raw["results"].loc[0, "status"] = "Retired"
    table = build(raw)
    assert list(table.loc[1, "clean"]) == [False, True, True, False, False]
    assert list(table.loc[2, "clean"]) == [False, True, False, False, True]


def remove_leader_time(raw, lap):
    raw["laps"].loc[lap - 1, "lap_duration"] = np.nan
    raw["jolpica_laps"] = raw["jolpica_laps"].drop(index=lap - 1)


def test_missing_time_for_the_leader_leaves_no_clean_laps_behind():
    raw = small_race()
    remove_leader_time(raw, 5)
    assert list(build(raw).loc[2, "clean"]) == [False, True, False, False, False]


def test_missing_time_for_the_leader_also_affects_the_next_lap():
    """It completes lap 4 without a time and retires: only the start of lap 5 is unknown."""
    raw = small_race()
    remove_leader_time(raw, 4)
    raw["laps"] = raw["laps"].drop(index=4)
    raw["jolpica_laps"] = raw["jolpica_laps"].drop(index=4)
    raw["results"].loc[0, "laps"] = 4
    assert not build(raw).loc[(2, 5), "clean"]


def test_lap_of_a_retirement_does_not_affect_the_others():
    raw = small_race()
    remove_leader_time(raw, 5)
    raw["results"].loc[0, "laps"] = 4
    assert build(raw).loc[(2, 5), "clean"]


def test_lap_without_stint_is_kept():
    raw = small_race()
    raw["stints"].loc[0, "lap_end"] = 4
    row = build(raw).loc[(1, 5)]
    assert pd.isna(row["compound"]) and pd.isna(row["tyre_age"])
    assert row["tyre_doubtful"] and not row["clean"]


def test_stint_that_starts_without_a_pit_exit_is_doubtful():
    raw = small_race()
    raw["stints"].loc[0, "lap_end"] = 2
    raw["stints"].loc[3] = [1, 3, 5, "MEDIUM", 0]
    table = build(raw)
    assert list(table.loc[1, "tyre_doubtful"]) == [False, False, True, True, True]
    assert list(table.loc[1, "clean"]) == [False, True, False, False, False]


def test_stint_with_a_pit_exit_inside_is_doubtful():
    raw = small_race()
    raw["stints"] = raw["stints"].drop(index=2)
    raw["stints"].loc[1, "lap_end"] = 5
    table = build(raw)
    assert table.loc[2, "tyre_doubtful"].all() and not table.loc[2, "clean"].any()


@pytest.mark.parametrize(
    ("deployed", "status"), [("SAFETY CAR DEPLOYED", "safety_car"), ("VSC DEPLOYED", "vsc")]
)
def test_neutralization_lasts_until_track_clear(deployed, status):
    raw = small_race()
    raw["race_control"] = race_control(
        (150, "SafetyCar", None, None, None, deployed),
        (160, "Flag", "YELLOW", "Sector", 4, "YELLOW IN TRACK SECTOR 4"),
        (220, "Flag", "CLEAR", "Sector", 4, "CLEAR IN TRACK SECTOR 4"),
        (230, "SafetyCar", None, None, None, "SAFETY CAR IN THIS LAP"),
        (350, "Flag", "CLEAR", "Track", None, "TRACK CLEAR"),
    )
    expected = ["green", status, status, status, "green"]
    assert list(build(raw).loc[1, "track_status"]) == expected


@pytest.mark.parametrize("flag", ["YELLOW", "DOUBLE YELLOW"])
def test_yellow_flag_lasts_until_its_sector_is_clear(flag):
    raw = small_race()
    raw["race_control"] = race_control(
        (150, "Flag", flag, "Sector", 4, f"{flag} IN TRACK SECTOR 4"),
        (160, "Flag", "CLEAR", "Sector", 5, "CLEAR IN TRACK SECTOR 5"),
        (250, "Flag", "CLEAR", "Sector", 4, "CLEAR IN TRACK SECTOR 4"),
    )
    assert list(build(raw).loc[1, "track_status"]) == ["green", "yellow", "yellow", "green", "green"]


@pytest.mark.parametrize(
    ("start", "end", "affected"),
    [(200.4, 250, [2, 3]), (200.6, 250, [3]), (150, 199.6, [2, 3]), (150, 199.4, [2])],
)
def test_messages_have_a_margin_of_half_a_second(start, end, affected):
    """Laps 2 and 3 of the first car meet at 200 s."""
    raw = small_race()
    raw["race_control"] = race_control(
        (start, "Flag", "YELLOW", "Sector", 4, "YELLOW IN TRACK SECTOR 4"),
        (end, "Flag", "CLEAR", "Sector", 4, "CLEAR IN TRACK SECTOR 4"),
    )
    status = build(raw).loc[1, "track_status"]
    assert list(status.index[status == "yellow"]) == affected


def test_lap_without_start_date_has_unknown_status_and_is_not_clean():
    raw = small_race()
    raw["laps"].loc[2, "date_start"] = None
    table = build(raw).loc[1]
    assert list(table["track_status"]) == ["green", "green", "unknown", "green", "green"]
    assert list(table["clean"]) == [False, True, False, True, True]


def test_red_flag_is_rejected_but_chequered_flag_is_not():
    chequered = (500, "Flag", "CHEQUERED", "Track", None, "CHEQUERED FLAG")
    assert calibration.track_intervals(race_control(chequered)).empty
    red = (100, "Other", None, None, None, "RED FLAG - RACE SUSPENDED")
    with pytest.raises(ValueError, match="red flag"):
        calibration.track_intervals(race_control(red, chequered))


def test_only_penalties_not_served_are_pending():
    given = "FIA STEWARDS: 5 SECOND TIME PENALTY FOR CAR {} (XXX) - CAUSING A COLLISION"
    served = "FIA STEWARDS: PENALTY SERVED - 5 SECOND TIME PENALTY FOR CAR 55 (XXX)"
    texts = [given.format(55), served, given.format(44), given.format(44)]
    messages = race_control(*[(i, "Other", None, None, None, t) for i, t in enumerate(texts)])
    assert calibration.pending_penalties(messages).to_dict() == {44: 10}


def test_positions_check_finds_a_swap():
    raw = small_race()
    raw["jolpica_laps"].loc[[4, 9], "position"] = [2, 1]
    table = calibration.build_lap_table("test", raw)
    differences = calibration.check_positions(table, raw["jolpica_laps"], raw["results"])
    assert list(zip(differences["car"], differences["lap"], strict=True)) == [(1, 5), (2, 5)]


def test_raw_tables_survive_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(files, "DATA_DIR", tmp_path)
    gaps = pd.DataFrame({"gap_to_leader": ["1.5", "+1 LAP", None]}, dtype="string")
    tables = dict.fromkeys(files.RAW_TABLES, gaps)
    assert not files.has_raw("race")
    files.save_raw("race", tables)
    assert files.has_raw("race")
    pd.testing.assert_frame_equal(files.load_raw("race")["gaps"], gaps)

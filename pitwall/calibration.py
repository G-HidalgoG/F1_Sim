"""From the raw tables of a race to its lap table, and checks of that table."""

import numpy as np
import pandas as pd

CLEAN_GAP_S = 2.5  # assumption, reviewed when fitting traffic
START_MARGIN_S = 0.5  # `date_start` is off by up to 0.45 s

GREEN, YELLOW, VSC, SAFETY_CAR = "green", "yellow", "vsc", "safety_car"
UNKNOWN = "unknown"  # the lap has no start date, so messages cannot be placed in it

_KEYS = ["driver_number", "lap_number"]
_COLUMNS = {
    "race": "race",
    "driver_number": "car",
    "lap_number": "lap",
    "lap_time_s": "lap_time_s",
    "lap_time_source": "lap_time_source",
    "H": "H",
    "duration_sector_1": "sector_1_s",
    "duration_sector_2": "sector_2_s",
    "duration_sector_3": "sector_3_s",
    "compound": "compound",
    "tyre_age": "tyre_age",
    "tyre_doubtful": "tyre_doubtful",
    "gap_ahead_s": "gap_ahead_s",
    "track_status": "track_status",
    "pit_entry": "pit_entry",
    "pit_exit": "pit_exit",
    "valid_for_gaps": "valid_for_gaps",
    "clean": "clean",
}


def build_lap_table(race: str, raw: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """One row per car and lap. `raw` holds the tables of both sources, by name."""
    laps = _join_sources(raw["laps"], raw["jolpica_laps"], raw["results"])
    laps = _add_pit_laps(laps, raw["pit_stops"])
    laps = _add_tyres(laps, raw["stints"])
    laps = _add_times(laps)
    laps["track_status"] = _lap_status(laps, track_intervals(raw["race_control"]))
    laps["clean"] = _is_clean(laps, raw["results"])
    laps["race"] = race
    return laps[list(_COLUMNS)].rename(columns=_COLUMNS)


def track_intervals(race_control: pd.DataFrame) -> pd.DataFrame:
    """Start, end, and status of each neutralization and sector yellow flag.

    Each one lasts until the track clear message or, for a yellow flag, until its sector is clear.
    Without such a message it has no end.
    """
    messages = race_control.assign(date=_dates(race_control["date"])).sort_values("date")
    text = messages["message"].fillna("")
    # Not a substring search: "CHEQUERED FLAG" contains "RED FLAG", whose own `flag` is empty.
    if (text.str.startswith("RED FLAG") | (messages["flag"] == "RED")).any():
        raise ValueError("races with a red flag are out of scope")

    clear = messages["flag"] == "CLEAR"
    track_clear = clear & (messages["scope"] == "Track")
    deployed = (messages["category"] == "SafetyCar") & text.str.contains("DEPLOYED")
    yellow = messages["flag"].isin(["YELLOW", "DOUBLE YELLOW"])
    rows = []
    for i, message in messages[deployed | yellow].iterrows():
        ends = track_clear
        status = VSC if "VSC" in text[i] or "VIRTUAL" in text[i] else SAFETY_CAR
        if yellow[i]:
            ends = track_clear | (clear & (messages["sector"] == message["sector"]))
            status = YELLOW
        after = messages.loc[ends & (messages["date"] >= message["date"]), "date"]
        rows.append((message["date"], after.min(), status))
    intervals = pd.DataFrame(rows, columns=["start", "end", "status"])
    return intervals.astype({"start": "datetime64[us, UTC]", "end": "datetime64[us, UTC]"})


def pending_penalties(race_control: pd.DataFrame) -> pd.Series:
    """Seconds added after the race to each car: time penalties given and not served in a stop."""
    text = race_control["message"].fillna("")
    found = text.str.extract(r"(?P<seconds>\d+) SECOND TIME PENALTY FOR CAR (?P<car>\d+)")
    found = found.assign(served=text.str.contains("PENALTY SERVED")).dropna().astype(int)
    signed = found["seconds"].where(found["served"] == 0, -found["seconds"])
    total = signed.groupby(found["car"]).sum()
    return total[total != 0]


def check_official_times(
    table: pd.DataFrame, results: pd.DataFrame, race_control: pd.DataFrame
) -> pd.DataFrame:
    """Sum of laps against the official time without penalties, per car (test D1).

    `difference_s` is missing for cars without an official time: they are not checked.
    """
    columns = {"driver_number": "car", "laps": "lap", "status": "status", "race_time_s": "official_s"}
    check = results.rename(columns=columns)[list(columns.values())]
    penalties = pending_penalties(race_control)
    check["penalty_s"] = check["car"].map(penalties).fillna(0).astype(int)
    check = check.merge(table[["car", "lap", "H"]], on=["car", "lap"], how="left")
    check["difference_s"] = (check["H"] - (check["official_s"] - check["penalty_s"])).round(3)
    return check


def check_positions(
    table: pd.DataFrame, jolpica_laps: pd.DataFrame, results: pd.DataFrame
) -> pd.DataFrame:
    """Laps where the order given by `H` is not Jolpica's position (test D2).

    A lap that only one of the sources can order counts as a difference.
    """
    official = _with_car_number(jolpica_laps, results).rename(
        columns={"driver_number": "car", "lap_number": "lap", "position": "position_jolpica"}
    )
    ordered = table[table["valid_for_gaps"]]
    ours = ordered[["car", "lap"]].assign(
        position_H=ordered.groupby("lap")["H"].rank(method="first")
    )
    both = ours.merge(official[["car", "lap", "position_jolpica"]], on=["car", "lap"], how="outer")
    return both[both["position_H"] != both["position_jolpica"]].reset_index(drop=True)


def _with_car_number(jolpica_laps, results):
    return jolpica_laps.merge(results[["driver_id", "driver_number"]], on="driver_id")


def _join_sources(openf1_laps, jolpica_laps, results):
    """Every lap of each car up to its last one, with the time chosen between both sources."""
    jolpica = _with_car_number(jolpica_laps, results)[[*_KEYS, "lap_time_s"]]
    both = openf1_laps.merge(jolpica, on=_KEYS, how="outer")
    last_lap = both.groupby("driver_number")["lap_number"].max()
    every_lap = [(car, lap) for car, last in last_lap.items() for lap in range(1, last + 1)]
    both = pd.DataFrame(every_lap, columns=_KEYS).merge(both, on=_KEYS, how="left")

    # OpenF1's first lap is too long, by a different amount per car.
    from_openf1 = both["lap_duration"].notna() & (
        (both["lap_number"] > 1) | both["lap_time_s"].isna()
    )
    source = pd.Series("jolpica", both.index).where(both["lap_time_s"].notna())
    both["lap_time_source"] = source.mask(from_openf1, "openf1")
    both["lap_time_s"] = both["lap_time_s"].mask(from_openf1, both["lap_duration"])
    both["date_start"] = _dates(both["date_start"])
    return both


def _add_pit_laps(laps, pit_stops):
    """The car enters the pit lane at the end of one lap and leaves it at the start of the next."""
    stops = pd.MultiIndex.from_frame(pit_stops[_KEYS])
    enters = pd.Series(pd.MultiIndex.from_frame(laps[_KEYS]).isin(stops), laps.index)
    exits = laps["is_pit_out_lap"].eq(True)
    car = laps["driver_number"]
    laps["pit_entry"] = enters | exits.groupby(car).shift(-1, fill_value=False)
    laps["pit_exit"] = exits | enters.groupby(car).shift(1, fill_value=False)
    return laps


def _add_tyres(laps, stints):
    """Compound and age of each lap, missing in laps without a stint.

    A stint is doubtful if it starts without a pit exit or has one inside: the source may have
    placed the tyre change on another lap.
    """
    pairs = laps[[*_KEYS, "pit_exit"]].merge(stints, on="driver_number")
    pairs = pairs[pairs["lap_number"].between(pairs["lap_start"], pairs["lap_end"])]
    pairs = pairs.sort_values("lap_start").drop_duplicates(_KEYS, keep="last")
    pairs["tyre_age"] = pairs["tyre_age_at_start"] + pairs["lap_number"] - pairs["lap_start"]
    starts = pairs["lap_number"] == pairs["lap_start"]
    mismatch = (starts != pairs["pit_exit"]) & (pairs["lap_number"] > 1)
    stint = [pairs["driver_number"], pairs["lap_start"]]
    pairs["tyre_doubtful"] = mismatch.groupby(stint).transform("any")
    laps = laps.merge(
        pairs[[*_KEYS, "compound", "tyre_age", "tyre_doubtful"]], on=_KEYS, how="left"
    )
    laps["tyre_age"] = laps["tyre_age"].astype("Int64")
    laps["tyre_doubtful"] = laps["tyre_doubtful"].ne(False)
    return laps


def _add_times(laps):
    """Accumulated time and gap at the end of the lap. A missing time leaves the later ones out."""
    by_car = laps.groupby("driver_number")["lap_time_s"]
    laps["H"] = by_car.transform(lambda times: times.cumsum(skipna=False)).round(3)
    laps["valid_for_gaps"] = laps["H"].notna()
    ordered = laps[laps["valid_for_gaps"]].sort_values(["lap_number", "H"])
    laps["gap_ahead_s"] = ordered.groupby("lap_number")["H"].diff().round(3)
    return laps


def _lap_status(laps, intervals):
    """Worst track status during each lap, with a margin for the error of `date_start`."""
    margin = pd.Timedelta(seconds=START_MARGIN_S)
    start = laps["date_start"]
    end = start.groupby(laps["driver_number"]).shift(-1)
    end = end.fillna(start + pd.to_timedelta(laps["lap_time_s"], unit="s"))
    status = pd.Series(GREEN, laps.index).mask(start.isna(), UNKNOWN)
    for level in (YELLOW, VSC, SAFETY_CAR):
        for interval in intervals[intervals["status"] == level].itertuples():
            # Without an end, the lap or the interval is taken to last until the end of the race.
            starts_before = pd.isna(interval.end) | (start - margin <= interval.end)
            ends_after = end.isna() | (end + margin >= interval.start)
            status = status.mask(start.notna() & starts_before & ends_after, level)
    return status


def _laps_with_unknown_order(laps, results):
    """Laps completed by some car without a valid `H`: it could be just ahead of any other.

    The lap in which a car retires is not one of them, because it does not complete it.
    """
    last_valid = laps[laps["valid_for_gaps"]].groupby("driver_number")["lap_number"].max()
    completed = results.set_index("driver_number")["laps"]
    return {
        lap
        for car, last in completed.items()
        for lap in range(last_valid.get(car, 0) + 1, last + 1)
    }


def _is_clean(laps, results):
    """Green, without pit stop, and far from the car ahead at both ends of the lap."""
    unknown_order = _laps_with_unknown_order(laps, results)
    gap_end = laps["gap_ahead_s"].fillna(np.inf)  # the first car has no gap
    gap_start = gap_end.groupby(laps["driver_number"]).shift(1)
    return (
        (laps["track_status"] == GREEN)
        & ~laps["pit_entry"]
        & ~laps["pit_exit"]
        & (laps["lap_number"] > 1)
        & laps["valid_for_gaps"]
        & ~laps["tyre_doubtful"]
        & ~laps["lap_number"].isin(unknown_order)
        & ~(laps["lap_number"] - 1).isin(unknown_order)
        & (gap_start > CLEAN_GAP_S)
        & (gap_end > CLEAN_GAP_S)
    )


def _dates(text):
    return pd.to_datetime(text, format="ISO8601", utc=True)

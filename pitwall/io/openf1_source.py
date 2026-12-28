"""OpenF1 adapter, main source: laps, stints, gaps, pit stops, and race control messages.

Returns tables with the rows of the public REST API; URLs and JSON stay inside this module.
"""

import time

import pandas as pd
import requests

_URL = "https://api.openf1.org/v1"
_TIMEOUT_S = 30
_HEAVY_PAUSE_S = 2.5  # besides the other: 20 requests per minute, under its limit of 30
_PAUSE_S = 0.5  # before each request; it answers 429 to several requests in a row


def find_race(year: int, circuit: str) -> int:
    """Session key of the race held in `year` at `circuit` (OpenF1 short name)."""
    query = {"year": year, "circuit_short_name": circuit, "session_name": "Race"}
    sessions = _get("sessions", query, ["session_key"])
    if len(sessions) != 1:
        raise ValueError(f"Expected one race for {year} {circuit}, found {len(sessions)}")
    return int(sessions["session_key"].iloc[0])


def find_race_on(day: str) -> int:
    """Session key of the race that started on a day, in UTC."""
    query = {"session_name": "Race", "date_start>": f"{day}T00:00:00", "date_start<": f"{day}T23:59:59"}
    sessions = _get("sessions", query, ["session_key"])
    if len(sessions) != 1:
        raise ValueError(f"Expected one race on {day}, found {len(sessions)}")
    return int(sessions["session_key"].iloc[0])


def load_location(session_key: int, car: int, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    """Where a car was, about 4 times per second, in the units of the source. Each car is a heavy
    request, so there is a longer pause."""
    time.sleep(_HEAVY_PAUSE_S)
    query = {"session_key": session_key, "driver_number": car}
    query |= {"date>": start.isoformat()[:19], "date<": end.isoformat()[:19]}
    return _get("location", query, ["date", "driver_number", "x", "y"])


def load_laps(session_key: int) -> pd.DataFrame:
    """One row per car and lap, times in seconds. `date_start` is approximate."""
    sectors = ["duration_sector_1", "duration_sector_2", "duration_sector_3"]
    columns = ["driver_number", "lap_number", "date_start", "lap_duration", *sectors]
    return _get("laps", {"session_key": session_key}, [*columns, "is_pit_out_lap"])


def load_stints(session_key: int) -> pd.DataFrame:
    """One row per car and stint: first and last lap, compound, and age of the tyre when fitted."""
    columns = ["driver_number", "lap_start", "lap_end", "compound", "tyre_age_at_start"]
    return _get("stints", {"session_key": session_key}, columns)


def load_gaps(session_key: int) -> pd.DataFrame:
    """Gaps during the race, as text: seconds, or "+1 LAP" for lapped cars."""
    columns = ["date", "driver_number", "gap_to_leader", "interval"]
    gaps = _get("intervals", {"session_key": session_key}, columns)
    # The API mixes numbers and text, which cannot be stored in one Parquet column.
    return gaps.astype({"gap_to_leader": "string", "interval": "string"})


def load_pit_stops(session_key: int) -> pd.DataFrame:
    """Seconds stationary (often missing) and in the pit lane, for each pit stop."""
    columns = ["date", "driver_number", "lap_number", "stop_duration", "lane_duration"]
    return _get("pit", {"session_key": session_key}, columns)


def load_race_control(session_key: int) -> pd.DataFrame:
    """Race control messages: flags, neutralizations, and penalties."""
    columns = ["date", "lap_number", "driver_number", "category", "flag", "scope", "sector"]
    return _get("race_control", {"session_key": session_key}, [*columns, "message"])


def load_season_sessions(year: int) -> pd.DataFrame:
    """Races held in a season, with their circuit (short name), and whether each one had a red flag
    or was run on wet tyres."""
    races = _get("sessions", {"year": year, "session_name": "Race"}, None)
    races = races[~races["is_cancelled"].astype(bool)] if "is_cancelled" in races else races
    races = races.rename(columns={"circuit_short_name": "circuit"})
    races = races[["year", "session_key", "date_start", "circuit"]].reset_index(drop=True)
    # Some messages of a red flag have no `flag`, and the API does not search inside a text.
    keys = {"session_key>": races["session_key"].min(), "session_key<": races["session_key"].max()}
    searches = {"red_flag": [("race_control", {"flag": "RED"})], "wet": []}
    searches["red_flag"] += [("race_control", {"message": "RED FLAG - RACE SUSPENDED"})]
    searches["wet"] += [("stints", {"compound": name}) for name in ("INTERMEDIATE", "WET")]
    for name, queries in searches.items():
        found = [_get(endpoint, query | keys, ["session_key"]) for endpoint, query in queries]
        races[name] = races["session_key"].isin(pd.concat(found)["session_key"])
    return races


def load_season_neutralizations(year: int) -> pd.DataFrame:
    """Messages about safety cars of every session of a season."""
    query = {"category": "SafetyCar", "date>": f"{year}-01-01", "date<": f"{year}-12-31T23:59:59"}
    return _get("race_control", query, ["session_key", "date", "lap_number", "message"])


def _get(endpoint: str, params: dict, columns: list[str] | None) -> pd.DataFrame:
    """Rows of a query, with every column if none is given. No rows is a 404 in this API."""
    time.sleep(_PAUSE_S)
    response = requests.get(f"{_URL}/{endpoint}", params=params, timeout=_TIMEOUT_S)
    if response.status_code == 404 and columns:
        return pd.DataFrame(columns=columns)
    response.raise_for_status()
    rows = pd.DataFrame(response.json())
    return rows if columns is None else rows[columns]

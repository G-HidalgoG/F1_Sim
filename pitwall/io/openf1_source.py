"""OpenF1 adapter, main source: laps, stints, gaps, pit stops, and race control messages.

Returns tables with the rows of the public REST API; URLs and JSON stay inside this module.
"""

import time

import pandas as pd
import requests

_URL = "https://api.openf1.org/v1"
_TIMEOUT_S = 30
_PAUSE_S = 0.5  # before each request; it answers 429 to several requests in a row


def find_race(year: int, circuit: str) -> int:
    """Session key of the race held in `year` at `circuit` (OpenF1 short name)."""
    query = {"year": year, "circuit_short_name": circuit, "session_name": "Race"}
    sessions = _get("sessions", query, ["session_key"])
    if len(sessions) != 1:
        raise ValueError(f"Expected one race for {year} {circuit}, found {len(sessions)}")
    return int(sessions["session_key"].iloc[0])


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


def _get(endpoint: str, params: dict, columns: list[str]) -> pd.DataFrame:
    time.sleep(_PAUSE_S)
    response = requests.get(f"{_URL}/{endpoint}", params=params, timeout=_TIMEOUT_S)
    response.raise_for_status()
    return pd.DataFrame(response.json())[columns]

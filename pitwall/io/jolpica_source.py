"""Jolpica adapter: lap times, positions, and official results, to check and complete OpenF1.

Asks for the pages of the Ergast-style REST API and returns tables with times in seconds.
"""

import time

import pandas as pd
import requests

_URL = "https://api.jolpi.ca/ergast/f1"
_TIMEOUT_S = 30
_PAGE_ROWS = 100  # maximum the API accepts
_PAUSE_S = 1.0  # between pages; its limits are 4 requests per second and 500 per hour
_MAX_RETRIES = 5  # after a 429, which can still come from the hourly limit


def find_round(year: int, circuit_id: str) -> int:
    """Round of the race held in `year` at `circuit_id` (Jolpica identifier)."""
    races = _get(f"{year}/circuits/{circuit_id}/races", 0)["RaceTable"]["Races"]
    if len(races) != 1:
        raise ValueError(f"Expected one race for {year} {circuit_id}, found {len(races)}")
    return int(races[0]["round"])


def load_results(year: int, race_round: int) -> pd.DataFrame:
    """Official result per car. `race_time_s` includes penalties and is missing if not given."""
    race = _get(f"{year}/{race_round}/results", 0)["RaceTable"]["Races"][0]
    rows = [
        {
            "driver_id": result["Driver"]["driverId"],
            "driver_number": int(result["number"]),
            "position": int(result["position"]),
            "laps": int(result["laps"]),
            "status": result["status"],
            "race_time_s": int(result["Time"]["millis"]) / 1000 if "Time" in result else None,
        }
        for result in race["Results"]
    ]
    return pd.DataFrame(rows)


def load_lap_times(year: int, race_round: int) -> pd.DataFrame:
    """Lap time and position of each driver at the end of each lap."""
    rows, offset, total = [], 0, 1
    while offset < total:
        page = _get(f"{year}/{race_round}/laps", offset)
        for race in page["RaceTable"]["Races"]:
            for lap in race["Laps"]:
                rows += [_lap_row(int(lap["number"]), timing) for timing in lap["Timings"]]
        total = int(page["total"])
        offset += _PAGE_ROWS
        time.sleep(_PAUSE_S)
    return pd.DataFrame(rows)


def load_season_results(year: int) -> pd.DataFrame:
    """Result and grid position of each car in every race of a season. In `position_text`, R is a
    retirement and W, a car that did not start. A car that stops with 90% of the race done has a number
    there, and only its `status` tells. A `grid` of 0 is a start from the pit lane."""
    rows, offset, total = [], 0, 1
    while offset < total:
        page = _get(f"{year}/results", offset)
        for race in page["RaceTable"]["Races"]:
            for result in race["Results"]:
                numbers = (result[name] for name in ("laps", "number", "grid", "position"))
                texts = (race["Circuit"]["circuitId"], result["positionText"], result["status"])
                rows.append((race["date"], *texts, *map(int, numbers)))
        total = int(page["total"])
        offset += _PAGE_ROWS
        time.sleep(_PAUSE_S)
    texts, numbers = ["circuit_id", "position_text", "status"], ["laps", "driver_number", "grid"]
    return pd.DataFrame(rows, columns=["date", *texts, *numbers, "position"])


def _lap_row(lap: int, timing: dict) -> dict:
    minutes, seconds = timing["time"].split(":")
    return {
        "driver_id": timing["driverId"],
        "lap_number": lap,
        "position": int(timing["position"]),
        "lap_time_s": round(int(minutes) * 60 + float(seconds), 3),
    }


def _get(path: str, offset: int) -> dict:
    query = {"limit": _PAGE_ROWS, "offset": offset}
    for attempt in range(_MAX_RETRIES + 1):
        response = requests.get(f"{_URL}/{path}/", params=query, timeout=_TIMEOUT_S)
        if response.status_code != 429:
            response.raise_for_status()
            return response.json()["MRData"]
        if attempt < _MAX_RETRIES:
            time.sleep(float(response.headers.get("Retry-After", _PAUSE_S)))
    raise RuntimeError(f"Jolpica still limits requests after {_MAX_RETRIES} retries: {path}")

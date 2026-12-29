"""Downloads the practice sessions and the extra dry races of the study, and keeps them in
`data/practice/`, where the simulator does not look. OpenF1 is asked at most 27 times per minute."""

import time

import pandas as pd
import requests

from pitwall import calibration
from pitwall.io import files, openf1_source

DIR = files.DATA_DIR / "practice"
YEAR = 2026
_URL = "https://api.openf1.org/v1"
_PAUSE_S = 2.2
_TABLES = {
    "laps": openf1_source.load_laps,
    "stints": openf1_source.load_stints,
    "race_control": openf1_source.load_race_control,
}
# Dry races that the simulator does not store: names in OpenF1 and in Jolpica.
EXTRA = {
    "melbourne": ("Melbourne", "albert_park"),
    "singapore": ("Singapore", "marina_bay"),
    "lusail": ("Lusail", "losail"),
    "yas_marina": ("Yas Marina Circuit", "yas_marina"),
}


def dry_races(circuits: dict) -> pd.DataFrame:
    """Dry races of the year without a red flag, in order. `circuits`: names in OpenF1 and Jolpica."""
    names = {openf1: name for name, (openf1, _) in (circuits | EXTRA).items()}
    sessions = files.load_history()["sessions"]
    dry = sessions[(sessions["year"] == YEAR) & ~sessions["red_flag"] & ~sessions["wet"]]
    return dry.assign(race=dry["circuit"].map(names)).sort_values("date_start")


def download_practice(races: pd.DataFrame) -> None:
    """Sessions, teams, and raw tables of the practices of those weekends that are not stored yet."""
    DIR.mkdir(parents=True, exist_ok=True)
    if not (DIR / "sessions.parquet").exists():
        everything = _get("sessions", {"year": YEAR})
        meeting = everything.set_index("session_key")["meeting_key"]
        name = pd.Series(races["race"].to_numpy(), races["session_key"].map(meeting))
        found = everything[everything["meeting_key"].isin(name.index)]
        found = found[found["session_name"].str.fullmatch(r"Practice \d")]
        found = found.assign(race=found["meeting_key"].map(name))
        found["session"] = "FP" + found["session_name"].str[-1]
        found = found[["race", "session", "session_key", "date_start"]].sort_values("date_start")
        found.reset_index(drop=True).to_parquet(DIR / "sessions.parquet")
    for row in pd.read_parquet(DIR / "sessions.parquet").itertuples():
        for table, load in _TABLES.items():
            path = DIR / f"{row.race}_{row.session}_{table}.parquet"
            if not path.exists():
                time.sleep(_PAUSE_S)
                load(row.session_key).to_parquet(path)
    for row in races.itertuples():
        path = DIR / f"{row.race}_drivers.parquet"
        if not path.exists():
            drivers = _get("drivers", {"session_key": row.session_key})
            drivers[["driver_number", "name_acronym", "team_name"]].to_parquet(path)


def download_extra(download) -> None:
    """Lap tables of the extra races. `download` gives the raw tables from the two names."""
    for race, names in EXTRA.items():
        path = DIR / f"{race}_lap_table.parquet"
        if not path.exists():
            time.sleep(60)  # its requests come close together, so the last minute has to be empty
            calibration.build_lap_table(race, download(*names)).to_parquet(path)


def load_sessions() -> pd.DataFrame:
    return pd.read_parquet(DIR / "sessions.parquet")


def load_practice(race: str, session: str) -> dict[str, pd.DataFrame]:
    return {name: pd.read_parquet(DIR / f"{race}_{session}_{name}.parquet") for name in _TABLES}


def load_drivers(race: str) -> pd.DataFrame:
    """Name and team of each car in that race."""
    return pd.read_parquet(DIR / f"{race}_drivers.parquet").set_index("driver_number")


def load_lap_table(race: str) -> pd.DataFrame:
    if race in EXTRA:
        return pd.read_parquet(DIR / f"{race}_lap_table.parquet")
    return files.load_lap_table(f"{YEAR}_{race}")


def _get(endpoint: str, params: dict) -> pd.DataFrame:
    time.sleep(_PAUSE_S)
    response = requests.get(f"{_URL}/{endpoint}", params=params, timeout=30)
    response.raise_for_status()
    return pd.DataFrame(response.json())

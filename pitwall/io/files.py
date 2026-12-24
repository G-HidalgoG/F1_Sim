"""Local copy of the races, in Parquet, and parameters of each circuit, in YAML."""

from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
import yaml

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
CONFIG_DIR = Path(__file__).resolve().parents[2] / "configs"
RAW_TABLES = (
    "laps",
    "stints",
    "gaps",
    "pit_stops",
    "race_control",
    "results",
    "jolpica_laps",
)
HISTORY_TABLES = ("sessions", "neutralizations", "results")


def has_raw(race: str) -> bool:
    """Whether every raw table of the race is stored."""
    return all(_raw_path(race, name).exists() for name in RAW_TABLES)


def save_raw(race: str, tables: dict[str, pd.DataFrame]) -> None:
    for name in RAW_TABLES:
        _write(tables[name], _raw_path(race, name))


def load_raw(race: str) -> dict[str, pd.DataFrame]:
    return {name: pd.read_parquet(_raw_path(race, name)) for name in RAW_TABLES}


def save_history(tables: dict[str, pd.DataFrame]) -> None:
    """Tables of several seasons, to know how often things happen."""
    for name in HISTORY_TABLES:
        _write(tables[name], DATA_DIR / "history" / f"{name}.parquet")


def load_history() -> dict[str, pd.DataFrame]:
    return {
        name: pd.read_parquet(DATA_DIR / "history" / f"{name}.parquet") for name in HISTORY_TABLES
    }


def has_history() -> bool:
    """Whether the seasons are stored. A copy from before the circuits, the grids, or the status of each
    car were kept does not count."""
    paths = {name: DATA_DIR / "history" / f"{name}.parquet" for name in HISTORY_TABLES}
    stored = all(path.exists() for path in paths.values())
    needed = (("sessions", "circuit"), ("results", "grid"), ("results", "status"))
    return stored and all(column in pq.read_schema(paths[n]).names for n, column in needed)


def save_lap_table(race: str, table: pd.DataFrame) -> None:
    _write(table, DATA_DIR / race / "lap_table.parquet")


def load_lap_table(race: str) -> pd.DataFrame:
    return pd.read_parquet(DATA_DIR / race / "lap_table.parquet")


def stored_races() -> list[str]:
    """Races with a lap table."""
    return sorted(path.parent.name for path in DATA_DIR.glob("*/lap_table.parquet"))


def save_config(race: str, parameters: dict) -> None:
    CONFIG_DIR.mkdir(exist_ok=True)
    header = "# Written by `python main.py calibrate`. Origin is `data`, `paper`, or `assumption`.\n"
    text = yaml.safe_dump(parameters, sort_keys=False, default_flow_style=None, width=100)
    (CONFIG_DIR / f"{race}.yaml").write_text(header + text)


def load_config(race: str) -> dict:
    return yaml.safe_load((CONFIG_DIR / f"{race}.yaml").read_text())


def _raw_path(race: str, name: str) -> Path:
    return DATA_DIR / race / "raw" / f"{name}.parquet"


def _write(table: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    table.to_parquet(path, index=False)

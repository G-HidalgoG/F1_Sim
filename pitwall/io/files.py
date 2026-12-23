"""Local copy of the races: raw tables from the sources and the lap table, in Parquet."""

from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
RAW_TABLES = (
    "laps",
    "stints",
    "gaps",
    "pit_stops",
    "race_control",
    "results",
    "jolpica_laps",
)


def has_raw(race: str) -> bool:
    """Whether every raw table of the race is stored."""
    return all(_raw_path(race, name).exists() for name in RAW_TABLES)


def save_raw(race: str, tables: dict[str, pd.DataFrame]) -> None:
    for name in RAW_TABLES:
        _write(tables[name], _raw_path(race, name))


def load_raw(race: str) -> dict[str, pd.DataFrame]:
    return {name: pd.read_parquet(_raw_path(race, name)) for name in RAW_TABLES}


def save_lap_table(race: str, table: pd.DataFrame) -> None:
    _write(table, DATA_DIR / race / "lap_table.parquet")


def load_lap_table(race: str) -> pd.DataFrame:
    return pd.read_parquet(DATA_DIR / race / "lap_table.parquet")


def stored_races() -> list[str]:
    """Races with a lap table."""
    return sorted(path.parent.name for path in DATA_DIR.glob("*/lap_table.parquet"))


def _raw_path(race: str, name: str) -> Path:
    return DATA_DIR / race / "raw" / f"{name}.parquet"


def _write(table: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    table.to_parquet(path, index=False)

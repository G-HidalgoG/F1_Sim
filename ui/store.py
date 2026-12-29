"""Results on disk, each one with a fingerprint of the calibration and of the code that gave it."""

import hashlib
import json
from datetime import datetime
from pathlib import Path

from pitwall.io import files

ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = ROOT / "results" / "ui"
CODE = ("pitwall/**/*.py", "ui/answers.py")
ALL_CODE = ("pitwall/**/*.py", "ui/*.py")


def fingerprint(calibration: str) -> dict:
    """It changes with any byte of the file of the circuit, or of the code that calculates."""
    config = hashlib.sha256((files.CONFIG_DIR / f"{calibration}.yaml").read_bytes())
    return {"config": config.hexdigest()[:12], "code": code_now()}


def code_now(patterns: tuple = CODE) -> str:
    """A fingerprint of the files as they are on disk."""
    code = hashlib.sha256()
    for path in sorted(path for pattern in patterns for path in ROOT.glob(pattern)):
        code.update(f"{path.relative_to(ROOT)}\n".encode() + path.read_bytes())
    return code.hexdigest()[:12]


def save(tab: str, options: dict, made_with: dict, answer: dict) -> dict:
    """`made_with` is the fingerprint of before calculating."""
    content = {"tab": tab, "options": options, "fingerprint": made_with}
    content |= {"made": datetime.now().isoformat(timespec="seconds"), "answer": files.json_ready(answer)}
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path = _path(tab, options)
    draft = path.with_suffix(".part")
    draft.write_text(json.dumps(content, allow_nan=False))
    draft.replace(path)  # never half a file
    return content


def load(tab: str, options: dict) -> dict | None:
    """A stored result, and which parts of its fingerprint have changed since then."""
    path = _path(tab, options)
    if not path.exists():
        return None
    content, now = json.loads(path.read_text()), fingerprint(options["calibration"])
    return content | {"changed": [part for part in now if now[part] != content["fingerprint"][part]]}


def latest(tab: str) -> list[dict]:
    """The options of the stored results of a tab, the last one first."""
    paths = sorted(RESULTS_DIR.glob(f"{tab}~*.json"), key=lambda path: -path.stat().st_mtime_ns)
    return [dict(part.split("=", 1) for part in path.stem.split("~")[1:]) for path in paths]


def _path(tab, options):
    """The options were checked, so they are safe in the name of a file."""
    return RESULTS_DIR / ("~".join([tab, *(f"{k}={v}" for k, v in options.items())]) + ".json")

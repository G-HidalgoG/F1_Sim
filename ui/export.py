"""Static export of the visual interface for hosting without a server (e.g. GitHub Pages).

Uses the same server functions as the live interface so every number is identical, writes only inside
the target folder, and refuses to overwrite a non-empty folder unless it is an earlier export."""

import json
import shutil
from pathlib import Path

from ui import options, server, store
from ui.tabs import TABS

MARKER = "data/catalog.json"


def static_path(endpoint: str, given: dict | None = None) -> str:
    """Canonical relative path under `data/` for a static JSON response."""
    parts = [f"{k}={v}" for k, v in sorted((given or {}).items()) if v is not None]
    return f"data/{'~'.join([endpoint, *parts])}.json"


def _safe_path(root: Path, rel: str) -> Path:
    """Resolve `root / rel` and refuse any path outside `root`."""
    resolved = (root / rel).resolve()
    if resolved != root and root not in resolved.parents:
        raise ValueError(f"refusing to write outside {root}: {rel}")
    return resolved


def _is_earlier_export(folder: Path) -> bool:
    catalog_file = folder / MARKER
    if not catalog_file.is_file() or catalog_file.is_symlink():
        return False
    try:
        data = json.loads(catalog_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return isinstance(data, dict) and data.get("demo") is True


def _prepare_folder(folder: Path) -> Path:
    """Create `folder` if needed, or clean it only if it is empty or an earlier export."""
    root = folder.resolve()
    if root.exists():
        if not root.is_dir():
            raise ValueError(f"{folder} exists and is not a folder")
        entries = [p for p in root.iterdir() if p.name != ".git"]
        if entries:
            if not _is_earlier_export(root):
                raise ValueError(f"{folder} is not empty and is not an earlier export")
            for entry in entries:
                if entry.name == ".nojekyll":
                    continue
                if entry.is_symlink() or entry.is_file():
                    entry.unlink()
                elif entry.is_dir():
                    shutil.rmtree(entry)
    else:
        root.mkdir(parents=True, exist_ok=True)
    return root


def _write_json(root: Path, rel: str, payload) -> None:
    target = _safe_path(root, rel)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, allow_nan=False, separators=(",", ":")), encoding="utf-8")


def _copy_static(root: Path) -> None:
    """Copy `ui/static/` (marking `index.html` for demo mode) and `ui/fonts/` with licenses."""
    for src in sorted(server.STATIC.rglob("*")):
        if not src.is_file() or src.suffix not in server.TYPES:
            continue
        rel = src.relative_to(server.STATIC).as_posix()
        dst = _safe_path(root, rel)
        dst.parent.mkdir(parents=True, exist_ok=True)
        if rel == "index.html":
            html = src.read_text(encoding="utf-8")
            if "<html lang=\"en\">" not in html:
                raise ValueError("index.html does not start with <html lang=\"en\">")
            dst.write_text(html.replace("<html lang=\"en\">", "<html lang=\"en\" data-demo=\"1\">", 1), encoding="utf-8")
        else:
            shutil.copyfile(src, dst)
    fonts_dir = _safe_path(root, "fonts")
    fonts_dir.mkdir(parents=True, exist_ok=True)
    for src in sorted(server.FONTS.iterdir()):
        if src.is_file() and (src.suffix == ".ttf" or src.name.endswith("-OFL.txt")):
            shutil.copyfile(src, _safe_path(root, f"fonts/{src.name}"))


def _matches(checked: dict, filters: dict) -> bool:
    if filters.get("calibration") and checked.get("calibration") != filters["calibration"]:
        return False
    if filters.get("pace") and "pace" in checked and checked["pace"] != filters["pace"]:
        return False
    if filters.get("races") is not None and "races" in checked and checked["races"] != filters["races"]:
        return False
    if filters.get("seed") is not None and "seed" in checked and checked["seed"] != filters["seed"]:
        return False
    return not (filters.get("targets") and "target" in checked and str(checked["target"]) not in filters["targets"])


def _export_tab(root: Path, tab, known_calibrations: set[str], filters: dict) -> tuple[list[dict], list[dict]]:
    """Export all matching up-to-date stored answers for `tab`. Returns (available_options, answers)."""
    exported_opts, answers_list = [], []
    seen = set()
    for raw_opts in store.latest(tab.name):
        if raw_opts.get("calibration") not in known_calibrations:
            continue
        try:
            checked = options.check(raw_opts, tab.options)
        except ValueError:
            continue
        if not _matches(checked, filters):
            continue
        key = tuple(checked.items())
        if key in seen:
            continue
        found = server.get_answer({"tab": tab.name, **{k: str(v) for k, v in checked.items()}})
        if found.get("changed"):
            continue
        seen.add(key)
        _write_json(root, static_path("answer", {"tab": tab.name, **checked}), found)
        exported_opts.append(checked)
        answers_list.append((checked, found))
    _write_json(root, static_path("latest", {"tab": tab.name}), exported_opts)
    return exported_opts, answers_list


def _export_explain_gaps(root: Path, items: list[tuple[dict, dict]]) -> int:
    """Export the simulated race gaps for every story in the exported `explain` answers."""
    seen = set()
    for checked, found in items:
        for one in found["answer"].get("races", []):
            key = (checked["calibration"], checked["pace"], checked["seed"], one["scenario"])
            if key in seen:
                continue
            seen.add(key)
            given = {
                "calibration": checked["calibration"],
                "pace": checked["pace"],
                "seed": str(checked["seed"]),
                "scenario": str(one["scenario"]),
            }
            _write_json(root, static_path("gaps", given), server.get_gaps(given))
    return len(seen)


def _export_pitwall_extras(root: Path, items: list[tuple[dict, dict]]) -> dict[str, int]:
    """Export real_race, exits, laps, and map for the exported `pitwall` answers."""
    calibrations, pairs = set(), set()
    for checked, _ in items:
        calibrations.add(checked["calibration"])
        pairs.add((checked["calibration"], checked["car"]))
    maps = 0
    for cal in sorted(calibrations):
        _write_json(root, static_path("laps", {"calibration": cal}), server.get_laps({"calibration": cal}))
        try:
            track = server.get_map({"calibration": cal})
        except server.NotFound:
            track = None
        if track is not None:
            _write_json(root, static_path("map", {"calibration": cal}), track)
            maps += 1
    for cal, car in sorted(pairs):
        given = {"calibration": cal, "car": str(car)}
        _write_json(root, static_path("race", given), server.get_race(given))
        _write_json(root, static_path("exits", given), server.get_exits(given))
    return {"laps": len(calibrations), "maps": maps, "races": len(pairs), "exits": len(pairs)}


def export(
    folder: Path,
    *,
    calibration: str | None = None,
    pace: str | None = None,
    races: int | None = None,
    seed: int | None = None,
    targets: tuple[str, ...] | list[str] | None = None,
) -> dict:
    """Write a complete static demo of the interface into `folder` and return a summary."""
    root = _prepare_folder(Path(folder))
    base_catalog = server.get_catalog({})
    known_calibrations = {c["calibration"] for c in base_catalog["circuits"]}
    filters = {
        "calibration": calibration,
        "pace": pace,
        "races": races,
        "seed": seed,
        "targets": set(targets) if targets else None,
    }
    _copy_static(root)
    available, used_calibrations = {}, set()
    counts = {}
    for tab in TABS:
        opts_list, items = _export_tab(root, tab, known_calibrations, filters)
        available[tab.name] = opts_list
        counts[tab.name] = len(opts_list)
        for checked in opts_list:
            used_calibrations.add(checked["calibration"])
        if tab.name == "explain":
            counts["gaps"] = _export_explain_gaps(root, items)
        elif tab.name == "pitwall":
            counts |= _export_pitwall_extras(root, items)
    demo_catalog = {
        **base_catalog,
        "circuits": [c for c in base_catalog["circuits"] if c["calibration"] in used_calibrations],
        "demo": True,
        "available": available,
    }
    _write_json(root, static_path("catalog"), demo_catalog)
    return {"folder": str(root), "counts": counts}

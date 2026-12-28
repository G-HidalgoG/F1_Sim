"""The tabs of the page, in order. A new one is a line here and a file in `static/tabs/` with its name."""

from collections.abc import Callable
from dataclasses import dataclass

from ui import answers, options


@dataclass(frozen=True)
class Tab:
    name: str
    title: str
    says: str  # what it answers, in one line
    options: dict  # what the calculation needs, each one with its check from `options.py`
    run: Callable  # run(options, progress), from `answers.py`


TABS = (
    Tab("explain", "What has to happen", "What goes together with a driver reaching a target, and what those races look like.", {"calibration": options.calibration, "pace": options.pace, "car": options.car_with_pace, "target": options.target, "races": options.races, "seed": options.seed}, answers.what_has_to_happen),
    Tab("simulate", "Simulate", "How likely each final position is for every driver, from the real grid.", {"calibration": options.calibration, "pace": options.pace, "races": options.races, "seed": options.seed}, answers.simulate),
    Tab("pitwall", "Pitwall", "What the engine advised a driver on each lap of a real race, and what the team did.", {"calibration": options.calibration, "car": options.car, "seed": options.seed}, answers.pitwall),
)  # fmt: skip

# Not a tab: the positions of the cars for the map, which are downloaded only when asked for.
MAP = Tab("map", "Map", "", {"calibration": options.calibration}, answers.download_map)

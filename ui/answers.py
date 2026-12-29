"""The calculations of the page: each one takes the options already checked and a function to tell its
progress, `progress(done, total)`, and returns plain values. The simulator does all the work."""

import base64
import warnings

import numpy as np
import pandas as pd

from pitwall import calibration, explain, monte_carlo, story, tracking
from pitwall.core_numba import simulate as run_races
from pitwall.engines import rollout
from pitwall.io import files, openf1_source, races
from pitwall.state import GREEN, SAFETY_CAR, VSC, positions
from ui import catalog

warnings.filterwarnings("ignore", message="tyres older")  # of any car, in thousands of races

LIMIT_S = 60.0  # for M2 on each lap, so that a busy computer never cuts it
MAP_STEP_S = 0.5
NOWHERE = -32768  # of a car without a position


def _question(options):
    name = options["calibration"]
    return races.load_question(catalog.race_of(name), files.load_config(name), options["pace"])


# What has to happen


def what_has_to_happen(options, progress):
    race, left_out = _question(options)
    n, seed, car = options["races"], options["seed"], options["car"]
    progress(0, n)
    found = explain.explain(
        race, car, options["target"], n, seed, progress=lambda done: progress(done, n)
    )
    for one in found["races"]:
        table = monte_carlo.one_race(race, seed, one["scenario"])
        one["race"] = story.picture(table, race.places)
        one["moments"] = story.tell(one["race"], car)
    events = found["events"]
    kept = ("n", "reached", "finished", "finished_reached", "probability", "races_needed")
    kept += ("rivals", "pairs", "races")
    answer = {name: found[name] for name in kept}
    answer |= {"events": events[events["shown"]].drop(columns="shown"), "left_out": left_out}
    return answer | {"sentences": sentences(found, options, race.places[car])}


STANDS_OUT = 2.0  # points of difference to be told in the answer: assumption
REACHED = {"win": "wins", "podium": "finishes on the podium", "points": "finishes in the points"}


def sentences(found, options, grid) -> list[str]:
    """The answer in plain words, from the numbers."""
    chance, target = found["probability"], options["target"]
    reaches = REACHED.get(target) or f"finishes {story.ordinal(int(target))} or better"
    first = f"Car {options['car']} {reaches} in {percent(chance['value'])} of the simulated races "
    first += f"({percent(chance['low'])} to {percent(chance['high'])}), from {story.ordinal(int(grid))} on the grid."
    if not found["reached"]:
        return [first, "No race reached the target, so there is nothing to compare."]
    events = found["events"]
    told = events["shown"] & events["clear"] & (events["ratio"] > 1)
    clear = events[told & (events["importance"] >= STANDS_OUT)]
    parts = []
    for kind, some in (("luck", clear[~clear["decision"]]), ("decisions", clear[clear["decision"]])):
        if len(some):
            top = some.sort_values("importance", ascending=False, kind="stable").iloc[0]
            rates = f"{percent(top['with_target'])} of those races, against {percent(top['in_general'])}"
            parts.append(f"in {kind}, {top['event']} ({rates} of all)")
    if not parts:
        return [first, "Nothing stands out: no event is clearly more frequent in those races by 2 points or more."]
    return [first, f"What stands out: {'; '.join(parts)}."]


def percent(share: float) -> str:
    """With enough figures to tell small ones apart."""
    value = 100 * share
    return f"{value:.0f}%" if value >= 10 else f"{value:.1f}%" if value >= 1 else f"{value:.2g}%"


# Simulate


def simulate(options, progress):
    """The table of `race`, with the positions of the races where each car finishes. Those where it retires
    are in `out`: the simulator puts them in the last positions."""
    race, left_out = _question(options)
    n, seed, cars = options["races"], options["seed"], list(race.config["lap_time"]["base"]["cars"])
    counts, placed = None, 0
    progress(0, n)
    for first in range(0, n, monte_carlo.BATCH):
        scenarios = np.arange(first, min(first + monte_carlo.BATCH, n))
        start = monte_carlo.set_up(race, seed, scenarios)
        some = monte_carlo.count(*start, seed, scenarios)
        counts = some if counts is None else counts + some
        placed = placed + _placed(run_races(*start, seed, scenarios))
        progress(counts.n, n)
    if (placed.sum(axis=1) != counts.finished).any():
        raise RuntimeError("the races counted apart are not the same races")
    table = monte_carlo.summary(counts, cars)
    scored = placed[:, : len(monte_carlo.POINTS)].sum(axis=1) / n
    table = table.assign(car=cars, grid=race.places.loc[cars].to_numpy(), in_points=scored)
    table["positions"], table["out"] = (placed / n).tolist(), 1 - counts.finished / n
    order = table.sort_values("position", kind="stable").drop(columns=["finish_low", "finish_high"])
    return {"n": n, "cars": order, "left_out": left_out}


def _placed(result):
    """(C, C): races that each car finishes in each position."""
    size = result.position.shape[1]
    ends = [(result.position[:, car], result.finished[:, car] == 1) for car in range(size)]
    return np.array([np.bincount(place[ran], minlength=size + 1)[1:] for place, ran in ends])


# Pitwall


def pitwall(options, progress):
    """The decisions of a car in a real race. They come from `tracking.follow`, as in the terminal."""
    name, number = options["calibration"], options["car"]
    race = catalog.race_of(name)
    raw, config, _ = races.load_before_race(race, files.load_config(name))
    table, cars = files.load_lap_table(race), list(config["lap_time"]["base"]["cars"])
    moments, zero = tracking.decision_moments(raw, number), _zero(raw, table)
    total = len(moments.loc[: int(raw["results"]["laps"].max())])
    progress(0, total)
    decisions = []
    for told in tracking.follow(race, raw, config, number, LIMIT_S, options["seed"]):
        lap = told.tracked.state.t
        real = tracking.real_action(table, number, lap)
        decided = (moments[lap] - zero).total_seconds()
        decisions.append(_decision(told, cars, number) | {"team": real, "at": decided})
        progress(len(decisions), total)
    return {"decisions": decisions}


def _decision(told, cars, number):
    state, car = told.tracked.state, cars.index(number)
    H, alive = state.H[0], state.alive[0] == 1
    ahead, behind = H[alive & (H < H[car])], H[alive & (H > H[car])]
    return {
        "lap": state.t,
        "position": int(positions(state.H, state.alive)[0, car]),
        "ahead_s": H[car] - ahead.max() if len(ahead) else None,
        "behind_s": behind.min() - H[car] if len(behind) else None,
        "compound": calibration.COMPOUNDS[state.c[0, car]],
        "age": int(state.e[0, car]),
        "track": int(state.z[0]),
        "out": told.out,
        "advice": _told(told.advice.calibrated),
        "easy": _told(told.advice.easy),
        "agree": tracking.agreement(told.advice),
        "chances": _chances(told, car),
        "doubtful": told.tracked.missing,
    }


def _told(advice):
    """A recommendation, with what it gains over the second option. `small`: too little to count. `close`
    are all the other actions for which that is so, by the same rule."""
    other, gain, error = tracking.second_option(advice)
    small = other is None or gain <= max(rollout.SMALLEST, 2 * error)
    gains = advice.values[advice.action] - advice.values
    errors = np.hypot(advice.errors[advice.action], advice.errors)
    near = gains <= np.maximum(rollout.SMALLEST, 2 * errors)  # false if it was not simulated
    close = [int(action) for action in np.flatnonzero(near) if action != advice.action]
    found = {"action": advice.action, "second": other, "gain": gain, "error": error, "small": small}
    return found | {"close": close, "values": advice.values, "enough": advice.enough, "old": advice.past_oldest}


def _chances(told, car):
    """For each action, the chance of finishing in each position or better, in the scenarios that the
    engine drew. A race where the car retires counts for none, although the simulator gives it one of the
    last positions. It is only shown: it does not change the recommendation."""
    actions = np.flatnonzero(~np.isnan(told.advice.calibrated.values))
    size = told.tracked.state.H.shape[1]

    def every_position(result, of_car):
        place = np.where(result.finished[:, of_car], result.position[:, of_car], 0)
        found.append(np.bincount(place, minlength=size + 1))
        return np.zeros(len(place))

    found = []
    for first in range(0, rollout.MOST, rollout.FIRST):
        rollout.block_means(
            told.tracked.state, car, actions, told.model, told.seed, every_position, first
        )
    tally = np.array(found).reshape(-1, len(actions), size + 1).sum(axis=0)
    shares = tally[:, 1:].cumsum(axis=1) / tally.sum(axis=1, keepdims=True)
    return {int(action): share.round(4).tolist() for action, share in zip(actions, shares)}


# A real race, to draw it


def _zero(raw, table):
    """The start of the race, from the starts of the laps and the accumulated times."""
    starts = raw["laps"].rename(columns={"driver_number": "car", "lap_number": "lap"})
    before = table[["car", "lap", "H"]].assign(lap=table["lap"] + 1)
    both = starts.merge(before, on=["car", "lap"]).dropna(subset=["H", "date_start"])
    dates = pd.to_datetime(both["date_start"], format="ISO8601", utc=True)
    return (dates - pd.to_timedelta(both["H"], unit="s")).median()


def real_race(name: str, car: int) -> dict:
    """A stored race in the form of `story.picture`, with the second in which each car ended each lap,
    and its moments for a car. A car counts as out 90 s after it was last heard, as in the pitwall. `age`
    are the laps of its tyres at the end of each lap, `neutral` the safety cars and VSCs, in seconds,
    `enters` the laps that end in the pits, and `result` the official positions."""
    race = catalog.race_of(name)
    raw, table = files.load_raw(race), files.load_lap_table(race)
    laps = int(raw["results"]["laps"].max())
    # A lap without a time was not completed.
    table = table[(table["lap"] <= laps) & table["H"].notna()].sort_values(["car", "lap"])
    status = raw["results"].set_index("driver_number")["status"]
    last = table.groupby("car")["lap"].transform("max") == table["lap"]
    out = ~table["car"].map(status).isin(["Finished", "Lapped"])
    kinds = {calibration.VSC: VSC, calibration.SAFETY_CAR: SAFETY_CAR}
    rows = pd.DataFrame(
        {
            "lap": table["lap"],
            "car": table["car"],
            "position": table.groupby("lap")["H"].rank(method="first").astype(int),
            "compound": table["compound"].where(table["compound"].notna(), "UNKNOWN"),
            "stops": table["pit_exit"],
            "track": table["track_status"].map(kinds).fillna(GREEN).astype(int),
            "retires": last & out,
        }
    )
    grid = calibration.starting_places(races.load_grid(race)[0])
    drawn = story.picture(rows.sort_values(["lap", "position"]), grid)
    drawn["crossed"] = {int(c): mine["H"].round(3).tolist() for c, mine in table.groupby("car")}
    drawn["enters"] = {
        int(c): mine.loc[mine["pit_entry"], "lap"].tolist() for c, mine in table.groupby("car")
    }
    official = raw["results"].set_index("driver_number")["position"]
    drawn["result"] = {int(c): int(place) for c, place in official.items() if pd.notna(place)}
    drawn["age"] = {
        int(c): [None if pd.isna(age) else int(age) + 1 for age in mine["tyre_age"]]
        for c, mine in table.groupby("car")
    }
    zero, heard = _zero(raw, table), tracking.last_heard(raw)
    drawn["neutral"] = [
        {
            "status": kinds[one.status],
            "from": (one.start - zero).total_seconds(),
            "to": None if pd.isna(one.end) else (one.end - zero).total_seconds(),
        }
        for one in calibration.track_intervals(raw["race_control"]).itertuples()
        if one.status in kinds
    ]
    drawn["out_at"] = {
        c: (heard[c] - zero).total_seconds() + tracking.SILENCE_S for c in drawn["retired"]
    }
    return {"race": drawn, "moments": story.tell(drawn, car)}


# Map


def download_map(options, progress):
    """Where every car was during a race, downloaded once and stored next to the race."""
    race = catalog.race_of(options["calibration"])
    raw, table = files.load_raw(race), files.load_lap_table(race)
    zero, cars = _zero(raw, table), sorted(raw["results"]["driver_number"])
    end = zero + pd.to_timedelta(table["H"].max() + 60, unit="s")
    session = openf1_source.find_race_on(raw["laps"]["date_start"].min()[:10])
    parts = []
    for done, car in enumerate(cars):
        progress(done, len(cars))
        parts.append(openf1_source.load_location(session, car, zero, end))
    files.save_location(race, pd.concat(parts, ignore_index=True))
    return {"cars": len(cars)}


def track_map(name: str) -> dict | None:
    """The positions of the cars every `step` seconds, as text of whole numbers of 16 bits, and the
    outline of the circuit from the fastest lap. None if they are not stored."""
    race = catalog.race_of(name)
    if not files.has_location(race):
        return None
    raw, table, found = files.load_raw(race), files.load_lap_table(race), files.load_location(race)
    zero = _zero(raw, table)
    seconds = (pd.to_datetime(found["date"], format="ISO8601", utc=True) - zero).dt.total_seconds()
    found = found.assign(t=seconds)[(found["x"] != 0) | (found["y"] != 0)]
    times = np.arange(0, table["H"].max() + 60, MAP_STEP_S)
    cars, tracks = [], []
    for car, mine in found.sort_values("t").groupby("driver_number"):
        place = np.column_stack([np.interp(times, mine["t"], mine[axis]) for axis in ("x", "y")])
        place[(times > mine["t"].iloc[-1]) | (times < mine["t"].iloc[0])] = NOWHERE
        cars.append(int(car))
        tracks.append(place.round().astype("<i2"))
    lap = table[table["clean"]].sort_values("lap_time_s").iloc[0]
    mine = found[found["driver_number"] == lap["car"]].sort_values("t")
    inside = mine["t"].between(lap["H"] - lap["lap_time_s"], lap["H"])
    return {
        "step": MAP_STEP_S,
        "cars": cars,
        "frames": len(times),
        "nowhere": NOWHERE,
        "positions": base64.b64encode(np.stack(tracks).tobytes()).decode(),
        "outline": mine.loc[inside, ["x", "y"]].astype(int).to_numpy().tolist(),
    }

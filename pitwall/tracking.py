"""Follows a real race: what is known at a moment, the state of the core that comes from it, the pace
corrected with the clean laps seen, and what M2 says with two models of traffic (specs/pitwall.md).

A stop on lap `t` starts at the pit entry, before the line that ends lap `t - 1`. So the decision for
lap `t` is taken when our car ends the second sector of lap `t - 1`, the last timing point before it,
and the state at the line is an estimate.
"""

import time
import warnings
from dataclasses import dataclass, fields

import numpy as np
import pandas as pd

from pitwall import calibration, policies
from pitwall.core_numba import simulate
from pitwall.engines import compare, rollout
from pitwall.state import ACTION_COMPOUND, CONTINUE, GREEN, SAFETY_CAR, VSC, State, positions

SILENCE_S = 90.0  # assumption: a car without any timing point for longer is out of the race
RECENT = 3  # normal laps of a car that tell its usual sectors: assumption
SCENARIOS = 2000  # to predict the final positions
_SECTORS = ["duration_sector_1", "duration_sector_2", "duration_sector_3"]
_TABLE_SECTORS = ["sector_1_s", "sector_2_s", "sector_3_s"]
_KEYS = ["driver_number", "lap_number"]


@dataclass
class Tracked:
    """State at the start of a lap, as estimated at the moment of the decision."""

    state: State
    missing: list[int]  # running cars with doubtful or missing data, estimated from what is known


@dataclass
class Advice:
    """What M2 says on a lap with the calibrated traffic, the main one, and with the easy one."""

    calibrated: rollout.Recommendation
    easy: rollout.Recommendation


@dataclass
class Decision:
    """All there is about the decision for a lap."""

    tracked: Tracked
    config: dict  # with the pace corrected until then
    model: rollout.Model
    seed: int  # of the engine
    advice: Advice
    out: dict  # from `after_pitting`
    seconds: float


def follow(race: str, raw: dict, config: dict, number: int, time_limit: float, seed: int):
    """Follow a race with one car, and give the `Decision` for each lap, from the real state on that lap.
    `config` has the pace of before the race, and `time_limit` is that of each lap."""
    laps, cars = int(raw["results"]["laps"].max()), list(config["lap_time"]["base"]["cars"])
    car = cars.index(number)
    # The source may have an empty lap after the last one of the race: there is nothing to decide there.
    moments = decision_moments(raw, number).loc[:laps]
    mean = policies.mean_parameters(config, laps)
    tables = rollout.believed_tables(config, laps)
    engine_seed = compare.seed_of_engine(seed, 0)

    def decide(lap):
        started = time.perf_counter()
        known = known_at(raw, moments[lap])
        seen = calibration.build_lap_table(race, known)
        tracked = track(known, seen, cars, number, lap, moments, mean)
        now = correct_pace(config, seen[seen["clean"]])
        model = rollout.Model(now, laps, car, tables)
        model.prepare(engine_seed)
        left = time_limit - (time.perf_counter() - started)
        advice = advise(tracked.state, car, model, left, engine_seed)
        seconds = time.perf_counter() - started
        loss = mean.typical_loss[0, tracked.state.z[0]]
        out = after_pitting(tracked.state, car, loss, cars)
        return Decision(tracked, now, model, engine_seed, advice, out, seconds)

    decide(moments.index[0])  # to compile
    for lap in moments.index:
        yield decide(lap)


# What is known


def decision_moments(raw: dict, car: int) -> pd.Series:
    """When the decision for each lap is taken, by lap, from lap 2 to the last one that the car starts.
    A lost sector is taken from the rest of the lap, or else from the previous one: it only sets when
    to decide, and is not told to anyone."""
    laps = raw["laps"][raw["laps"]["driver_number"] == car].sort_values("lap_number")
    two = laps[_SECTORS[0]] + laps[_SECTORS[1]]
    two = two.fillna(laps["lap_duration"] - laps[_SECTORS[2]]).ffill()
    moments = _dates(laps["date_start"]) + pd.to_timedelta(two, unit="s")
    return pd.Series(moments.to_numpy(), laps["lap_number"].to_numpy() + 1).iloc[:-1]


def known_at(raw: dict, moment: pd.Timestamp) -> dict:
    """The raw tables as they were at a moment: without the rows from after it, and with the values that
    were not known yet as missing. The results only keep who takes part and the laps completed.

    After a lost sector, the next ones are only known when the lap ends: nothing else tells when they
    ended."""
    laps = raw["laps"].assign(start=_dates(raw["laps"]["date_start"]))
    laps = laps[laps["start"] <= moment].copy()
    passed = (moment - laps["start"]).dt.total_seconds()
    ended = laps["lap_duration"] <= passed
    ends = laps[_SECTORS].cumsum(axis=1, skipna=False).le(passed, axis=0)
    laps[_SECTORS] = laps[_SECTORS].where(ends.apply(lambda sector: sector | ended))
    laps["lap_duration"] = laps["lap_duration"].where(ended)

    numbers = raw["results"][["driver_id", "driver_number"]]
    official = raw["jolpica_laps"].merge(numbers, on="driver_id")
    official = official.merge(laps[[*_KEYS, "start"]], on=_KEYS)
    ended = official["lap_time_s"] <= (moment - official["start"]).dt.total_seconds()
    official = official[ended]

    stops = raw["pit_stops"]
    left = _dates(stops["date"])
    entered = left - pd.to_timedelta(stops["lane_duration"], unit="s")
    inside = stops[(entered <= moment) & (left > moment)]
    stops = stops[entered <= moment].copy()
    stops.loc[inside.index, ["date", "stop_duration", "lane_duration"]] = None

    # The tyres of a stint are seen when the car leaves the pits.
    current = laps.groupby("driver_number")["lap_number"].max()
    in_pits = pd.MultiIndex.from_arrays([inside["driver_number"], inside["lap_number"] + 1])
    stints = raw["stints"]
    seen = stints["lap_start"] <= stints["driver_number"].map(current)
    seen &= ~pd.MultiIndex.from_frame(stints[["driver_number", "lap_start"]]).isin(in_pits)
    stints = stints[seen]
    until = np.minimum(stints["lap_end"], stints["driver_number"].map(current))

    completed = pd.concat([laps.loc[laps["lap_duration"].notna(), _KEYS], official[_KEYS]])
    completed = completed.groupby("driver_number")["lap_number"].max()
    results = numbers.assign(status="", laps=numbers["driver_number"].map(completed).fillna(0))
    return {
        "laps": laps.drop(columns="start"),
        "stints": stints.assign(lap_end=until),
        "gaps": raw["gaps"][_dates(raw["gaps"]["date"]) <= moment],
        "pit_stops": stops,
        "race_control": raw["race_control"][_dates(raw["race_control"]["date"]) <= moment],
        "results": results.astype({"laps": int}),
        "jolpica_laps": official[raw["jolpica_laps"].columns],
    }


# From data to state


def track(known, table, cars, ours, lap, moments, parameters) -> Tracked:
    """State at the start of `lap`. `known` comes from `known_at`, `table` is its lap table, `ours`
    is our car, one of `cars`, `moments` are its decisions, and `parameters` the mean ones, for the time lost in a stop and behind a
    neutralization. The noise of the cars is not known."""
    z, z_age = track_status(known["race_control"], lap, moments)
    clock = _race_clock(known["laps"], table, moments[lap])
    slower = parameters.neutral_lap[0, z] / parameters.neutral_lap[0, GREEN]
    loss = parameters.typical_loss[0, z]
    sectors = _usual_sectors(table, cars, lap, parameters.neutral_lap[0, GREEN]) * slower
    heard = last_heard(known)
    laps_done = known["results"].set_index("driver_number")["laps"]
    by_car = {car: rows.set_index("lap") for car, rows in table[table["lap"] <= lap].groupby("car")}
    rows, missing = [], []
    for car in cars:
        mine = by_car[car]
        alive = (moments[lap] - heard[car]).total_seconds() <= SILENCE_S
        compound, age, two, stopped, doubtful = _tyres(mine, lap)
        usual = sectors.loc[car].to_numpy()
        H = _crossing(mine, lap, usual, clock, loss)
        if car == ours and mine.loc[lap - 1, ["H", *_TABLE_SECTORS[:2]]].isna().sum() > 1:
            H = clock + usual[2]  # a sector was lost, but it has just ended the second one
        rows.append((H + loss * stopped, compound, age, two, alive))
        completed = mine.loc[: min(lap - 1, laps_done[car]), "H"]
        if alive and (doubtful or completed.isna().any()):
            missing.append(car)
    H, c, e, u, alive = (np.array([column]) for column in zip(*rows))
    state = State(
        H=H.astype(float),
        c=c.astype(np.int8),
        e=e.astype(np.int16),
        u=u.astype(np.int8),
        alive=alive.astype(np.int8),
        z=np.array([z], np.int8),
        z_age=np.array([z_age], np.int16),
        t=int(lap),
    )
    return Tracked(state, missing)


def last_heard(known) -> pd.Series:
    """The last timing point of each car: the start of a lap, the end of a sector, or a pit exit."""
    laps = known["laps"]
    passed = laps[_SECTORS].cumsum(axis=1).max(axis=1).fillna(0)
    points = _dates(laps["date_start"]) + pd.to_timedelta(passed, unit="s")
    exits = _dates(known["pit_stops"]["date"])
    points = pd.concat([points, exits])
    cars = pd.concat([laps["driver_number"], known["pit_stops"]["driver_number"]])
    return points.groupby(cars.to_numpy()).max()


def track_status(race_control, lap, moments) -> tuple[int, int]:
    """Status when deciding `lap`, and how many laps in a row before it were decided with the same.
    Lap 1 counts as green. As in the calibration, a neutralization is over with the message that says
    that it is ending, some seconds before the track is clear: a stop would not be under it."""
    messages = race_control.assign(date=_dates(race_control["date"])).sort_values("date")
    text = messages["message"].fillna("")
    status = pd.Series(np.nan, messages.index)
    status[(messages["flag"] == "CLEAR") & (messages["scope"] == "Track")] = GREEN
    of_safety_car = messages["category"] == "SafetyCar"
    status[of_safety_car & text.str.contains("ENDING|IN THIS LAP")] = GREEN
    deployed = of_safety_car & text.str.contains("DEPLOYED")
    virtual = text.str.contains("VSC|VIRTUAL")
    status[deployed & virtual], status[deployed & ~virtual] = VSC, SAFETY_CAR

    def at(moment):
        told = status[messages["date"] <= moment].dropna()
        return int(told.iloc[-1]) if len(told) else GREEN

    z, before = at(moments[lap]), lap - 1
    while before >= 2 and at(moments[before]) == z:
        before -= 1
    if before == 1 and z == GREEN:
        before = 0
    return z, lap - 1 - before


def _race_clock(laps, table, moment) -> float:
    """The moment in the time of `H`. The start of the race comes from the starts of the laps, each of
    them up to 0.45 s off."""
    starts = laps.rename(columns={"driver_number": "car", "lap_number": "lap"})
    before = table[["car", "lap", "H"]].assign(lap=table["lap"] + 1)
    both = starts.merge(before, on=["car", "lap"]).dropna(subset="H")
    zero = _dates(both["date_start"]) - pd.to_timedelta(both["H"], unit="s")
    if zero.empty:  # nobody has completed a lap
        zero = _dates(laps["date_start"])
    return (moment - zero.median()).total_seconds()


def _usual_sectors(table, cars, lap, green_lap) -> pd.DataFrame:
    """Green sector times of each car: those of its last normal laps, or else those of the others on the
    lap before `lap` or the previous one, or a third of a lap."""
    normal = (table["track_status"] == calibration.GREEN) & (table["lap"] > 1)
    normal &= ~table["pit_entry"] & ~table["pit_exit"]
    laps = table[normal].dropna(subset=_TABLE_SECTORS).sort_values("lap")
    own = laps.groupby("car").tail(RECENT).groupby("car")[_TABLE_SECTORS].median()
    others = pd.Series(np.nan, _TABLE_SECTORS)
    for number in (lap - 1, lap - 2):
        others = others.fillna(table.loc[table["lap"] == number, _TABLE_SECTORS].median())
    return own.reindex(cars).fillna(others.fillna(green_lap / 3))


def _tyres(mine, lap):
    """Compound, age on `lap`, whether two have been used, whether the car is known to have stopped at
    the start of `lap`, and whether something of this is doubtful."""
    codes = {name: code for code, name in enumerate(calibration.COMPOUNDS)}
    compound = mine["compound"].map(codes)
    stopped = lap in mine.index and bool(mine.loc[lap, "pit_exit"]) and pd.notna(compound[lap])
    seen = compound.loc[: lap if stopped else lap - 1]
    known = seen.dropna()
    if known.empty:
        raise ValueError(f"no tyres are known on lap {lap}")
    last = known.index[-1]
    age = int(mine.loc[last, "tyre_age"]) + (lap - last)
    before = mine["tyre_doubtful"].loc[seen.index]
    return int(known.iloc[-1]), age, known.nunique() > 1, stopped, bool(before.iloc[-1])


def _crossing(mine, lap, usual, clock, loss) -> float:
    """Accumulated time at the start of `lap`, as if the car did not stop there.

    From the last line it crossed, it adds the sectors it has run and the usual ones for the rest. The
    sector it is in cannot end before now. The first one after a stop takes what is left of the loss,
    also if the car is still in the pits, before the line.
    """
    entry, exit_ = mine["pit_entry"], mine["pit_exit"]
    done = mine.loc[: lap - 1, "H"].dropna()
    if len(done) and done.index[-1] == lap - 1:
        if not entry[lap - 1]:
            return done.iloc[-1]
        done = done.iloc[:-1]
    first, point = (done.index[-1] + 1, done.iloc[-1]) if len(done) else (1, 0.0)
    ran = mine[_TABLE_SECTORS].reindex(range(first, lap)).to_numpy(float)
    if entry.get(lap - 1, False):
        ran[-1, 2] = np.nan  # part of the stop
    known = np.flatnonzero(~np.isnan(ran.ravel()))
    now_in = known[-1] + 1 if len(known) else 0  # the ones missing before this were lost
    for number, seconds in enumerate(ran.ravel()):
        on_lap, sector = first + number // 3, number % 3
        if np.isnan(seconds):
            seconds = usual[sector]
            if sector == 0 and (exit_.get(on_lap, False) or entry.get(on_lap - 1, False)):
                last = mine[_TABLE_SECTORS[2]].get(on_lap - 1, np.nan)
                lost = 0.0 if np.isnan(last) else max(last - usual[2], 0.0)
                seconds += max(loss - lost, 0.0)
            if number == now_in and not entry.get(on_lap, False):
                seconds = max(seconds, clock - point)
        point += seconds
    return float(point)


# Pace


def correct_pace(config: dict, clean: pd.DataFrame) -> dict:
    """The file of the circuit with the pace of each car corrected with the `clean` laps seen, from the
    lap table. It weighs both by their errors, so the laps count more as they accumulate.

    The noise of the laps of a car fades as in the calibration. Fuel, compounds, and wear come from this
    same race, so correcting them would count its laps twice: they stay as they are, with their errors,
    and only their correlation with the pace changes.
    """
    lap = config["lap_time"]
    names, cars = lap["correlations"]["names"], list(lap["base"]["cars"])
    clean = clean[clean["car"].isin(cars)]
    if clean.empty:
        return config
    entries = {f"base_{car}": lap["base"]["cars"][car] for car in cars} | {"fuel": lap["fuel"]}
    entries |= {f"pace_{c}": lap["compound_pace"][c] for c in calibration.COMPOUNDS[1:]}
    entries |= {f"wear_{c}": lap["wear"][c] for c in calibration.COMPOUNDS}
    value = np.array([entries[name]["value"] for name in names])
    error = np.array([entries[name]["error"] for name in names])
    lower = np.zeros((len(names), len(names)))
    for i, row in enumerate(lap["correlations"]["lower_triangle"]):
        lower[i, : i + 1] = row
    covariance = (lower + np.tril(lower, -1).T) * np.outer(error, error)

    D = calibration.pace_design(clean).reindex(columns=names, fill_value=0.0).to_numpy()
    deviation = clean["car"].map({car: lap["noise"]["cars"][car]["value"] for car in cars})
    car, number = clean["car"].to_numpy(), clean["lap"].to_numpy()
    fades = lap["noise_persistence"]["value"] ** np.abs(number[:, None] - number)
    noise = np.where(car[:, None] == car, fades, 0.0) * np.outer(deviation, deviation)
    gain = np.linalg.solve(D @ covariance @ D.T + noise, D @ covariance).T
    gain[[not name.startswith("base_") for name in names]] = 0.0
    value = value + gain @ (clean["lap_time_s"].to_numpy() - D @ value)
    left = np.eye(len(names)) - gain @ D
    covariance = left @ covariance @ left.T + gain @ noise @ gain.T

    error = np.sqrt(np.diag(covariance))
    scale = np.where(error > 0, error, 1.0)
    correlation = covariance / np.outer(scale, scale)
    found = dict(zip(names, zip(value, error)))
    base = {
        car: {"value": float(found[f"base_{car}"][0]), "error": float(found[f"base_{car}"][1])}
        for car in cars
    }
    triangle = [[float(x) for x in row[: i + 1]] for i, row in enumerate(correlation)]
    changes = {
        "base": lap["base"] | {"cars": base},
        "correlations": {"names": names, "lower_triangle": triangle},
    }
    return config | {"lap_time": lap | changes}


# Recommendation


def advise(state, car: int, model, time_limit: float, seed) -> Advice:
    """Ask M2 twice from the same state, with the same random numbers: with the traffic of `model`, and
    with the easy one of the comparison of engines. `time_limit` is that of both together."""
    started = time.perf_counter()
    calibrated = rollout.two_stages(state, car, model, time_limit / 2, seed)
    left = time_limit - (time.perf_counter() - started)
    return Advice(calibrated, rollout.two_stages(state, car, easy_model(model), left, seed))


def easy_model(model):
    """The same model with the easy traffic."""

    def easy(seed, scenarios):
        parameters, policy = model(seed, scenarios)
        return compare.easy_traffic(parameters, model.config), policy

    return easy


def second_option(told):
    """The best of the other actions, what the recommended one gains over it, and the error, missing if
    there is no other. If none of the two is the base, the error is an approximation: that of two
    differences that were independent."""
    values = told.values.copy()
    values[told.action] = np.nan
    if np.isnan(values).all():
        return None, np.nan, np.nan
    other = int(np.nanargmax(values))
    error = float(np.hypot(told.errors[told.action], told.errors[other]))  # that of the base is 0
    return other, float(told.values[told.action] - values[other]), error


def agreement(advice: Advice) -> str:
    """Whether both models of traffic lead to the same action."""
    one, other = advice.calibrated.action, advice.easy.action
    if one == other:
        return "yes"
    return "NO" if CONTINUE in (one, other) else "tyre"  # both stop, for different tyres


def predict(state, model, seed) -> pd.DataFrame:
    """Per car, the 80% interval of the final position if all of them follow the tables, and the
    probability that it really has, which is higher because positions are whole numbers."""
    scenarios = np.arange(SCENARIOS)
    parameters, policy = model(seed, scenarios)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="tyres older")  # of any car
        final = simulate(state, policy, parameters, seed, scenarios).position
    low, high = np.quantile(final, [0.1, 0.9], axis=0, method="inverted_cdf")
    inside = ((final >= low) & (final <= high)).mean(axis=0)
    return pd.DataFrame({"low": low, "high": high, "said": inside})


# What is shown


def after_pitting(state, car: int, loss: float, cars) -> dict:
    """Position in which `car` would come out if it stopped now, and the numbers of the cars just ahead
    and just behind, from the gaps of `state`. `loss` is the mean one of a stop with its track status.
    The others are taken as if they did not stop."""
    H = state.H.copy()
    H[0, car] += loss
    place = positions(H, state.alive)[0]
    number = {int(p): int(n) for p, n, runs in zip(place, cars, state.alive[0]) if runs}
    out = int(place[car])
    return {"position": out, "ahead": number.get(out - 1), "behind": number.get(out + 1)}


def real_action(table, car: int, lap: int) -> int:
    """What the team did at the start of `lap`, from the whole lap table: only to show it."""
    row = table[(table["car"] == car) & (table["lap"] == lap)].iloc[0]
    if not row["pit_exit"]:
        return CONTINUE
    if row["compound"] not in calibration.COMPOUNDS:
        raise ValueError(f"the tyres of car {car} on lap {lap} are not known")
    fitted = calibration.COMPOUNDS.index(row["compound"])
    return int(np.flatnonzero(ACTION_COMPOUND == fitted)[0])


def describe(state, car: int, advice: Advice, out: dict, missing: list[int], real: int) -> dict:
    """The row of a lap, as text. `out` comes from `after_pitting`, and `missing` are the cars with
    doubtful data. A gain over the second option too small to count is marked with `~`."""
    H, alive = state.H[0], state.alive[0] == 1
    ahead = H[alive & (H < H[car])]
    behind = H[alive & (H > H[car])]

    def gain(told):
        other, value, error = second_option(told)
        if other is None:
            return "", ""
        small = value <= max(rollout.SMALLEST, 2 * error)
        return f"{value:+.2f} ± {error:.2f}{' ~' if small else '  '}", compare.ACTION_NAMES[other]

    advantage, second = gain(advice.calibrated)
    return {
        "lap": state.t,
        "pos": int(positions(state.H, state.alive)[0, car]),
        "ahead": f"{H[car] - ahead.max():.1f}" if len(ahead) else "-",
        "behind": f"{behind.min() - H[car]:.1f}" if len(behind) else "-",
        "tyre": f"{calibration.COMPOUNDS[state.c[0, car]].lower()} {state.e[0, car]}",
        "track": compare.TRACK_NAMES[state.z[0]] or "green",
        "if it pits": f"{out['position']} ({out['ahead'] or '-'}, {out['behind'] or '-'})",
        "RECOMMENDED": compare.ACTION_NAMES[advice.calibrated.action],
        "advantage": advantage,
        "second": second,
        "easy traffic": compare.ACTION_NAMES[advice.easy.action],
        "advantage ": gain(advice.easy)[0],
        "agree": agreement(advice),
        "team did": compare.ACTION_NAMES[real],
        "doubtful": ", ".join(map(str, missing)) or "-",
    }


# Saved decisions


def pack(state, config: dict, advice: Advice, out: dict, missing: list[int]) -> dict:
    """A decision as plain values: the state, the cars with doubtful data, the part of the parameters
    that changes on each lap, where the car would come out of a stop, and what M2 said."""
    arrays = {f.name: getattr(state, f.name).tolist() for f in fields(state) if f.name != "t"}
    lap_time = {name: config["lap_time"][name] for name in ("base", "correlations")}
    told = {name: _plain(getattr(advice, name)) for name in ("calibrated", "easy")}
    data = {"lap": state.t, "state": arrays, "doubtful": missing, "lap_time": lap_time}
    return data | {"after_pitting": out} | told


def unpack(decision: dict, config: dict):
    """The state and the parameters of a decision of `pack`. `config` is that of before the race."""
    types = {"H": float, "r": float, "e": np.int16, "z_age": np.int16}
    types |= dict.fromkeys(("c", "u", "alive", "z"), np.int8)
    arrays = {name: np.array(decision["state"][name], kind) for name, kind in types.items()}
    changed = config | {"lap_time": config["lap_time"] | decision["lap_time"]}
    return State(t=decision["lap"], **arrays), changed


def repeat(decision: dict, car: int, model, seed) -> tuple[Advice, bool]:
    """Take a saved decision again, and say whether it gives exactly the same. Without a limit of time,
    except where it was what stopped M2 after its first stage."""
    state, _ = unpack(decision, model.config)
    told = {}
    for name, its_model in (("calibrated", model), ("easy", easy_model(model))):
        before = decision[name]
        stopped = not before["enough"] and before["blocks"] < rollout.MOST
        told[name] = rollout.two_stages(state, car, its_model, 0.0 if stopped else np.inf, seed)
    again = Advice(**told)
    same = all(repr(_plain(told[name])) == repr(decision[name]) for name in told)
    return again, same


def _plain(told) -> dict:
    """A recommendation without its time, which is never the same."""
    found = {f.name: getattr(told, f.name) for f in fields(told) if f.name != "seconds"}
    return {name: np.asarray(value).tolist() for name, value in found.items()}


def _dates(text):
    return pd.to_datetime(text, format="ISO8601", utc=True)

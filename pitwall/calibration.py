"""From the raw tables of a race to its lap table, checks of that table, and the pace fit."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import linalg, optimize

from pitwall import rng
from pitwall.car import normal_quantile
from pitwall.state import Parameters

CLEAN_GAP_S = 2.5  # assumption, reviewed when fitting traffic
LAPS_BEFORE_RETIREMENT = 5  # assumption: how long before stopping a car may have a problem
NEAR_ON_TRACK_S = 8.0  # assumption: cars this close meet a neutralization at the same time
LAPS_FOR_NOISE = 10  # assumption: with fewer clean laps, a car takes the noise of all of them
LANE_ROUNDING_S = 0.05  # half of the last digit of the rounded pit lane times
START_MARGIN_S = 0.5  # `date_start` is off by up to 0.45 s

GREEN, YELLOW, VSC, SAFETY_CAR = "green", "yellow", "vsc", "safety_car"
UNKNOWN = "unknown"  # the lap has no start date, so messages cannot be placed in it

COMPOUNDS = ("SOFT", "MEDIUM", "HARD")  # in the order of the state

_KEYS = ["driver_number", "lap_number"]
_COLUMNS = {
    "race": "race",
    "driver_number": "car",
    "lap_number": "lap",
    "lap_time_s": "lap_time_s",
    "lap_time_source": "lap_time_source",
    "H": "H",
    "duration_sector_1": "sector_1_s",
    "duration_sector_2": "sector_2_s",
    "duration_sector_3": "sector_3_s",
    "compound": "compound",
    "tyre_age": "tyre_age",
    "tyre_doubtful": "tyre_doubtful",
    "gap_ahead_s": "gap_ahead_s",
    "track_status": "track_status",
    "pit_entry": "pit_entry",
    "pit_exit": "pit_exit",
    "valid_for_gaps": "valid_for_gaps",
    "clean": "clean",
}


@dataclass
class PaceFit:
    """Parameters of `car.lap_time` for one race. The degradation is a straight line."""

    parameters: pd.DataFrame  # value, error, laps, and stints of each one, by name
    covariance: pd.DataFrame  # of the estimates, with the laps grouped by stint
    noise: pd.Series  # s, standard deviation of a lap, by car
    persistence: float  # fraction of the noise kept from one lap to the next
    persistence_error: float
    pairs: int  # of consecutive clean laps in a stint, from which the persistence comes


def build_lap_table(race: str, raw: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """One row per car and lap. `raw` holds the tables of both sources, by name."""
    laps = _join_sources(raw["laps"], raw["jolpica_laps"], raw["results"])
    laps = _add_pit_laps(laps, raw["pit_stops"])
    laps = _add_tyres(laps, raw["stints"])
    laps = _add_times(laps)
    laps["track_status"] = _lap_status(laps, track_intervals(raw["race_control"]))
    laps["clean"] = _is_clean(laps, raw["results"])
    laps["race"] = race
    return laps[list(_COLUMNS)].rename(columns=_COLUMNS)


def track_intervals(race_control: pd.DataFrame) -> pd.DataFrame:
    """Start, end, and status of each neutralization and sector yellow flag.

    Each one lasts until the track clear message or, for a yellow flag, until its sector is clear.
    Without such a message it has no end.
    """
    messages = race_control.assign(date=_dates(race_control["date"])).sort_values("date")
    text = messages["message"].fillna("")
    # Not a substring search: "CHEQUERED FLAG" contains "RED FLAG", whose own `flag` is empty.
    if (text.str.startswith("RED FLAG") | (messages["flag"] == "RED")).any():
        raise ValueError("races with a red flag are out of scope")

    clear = messages["flag"] == "CLEAR"
    track_clear = clear & (messages["scope"] == "Track")
    deployed = (messages["category"] == "SafetyCar") & text.str.contains("DEPLOYED")
    yellow = messages["flag"].isin(["YELLOW", "DOUBLE YELLOW"])
    rows = []
    for i, message in messages[deployed | yellow].iterrows():
        ends = track_clear
        status = VSC if "VSC" in text[i] or "VIRTUAL" in text[i] else SAFETY_CAR
        if yellow[i]:
            ends = track_clear | (clear & (messages["sector"] == message["sector"]))
            status = YELLOW
        after = messages.loc[ends & (messages["date"] >= message["date"]), "date"]
        rows.append((message["date"], after.min(), status))
    intervals = pd.DataFrame(rows, columns=["start", "end", "status"])
    return intervals.astype({"start": "datetime64[us, UTC]", "end": "datetime64[us, UTC]"})


def pending_penalties(race_control: pd.DataFrame) -> pd.Series:
    """Seconds added after the race to each car: time penalties given and not served in a stop."""
    text = race_control["message"].fillna("")
    found = text.str.extract(r"(?P<seconds>\d+) SECOND TIME PENALTY FOR CAR (?P<car>\d+)")
    found = found.assign(served=text.str.contains("PENALTY SERVED")).dropna().astype(int)
    signed = found["seconds"].where(found["served"] == 0, -found["seconds"])
    total = signed.groupby(found["car"]).sum()
    return total[total != 0]


def check_official_times(
    table: pd.DataFrame, results: pd.DataFrame, race_control: pd.DataFrame
) -> pd.DataFrame:
    """Sum of laps against the official time without penalties, per car (test D1).

    `difference_s` is missing for cars without an official time: they are not checked.
    """
    columns = {"driver_number": "car", "laps": "lap", "status": "status", "race_time_s": "official_s"}
    check = results.rename(columns=columns)[list(columns.values())]
    penalties = pending_penalties(race_control)
    check["penalty_s"] = check["car"].map(penalties).fillna(0).astype(int)
    check = check.merge(table[["car", "lap", "H"]], on=["car", "lap"], how="left")
    check["difference_s"] = (check["H"] - (check["official_s"] - check["penalty_s"])).round(3)
    return check


def check_positions(
    table: pd.DataFrame, jolpica_laps: pd.DataFrame, results: pd.DataFrame
) -> pd.DataFrame:
    """Laps where the order given by `H` is not Jolpica's position (test D2).

    A lap that only one of the sources can order counts as a difference.
    """
    official = _with_car_number(jolpica_laps, results).rename(
        columns={"driver_number": "car", "lap_number": "lap", "position": "position_jolpica"}
    )
    ordered = table[table["valid_for_gaps"]]
    ours = ordered[["car", "lap"]].assign(
        position_H=ordered.groupby("lap")["H"].rank(method="first")
    )
    both = ours.merge(official[["car", "lap", "position_jolpica"]], on=["car", "lap"], how="outer")
    return both[both["position_H"] != both["position_jolpica"]].reset_index(drop=True)


def fit_pace(table: pd.DataFrame, wear: bool = True) -> PaceFit:
    """Two least squares fits on the clean laps of one race, with all the cars together.

    The first gives compounds and wear, with one effect per lap instead of the fuel line, so that
    what happens to every car on the same lap does not end up in the tyres. With those fixed, the
    second gives the base pace of each car and the fuel line. `wear=False` leaves out degradation.

    The errors come from how much the stints differ. The residuals of a car with a single stint add
    up to zero and say nothing about it, so its part comes from the noise model instead.

    It is longer than 45 lines because both steps and their errors share the same matrices: split, they
    would have to be passed around and the algebra would be harder to follow.
    """
    laps = table.assign(stint=stint_number(table))[table["clean"]]
    design = pace_design(laps, wear)
    tyres = [name for name in design if name.startswith(("pace_", "wear_"))]
    rest = [name for name in design if name not in tyres]
    Z, S, y = design[tyres].to_numpy(), design[rest].to_numpy(), laps["lap_time_s"].to_numpy()
    cars = design[[name for name in rest if name != "fuel"]].to_numpy()
    lap_effects = pd.get_dummies(laps["lap"]).to_numpy(float)[:, 1:]
    first = np.column_stack([Z, cars, lap_effects])

    # Every estimate is a fixed combination of the lap times: the rows of these matrices.
    solve_first, solve_second = _least_squares(first), _least_squares(S)
    solve_tyres = solve_first[: len(tyres)]
    solve_rest = solve_second - solve_second @ Z @ solve_tyres
    leaves_first = np.eye(len(y)) - first @ solve_first
    leaves = np.eye(len(y)) - Z @ solve_tyres - S @ solve_rest
    residuals = leaves @ y

    group = laps.groupby(["car", "stint"]).ngroup().to_numpy()
    of_tyres = _group_contributions(solve_tyres, leaves_first, leaves_first @ y, group)
    of_rest = _group_contributions(solve_second, leaves, residuals, group)
    contributions = np.hstack([of_rest - of_tyres @ (solve_second @ Z).T, of_tyres])
    noise, persistence, *rest_of_noise = _fading_noise(laps, residuals, leaves, group)
    single = laps.groupby("car")["stint"].transform("nunique").to_numpy() == 1
    contributions = contributions[~pd.Series(single).groupby(group).first().to_numpy()]
    from_noise = np.vstack([solve_rest, solve_tyres])[:, single]
    deviation = laps["car"].map(noise).to_numpy()[single]
    of_single = _same_car_correlation(laps[single], persistence) * np.outer(deviation, deviation)
    covariance = contributions.T @ contributions + from_noise @ of_single @ from_noise.T

    names = rest + tyres
    used = design[names] != 0
    parameters = pd.DataFrame(
        {
            "value": np.concatenate([solve_rest @ y, solve_tyres @ y]),
            "error": np.sqrt(np.diag(covariance)),
            "laps": used.sum(),
            "stints": used.groupby(group).any().sum(),
        },
        index=names,
    )
    covariance = pd.DataFrame(covariance, names, names)
    return PaceFit(parameters, covariance, noise, persistence, *rest_of_noise)


def _same_car_correlation(laps, persistence):
    """Between the noise of every two laps: it fades with the laps between them, also after a stop."""
    car, lap = laps["car"].to_numpy(), laps["lap"].to_numpy()
    apart = np.abs(lap[:, None] - lap)
    return np.where(car[:, None] == car, float(persistence) ** apart, 0.0)


def _fading_noise(laps, residuals, leaves, group):
    """Deviation of the noise of each car, and the fraction that lasts to the next lap, with its error
    and the number of pairs of consecutive laps it comes from.

    The fit follows part of the noise, so the residuals are smaller and less alike than the noise.
    Both are chosen so that the residuals they give, on average, after the fit, match the real ones.
    """
    lap = laps["lap"].to_numpy()
    one, following = np.nonzero((group[:, None] == group) & (lap - lap[:, None] == 1))
    products = residuals[one] * residuals[following]
    squares = residuals**2
    seen = products.mean() / squares.mean()
    # Weight of the correlation at each number of laps apart, in the products and in the squares.
    car = laps["car"].to_numpy()
    same = car[:, None] == car
    apart = np.abs(lap[:, None] - lap)[same]
    of_pairs = np.bincount(apart, (leaves[one].T @ leaves[following])[same]) / len(one)
    of_squares = np.bincount(apart, (leaves.T @ leaves)[same]) / len(lap)

    def expected(persistence):
        fades = float(persistence) ** np.arange(len(of_pairs))
        return (fades @ of_pairs) / (fades @ of_squares)

    persistence, top = 0.0, 0.95
    if expected(0.0) < seen < expected(top):
        persistence = optimize.brentq(lambda x: expected(x) - seen, 0.0, top, xtol=1e-4)
    # Error of the ratio, with the laps grouped by stint, passed on to the persistence.
    pull = np.bincount(group[one], products, group.max() + 1) / products.sum()
    pull -= np.bincount(group, squares) / squares.sum()
    slope = (expected(persistence + 0.02) - expected(max(persistence - 0.02, 0.0))) / 0.04
    error = abs(seen) * np.sqrt((pull**2).sum()) / slope

    share = ((leaves @ _same_car_correlation(laps, persistence)) * leaves).sum(axis=1)
    sums = pd.DataFrame({"squares": squares, "share": share}).groupby(laps["car"].to_numpy()).sum()
    noise = np.sqrt(sums["squares"] / sums["share"])
    few = laps.groupby("car").size() < LAPS_FOR_NOISE
    noise = noise.mask(few, np.sqrt(squares.sum() / share.sum()))
    return noise, persistence, error, len(one)


def stint_number(table):
    """Stint of each lap, from 0, counted by the pit exits of its car."""
    return table.sort_values("lap").groupby("car")["pit_exit"].cumsum()


def pace_design(laps, wear=True):
    """One column per parameter, with the signs of `car.lap_time`: `fuel` is subtracted."""
    columns = {f"base_{car}": laps["car"] == car for car in sorted(laps["car"].unique())}
    columns["fuel"] = -laps["lap"]
    for compound in COMPOUNDS[1:]:
        columns[f"pace_{compound}"] = laps["compound"] == compound
    for compound in COMPOUNDS if wear else ():
        columns[f"wear_{compound}"] = laps["tyre_age"] * (laps["compound"] == compound)
    return pd.DataFrame(columns).astype(float)


def expected_times(laps: pd.DataFrame, value: pd.Series) -> pd.Series:
    """Lap time on a clear green track, missing in cars out of the fit and laps without a tyre."""
    known = laps["compound"].isin(COMPOUNDS) & ("base_" + laps["car"].astype(str)).isin(value.index)
    design = pace_design(laps[known]).reindex(columns=value.index, fill_value=0.0)
    return (design @ value).reindex(laps.index)


def pit_losses(
    table: pd.DataFrame, pit_stops: pd.DataFrame, race_control: pd.DataFrame, fit: PaceFit
) -> pd.DataFrame:
    """Each stop, with its time in the pit lane and what it loses against not stopping.

    The loss is the time of the lap that enters the pits and the one that leaves them, minus their
    expected times. `free` marks the stops with a green track and no car close ahead, which are the
    ones that measure the loss: traffic is a different parameter.
    """
    stops = pit_stops.rename(columns={"driver_number": "car", "lap_number": "lap"})
    stops = stops[["car", "lap", "lane_duration"]].rename(columns={"lane_duration": "lane_s"})
    stops["penalty"] = _serves_penalty(pit_stops, race_control)
    laps = table.sort_values(["car", "lap"])
    laps["excess_s"] = laps["lap_time_s"] - expected_times(laps, fit.parameters["value"])
    far = laps["valid_for_gaps"] & ~(laps["gap_ahead_s"] <= CLEAN_GAP_S)
    laps["far"] = far & far.groupby(laps["car"]).shift(1, fill_value=False)
    laps["usable"] = (laps["track_status"] == GREEN) & ~laps["tyre_doubtful"]
    after = laps.groupby("car")[["excess_s", "far", "usable"]].shift(-1)
    laps["loss_s"] = laps["excess_s"] + after["excess_s"]
    laps["green"] = laps["usable"] & after["usable"].eq(True)
    laps["free"] = laps["green"] & laps["far"] & after["far"].eq(True)
    stops = stops.merge(laps[["car", "lap", "loss_s", "green", "free"]], on=["car", "lap"])
    stops[["green", "free"]] = stops[["green", "free"]].mul(~stops["penalty"], axis=0)
    return stops


def vsc_losses(
    table: pd.DataFrame, pit_stops: pd.DataFrame, race_control: pd.DataFrame, fit: PaceFit
) -> pd.DataFrame:
    """What each stop made entirely under a VSC loses against the cars that were near it and did not stop.

    Those cars also slow down, at the same time and place, so the difference is only the stop.
    """
    laps = table.sort_values(["car", "lap"])
    laps["excess_s"] = laps["lap_time_s"] - expected_times(laps, fit.parameters["value"])
    laps["start_s"] = laps["H"] - laps["lap_time_s"]
    laps["pits"] = laps["pit_entry"] | laps["pit_exit"]
    after = laps.groupby("car")[["excess_s", "pits"]].shift(-1)
    laps["two_laps_s"] = laps["excess_s"] + after["excess_s"]
    stays = laps[~laps["pits"] & after["pits"].eq(False) & laps["two_laps_s"].notna()]

    left = _dates(pit_stops["date"])  # the source gives the time of the pit exit
    entered = left - pd.to_timedelta(pit_stops["lane_duration"], unit="s")
    vsc = track_intervals(race_control).query("status == @VSC")
    during = pd.Series(False, pit_stops.index)
    for interval in vsc.itertuples():
        during |= (entered >= interval.start) & (left <= interval.end)
    rows = []
    for stop in pit_stops[during & ~_serves_penalty(pit_stops, race_control)].itertuples():
        mine = laps[(laps["car"] == stop.driver_number) & (laps["lap"] == stop.lap_number)].iloc[0]
        near = stays[(stays["start_s"] - mine["start_s"]).abs() < NEAR_ON_TRACK_S]
        loss = mine["two_laps_s"] - near["two_laps_s"].mean()
        rows.append((mine["car"], mine["lap"], loss, len(near)))
    return pd.DataFrame(rows, columns=["car", "lap", "loss_s", "near"]).dropna()


def compare_compounds(fit: PaceFit, table: pd.DataFrame, lengths) -> pd.DataFrame:
    """Difference in total time between two new compounds over a stint, with its error.

    `beyond` marks the lengths with ages that one of the two never reaches in the clean laps.
    """
    oldest = table[table["clean"]].groupby("compound")["tyre_age"].max()
    rows = []
    for length in lengths:
        for one, other in (("MEDIUM", "SOFT"), ("HARD", "SOFT"), ("HARD", "MEDIUM")):
            weights = pd.Series(0.0, fit.parameters.index)
            for compound, sign in ((one, 1), (other, -1)):
                if compound != COMPOUNDS[0]:
                    weights[f"pace_{compound}"] = sign * length
                weights[f"wear_{compound}"] = sign * length * (length - 1) / 2  # ages 0 to n - 1
            difference = weights @ fit.parameters["value"]
            error = np.sqrt(weights @ fit.covariance @ weights)
            beyond = length - 1 > min(oldest[one], oldest[other])
            rows.append((length, one, other, difference, error, beyond))
    columns = ["laps", "compound", "against", "difference_s", "error_s", "beyond"]
    return pd.DataFrame(rows, columns=columns)


def delay_errors(lane_s, repetitions: int = 200, seed: int = 2026) -> pd.Series:
    """Error of the median and spread of the delay, drawing the stops again with replacement."""
    random = np.random.default_rng(seed)
    lane_s = np.asarray(lane_s, dtype=float)
    draws = [
        fit_delay(random.choice(lane_s, len(lane_s)))
        for _ in range(repetitions)
    ]
    return pd.DataFrame(draws).std()


def fit_delay(lane_s) -> pd.Series:
    """Median and spread of `car.pit_delay`, from the times in the pit lane.

    That time is a minimum plus a log-logistic. It is maximum likelihood, counting each time as an
    interval, because some are rounded to 0.1 s.
    """
    lane_s = np.sort(np.asarray(lane_s, dtype=float))
    below, above = lane_s - LANE_ROUNDING_S, lane_s + LANE_ROUNDING_S

    def unpack(x):
        room, median, spread = np.exp(x)
        return above[0] - room, median, spread

    def minus_log_likelihood(x):
        minimum, median, spread = unpack(x)
        low, high = (
            1 / (1 + (np.maximum(edge - minimum, 1e-12) / median) ** (-1 / spread))
            for edge in (below, above)
        )
        return -np.log(np.maximum(high - low, 1e-300)).sum()

    starts = [(room, 0.0, spread) for room in (-2.0, 0.0) for spread in (-1.5, -0.5)]
    fits = [optimize.minimize(minus_log_likelihood, x, method="Nelder-Mead") for x in starts]
    best = min(fits, key=lambda fit: fit.fun)
    return pd.Series(unpack(best.x)[1:], ["median", "spread"])


def draw_values(value, covariance, seed: int, scenarios) -> np.ndarray:
    """Parameters of each scenario, one row each, with their errors and correlations.

    The draws come from the key of `rng.py`, with the number of the parameter as the car.
    """
    size, direction = np.linalg.eigh(np.asarray(covariance))
    root = (direction * np.sqrt(np.clip(size, 0, None))) @ direction.T
    drawn = np.tile(np.asarray(value, dtype=float), (len(scenarios), 1))
    # One parameter at a time: a matrix product rounds differently with another number of scenarios.
    for i, moves in enumerate(root.T):
        uniforms = [rng.uniform(seed, n, i, 0, rng.PARAMETERS) for n in scenarios]
        drawn += np.outer([normal_quantile(w) for w in uniforms], moves)
    return drawn


def _serves_penalty(pit_stops, race_control):
    """The last stop of a car before the message that says it has served its penalty."""
    left = _dates(pit_stops["date"])
    served = pd.Series(False, pit_stops.index)
    text = race_control["message"].fillna("")
    found = text.str.extract(r"PENALTY SERVED.*FOR CAR (\d+)")[0].dropna().astype(int)
    for message, car in found.items():
        told = _dates(race_control.loc[[message], "date"]).iloc[0]
        before = left[(pit_stops["driver_number"] == car) & (left < told)]
        if len(before):
            served[before.idxmax()] = True
    return served


def calibrate(race: str, table: pd.DataFrame, raw: dict[str, pd.DataFrame]):
    """Content of the file of the circuit, with the fit and the stops it comes from: all of them,
    and those under a VSC."""
    fit = fit_pace(table)
    stops = pit_losses(table, raw["pit_stops"], raw["race_control"], fit)
    vsc = vsc_losses(table, raw["pit_stops"], raw["race_control"], fit)
    lane_s = stops.loc[~stops["penalty"], "lane_s"]
    delay = {"unit": "s, except `spread`, without unit", "origin": "data", "stops": len(lane_s)}
    value, error = fit_delay(lane_s), delay_errors(lane_s)
    for name in ("median", "spread"):
        delay[name] = {"value": round(float(value[name]), 4), "error": round(float(error[name]), 4)}
    losses = {GREEN: stops.loc[stops["free"], "loss_s"], VSC: vsc["loss_s"]}
    config = circuit_parameters(race, table, fit, {"losses": losses, "delay": delay})
    return config, fit, stops, vsc


def circuit_parameters(race: str, table: pd.DataFrame, fit: PaceFit, stops: dict) -> dict:
    """Content of the file of the circuit in `configs/`: every parameter with its unit, origin,
    error, and number of data points. `stops` holds the losses by track status and the delays.

    It is longer than 45 lines because it shows the whole layout of the file in one place.
    """
    values = fit.parameters
    pairs = np.sqrt(np.diag(fit.covariance))
    correlation = (fit.covariance / np.outer(pairs, pairs)).to_numpy()

    def entry(name):
        row = values.loc[name]
        result = {"value": _round(row["value"]), "error": _round(row["error"])}
        result |= {"laps": int(row["laps"]), "stints": int(row["stints"])}
        return result

    def noise(car):
        laps = int(values.loc[f"base_{car}", "laps"])
        kept = fit.persistence**2
        used = laps if laps >= LAPS_FOR_NOISE else int(values.loc["fuel", "laps"])
        error = fit.noise[car] / np.sqrt(2 * used * (1 - kept) / (1 + kept))
        return {"value": _round(fit.noise[car]), "error": _round(error), "laps": used}

    def loss(values_s):
        error = values_s.std() / np.sqrt(len(values_s))
        return {"value": _round(values_s.mean()), "error": _round(error), "stops": len(values_s)}

    cars = [int(car) for car in fit.noise.index]
    seconds, per_lap = ({"unit": unit, "origin": "data"} for unit in ("s", "s/lap"))
    oldest = table[table["clean"]].groupby("compound")["tyre_age"].max()
    return {
        "race": race,
        "lap_time": {
            "base": seconds | {"cars": {car: entry(f"base_{car}") for car in cars}},
            "fuel": per_lap | entry("fuel"),
            "compound_pace": seconds
            | {"relative_to": COMPOUNDS[0]}
            | {compound: entry(f"pace_{compound}") for compound in COMPOUNDS[1:]},
            "wear": per_lap | {compound: entry(f"wear_{compound}") for compound in COMPOUNDS},
            "noise": seconds | {"cars": {car: noise(car) for car in cars}},
            "noise_persistence": {"unit": "fraction kept per lap", "origin": "data"}
            | {"value": _round(fit.persistence), "error": _round(fit.persistence_error)}
            | {"pairs": fit.pairs},
            "oldest_tyre": {"unit": "laps", "origin": "data"}
            | {compound: int(oldest[compound]) for compound in COMPOUNDS},
            "correlations": {
                "names": list(values.index),
                "lower_triangle": [
                    [round(float(x), 3) for x in row[: i + 1]] for i, row in enumerate(correlation)
                ],
            },
        },
        "pit_stop": {
            "typical_loss": seconds
            | {status: loss(losses) for status, losses in stops["losses"].items()}
            | {SAFETY_CAR: {"value": None, "note": "no safety car in this race"}},
            "delay": stops["delay"],
        },
    }


def race_parameters(config: dict, laps: int, seed: int, scenarios) -> Parameters:
    """Parameters to simulate a race, from the file of its circuit, drawn once per scenario.

    The cars are those of the file, in its order. The noise and the delay of the stops are taken as
    exact. The loss under a safety car is missing if the file does not have it.
    """
    lap, stop = config["lap_time"], config["pit_stop"]
    names = lap["correlations"]["names"]
    cars = list(lap["base"]["cars"])
    entries = {f"base_{car}": lap["base"]["cars"][car] for car in cars} | {"fuel": lap["fuel"]}
    entries |= {f"pace_{name}": lap["compound_pace"][name] for name in COMPOUNDS[1:]}
    entries |= {f"wear_{name}": lap["wear"][name] for name in COMPOUNDS}
    correlation = np.zeros((len(names), len(names)))
    for i, row in enumerate(lap["correlations"]["lower_triangle"]):
        correlation[i, : i + 1] = correlation[: i + 1, i] = row
    statuses = [GREEN, VSC, SAFETY_CAR]
    entries |= {status: stop["typical_loss"][status] for status in statuses}
    names = names + statuses
    correlation = linalg.block_diag(correlation, np.eye(len(statuses)))

    # A loss that is not known has no value, which becomes NaN, and no error.
    value = np.array([entries[name]["value"] for name in names], dtype=float)
    error = np.array([entries[name].get("error", 0.0) for name in names])
    drawn = draw_values(value, correlation * np.outer(error, error), seed, scenarios)
    drawn = pd.DataFrame(drawn, columns=names)
    drawn[f"pace_{COMPOUNDS[0]}"] = 0.0
    return Parameters(
        laps=laps,
        base=drawn[[f"base_{car}" for car in cars]].to_numpy(),
        fuel=drawn[["fuel"]].to_numpy(),
        compound_pace=drawn[[f"pace_{name}" for name in COMPOUNDS]].to_numpy(),
        wear=drawn[[f"wear_{name}" for name in COMPOUNDS]].to_numpy(),
        noise_persistence=lap["noise_persistence"]["value"],
        noise_deviation=np.array([lap["noise"]["cars"][car]["value"] for car in cars]),
        typical_loss=drawn[statuses].to_numpy(),
        delay_median=stop["delay"]["median"]["value"],
        delay_spread=stop["delay"]["spread"]["value"],
        oldest_tyre=np.array([lap["oldest_tyre"][name] for name in COMPOUNDS]),
    )


def _round(x):
    return round(float(x), 5)


def _least_squares(X):
    """Matrix that turns the observations into the estimates."""
    products = X.T @ X
    if np.linalg.matrix_rank(products, hermitian=True) < X.shape[1]:
        raise ValueError("the clean laps cannot separate all the parameters")
    return np.linalg.solve(products, X.T)


def _group_contributions(solve, leaves, residuals, group):
    """How far the noise of each group moves the estimates, one row per group.

    `leaves` turns the noise into the residuals. With few groups, the residuals are smaller than
    the noise, because the fit follows part of it. The CR2 correction (Bell and McCaffrey, 2002)
    undoes it group by group.
    """
    rows = []
    for g in np.unique(group):
        mine = group == g
        size, direction = np.linalg.eigh(leaves[mine] @ leaves[mine].T)
        known = size > 1e-8  # the rest is fitted exactly and leaves no residual
        direction = direction[:, known]
        corrected = direction @ (direction.T @ residuals[mine] / np.sqrt(size[known]))
        rows.append(solve[:, mine] @ corrected)
    return np.array(rows)


def _with_car_number(jolpica_laps, results):
    return jolpica_laps.merge(results[["driver_id", "driver_number"]], on="driver_id")


def _join_sources(openf1_laps, jolpica_laps, results):
    """Every lap of each car up to its last one, with the time chosen between both sources."""
    jolpica = _with_car_number(jolpica_laps, results)[[*_KEYS, "lap_time_s"]]
    both = openf1_laps.merge(jolpica, on=_KEYS, how="outer")
    last_lap = both.groupby("driver_number")["lap_number"].max()
    every_lap = [(car, lap) for car, last in last_lap.items() for lap in range(1, last + 1)]
    both = pd.DataFrame(every_lap, columns=_KEYS).merge(both, on=_KEYS, how="left")

    # OpenF1's first lap is too long, by a different amount per car.
    from_openf1 = both["lap_duration"].notna() & (
        (both["lap_number"] > 1) | both["lap_time_s"].isna()
    )
    source = pd.Series("jolpica", both.index).where(both["lap_time_s"].notna())
    both["lap_time_source"] = source.mask(from_openf1, "openf1")
    both["lap_time_s"] = both["lap_time_s"].mask(from_openf1, both["lap_duration"])
    both["date_start"] = _dates(both["date_start"])
    return both


def _add_pit_laps(laps, pit_stops):
    """The car enters the pit lane at the end of one lap and leaves it at the start of the next."""
    stops = pd.MultiIndex.from_frame(pit_stops[_KEYS])
    enters = pd.Series(pd.MultiIndex.from_frame(laps[_KEYS]).isin(stops), laps.index)
    exits = laps["is_pit_out_lap"].eq(True)
    car = laps["driver_number"]
    laps["pit_entry"] = enters | exits.groupby(car).shift(-1, fill_value=False)
    laps["pit_exit"] = exits | enters.groupby(car).shift(1, fill_value=False)
    return laps


def _add_tyres(laps, stints):
    """Compound and age of each lap, missing in laps without a stint.

    A stint is doubtful if it starts without a pit exit or has one inside: the source may have
    placed the tyre change on another lap.
    """
    pairs = laps[[*_KEYS, "pit_exit"]].merge(stints, on="driver_number")
    pairs = pairs[pairs["lap_number"].between(pairs["lap_start"], pairs["lap_end"])]
    pairs = pairs.sort_values("lap_start").drop_duplicates(_KEYS, keep="last")
    pairs["tyre_age"] = pairs["tyre_age_at_start"] + pairs["lap_number"] - pairs["lap_start"]
    starts = pairs["lap_number"] == pairs["lap_start"]
    mismatch = (starts != pairs["pit_exit"]) & (pairs["lap_number"] > 1)
    stint = [pairs["driver_number"], pairs["lap_start"]]
    pairs["tyre_doubtful"] = mismatch.groupby(stint).transform("any")
    laps = laps.merge(
        pairs[[*_KEYS, "compound", "tyre_age", "tyre_doubtful"]], on=_KEYS, how="left"
    )
    laps["tyre_age"] = laps["tyre_age"].astype("Int64")
    laps["tyre_doubtful"] = laps["tyre_doubtful"].ne(False)
    return laps


def _add_times(laps):
    """Accumulated time and gap at the end of the lap. A missing time leaves the later ones out."""
    by_car = laps.groupby("driver_number")["lap_time_s"]
    laps["H"] = by_car.transform(lambda times: times.cumsum(skipna=False)).round(3)
    laps["valid_for_gaps"] = laps["H"].notna()
    ordered = laps[laps["valid_for_gaps"]].sort_values(["lap_number", "H"])
    laps["gap_ahead_s"] = ordered.groupby("lap_number")["H"].diff().round(3)
    return laps


def _lap_status(laps, intervals):
    """Worst track status during each lap, with a margin for the error of `date_start`."""
    margin = pd.Timedelta(seconds=START_MARGIN_S)
    start = laps["date_start"]
    end = start.groupby(laps["driver_number"]).shift(-1)
    end = end.fillna(start + pd.to_timedelta(laps["lap_time_s"], unit="s"))
    status = pd.Series(GREEN, laps.index).mask(start.isna(), UNKNOWN)
    for level in (YELLOW, VSC, SAFETY_CAR):
        for interval in intervals[intervals["status"] == level].itertuples():
            # Without an end, the lap or the interval is taken to last until the end of the race.
            starts_before = pd.isna(interval.end) | (start - margin <= interval.end)
            ends_after = end.isna() | (end + margin >= interval.start)
            status = status.mask(start.notna() & starts_before & ends_after, level)
    return status


def _laps_with_unknown_order(laps, results):
    """Laps completed by some car without a valid `H`: it could be just ahead of any other.

    The lap in which a car retires is not one of them, because it does not complete it.
    """
    last_valid = laps[laps["valid_for_gaps"]].groupby("driver_number")["lap_number"].max()
    completed = results.set_index("driver_number")["laps"]
    return {
        lap
        for car, last in completed.items()
        for lap in range(last_valid.get(car, 0) + 1, last + 1)
    }


def _is_being_lapped(laps, results):
    """Laps in which some other car gains a full lap on this one.

    At the end of each lap, a car that has completed more laps is that many laps ahead. If a car
    still running has no valid `H`, it is not known whom it laps from then on: all those laps count.
    """
    completed = results.set_index("driver_number")["laps"]
    lapped = pd.Series(False, laps.index)
    for car, ends in laps[laps["valid_for_gaps"]].groupby("driver_number")["H"]:
        laps_done = np.searchsorted(ends, laps["H"], side="right")
        laps_ahead = (laps_done - laps["lap_number"]).clip(lower=0)
        before = laps_ahead.groupby(laps["driver_number"]).shift(1, fill_value=0)
        lapped |= laps_ahead > before
        if completed.get(car, 0) > len(ends):
            lapped |= laps["H"] > ends.max()
    return lapped


def _is_before_retirement(laps, results):
    """Last completed laps of the cars that retire, and the one in which they stop."""
    retired = results[results["status"] == "Retired"].set_index("driver_number")["laps"]
    last = laps["driver_number"].map(retired)
    return laps["lap_number"] > last - LAPS_BEFORE_RETIREMENT


def _is_clean(laps, results):
    """Green, without pit stop, far from the car ahead at both ends of the lap, not being lapped,
    and not just before a retirement."""
    unknown_order = _laps_with_unknown_order(laps, results)
    gap_end = laps["gap_ahead_s"].fillna(np.inf)  # the first car has no gap
    gap_start = gap_end.groupby(laps["driver_number"]).shift(1)
    return (
        (laps["track_status"] == GREEN)
        & ~laps["pit_entry"]
        & ~laps["pit_exit"]
        & (laps["lap_number"] > 1)
        & laps["valid_for_gaps"]
        & ~laps["tyre_doubtful"]
        & ~laps["lap_number"].isin(unknown_order)
        & ~(laps["lap_number"] - 1).isin(unknown_order)
        & (gap_start > CLEAN_GAP_S)
        & (gap_end > CLEAN_GAP_S)
        & ~_is_being_lapped(laps, results)
        & ~_is_before_retirement(laps, results)
    )


def _dates(text):
    return pd.to_datetime(text, format="ISO8601", utc=True)

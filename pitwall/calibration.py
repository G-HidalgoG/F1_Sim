"""From the raw tables of a race to its lap table, checks of that table, and the pace fit."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import linalg, optimize, special, stats

from pitwall import rng
from pitwall.car import normal_quantile
from pitwall.state import Parameters

CLEAN_GAP_S = 2.5  # assumption, reviewed when fitting traffic
LAPS_BEFORE_RETIREMENT = 5  # assumption: how long before stopping a car may have a problem
NEAR_ON_TRACK_S = 8.0  # assumption: cars this close meet a neutralization at the same time
LAPS_FOR_NOISE = 10  # assumption: with fewer clean laps, a car takes the noise of all of them
LANE_ROUNDING_S = 0.05  # half of the last digit of the rounded pit lane times
START_MARGIN_S = 0.5  # `date_start` is off by up to 0.45 s
TRAFFIC_REACH_S = CLEAN_GAP_S  # assumption: the data do not tell it, and clean laps end there
BLOCKED_GAP_S = 1.0  # assumption: a car this close at the end of a lap may have been held up
PAIR_GAP_S = 8.0  # assumption: pairs of cars further apart say nothing about traffic
UNUSUAL_S = 3.0  # assumption: a lap this far from the expected one had some other problem
MIN_STOPS = 3  # assumption: a race with fewer stops of a kind does not give its typical loss
MIN_VSC_STOPS = 5  # assumption: with fewer, the VSC loss of a circuit comes from the other races
STATUS_AGES = 5  # ages 0 to 4 in the table of track changes; the last holds for the older ones

GREEN, YELLOW, VSC, SAFETY_CAR = "green", "yellow", "vsc", "safety_car"
_STATUS = {GREEN: 0, VSC: 1, SAFETY_CAR: 2}  # as in the state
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


def fit_pace(table: pd.DataFrame, wear: bool = True, compounds=COMPOUNDS) -> PaceFit:
    """Two least squares fits on the clean laps of one race, with all the cars together.

    The first gives compounds and wear, with one effect per lap instead of the fuel line, so that
    what happens to every car on the same lap does not end up in the tyres. With those fixed, the
    second gives the base pace of each car and the fuel line. `wear=False` leaves out degradation.
    It is an error if one of the `compounds` has no clean laps to compare.

    The errors come from how much the stints differ. The residuals of a car with a single stint add
    up to zero and say nothing about it, so its part comes from the noise model instead.

    It is longer than 45 lines because both steps and their errors share the same matrices: split, they
    would have to be passed around and the algebra would be harder to follow.
    """
    laps = table.assign(stint=stint_number(table))[table["clean"]]
    design = pace_design(laps, wear, compounds)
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
    present = design[names] != 0
    parameters = pd.DataFrame(
        {
            "value": np.concatenate([solve_rest @ y, solve_tyres @ y]),
            "error": np.sqrt(np.diag(covariance)),
            "laps": present.sum(),
            "stints": present.groupby(group).any().sum(),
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


def pace_design(laps, wear=True, compounds=COMPOUNDS):
    """One column per parameter, with the signs of `car.lap_time`: `fuel` is subtracted.

    The first of `compounds` is the reference of the others.
    """
    columns = {f"base_{car}": laps["car"] == car for car in sorted(laps["car"].unique())}
    columns["fuel"] = -laps["lap"]
    for compound in compounds[1:]:
        columns[f"pace_{compound}"] = laps["compound"] == compound
    for compound in compounds if wear else ():
        columns[f"wear_{compound}"] = laps["tyre_age"] * (laps["compound"] == compound)
    return pd.DataFrame(columns).astype(float)


def expected_times(laps: pd.DataFrame, value: pd.Series) -> pd.Series:
    """Lap time on a clear green track, missing in cars and compounds out of the fit."""
    fitted = [c for c in COMPOUNDS if f"wear_{c}" in value.index] or COMPOUNDS
    known = laps["compound"].isin(fitted) & ("base_" + laps["car"].astype(str)).isin(value.index)
    design = pace_design(laps[known]).reindex(columns=value.index, fill_value=0.0)
    return (design @ value).reindex(laps.index)


def pit_losses(
    table: pd.DataFrame, pit_stops: pd.DataFrame, race_control: pd.DataFrame, fit: PaceFit
) -> pd.DataFrame:
    """Each stop, with its time in the pit lane and what it loses against not stopping.

    The loss is the time of the lap that enters the pits and the one that leaves them, minus their
    expected times. `free` marks the stops with a green track and no car close ahead, which are the
    ones that measure the loss: traffic is a different parameter. `counts` is false for the stops
    that serve a penalty and for the repairs, which say nothing about a normal stop.
    """
    stops = pit_stops.rename(columns={"driver_number": "car", "lap_number": "lap"})
    stops = stops[["car", "lap", "lane_duration"]].rename(columns={"lane_duration": "lane_s"})
    stops["penalty"] = _serves_penalty(pit_stops, race_control)
    stops["repair"] = _is_repair(pit_stops, table)
    stops["counts"] = ~stops["penalty"] & ~stops["repair"]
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
    stops[["green", "free"]] = stops[["green", "free"]].mul(stops["counts"], axis=0)
    return stops


def neutralized_losses(
    table: pd.DataFrame,
    pit_stops: pd.DataFrame,
    race_control: pd.DataFrame,
    fit: PaceFit,
    status: str,
) -> pd.DataFrame:
    """What each stop made entirely under a VSC, or a safety car, loses against the cars that were
    near it and did not stop.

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
    neutralized = track_intervals(race_control).query("status == @status")
    during = pd.Series(False, pit_stops.index)
    for interval in neutralized.itertuples():
        during |= (entered >= interval.start) & (left <= interval.end)
    counts = ~_serves_penalty(pit_stops, race_control) & ~_is_repair(pit_stops, table)
    rows = []
    for stop in pit_stops[during & counts].itertuples():
        mine = laps[(laps["car"] == stop.driver_number) & (laps["lap"] == stop.lap_number)]
        if mine.empty:  # it retired in the pits
            continue
        mine = mine.iloc[0]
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


def _is_repair(pit_stops, table):
    """Longer in the pit lane than a normal green lap of the circuit: a repair, not a pit stop."""
    return pit_stops["lane_duration"] > _green_lap(table)


def _green_lap(table):
    return table.loc[table["clean"], "lap_time_s"].median()


def safety_car_effect(reference: dict) -> dict:
    """What a neutralization does to the pace, the gaps, and the loss of a stop, relative to the green
    laps of the same race. `reference` holds the lap table and the raw tables of each race.

    `loss` is, per race, the median loss under the safety car over that of the green stops.
    """
    laps, gaps, slowed = {}, [], []
    for race, (table, raw) in reference.items():
        whole, slowdowns = _neutralized_laps(table, raw, _fit_present(table))
        slowed += slowdowns
        if len(whole):
            laps[race] = (whole["ratio"].median(), len(whole))
            gaps.append(whole.assign(race=race))
    columns = ["ratio", "data"]
    return {
        "races": list(reference),
        "loss": loss_ratios(reference, SAFETY_CAR),
        "lap": pd.DataFrame.from_dict(laps, "index", columns=columns),
        "gaps": pd.concat(gaps).dropna(subset=["gap_before", "gap_after"]),
        "vsc": pd.DataFrame(slowed, columns=["duration_s", "excess_s"]).dropna(),
    }


def loss_ratios(reference: dict, status: str) -> pd.DataFrame:
    """Per race, the median loss of the stops under a VSC, or a safety car, over that of the green
    ones, `ratio`, and how many of the first there are, `data`. A race with fewer than MIN_STOPS of
    either kind is left out. `reference` holds the lap table and the raw tables of each race."""
    ratios = {}
    for race, (table, raw) in reference.items():
        sources = (table, raw["pit_stops"], raw["race_control"], _fit_present(table))
        stops, slow = pit_losses(*sources), neutralized_losses(*sources, status)
        green = stops.loc[stops["green"], "loss_s"]
        if min(len(green), len(slow)) >= MIN_STOPS:
            ratios[race] = (slow["loss_s"].median() / green.median(), len(slow))
    return pd.DataFrame.from_dict(ratios, "index", columns=["ratio", "data"])


def _fit_present(table):
    """The pace fit of a race with the compounds that have clean laps in it."""
    clean = table.loc[table["clean"], "compound"]
    return fit_pace(table, compounds=[c for c in COMPOUNDS if (clean == c).any()])


def _neutralized_laps(table, raw, fit):
    """Laps run entirely behind the safety car, with their time over the expected one and the gap to
    the car ahead before and after; and, for each VSC, its duration and what it cost to a car.

    A VSC is shorter than two laps, so its slowdown comes from the laps it touches. The gaps are
    only those of cars on the lead lap: the others cannot close on a car a lap ahead of them.
    """
    laps = table.sort_values(["car", "lap"]).reset_index(drop=True)
    source = raw["laps"].rename(columns={"driver_number": "car", "lap_number": "lap"})
    laps = laps.merge(source[["car", "lap", "date_start"]], on=["car", "lap"], how="left")
    laps["start"] = _dates(laps["date_start"])
    laps["end"] = laps["start"] + pd.to_timedelta(laps["lap_time_s"], unit="s")
    laps["expected"] = expected_times(laps, fit.parameters["value"])
    laps["ratio"] = laps["lap_time_s"] / laps["expected"]
    laps["pits"] = laps["pit_entry"] | laps["pit_exit"]
    laps["H_start"] = laps.groupby("car")["H"].shift(1)
    ordered = laps[laps["H_start"].notna() & laps["H"].notna()].sort_values(["lap", "H_start"])
    ahead = ordered.groupby("lap")[["H_start", "H", "pits"]].shift(1)
    behind = ordered["H_start"] - ordered.groupby("lap")["H_start"].transform("min")
    use = ahead["pits"].eq(False) & ~ordered["pits"] & (behind < ordered["expected"].median())
    use &= ordered["H"] > ahead["H"]
    laps["gap_before"] = (ordered["H_start"] - ahead["H_start"]).where(use)
    laps["gap_after"] = (ordered["H"] - ahead["H"]).where(use)

    whole, slowdowns = [laps.iloc[:0]], []
    for interval in track_intervals(raw["race_control"]).itertuples():
        if interval.status == SAFETY_CAR:
            inside = (laps["start"] >= interval.start) & (laps["end"] <= interval.end)
            whole.append(laps[inside & ~laps["pits"] & laps["ratio"].notna()])
        elif interval.status == VSC:
            touched = laps[(laps["end"] > interval.start) & (laps["start"] < interval.end)]
            excess = (touched["lap_time_s"] - touched["expected"]).mask(touched["pits"])
            by_car = excess.groupby(touched["car"]).agg(lambda x: x.sum(skipna=False))
            duration = (interval.end - interval.start).total_seconds()
            slowdowns.append((duration, by_car.median()))
    return pd.concat(whole)[["ratio", "gap_before", "gap_after"]], slowdowns


def fit_closing(gaps: pd.DataFrame) -> pd.DataFrame:
    """The gap that cars keep behind the safety car, and the fraction of the rest that a lap leaves.

    It minimizes absolute errors, because a few cars take several laps to join the others. The
    errors come from leaving out one race at a time.
    """

    def fit(data):
        before, after = data["gap_before"].to_numpy(), data["gap_after"].to_numpy()

        def error(x):
            closed = np.where(before > x[0], x[0] + x[1] * (before - x[0]), before)
            return np.abs(after - closed).sum()

        starts = ([0.5, 0.3], [1.0, 0.3], [2.0, 0.3])
        fits = [optimize.minimize(error, x, method="Nelder-Mead") for x in starts]
        return min(fits, key=lambda result: result.fun).x

    races = gaps["race"].unique()
    without = np.array([fit(gaps[gaps["race"] != race]) for race in races])
    index = ["short_gap", "kept"]
    return pd.DataFrame({"value": fit(gaps), "error": _jackknife_error(without)}, index)


def _jackknife_error(without):
    """Error of an estimate from its values without each part of the data."""
    n = len(without)
    return np.sqrt((n - 1) / n * ((without - without.mean(axis=0)) ** 2).sum(axis=0))


def vsc_lap_ratio(slowdowns: pd.DataFrame) -> tuple[float, float]:
    """Lap time under a VSC over the green one, with its error, from what it costs while it lasts."""

    def ratio(data):
        return 1 / (1 - data["excess_s"].sum() / data["duration_s"].sum())

    without = np.array([ratio(slowdowns.drop(index=i)) for i in slowdowns.index])
    return ratio(slowdowns), _jackknife_error(without)


def close_pairs(table: pd.DataFrame, results: pd.DataFrame, fit: PaceFit) -> pd.DataFrame:
    """Each car and the one just ahead of it at the start of a lap, when both ran it normally.

    `distance` is the gap at the start; `margin`, how much earlier it arrived than the car ahead,
    negative if it stayed behind; and `expected`, what the margin would have been with its expected
    time and nobody in the way.
    """
    laps = table.sort_values(["car", "lap"]).reset_index(drop=True)
    source = laps.rename(columns={"car": "driver_number", "lap": "lap_number"})
    normal = (laps["track_status"] == GREEN) & ~laps["pit_entry"] & ~laps["pit_exit"]
    normal &= ~laps["tyre_doubtful"] & ~_is_being_lapped(source, results)
    laps["normal"] = normal & ~_is_before_retirement(source, results)
    laps["H_start"] = laps.groupby("car")["H"].shift(1)
    laps["alone"] = laps["H_start"] + expected_times(laps, fit.parameters["value"])
    laps = laps[laps["H_start"].notna() & laps["H"].notna()].sort_values(["lap", "H_start"])
    ahead = laps.groupby("lap")[["car", "H", "H_start", "normal"]].shift(1)
    pairs = pd.DataFrame(
        {
            "car": laps["car"],
            "lap": laps["lap"],
            "distance": laps["H_start"] - ahead["H_start"],
            "margin": ahead["H"] - laps["H"],
            "expected": ahead["H"] - laps["alone"],
        }
    )
    pairs = pairs[laps["normal"] & ahead["normal"].eq(True)].dropna()
    usual = (pairs["expected"] - pairs["margin"]).abs() < UNUSUAL_S
    return pairs[usual & (pairs["distance"] < PAIR_GAP_S)].reset_index(drop=True)


def fit_encounters(pairs: pd.DataFrame, reach: float = TRAFFIC_REACH_S):
    """Traffic and overtaking together, by maximum likelihood: values, and their covariance.

    A car that ends just behind another one hides how fast it was, so its lap only says that it was
    not slower than that and, if it was faster, that it did not pass. The others give their pace.
    The covariance groups the laps by car. The spread and the noise are fitted as logarithms.

    It is longer than 45 lines because the likelihood is used for the fit and for its errors, and
    shares the data with both.
    """
    margin, expected = pairs["margin"].to_numpy(), pairs["expected"].to_numpy()
    near = np.clip(1 - pairs["distance"].to_numpy() / reach, 0, None) ** 2
    passes, held = margin > 0, (margin <= 0) & (margin >= -BLOCKED_GAP_S)
    nodes, weights = np.polynomial.legendre.leggauss(40)
    faster, weights = UNUSUAL_S * (nodes + 1), UNUSUAL_S * weights  # margins from 0 to 6 s

    def log_likelihood(x):
        loss, midpoint, spread, noise = x[0], x[1], *np.exp(np.clip(x[2:], -5, 3))
        alone = expected - loss * near
        total = stats.norm.logpdf(alone - margin, 0, noise)
        total[passes] += special.log_expit((margin[passes] - midpoint) / spread)
        density = stats.norm.pdf(alone[held][:, None] - faster, 0, noise)
        passed = (density * special.expit((faster - midpoint) / spread)) @ weights
        arrives = special.ndtr((alone[held] + BLOCKED_GAP_S) / noise)
        total[held] = np.log(np.maximum(arrives - passed, 1e-12))
        return total

    start = [0.3, 1.0, -1.0, -0.6]
    options = {"maxiter": 2000, "maxfev": 2000, "xatol": 1e-5, "fatol": 1e-7}
    best = optimize.minimize(
        lambda x: -log_likelihood(x).sum(), start, method="Nelder-Mead", options=options
    ).x
    step = 1e-3 * np.eye(4)
    scores = np.array([log_likelihood(best + h) - log_likelihood(best - h) for h in step]) / 2e-3
    minus = np.array(
        [
            [
                sum(
                    sign * log_likelihood(best + a + b).sum()
                    for sign, a, b in ((1, h, k), (-1, h, -k), (-1, -h, k), (1, -h, -k))
                )
                for k in step
            ]
            for h in step
        ]
    )
    # With so few passes that the spread ends at its limit, it has no curvature to invert.
    curvature = np.linalg.pinv(-minus / 4e-6)
    by_car = pd.DataFrame(scores.T).groupby(pairs["car"].to_numpy()).sum().to_numpy()
    names = ["loss", "midpoint", "log_spread", "log_noise"]
    covariance = pd.DataFrame(curvature @ (by_car.T @ by_car) @ curvature, names, names)
    return pd.Series(best, names), covariance


def held_gaps(pairs: pd.DataFrame) -> pd.Series:
    """Gap at the end of the lap of the cars that were expected to pass and did not."""
    held = pairs[(pairs["expected"] > 0) & (pairs["margin"] <= 0)]
    return -held["margin"]


def season_laps(history: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Track status at the start of each lap of the dry races without a red flag, one row per lap.

    `before` is the status of the previous lap and `age`, the laps spent in it. A neutralization
    counts from the lap after its message until the lap in which it ends, so one that does not
    cover the start of any lap does not appear. `running` are the cars that start the lap and
    `retired`, those that do not finish it.
    """
    sessions = history["sessions"].assign(date=_dates(history["sessions"]["date_start"]))
    sessions = sessions[~sessions["red_flag"] & ~sessions["wet"]].sort_values("date")
    results = history["results"].assign(day=_dates(history["results"]["date"]))
    results = results[results["position_text"] != "W"]  # they did not start
    days = results[["day"]].drop_duplicates().sort_values("day")
    # The date of a race may be that of the day before in the other source, for the time zone.
    limit = pd.Timedelta(days=2)
    sessions = pd.merge_asof(
        sessions, days, left_on="date", right_on="day", tolerance=limit, direction="nearest"
    )
    rows = []
    for session in sessions.itertuples():
        cars = results[results["day"] == session.day]
        messages = history["neutralizations"].query("session_key == @session.session_key")
        rows += _race_laps(session, cars, messages.sort_values("date"))
    return pd.DataFrame(
        rows,
        columns=["year", "circuit", "race", "lap", "before", "age", "status", "running", "retired"],
    )


def _race_laps(session, cars, messages):
    laps = int(cars["laps"].max())
    status = np.zeros(laps + 2, dtype=int)
    current, since = 0, 0
    for message in messages.itertuples():
        deployed = "DEPLOYED" in message.message
        if not (deployed or "ENDING" in message.message or "IN THIS LAP" in message.message):
            continue
        lap = int(message.lap_number)
        status[since + 1 : lap + 1] = current
        virtual = "VSC" in message.message or "VIRTUAL" in message.message
        current, since = (1 if virtual else 2) if deployed else 0, lap
    status[since + 1 :] = current

    done = cars["laps"].to_numpy()
    # A car that stops with 90% of the race done is classified with a number.
    out = (cars["position_text"].eq("R") | cars["status"].eq("Retired")).to_numpy()
    rows, age = [], 0
    for lap in range(1, laps + 1):
        running = int((done >= lap).sum() + (out & (done == lap - 1)).sum())
        retired = int((out & (done == lap - 1)).sum())
        row = (session.year, session.circuit, session.session_key, lap, status[lap - 1], age)
        rows.append((*row, status[lap], running, retired))
        age = age + 1 if status[lap] == status[lap - 1] else 1
    return rows


def season_rates(laps: pd.DataFrame, recent: pd.DataFrame) -> dict:
    """Probabilities of the neutralizations and of a retirement, each with its error and data.

    `recent` are the laps of the current season. In it, there are more virtual safety cars and
    retirements than before, so how often they happen comes only from it.
    """

    def rate(times, chances):
        # With no case, or nothing else, the error is that of one case.
        p = np.clip(times / chances, 1 / (chances + 1), chances / (chances + 1))
        error = float(np.sqrt(p * (1 - p) / chances))
        return {"value": _round(times / chances), "error": _round(error), "chances": int(chances)}

    def change(data, before, new, first, last=np.inf):
        data = data[(data["before"] == before) & data["age"].between(first, last)]
        return rate((data["status"] == new).sum(), len(data))

    ends = {f"after_{age}_laps": change(laps, 2, 0, age, age) for age in (1, 2, 3)}
    ends["later"] = change(laps, 2, 0, 4)
    return {
        "green_to_vsc": change(recent, 0, 1, 1),
        "green_to_safety_car": {
            "first_lap": change(laps, 0, 2, 1, 1),
            "later": change(laps, 0, 2, 2),
        },
        "vsc_to_green": {"after_1_lap": change(laps, 1, 0, 1, 1), "later": change(laps, 1, 0, 2)},
        "vsc_to_safety_car": change(laps, 1, 2, 1),
        "safety_car_to_green": ends,
        "retirement": rate(recent["retired"].sum(), recent["running"].sum()),
    }


def race_starts(laps: pd.DataFrame, kind: str) -> pd.DataFrame:
    """Neutralizations of a kind that start from green in each race, `events`, and its laps after a
    green one: the `first` after the start or a restart, and the `later` ones. `first_events` are
    the events on the first ones. `laps` comes from `season_laps`."""
    green = laps[(laps["before"] == 0) & (laps["age"] >= 1)]
    first, event = green["age"] == 1, green["status"] == _STATUS[kind]
    counts = green[["year", "circuit", "race"]].assign(
        first=first, later=~first, first_events=event & first, events=event
    )
    return counts.groupby(["year", "circuit", "race"], as_index=False).sum()


def expected_starts(starts: pd.DataFrame, kind: str, known: pd.DataFrame) -> pd.Series:
    """Events of each race of `starts` with the common rates of `known`: those of the safety car,
    or that of the VSC in each season. A season that is not in `known` takes the VSC rate of all."""
    if kind == SAFETY_CAR:
        total = known[["first", "later", "first_events", "events"]].sum()
        first = total["first_events"] / total["first"]
        later = (total["events"] - total["first_events"]) / total["later"]
        return starts["first"] * first + starts["later"] * later
    total = known.assign(laps=known["first"] + known["later"])
    season = total.groupby("year")[["events", "laps"]].sum()
    rate = starts["year"].map(season["events"] / season["laps"])
    rate = rate.fillna(total["events"].sum() / total["laps"].sum())
    return (starts["first"] + starts["later"]) * rate


def fit_spread(events, expected) -> float:
    """Standard deviation between circuits of the real multipliers, by maximum likelihood.

    With gamma multipliers around 1 and Poisson events, the events are negative binomial. It is 0
    if no spread explains them better than equal circuits.
    """
    n, mean = np.asarray(events, dtype=float), np.asarray(expected, dtype=float)
    n, mean = n[mean > 0], mean[mean > 0]

    def loss(spread):
        # Minus the logarithm of the likelihood over that of equal circuits.
        a = 1 / spread**2
        terms = special.gammaln(n + a) - special.gammaln(a) - (n + a) * np.log(a + mean)
        return -(terms + a * np.log(a) + mean).sum()

    tried = np.geomspace(0.02, 20, 60)
    best = int(np.argmin([loss(spread) for spread in tried]))
    limits = (tried[max(best - 1, 0)], tried[min(best + 1, len(tried) - 1)])
    found = optimize.minimize_scalar(loss, bounds=limits, method="bounded")
    return float(found.x) if found.fun < -1e-6 else 0.0  # the rounding of `gammaln` is smaller


def circuit_multipliers(starts: pd.DataFrame, kind: str) -> tuple[float, pd.DataFrame]:
    """Spread between circuits and, per circuit, how many times the common rate it has.

    `starts` comes from `race_starts`. The multipliers are rescaled so that the events expected in
    the races that set the common rate stay the same: all of them for the safety car, and those of
    the last season for the VSC.
    """
    starts = starts.assign(expected=expected_starts(starts, kind, starts))
    table = starts.groupby("circuit")[["events", "expected"]].sum()
    spread = fit_spread(table["events"], table["expected"])
    if spread == 0:
        return spread, table.assign(weight=0.0, multiplier=1.0, error=0.0)
    prior = 1 / spread**2
    table["weight"] = table["expected"] / (table["expected"] + prior)
    raw = (table["events"] + prior) / (table["expected"] + prior)
    level = starts if kind == SAFETY_CAR else starts[starts["year"] == starts["year"].max()]
    # In a season without events every lap still counts the same.
    laps = level["expected"] if level["expected"].any() else level["first"] + level["later"]
    scale = np.average(level["circuit"].map(raw), weights=laps)
    table["multiplier"] = raw / scale
    table["error"] = np.sqrt(table["events"] + prior) / (table["expected"] + prior) / scale
    return spread, table


def left_out_gains(starts: pd.DataFrame, kind: str) -> pd.Series:
    """Per season, how much better the multipliers fitted with the others place its events among its
    races: difference in the logarithm of the probability, against the common rate."""
    gains = {}
    for year in sorted(starts["year"].unique()):
        known, left = starts[starts["year"] != year], starts[starts["year"] == year]
        _, table = circuit_multipliers(known, kind)
        multiplier = left["circuit"].map(table["multiplier"]).fillna(1.0)  # without history
        # A common factor cancels out, so the VSC only needs the laps.
        expected = (
            expected_starts(left, kind, known)
            if kind == SAFETY_CAR
            else left["first"] + left["later"]
        )
        mean = np.average(multiplier, weights=expected)
        gains[year] = float((left["events"] * np.log(multiplier / mean)).sum())
    return pd.Series(gains, name="gain")


def circuit_rates(laps: pd.DataFrame) -> dict:
    """For each kind of neutralization, the `spread` between circuits, the `gains` of each left-out
    season, whether the multipliers are `adopted`, and their `table`, one row per circuit."""
    found = {}
    for kind in (VSC, SAFETY_CAR):
        starts = race_starts(laps, kind)
        spread, table = circuit_multipliers(starts, kind)
        gains = left_out_gains(starts, kind)
        adopted = bool(spread > 0 and gains.sum() > 0)
        found[kind] = {"spread": spread, "gains": gains, "adopted": adopted, "table": table}
    return found


def multiplier_entries(circuit: str, found: dict) -> dict:
    """Multipliers of a circuit for its file, only of the kinds adopted in `circuit_rates`."""
    entries = {}
    for kind, result in found.items():
        if not result["adopted"]:
            continue
        spread, table = result["spread"], result["table"]
        # A circuit without history has the common rate, and the spread as its error.
        row = {"multiplier": 1.0, "error": spread, "events": 0, "expected": 0.0, "weight": 0.0}
        row = table.loc[circuit] if circuit in table.index else row
        entries[kind] = {"value": _round(row["multiplier"]), "error": _round(row["error"])}
        entries[kind] |= {"events": int(row["events"]), "expected": _round(row["expected"])}
        entries[kind] |= {"weight": _round(row["weight"]), "spread": _round(spread)}
    if not entries:
        return {}
    return {"circuit_multiplier": {"unit": "times the common rate", "origin": "data"} | entries}


def status_changes(rates: dict) -> np.ndarray:
    """Table of `track.next_status`, (3, STATUS_AGES, 3), or (N, 3, STATUS_AGES, 3) if each value of
    `rates` is an array with one per scenario. The first lap of a race is always green."""
    ages = range(1, STATUS_AGES)
    start = rates["green_to_safety_car"]
    end = rates["safety_car_to_green"]
    size = np.shape(rates["green_to_vsc"])
    table = np.zeros((*size, 3, STATUS_AGES, 3))
    for age in ages:
        table[..., 0, age, 1] = rates["green_to_vsc"]
        table[..., 0, age, 2] = start["first_lap"] if age == 1 else start["later"]
        table[..., 1, age, 0] = rates["vsc_to_green"]["after_1_lap" if age == 1 else "later"]
        table[..., 1, age, 2] = rates["vsc_to_safety_car"]
        table[..., 2, age, 0] = end[f"after_{age}_laps" if age <= 3 else "later"]
    for status in range(3):
        left = table[..., status, :, :].sum(axis=-1)
        # Drawn with their errors, two probabilities could add up to more than 1.
        table[..., status, :, :] /= np.maximum(left, 1)[..., None]
        table[..., status, :, status] = 1 - np.minimum(left, 1)
    return table


def calibrate(
    race: str, circuit: str, table: pd.DataFrame, raw: dict, effect: dict, seasons: pd.DataFrame
):
    """Content of the file of the circuit, with the fit and the stops it comes from: all of them,
    and those under a VSC. `effect` is what a neutralization does, from `safety_car_effect`, with the
    `loss_ratios` under a VSC in `vsc_loss`, and `seasons` tells how often things happen, from
    `season_laps`: both are the same for all circuits.
    `circuit` is the name of the circuit in `seasons`."""
    fit = fit_pace(table)
    stops = pit_losses(table, raw["pit_stops"], raw["race_control"], fit)
    vsc = neutralized_losses(table, raw["pit_stops"], raw["race_control"], fit, VSC)
    lane_s = stops.loc[stops["counts"], "lane_s"]
    delay = {"unit": "s, except `spread`, without unit", "origin": "data", "stops": len(lane_s)}
    value, error = fit_delay(lane_s), delay_errors(lane_s)
    for name in ("median", "spread"):
        delay[name] = {"value": round(float(value[name]), 4), "error": round(float(error[name]), 4)}
    losses = {GREEN: stops.loc[stops["free"], "loss_s"], VSC: vsc["loss_s"]}
    config = circuit_parameters(race, table, fit, {"losses": losses, "delay": delay})
    loss = config["pit_stop"]["typical_loss"]
    loss[VSC] = _vsc_loss(loss, effect["vsc_loss"])
    loss[SAFETY_CAR] = _loss_from_ratio(loss[GREEN], effect["loss"])
    config |= race_section(table, close_pairs(table, raw["results"], fit), effect, seasons)
    config["neutralizations"] |= multiplier_entries(circuit, circuit_rates(seasons))
    return config, fit, stops, vsc


def _mean_ratio(ratios):
    """Mean over races, each one counting the same, with the error from how much they differ."""
    values = ratios["ratio"]
    error = values.std() / np.sqrt(len(values))
    result = {"value": _round(values.mean()), "error": _round(error)}
    return result | {"races": len(values), "data": int(ratios["data"].sum())}


def _vsc_loss(loss, ratios):
    """The VSC loss of the circuit, `loss["vsc"]`, if it comes from enough stops. If not, its green loss
    times the ratio of other races, as with the safety car."""
    own = loss[VSC]["stops"]
    if own >= MIN_VSC_STOPS:
        return loss[VSC]
    least = {"value": MIN_VSC_STOPS, "origin": "assumption"}
    entry = _loss_from_ratio(loss[GREEN], ratios) | {"from_races": list(ratios.index)}
    return entry | {"own_stops": own, "own_stops_needed": least}


def _loss_from_ratio(green, ratios):
    """Green loss of the circuit times the ratio of other races, with the errors of both."""
    ratio = _mean_ratio(ratios)
    value = green["value"] * ratio["value"]
    error = np.hypot(green["value"] * ratio["error"], green["error"] * ratio["value"])
    return {"value": _round(value), "error": _round(error), "ratio_to_green": ratio}


def race_section(table, pairs, effect: dict, seasons: pd.DataFrame) -> dict:
    """Part of the file of the circuit about traffic, overtaking, neutralizations, and retirements.

    It is longer than 45 lines because it shows that part of the layout of the file in one place.
    """
    found, covariance = fit_encounters(pairs)
    error = pd.Series(np.sqrt(np.diag(covariance)), covariance.index)
    spread = np.exp(found["log_spread"])
    seconds = {"unit": "s", "origin": "data"}

    def entry(value, its_error, **more):
        return {"value": _round(value), "error": _round(its_error)} | more

    held = held_gaps(pairs)
    drawn = ["loss", "midpoint", "log_spread"]
    correlation = (covariance / np.outer(error, error)).loc[drawn, drawn].to_numpy()
    vsc = vsc_lap_ratio(effect["vsc"])
    closing = fit_closing(effect["gaps"])
    first, last = seasons["year"].min(), seasons["year"].max()
    rates = season_rates(seasons, seasons[seasons["year"] == last])
    probability = {"unit": "probability per lap", "origin": "data"}
    return {
        "reference_races": effect["races"],  # of what a neutralization does
        "traffic": {
            "loss": seconds | entry(found["loss"], error["loss"], pairs=len(pairs)),
            "reach": {"unit": "s", "origin": "assumption", "value": TRAFFIC_REACH_S},
        },
        "overtaking": {
            "midpoint": seconds
            | entry(found["midpoint"], error["midpoint"], passes=int((pairs["margin"] > 0).sum())),
            "spread": seconds | entry(spread, spread * error["log_spread"]),
            "separation": seconds | {"value": _round(held.median()), "laps": len(held)},
            "correlations": {
                "names": ["traffic loss", "midpoint", "logarithm of spread"],
                "lower_triangle": [
                    [round(float(x), 3) for x in row[: i + 1]] for i, row in enumerate(correlation)
                ],
            },
        },
        "neutralized_laps": {
            "green_lap": seconds
            | {"value": _round(_green_lap(table))},
            "ratio": {"unit": "fraction of the green lap time", "origin": "data"}
            | {VSC: entry(*vsc, periods=len(effect["vsc"]))}
            | {SAFETY_CAR: _mean_ratio(effect["lap"])},
            "safety_car_gap": seconds | entry(*closing.loc["short_gap"], gaps=len(effect["gaps"])),
            "safety_car_kept": {"unit": "fraction of the rest kept per lap", "origin": "data"}
            | entry(*closing.loc["kept"], gaps=len(effect["gaps"])),
        },
        "neutralizations": probability
        | {"seasons": f"{first} to {last}, dry races without a red flag"}
        | {"only_last_season": ["green_to_vsc"]}
        | {name: value for name, value in rates.items() if name != "retirement"},
        "retirement": {"unit": "probability per car and lap", "origin": "data"}
        | rates["retirement"],
    }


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
            | {status: loss(losses) for status, losses in stops["losses"].items()},
            "delay": stops["delay"],
        },
    }


def race_parameters(config: dict, laps: int, seed: int, scenarios) -> Parameters:
    """Parameters to simulate a race, from the file of its circuit, drawn once per scenario.

    The cars are those of the file, in its order. The noise and the delay of the stops are taken as
    exact, and so is the separation between cars.

    It is longer than 45 lines because every field of the core is matched with its entry here.
    """
    lap, stop = config["lap_time"], config["pit_stop"]
    names = lap["correlations"]["names"]
    cars = list(lap["base"]["cars"])
    entries = {f"base_{car}": lap["base"]["cars"][car] for car in cars} | {"fuel": lap["fuel"]}
    entries |= {f"pace_{name}": lap["compound_pace"][name] for name in COMPOUNDS[1:]}
    entries |= {f"wear_{name}": lap["wear"][name] for name in COMPOUNDS}
    of_pace, of_encounters = (
        _full_matrix(part["correlations"]["lower_triangle"]) for part in (lap, config["overtaking"])
    )
    statuses = [GREEN, VSC, SAFETY_CAR]
    entries |= {status: stop["typical_loss"][status] for status in statuses}
    race, limits = _race_entries(config)
    entries |= race
    names = names + statuses + list(race)  # the first ones of `race` are those of the encounters
    others = len(race) - len(of_encounters)
    correlation = linalg.block_diag(of_pace, np.eye(len(statuses)), of_encounters, np.eye(others))

    value = np.array([entries[name]["value"] for name in names], dtype=float)
    error = np.array([entries[name].get("error", 0.0) for name in names])
    drawn = draw_values(value, correlation * np.outer(error, error), seed, scenarios)
    drawn = pd.DataFrame(drawn, columns=names)
    drawn[f"pace_{COMPOUNDS[0]}"] = 0.0
    for name, (lowest, highest) in limits.items():
        drawn[name] = drawn[name].clip(lowest, highest)
    green_lap = config["neutralized_laps"]["green_lap"]["value"]
    neutral = drawn[["ratio_vsc", "ratio_safety_car"]].to_numpy() * green_lap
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
        traffic_loss=drawn["traffic_loss"].to_numpy(),
        traffic_reach=config["traffic"]["reach"]["value"],
        separation=config["overtaking"]["separation"]["value"],
        overtake_midpoint=drawn["midpoint"].to_numpy(),
        overtake_spread=np.exp(drawn["log_spread"].to_numpy()),
        status_changes=status_changes(_drawn_rates(config["neutralizations"], drawn)),
        neutral_lap=np.column_stack([np.full(len(drawn), green_lap), neutral]),
        safety_car_gap=drawn["safety_car_gap"].to_numpy(),
        safety_car_kept=drawn["safety_car_kept"].to_numpy(),
        retirement=drawn["retirement"].to_numpy(),
    )


def starting_places(results: pd.DataFrame) -> pd.Series:
    """Place of each car of a race on the grid, from 1, by car number. Those that start from the pit
    lane go last, and those that did not start do not count."""
    started = results[results["position_text"] != "W"].set_index("driver_number")["grid"]
    return started.where(started > 0, np.inf).rank(method="first").astype(int)


def fit_start(first_laps: dict, seed: int = 2026, draws: int = 400) -> dict:
    """What happens on the first lap. `first_laps` holds, per race, a table by car with its `place` on
    the grid and `H` at the end of the lap, and the green lap of the circuit in `green_lap`.

    Each car gets its place plus a normal variation, and their order is the one after the lap. The
    deviation, in places, is the one that gives the real mean change of position. `gaps` are the
    seconds to the leader of each position, the median of the races, and `leader`, the time of the
    leader over the green lap. `error` is that of the deviation, leaving out one race at a time.
    """
    random, moves, gaps, leader = np.random.default_rng(seed), {}, {}, []
    for race, (cars, green_lap) in first_laps.items():
        cars = cars.dropna()
        H = np.sort(cars["H"].to_numpy())
        gaps[race] = pd.Series(H - H[0], np.arange(1, len(H) + 1))
        leader.append(H[0] / green_lap)
        place = cars["place"].rank().to_numpy()
        change = np.abs(cars["H"].rank(method="first").to_numpy() - place).mean()
        moves[race] = (place, change, random.standard_normal((draws, len(H))))

    def deviation(races):
        def excess(spread):
            simulated = [
                np.abs(stats.rankdata(place + spread * normal, axis=1) - place).mean()
                for place, _, normal in (moves[race] for race in races)
            ]
            return np.mean(simulated) - np.mean([moves[race][1] for race in races])

        return optimize.brentq(excess, 0.0, 50.0, xtol=1e-3)

    without = np.array([deviation([r for r in moves if r != race]) for race in moves])
    # The last positions come from fewer races, so their medians could go backwards.
    of_position = pd.DataFrame(gaps).median(axis=1).cummax()
    return {
        "deviation": float(deviation(list(moves))),
        "error": float(_jackknife_error(without)),
        "gaps": of_position.to_numpy(),
        "leader": float(np.median(leader)),
        "races": len(moves),
    }


def pace_in_races(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Pace of each car, as the seconds per lap to the fastest one, over several races: the mean, its
    `error` when predicting another race, and the number of `races`. `tables` are lap tables.

    A race only counts for the cars with enough clean laps in it, the ones that have their own noise.
    The spread between races is common to all the cars, because each one has few.
    """
    gaps = {}
    for race, table in tables.items():
        clean = table.loc[table["clean"], "compound"]
        fit = fit_pace(table, compounds=[c for c in COMPOUNDS if (clean == c).any()])
        base = fit.parameters.filter(like="base_", axis=0)
        base = base.loc[base["laps"] >= LAPS_FOR_NOISE, "value"]
        gaps[race] = base - base.min()
    gaps = pd.DataFrame(gaps)
    gaps.index = gaps.index.str.removeprefix("base_").astype(int)
    mean, races = gaps.mean(axis=1), gaps.count(axis=1)
    squares = gaps.sub(mean, axis=0).pow(2).to_numpy()
    spread = np.sqrt(np.nansum(squares) / (races - 1).sum())
    error = spread * np.sqrt(1 + 1 / races)
    return pd.DataFrame({"gap_s": mean, "error": error, "races": races}).sort_index()


def with_other_pace(config: dict, pace: pd.DataFrame) -> dict:
    """The file of a circuit with the cars and the pace of `pace`, from `pace_in_races`, instead of
    those of its own race, and the same noise for every car: the deviation of all of them.

    What stays is of the circuit, and that includes the base pace of its fastest car, which is common
    to all and does not change the positions. The new paces are drawn apart from the other values.
    """
    lap = config["lap_time"]
    own, noise = lap["base"]["cars"], lap["noise"]["cars"]
    fastest = min(entry["value"] for entry in own.values())
    laps = np.array([own[car]["laps"] for car in own])
    common = np.sqrt(np.average([noise[car]["value"] ** 2 for car in own], weights=laps))
    names, matrix = lap["correlations"]["names"], lap["correlations"]["lower_triangle"]
    kept = [i for i, name in enumerate(names) if not name.startswith("base_")]
    inner = _full_matrix(matrix)[np.ix_(kept, kept)]
    correlation = linalg.block_diag(np.eye(len(pace)), inner)
    base = {
        int(car): {"value": float(fastest + row.gap_s), "error": float(row.error)}
        for car, row in pace.iterrows()
    }
    correlations = {
        "names": [f"base_{car}" for car in base] + [names[i] for i in kept],
        "lower_triangle": [list(row[: i + 1]) for i, row in enumerate(correlation)],
    }
    changes = {
        "base": lap["base"] | {"cars": base},
        "noise": lap["noise"] | {"cars": {car: {"value": float(common)} for car in base}},
        "correlations": correlations,
    }
    return config | {"lap_time": lap | changes}


def _full_matrix(lower_triangle):
    matrix = np.zeros((len(lower_triangle), len(lower_triangle)))
    for i, row in enumerate(lower_triangle):
        matrix[i, : i + 1] = matrix[: i + 1, i] = row
    return matrix


_RATES = ("green_to_vsc", "green_to_safety_car", "vsc_to_green", "vsc_to_safety_car")
_RATES += ("safety_car_to_green",)


def _race_entries(config):
    """Entries about the race that are drawn per scenario, by name, and the limits of each one."""
    ratio, overtaking = config["neutralized_laps"]["ratio"], config["overtaking"]
    any_value, positive = (-np.inf, np.inf), (0.0, np.inf)
    spread = overtaking["spread"]  # drawn as a logarithm, so that it is never negative
    log_spread = {"value": np.log(spread["value"]), "error": spread["error"] / spread["value"]}
    entries = {
        "traffic_loss": (config["traffic"]["loss"], positive),
        "midpoint": (overtaking["midpoint"], any_value),
        "log_spread": (log_spread, any_value),
        "ratio_vsc": (ratio[VSC], (1.0, np.inf)),
        "ratio_safety_car": (ratio[SAFETY_CAR], (1.0, np.inf)),
        "safety_car_gap": (
            config["neutralized_laps"]["safety_car_gap"],
            (overtaking["separation"]["value"], np.inf),
        ),
        "safety_car_kept": (config["neutralized_laps"]["safety_car_kept"], (0.0, 1.0)),
        "retirement": (config["retirement"], (0.0, 1.0)),
    }
    for name in _RATES:
        rate = config["neutralizations"][name]
        for case, entry in {"": rate}.items() if "value" in rate else rate.items():
            entries[f"{name}{case}"] = (entry, (0.0, 1.0))
    # Last, so that the draws of the others are the same with and without them.
    for kind, entry in _multipliers(config).items():
        entries[f"multiplier_{kind}"] = (entry, positive)
    return {k: v[0] for k, v in entries.items()}, {k: v[1] for k, v in entries.items()}


def _multipliers(config):
    """Entries of the multipliers of the circuit, by kind of neutralization, if it has any."""
    found = config["neutralizations"].get("circuit_multiplier", {})
    return {kind: found[kind] for kind in (VSC, SAFETY_CAR) if kind in found}


def _drawn_rates(rates, drawn):
    """The rates of the file with the values drawn per scenario instead of their entries, and those
    of a neutralization that starts from green times the multiplier of the circuit."""
    found = {
        name: drawn[name].to_numpy()
        if "value" in rates[name]
        else {case: drawn[f"{name}{case}"].to_numpy() for case in rates[name]}
        for name in _RATES
    }
    if "multiplier_vsc" in drawn:
        found["green_to_vsc"] = found["green_to_vsc"] * drawn["multiplier_vsc"].to_numpy()
    if "multiplier_safety_car" in drawn:
        times = drawn["multiplier_safety_car"].to_numpy()
        starts = found["green_to_safety_car"]
        found["green_to_safety_car"] = {case: rate * times for case, rate in starts.items()}
    return found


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

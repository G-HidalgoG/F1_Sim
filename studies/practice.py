"""Study: from the long runs of practice to the pace and the noise of each driver before a race.

Paces are in seconds per lap and only their differences between cars matter. See `specs/practice.md`.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from pitwall import calibration

MIN_RUN = 5  # laps
BAND = (1.01, 1.12)  # times the best lap of the session
NEAR_MEDIAN = 0.015
SECTORS_S = 0.5
MIN_LAPS = calibration.LAPS_FOR_NOISE
LAP_NOISE_S, COMPOUND_S, WEAR_S, WEAR_ERROR_S = 0.4, 0.5, 0.05, 0.05
SESSION_CARS = 20  # weight of all the sessions in the variance of one
TEAM_CARS = 10  # weight of all the teams in the variance of one
LEAST_VARIANCE = 0.1**2
SESSIONS = ("FP1", "FP2", "FP3")
FIXED = {"FP1": 0.2, "FP2": 0.6, "FP3": 0.2}
Z90 = 1.6448536
NOW = "now"


@dataclass
class Weekend:
    """What is known of a race weekend. The last three are only known after the race."""

    race: str
    teams: pd.Series  # by car
    practice: pd.DataFrame  # pace, one row per car and one column per session
    run_noise: pd.Series  # deviation of a lap in the long runs, by car with enough laps
    pace: pd.Series  # in the race, by car with enough laps
    noise: pd.Series  # deviation of a lap in the race, by the same cars
    residuals: pd.DataFrame  # car and residual of the clean laps of those cars


# --- From laps to pace ---


def long_runs(laps: pd.DataFrame, stints: pd.DataFrame, race_control: pd.DataFrame) -> pd.DataFrame:
    """Laps of the long runs of a session: car, lap, run, compound, age, and time."""
    laps = laps.rename(columns={"lap_duration": "lap_time_s"})
    laps = laps.sort_values(["driver_number", "lap_number"]).reset_index(drop=True)
    laps["date_start"] = pd.to_datetime(laps["date_start"], format="ISO8601", utc=True)
    # A time that is not the sum of its sectors is an error of the source, and counts as missing.
    total = laps[[f"duration_sector_{i}" for i in (1, 2, 3)]].astype(float).sum(axis=1, skipna=False)
    wrong = (laps["lap_time_s"].astype(float) - total).abs() > SECTORS_S
    laps["lap_time_s"] = laps["lap_time_s"].astype(float).mask(wrong)
    laps = _with_tyres(laps, stints)
    out = laps["is_pit_out_lap"].eq(True)
    before_out = out.groupby(laps["driver_number"]).shift(-1).ne(False)  # also the last lap
    best = laps["lap_time_s"].min()
    fine = ~out & ~before_out & laps["lap_time_s"].between(best * BAND[0], best * BAND[1])
    fine &= laps["compound"].isin(calibration.COMPOUNDS) & laps["age"].notna()
    fine &= _green(laps, race_control)
    run = _consecutive(laps, fine)
    median = laps.groupby(run)["lap_time_s"].transform("median")
    fine &= (laps["lap_time_s"] / median - 1).abs() <= NEAR_MEDIAN
    laps["run"] = _consecutive(laps, fine)
    laps = laps.rename(columns={"driver_number": "car", "lap_number": "lap"})
    columns = ["car", "lap", "run", "compound", "age", "lap_time_s"]
    return laps.loc[laps["run"].notna(), columns].reset_index(drop=True)


def _with_tyres(laps, stints):
    pairs = laps[["driver_number", "lap_number"]].merge(stints, on="driver_number")
    pairs = pairs[pairs["lap_number"].between(pairs["lap_start"], pairs["lap_end"])]
    pairs = pairs.sort_values("lap_start").drop_duplicates(["driver_number", "lap_number"], keep="last")
    pairs["age"] = (pairs["tyre_age_at_start"] + pairs["lap_number"] - pairs["lap_start"]).astype(float)
    pairs = pairs[["driver_number", "lap_number", "lap_start", "compound", "age"]]
    return laps.merge(pairs, on=["driver_number", "lap_number"], how="left")


def _green(laps, race_control):
    """Laps without a flag, VSC, or safety car. The laps of a red flag are too slow to count anyway."""
    red = race_control["message"].fillna("").str.startswith("RED FLAG") | (race_control["flag"] == "RED")
    messages = race_control[~red]
    if messages.empty:
        return pd.Series(True, laps.index)
    # `track_intervals` fails if no flag has an end, so all end long after the session.
    end = pd.to_datetime(messages["date"], format="ISO8601", utc=True).max() + pd.Timedelta(days=1)
    clear = {"date": end.isoformat(), "flag": "CLEAR", "scope": "Track", "message": "TRACK CLEAR"}
    messages = pd.concat([messages, pd.DataFrame([clear])], ignore_index=True)
    return calibration._lap_status(laps, calibration.track_intervals(messages)) == "green"


def _consecutive(laps, fine):
    """Number of the run of each lap, missing outside the runs of at least `MIN_RUN` laps."""
    same = laps["driver_number"].eq(laps["driver_number"].shift())
    same &= laps["lap_number"].eq(laps["lap_number"].shift() + 1)
    same &= laps["lap_start"].eq(laps["lap_start"].shift()) & fine.shift(fill_value=False)
    run = (~(same & fine)).cumsum().where(fine)
    return run.where(run.groupby(run).transform("size") >= MIN_RUN)


def practice_pace(runs: pd.DataFrame):
    """Pace of each car in each session (cars x sessions), corrected for compound and wear, and the
    residual of each lap. `runs` holds the long runs of a weekend, with their `session`."""
    if runs.empty:
        return pd.DataFrame(index=pd.Index([], dtype=int)), pd.Series(dtype=float)
    keys = pd.MultiIndex.from_frame(runs[["car", "session"]])
    own = pd.get_dummies(keys.map(lambda key: f"{key[0]} {key[1]}")).astype(float)
    tyres = {f"pace_{c}": runs["compound"] == c for c in ("SOFT", "HARD")}
    tyres |= {f"wear_{c}": runs["age"] * (runs["compound"] == c) for c in calibration.COMPOUNDS}
    tyres = pd.DataFrame(tyres).astype(float)
    X = np.column_stack([own, tyres])
    wear = np.array([name.startswith("wear") for name in tyres])
    start, spread = np.where(wear, WEAR_S, 0.0), np.where(wear, WEAR_ERROR_S, COMPOUND_S)
    prior = np.column_stack([np.zeros((len(spread), own.shape[1])), np.diag(LAP_NOISE_S / spread)])
    y = runs["lap_time_s"].to_numpy()
    values = np.linalg.lstsq(
        np.vstack([X, prior]), np.append(y, start * LAP_NOISE_S / spread), rcond=None
    )[0]
    pace = pd.Series(values[: own.shape[1]], own.columns)
    pace.index = pd.MultiIndex.from_tuples([(int(k.split()[0]), k.split()[1]) for k in pace.index])
    return pace.unstack(), pd.Series(y - X @ values, runs.index)


def weekend(race: str, runs: pd.DataFrame, table: pd.DataFrame, teams: pd.Series) -> Weekend:
    """From the long runs and the lap table of the race."""
    practice, left = practice_pace(runs)
    by_car = left.pow(2).groupby(runs["car"])
    free = by_car.size() - runs.groupby("car")["session"].nunique()
    run_noise = np.sqrt(by_car.sum() / free)[by_car.size() >= MIN_LAPS]

    clean = table[table["clean"]]
    present = [c for c in calibration.COMPOUNDS if (clean["compound"] == c).any()]
    fit = calibration.fit_pace(table, compounds=present)
    base = fit.parameters.filter(like="base_", axis=0)
    base.index = base.index.str.removeprefix("base_").astype(int)
    pace = base.loc[base["laps"] >= MIN_LAPS, "value"]
    residual = clean["lap_time_s"] - calibration.expected_times(clean, fit.parameters["value"])
    residuals = pd.DataFrame({"car": clean["car"], "residual": residual})
    residuals = residuals[residuals["car"].isin(pace.index)]
    return Weekend(race, teams, practice, run_noise, pace, fit.noise.loc[pace.index], residuals)


# --- Errors measured on earlier races ---


def pace_now(earlier: list[Weekend]) -> pd.DataFrame:
    """The same as `calibration.pace_in_races`, from fits already done."""
    gaps = pd.DataFrame({w.race: w.pace - w.pace.min() for w in earlier})
    mean, races = gaps.mean(axis=1), gaps.count(axis=1)
    spread2 = np.nansum(gaps.sub(mean, axis=0) ** 2) / (races - 1).sum()
    return pd.DataFrame({"gap_s": mean, "error": np.sqrt(spread2 * (1 + 1 / races))})


def source_errors(weekends: list[Weekend], i: int) -> pd.DataFrame:
    """Race minus each source (cars x sources) in one race, whose earlier ones give the pace used now."""
    w = weekends[i]
    sources = w.practice.copy()
    if i >= 2:  # one race does not give a spread
        sources[NOW] = pace_now(weekends[:i])["gap_s"]
    return (-sources).add(w.pace, axis=0).reindex(w.pace.index)


def _moment(tables, one, other):
    """Variance or covariance between the errors of two sources, apart from the constant of each race,
    and the number of cars it comes from."""
    total, free = 0.0, 0
    for table in tables:
        if one in table and other in table:
            x, y = table[one].to_numpy(), table[other].to_numpy()
            both = ~np.isnan(x + y)
            if both.sum() > 1:
                total += ((x[both] - x[both].mean()) * (y[both] - y[both].mean())).sum()
                free += both.sum() - 1
    return total, free


def shift_variances(tables: list[pd.DataFrame]) -> dict:
    """`common` (shared by the sessions of a weekend), `session` (own of each one), and `with_now`
    (covariance with the error of the pace used now), from the errors of the earlier races."""
    own = {s: _moment(tables, s, s) for s in SESSIONS}
    everything = sum(t for t, _ in own.values()) / sum(n for _, n in own.values())
    total = {s: (t + SESSION_CARS * everything) / (n + SESSION_CARS) for s, (t, n) in own.items()}
    pairs = [_moment(tables, *p) for p in (("FP1", "FP2"), ("FP1", "FP3"), ("FP2", "FP3"))]
    crossed = [_moment(tables, NOW, s) for s in SESSIONS]

    def mean(moments):
        free = sum(n for _, n in moments)
        return max(sum(t for t, _ in moments) / free, 0.0) if free else 0.0

    common = min(mean(pairs), min(total.values()))
    session = {s: max(total[s] - common, LEAST_VARIANCE) for s in SESSIONS}
    return {"common": common, "session": session, "with_now": mean(crossed)}


def covariance(sources, variances: dict, now2: float = 0.0, scale: float = 1.0) -> np.ndarray:
    """Of the errors of the sources of one car. `scale` is that of its team."""
    common = variances["common"] * scale
    matrix = np.full((len(sources), len(sources)), common)
    for i, source in enumerate(sources):
        if source == NOW:
            matrix[i, :] = matrix[:, i] = min(variances["with_now"], now2, common)
            matrix[i, i] = now2
    for i, source in enumerate(sources):
        if source != NOW:
            matrix[i, i] = common + variances["session"][source] * scale
    return matrix


def combine(sources: pd.DataFrame, covariances: dict, weights: dict | None = None) -> pd.DataFrame:
    """Pace of each car, centred, and its error, by generalized least squares with a free constant per
    source. `weights` fixes those of the sources, but the error is still that of `covariances`."""
    sources = sources.dropna(how="all").dropna(axis=1, how="all")
    cars, names = list(sources.index), list(sources.columns)
    seen = sources.notna().to_numpy()
    row, column = np.nonzero(seen)
    X = np.zeros((len(row), len(cars) + len(names) - 1))
    X[np.arange(len(row)), row] = 1
    later = column > 0
    X[np.flatnonzero(later), len(cars) + column[later] - 1] = 1
    if not _reached(seen).all():
        raise ValueError("some sessions share no car, so their paces cannot be compared")
    real, precision = np.zeros((2, len(row), len(row)))
    for i, car in enumerate(cars):
        mine = np.ix_(row == i, row == i)
        block = covariances[car][np.ix_(seen[i], seen[i])]
        real[mine] = block
        # Without weights, those of the least error.
        fixed = None if weights is None else [weights[names[j]] for j in np.flatnonzero(seen[i])]
        precision[mine] = np.linalg.inv(block) if fixed is None else np.diag(fixed)
    solve = np.linalg.solve(X.T @ precision @ X, X.T @ precision)[: len(cars)]
    solve = solve - solve.mean(axis=0)
    error = np.sqrt(np.einsum("ij,jk,ik->i", solve, real, solve))
    return pd.DataFrame({"pace": solve @ sources.to_numpy()[row, column], "error": error}, cars)


def _reached(seen, column=0):
    """Columns that can be reached from one of them through the cars they share."""
    reached = np.arange(seen.shape[1]) == column
    for _ in range(seen.shape[1]):
        reached = reached | seen[seen[:, reached].any(axis=1)].any(axis=0)
    return reached


def linked(paces: pd.DataFrame) -> pd.DataFrame:
    """The cars and sessions that can be compared. If some sessions share no car with the others, the
    group with the most cars."""
    paces = paces.dropna(how="all").dropna(axis=1, how="all")
    seen = paces.notna().to_numpy()
    groups = [paces.loc[:, _reached(seen, j)].dropna(how="all") for j in range(seen.shape[1])]
    return max(groups, key=len, default=paces)


def shrunk_means(values: pd.DataFrame) -> pd.DataFrame:
    """Mean of each group, pulled towards 0 by random effects. `values`: columns `group` and `value`."""
    groups = values.groupby("group")["value"]
    mean, n = groups.mean(), groups.size()
    within = (values["value"] - groups.transform("mean")).pow(2).sum() / max((n - 1).sum(), 1)
    between = max((mean**2 - within / n).mean(), 0.0)
    if (n - 1).sum() == 0 or between == 0:
        between, kept = 0.0, n * 0.0
    else:
        kept = between / (between + within / n)
    raw_error = np.sqrt(within / n)
    columns = {"raw": mean, "raw_error": raw_error, "mean": mean * kept, "n": n}
    return pd.DataFrame(columns | {"error": raw_error * np.sqrt(kept), "kept": kept})


def practice_alone(w: Weekend, variances: dict, weights=None, cars=None) -> pd.DataFrame:
    paces = linked(w.practice if cars is None else w.practice.loc[cars])
    same = covariance(list(paces.dropna(axis=1, how="all")), variances)
    return combine(paces, dict.fromkeys(paces.index, same), weights)


def team_shifts(earlier: list[Weekend], variances: dict) -> pd.DataFrame:
    """Shift of each team: its mean pulled towards that of all, and `scale`, that of its variance."""
    rows = []
    for w in earlier:
        cars = w.practice.index.intersection(w.pace.index)
        if len(cars) < 2:
            continue
        found = practice_alone(w, variances, cars=cars)
        cars = found.index
        error = w.pace[cars] - w.pace[cars].mean() - found["pace"]
        team = w.teams[cars]
        rows.append(pd.DataFrame({"race": w.race, "team": team, "error": error, "sd": found["error"]}))
    rows = pd.concat(rows)
    by_race = rows.groupby(["team", "race"])["error"].mean().reset_index()
    teams = shrunk_means(by_race.rename(columns={"team": "group", "error": "value"}))
    z2 = ((rows["error"] - rows["team"].map(teams["mean"])) / rows["sd"]).pow(2).groupby(rows["team"])
    return teams.assign(scale=(TEAM_CARS + z2.sum()) / (TEAM_CARS + z2.size()), cars=z2.size())


# --- Predictions ---


def predict(weekends: list[Weekend], i: int, cars, errors=None) -> dict[str, pd.DataFrame]:
    """Pace of `cars` in race `i` with each method, and its error, from the earlier races. `errors`
    holds `source_errors` of each race, if already done: each one only looks at its earlier races."""
    w, earlier = weekends[i], weekends[:i]
    now = pace_now(earlier).loc[cars]
    errors = errors or [source_errors(weekends, j) for j in range(i)]
    variances = shift_variances(errors[:i])
    teams = team_shifts(earlier, variances).reindex(w.teams.unique())
    mean, scale = teams["mean"].fillna(0.0), teams["scale"].fillna(1.0)
    paces = w.practice.loc[cars].dropna(axis=1, how="all")
    both = pd.concat([now["gap_s"].rename(NOW), paces], axis=1)
    shifted = both.assign(**{s: both[s] + w.teams[cars].map(mean) for s in paces})
    names, variance = list(both), now["error"] ** 2
    same = {car: covariance(names, variances, variance[car]) for car in cars}
    own = {car: covariance(names, variances, variance[car], scale[w.teams[car]]) for car in cars}
    return {
        "a": combine(both[[NOW]], {car: np.array([[variance[car]]]) for car in cars}),
        "b": practice_alone(w, variances, cars=cars),
        "b20": practice_alone(w, variances, FIXED, cars),
        "c": combine(both, same),
        "d": combine(shifted, own),
    }


def comparable(weekends: list[Weekend], i: int) -> list[int]:
    """Cars of race `i` with a true pace that every method can predict."""
    w = weekends[i]
    known = pace_now(weekends[:i]).index.intersection(w.practice.index)
    known = known.intersection(w.pace.index)
    return sorted(linked(w.practice.loc[known]).index)


def test_paces(weekends: list[Weekend], first: int = 4, least: int = 8) -> pd.DataFrame:
    """One row per test race, car, and method: predicted and real pace, and the error expected."""
    rows = []
    errors = [source_errors(weekends, i) for i in range(len(weekends))]
    for i in range(first, len(weekends)):
        cars = comparable(weekends, i)
        if len(cars) < least:
            continue
        real = weekends[i].pace[cars] - weekends[i].pace[cars].mean()
        for method, found in predict(weekends, i, cars, errors).items():
            found = found.assign(real=real, race=weekends[i].race, method=method)
            rows.append(found.rename_axis("car").reset_index())
    rows = pd.concat(rows, ignore_index=True)
    rows["miss"] = (rows["pace"] - rows["real"]).abs()
    return rows.assign(inside=rows["miss"] <= Z90 * rows["error"])


test_paces.__test__ = False  # it is not a test of pytest


def centred_log(noise: pd.Series) -> pd.Series:
    return np.log(noise) - np.log(noise).mean()


def noise_table(weekends: list[Weekend], i: int, runs: bool) -> pd.DataFrame:
    """Values of the noise of each driver known before race `i`."""
    known = [centred_log(w.noise) for w in weekends[:i]]
    if runs:
        known += [centred_log(w.run_noise) for w in weekends[: i + 1] if len(w.run_noise) > 1]
    values = pd.concat(known)
    return pd.DataFrame({"group": values.index, "value": values.to_numpy()})


def test_noise(weekends: list[Weekend], first: int = 4) -> pd.DataFrame:
    """One row per test race, car, and method: `common`, `driver`, and `driver_runs`. `inside` is the
    share of the clean laps of the car within the 90% interval of a lap."""
    rows = []
    for i in range(first, len(weekends)):
        w = weekends[i]
        level = np.mean([np.log(x.noise).mean() for x in weekends[:i]])
        real = centred_log(w.noise)
        for method in ("common", "driver", "driver_runs"):
            guess = pd.Series(0.0, real.index)
            if method != "common":
                found = shrunk_means(noise_table(weekends, i, method == "driver_runs"))["mean"]
                guess = found.reindex(real.index).fillna(0.0)
                guess -= guess.mean()
            limit = Z90 * np.exp(level + w.residuals["car"].map(guess))
            inside = (w.residuals["residual"].abs() <= limit).groupby(w.residuals["car"])
            columns = {"miss": (guess - real).abs(), "inside": inside.sum(), "laps": inside.size()}
            columns = pd.DataFrame(columns).assign(race=w.race, method=method)
            rows.append(columns.rename_axis("car").reset_index())
    return pd.concat(rows, ignore_index=True)


test_noise.__test__ = False


# --- Summaries ---


def mean_and_error(values) -> tuple[float, float]:
    values = np.asarray(values, float)
    return float(values.mean()), float(values.std(ddof=1) / np.sqrt(len(values)))


def difference(rows: pd.DataFrame, one: str, other: str, column: str = "miss"):
    """`one` minus `other`: the value of each race, their mean, and its error."""
    by_race = rows.groupby(["race", "method"], sort=False)[column].mean().unstack()
    gap = by_race[one] - by_race[other]
    return gap, *mean_and_error(gap)


def practice_against_race(weekends: list[Weekend]) -> pd.DataFrame:
    """PR6: logarithm of the deviation in practice over that of the race, by race and measure."""
    rows = []
    for i, w in enumerate(weekends):
        errors = source_errors(weekends, i)
        for session in SESSIONS:
            if NOW in errors and session in errors:
                pair = errors[[session, NOW]].dropna()
                if len(pair) >= 5:
                    ratio = np.log(pair[session].std() / pair[NOW].std())
                    rows.append((w.race, session, ratio, pair[session].std(), pair[NOW].std()))
        cars = w.run_noise.index.intersection(w.noise.index)
        if len(cars) >= 5:
            lap = [np.sqrt((noise[cars] ** 2).mean()) for noise in (w.run_noise, w.noise)]
            rows.append((w.race, "lap", np.log(lap[0] / lap[1]), *lap))
    return pd.DataFrame(rows, columns=["race", "measure", "log_ratio", "practice", "race_value"])

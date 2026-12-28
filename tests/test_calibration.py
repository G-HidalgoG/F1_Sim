"""D4, C1, C2, and C4, on the design of the real races, and the calibration of the pit stops."""

from dataclasses import fields, replace

import numpy as np
import pandas as pd
import pytest
from numba import njit
from scipy import stats

from pitwall import calibration, car
from pitwall.core import simulate
from pitwall.io import files
from pitwall.rng import PACE as PACE_USE
from pitwall.rng import uniform
from pitwall.state import MEDIUM, Parameters, State

CIRCUITS = ("2026_hungaroring", "2026_spielberg", "2026_austin", "2026_catalunya")  # the calibrated ones
NAMES = dict(zip(CIRCUITS, ("Hungaroring", "Spielberg", "Austin", "Catalunya"), strict=True))  # in the seasons
RACES = [race for race in CIRCUITS if race in files.stored_races()]
SEED = 2026
REPETITIONS = 200
SCENARIOS = 10_000
NOISE = 0.35  # s
PERSISTENCE = 0.5
# Invented values, only to be recovered. By compound: soft, medium, and hard.
FUEL = 0.04
PACE = np.array([0.0, 0.5, 0.9])
WEAR = np.array([0.09, 0.05, 0.02])


@pytest.fixture(scope="module", params=RACES or [None])
def table(request):
    if request.param is None:
        pytest.skip("no stored races: run `python main.py data --circuit hungaroring`")
    return files.load_lap_table(request.param)


def generate(table):
    """The same cars, laps, and tyres, with known times without noise, and the true parameters."""
    cars = sorted(table.loc[table["clean"], "car"].unique())
    base = {number: 80 + 0.1 * i for i, number in enumerate(cars)}
    times = table["lap_time_s"].copy()
    known = table["car"].isin(cars) & table["compound"].notna()
    for row in table[known].itertuples():
        compound = calibration.COMPOUNDS.index(row.compound)
        times[row.Index] = car.lap_time(
            compound, row.tyre_age, row.lap, base[row.car], FUEL, PACE, WEAR
        )
    truth = {f"base_{number}": value for number, value in base.items()}
    truth |= {"fuel": FUEL, "pace_MEDIUM": PACE[1], "pace_HARD": PACE[2]}
    truth |= {f"wear_{c}": value for c, value in zip(calibration.COMPOUNDS, WEAR, strict=True)}
    return table.assign(lap_time_s=times), truth


def test_d4_without_noise_the_fit_is_exact(table):
    generated, truth = generate(table)
    fit = calibration.fit_pace(generated)
    assert set(fit.parameters.index) == set(truth)
    for name, value in truth.items():
        assert fit.parameters.loc[name, "value"] == pytest.approx(value, abs=1e-8), name
    assert fit.noise.max() < 1e-6


def fading_noise(rng, table):
    """Noise of each lap of the table, keeping PERSISTENCE of that of the previous lap."""
    fresh = rng.normal(0, NOISE, (table["car"].max() + 1, table["lap"].max() + 1))
    noise = np.zeros_like(fresh)
    for lap in range(1, noise.shape[1]):
        kept = PERSISTENCE * noise[:, lap - 1]
        noise[:, lap] = kept + np.sqrt(1 - PERSISTENCE**2) * fresh[:, lap]
    return noise[table["car"], table["lap"]]


def test_d4_with_noise_the_fit_recovers_the_parameters_within_its_error(table):
    """Many races with the same truth: the mean estimate is right, and so is the reported error.

    Margins are 4 standard errors: deviation / sqrt(n) for the mean, and sqrt(2 / (n - 1)) for the
    ratio of variances. The persistence and the deviation of the noise are not linear in the data,
    so they keep a small bias: 0.02 and 5%.
    """
    generated, truth = generate(table)
    rng = np.random.default_rng(SEED)
    fits = [
        calibration.fit_pace(
            generated.assign(lap_time_s=lambda t: t["lap_time_s"] + fading_noise(rng, t))
        )
        for _ in range(REPETITIONS)
    ]
    values = np.array([fit.parameters["value"] for fit in fits])
    reported = np.mean([fit.parameters["error"] ** 2 for fit in fits], axis=0)
    names = fits[0].parameters.index
    bias = values.mean(axis=0) - [truth[name] for name in names]
    actual = values.var(axis=0, ddof=1)
    assert (np.abs(bias) < 4 * np.sqrt(actual / REPETITIONS)).all()
    ratio = reported / actual
    assert (np.abs(ratio - 1) < 4 * np.sqrt(2 / (REPETITIONS - 1))).all(), ratio.round(2)

    persistence = np.array([fit.persistence for fit in fits])
    assert persistence.mean() == pytest.approx(PERSISTENCE, abs=0.02)
    reported = np.mean([fit.persistence_error for fit in fits])
    assert reported == pytest.approx(persistence.std(), rel=0.25)
    assert np.mean([fit.noise for fit in fits]) == pytest.approx(NOISE, rel=0.05)


def test_parameters_that_cannot_be_separated_are_rejected(table):
    """With a single tyre in the whole race, there is nothing to compare the compounds with."""
    with pytest.raises(ValueError, match="cannot separate"):
        calibration.fit_pace(table.assign(compound="HARD"))


@pytest.fixture(scope="module")
def left_out(table):
    """Car, stint, clean laps, and fits without that stint, with and without degradation.

    Only for cars with clean laps in another stint: without them, their base pace is not known.
    """
    stint = calibration.stint_number(table)
    clean = table[table["clean"]]
    parts = []
    for (number, one), laps in clean.groupby(["car", stint]):
        if stint[clean.index][clean["car"] == number].nunique() > 1:
            others = table[~((table["car"] == number) & (stint == one))]
            fits = [calibration.fit_pace(others, wear) for wear in (True, False)]
            parts.append((number, one, laps, *fits))
    return parts


def grouped_mean(values, group):
    """Mean and its error, when the values of a group are not independent."""
    sums = (values - values.mean()).groupby(group).sum()
    return values.mean(), np.sqrt(len(sums) / (len(sums) - 1) * (sums**2).sum()) / len(values)


def test_c1_wear_predicts_stints_left_out_of_the_fit(left_out):
    """The margin, set by the user: better than without degradation by more than the noise, taken
    as 2 errors of the difference, with the laps grouped by stint."""
    gains, stints = [], []
    for i, (_, _, laps, *fits) in enumerate(left_out):
        with_wear, without = (
            (laps["lap_time_s"] - calibration.expected_times(laps, fit.parameters["value"])).abs()
            for fit in fits
        )
        gains.append(without - with_wear)
        stints += [i] * len(laps)
    gain, error = grouped_mean(pd.concat(gains, ignore_index=True), stints)
    assert gain > 2 * error


@njit
def stint_totals(number, laps, in_stint, compounds, ages, drawn, noise, seed):
    """Total time of the marked laps, one per scenario. The noise runs from the first lap given.

    `drawn` has base, fuel, pace, and wear of each scenario, and `noise` persistence and deviation.
    """
    totals = np.zeros(len(drawn))
    for n in range(len(drawn)):
        base, fuel, pace, wear = drawn[n, 0], drawn[n, 1], drawn[n, 2:5], drawn[n, 5:8]
        r = 0.0
        for i in range(len(laps)):
            r = car.next_noise(r, uniform(seed, n, number, laps[i], PACE_USE), noise[0], noise[1])
            if in_stint[i]:
                totals[n] += car.lap_time(compounds[i], ages[i], laps[i], base, fuel, pace, wear, r)
    return totals


# Stints inside, and the minimum: known limit, accepted by the user (reports/car.md).
C2_FAILS = {
    "2026_hungaroring": "41 of 52 (78.8%, minimum 81.7%)",
    "2026_spielberg": "39 of 49 (79.6%, minimum 81.4%)",
    "2026_austin": "33 of 42 (78.6%, minimum 80.7%)",
}


def test_c2_totals_of_left_out_stints_fall_in_the_90_interval(table, left_out, request):
    """The margin was set by the user before seeing the result: 2 binomial errors around 90%."""
    if reason := C2_FAILS.get(table["race"].iloc[0]):
        request.applymarker(pytest.mark.xfail(strict=True, raises=AssertionError, reason=reason))
    inside = []
    for number, _, clean, fit, _ in left_out:
        race = table[(table["car"] == number) & table["compound"].notna()].sort_values("lap")
        drawn = calibration.draw_values(
            fit.parameters["value"], fit.covariance, SEED, np.arange(SCENARIOS)
        )
        drawn = pd.DataFrame(drawn, columns=fit.parameters.index).assign(pace_SOFT=0.0)
        columns = [f"{kind}_{name}" for kind in ("pace", "wear") for name in calibration.COMPOUNDS]
        totals = stint_totals(
            number,
            race["lap"].to_numpy(),
            race.index.isin(clean.index),
            race["compound"].map(calibration.COMPOUNDS.index).to_numpy(),
            race["tyre_age"].to_numpy(int),
            np.ascontiguousarray(drawn[[f"base_{number}", "fuel", *columns]]),
            np.array([fit.persistence, fit.noise[number]]),
            SEED,
        )
        low, high = np.quantile(totals, [0.05, 0.95])
        inside.append(low <= clean["lap_time_s"].sum() <= high)
    margin = 2 * np.sqrt(0.9 * 0.1 / len(inside))
    assert abs(np.mean(inside) - 0.9) <= margin, f"{sum(inside)} of {len(inside)}"


def test_compound_comparison_by_hand(table):
    generated, _ = generate(table)
    fit = calibration.fit_pace(generated)
    compared = calibration.compare_compounds(fit, table, [10]).set_index(["compound", "against"])
    # 10 laps of difference when new, and ages 0 to 9 add up to 45.
    by_hand = 10 * (PACE[2] - PACE[1]) + 45 * (WEAR[2] - WEAR[1])
    assert compared.loc[("HARD", "MEDIUM"), "difference_s"] == pytest.approx(by_hand, abs=1e-6)
    long = calibration.compare_compounds(fit, table, [1, 100])
    assert list(long["beyond"]) == [False] * 3 + [True] * 3


@pytest.fixture(scope="module")
def raw(table):
    return files.load_raw(table["race"].iloc[0])


def test_pit_losses_recover_a_known_loss(table, raw):
    generated, _ = generate(table)
    fit = calibration.fit_pace(generated)
    generated["lap_time_s"] += 20.0 * generated["pit_exit"]
    # Every lap from a VSC on is slower, for all the cars: it is not part of the stop.
    generated["lap_time_s"] += 5.0 * (generated["track_status"] == "vsc")
    tables = (generated, raw["pit_stops"], raw["race_control"], fit)
    stops = calibration.pit_losses(*tables)
    served = {"2026_hungaroring": 1, "2026_spielberg": 1, "2026_austin": 2}  # penalties
    assert stops["free"].sum() > 5 and stops["penalty"].sum() == served.get(table["race"].iloc[0], 0)
    known = stops["car"].isin(table.loc[table["clean"], "car"])  # the others have no expected time
    np.testing.assert_allclose(stops.loc[stops["green"] & known, "loss_s"], 20, atol=1e-6)
    vsc = calibration.neutralized_losses(*tables, calibration.VSC)
    assert len(vsc) >= 1
    assert vsc["loss_s"].median() == pytest.approx(20, abs=5)


def test_a_stop_longer_than_a_green_lap_is_a_repair(table, raw):
    """Just under a normal green lap in the pit lane is still a stop. Just over, it is left out of the
    green loss and the delay, and the other stops do not change."""
    fit = calibration.fit_pace(table)
    green_lap = table.loc[table["clean"], "lap_time_s"].median()
    stops = calibration.pit_losses(table, raw["pit_stops"], raw["race_control"], fit)
    car, lap = stops.loc[stops["free"], ["car", "lap"]].iloc[0]
    for lane, repair in ((green_lap - 0.1, False), (green_lap + 0.1, True)):
        pits = raw["pit_stops"].copy()
        this = (pits["driver_number"] == car) & (pits["lap_number"] == lap)
        pits.loc[this, "lane_duration"] = lane
        found = calibration.pit_losses(table, pits, raw["race_control"], fit)
        same = (found["car"] == car) & (found["lap"] == lap)
        changed = found[same].iloc[0]
        assert changed["repair"] == repair
        assert changed["counts"] == changed["green"] == changed["free"] == (not repair)
        pd.testing.assert_frame_equal(found[~same], stops[~same])


def test_a_repair_under_a_vsc_does_not_measure_its_loss(table, raw):
    """The green lap is made shorter than the stops, so all of them are repairs, and none is left."""
    fit = calibration.fit_pace(table)
    pits, control = raw["pit_stops"], raw["race_control"]
    assert len(calibration.neutralized_losses(table, pits, control, fit, calibration.VSC))
    short = table.copy()
    short.loc[short["clean"], "lap_time_s"] = 1.0
    assert calibration.neutralized_losses(short, pits, control, fit, calibration.VSC).empty


def test_the_only_repair_in_the_stored_races_is_that_of_catalunya():
    """13 minutes of car 23. The files of the other circuits do not depend on this rule."""
    found = []
    for race in files.stored_races():
        table, raw = files.load_lap_table(race), files.load_raw(race)
        repair = calibration._is_repair(raw["pit_stops"], table)
        found += [(race, car) for car in raw["pit_stops"].loc[repair, "driver_number"]]
    assert found == ([("2026_catalunya", 23)] if "2026_catalunya" in files.stored_races() else [])


def test_delay_fit_recovers_known_parameters():
    """20,000 stops: the errors are near 0.01, and the margin of 0.05 is well above them."""
    uniforms = np.random.default_rng(SEED).uniform(size=20_000)
    lane_s = np.round(23 + np.array([car.pit_delay(u, 0.8, 0.4) for u in uniforms]), 1)
    found = calibration.fit_delay(lane_s)
    assert found["median"] == pytest.approx(0.8, abs=0.05)
    assert found["spread"] == pytest.approx(0.4, abs=0.05)


def test_c4_simulated_delays_have_the_quantiles_of_the_real_ones(table, raw):
    """Each real quantile is within the 99% of the simulated samples with as many stops.

    With 99% and 5 quantiles, a correct model would fail about once in 20 or more. Both samples are
    centred on their own mean, as the delay has zero mean.
    """
    fit = calibration.fit_pace(table)
    stops = calibration.pit_losses(table, raw["pit_stops"], raw["race_control"], fit)
    real = stops.loc[stops["counts"], "lane_s"].to_numpy()
    median, spread = calibration.fit_delay(real)
    uniforms = np.random.default_rng(SEED).uniform(size=(2000, len(real)))
    simulated = np.array([[car.pit_delay(u, median, spread) for u in row] for row in uniforms])
    simulated -= simulated.mean(axis=1, keepdims=True)
    levels = [0.1, 0.25, 0.5, 0.75, 0.9]
    low, high = np.quantile(np.quantile(simulated, levels, axis=1), [0.005, 0.995], axis=1)
    quantiles = np.quantile(real - real.mean(), levels)
    assert ((low <= quantiles) & (quantiles <= high)).all(), (low, quantiles, high)


def test_drawn_parameters_keep_errors_and_correlations():
    """Margin: 4 standard errors, 1 / sqrt(n) for unit deviations and correlations."""
    n = 20_000
    errors, correlation = np.array([0.3, 0.02]), 0.6
    covariance = np.outer(errors, errors) * np.array([[1, correlation], [correlation, 1]])
    drawn = calibration.draw_values([80.0, 0.05], covariance, SEED, np.arange(n))
    scaled = (drawn - [80.0, 0.05]) / errors
    margin = 4 / np.sqrt(n)
    assert (np.abs(scaled.mean(axis=0)) < margin).all()
    assert (np.abs(scaled.std(axis=0) - 1) < margin).all()
    assert abs(np.corrcoef(scaled.T)[0, 1] - correlation) < margin
    again = calibration.draw_values([80.0, 0.05], covariance, SEED, [7])
    np.testing.assert_array_equal(again[0], drawn[7])


def test_every_parameter_in_configs_has_unit_and_origin():
    for race in CIRCUITS:
        config = files.load_config(race)
        blocks = [value for name, value in config["lap_time"].items() if name != "correlations"]
        blocks += [*config["pit_stop"].values(), *config["traffic"].values()]
        blocks += [value for k, value in config["overtaking"].items() if k != "correlations"]
        blocks += [*config["neutralized_laps"].values(), config["neutralizations"]]
        for block in [*blocks, config["retirement"]]:
            assert block["unit"] and block["origin"] in ("data", "paper", "assumption")


def leaves(content, path=()):
    """Every value of nested dictionaries and lists, by its path."""
    if not isinstance(content, dict | list):
        return {path: content}
    items = content.items() if isinstance(content, dict) else enumerate(content)
    return {k: v for key, inner in items for k, v in leaves(inner, (*path, key)).items()}


@pytest.fixture(scope="module")
def common():
    """What the files of every circuit share, from the other races and seasons."""
    races = files.load_config(CIRCUITS[0])["reference_races"]
    of_vsc = files.load_config("2026_austin")["pit_stop"]["typical_loss"]["vsc"]["from_races"]
    if not {*races, *of_vsc} <= set(files.stored_races()) or not files.has_history():
        pytest.skip("races or seasons missing: run `python main.py data` for each one")
    reference, vsc = (
        {race: (files.load_lap_table(race), files.load_raw(race)) for race in some}
        for some in (races, of_vsc)
    )
    effect = calibration.safety_car_effect(reference)
    effect["vsc_loss"] = calibration.loss_ratios(vsc, calibration.VSC)
    return effect, calibration.season_laps(files.load_history())


def test_configs_are_the_current_fit(table, raw, common):
    """The whole file: it is not edited by hand, nor left behind when the fit changes. The margin
    is one unit of the last stored digit, which another machine may round differently."""
    race = table["race"].iloc[0]
    stored = leaves(files.load_config(race))
    assert NAMES[race] in set(common[1]["circuit"])
    fresh = leaves(calibration.calibrate(race, NAMES[race], table, raw, *common)[0])
    assert stored.keys() == fresh.keys()
    for path, value in fresh.items():
        if isinstance(value, float):
            digits = 3 if "correlations" in path else 4 if "delay" in path else 5
            value = pytest.approx(value, abs=1.1 * 10**-digits)
        assert stored[path] == value, path


def test_a_circuit_with_few_stops_under_a_vsc_takes_the_ratio_of_the_others():
    """With 5 stops, its own loss, untouched. With 4 or none, its green loss times the mean ratio of the
    races, each one counting the same, with the errors of both. By hand: ratios 0.4, 0.5, and 0.6."""
    ratios = pd.DataFrame({"ratio": [0.4, 0.5, 0.6], "data": [3, 9, 4]}, ["a", "b", "c"])
    green, own = {"value": 20.0, "error": 0.8, "stops": 9}, {"value": 15.0, "error": 1.0}
    enough = own | {"stops": 5}
    assert calibration._vsc_loss({"green": green, "vsc": enough}, ratios) == enough
    for stops in (4, 0):
        vsc = own | {"stops": stops} if stops else {"value": np.nan, "error": np.nan, "stops": 0}
        found = calibration._vsc_loss({"green": green, "vsc": vsc}, ratios)
        assert found["value"] == pytest.approx(10.0)
        assert found["error"] == pytest.approx(np.hypot(20 * 0.1 / np.sqrt(3), 0.8 * 0.5), abs=1e-4)
        assert found["ratio_to_green"] == {"value": 0.5, "error": 0.05774, "races": 3, "data": 16}
        assert found["from_races"] == ["a", "b", "c"] and found["own_stops"] == stops
        assert found["own_stops_needed"] == {"value": 5, "origin": "assumption"}


def test_the_files_take_the_vsc_loss_from_the_right_place():
    for race, stops in zip(CIRCUITS, (5, 5, 1, 2), strict=True):
        vsc = files.load_config(race)["pit_stop"]["typical_loss"]["vsc"]
        assert vsc.get("stops", vsc.get("own_stops")) == stops
        assert ("ratio_to_green" in vsc) == (stops < calibration.MIN_VSC_STOPS)


def test_the_ratio_of_a_race_needs_stops_of_both_kinds(table, raw):
    """In a race where a stop costs 20 s on green and 8 s less under a VSC. The other cars slow down
    with it, so the loss under a VSC is only known within some seconds."""
    generated, _ = generate(table)
    in_vsc = generated["track_status"] == "vsc"
    generated["lap_time_s"] += 20.0 * generated["pit_exit"] - 8.0 * (generated["pit_exit"] & in_vsc)
    reference = {"race": (generated, raw)}
    tables = (generated, raw["pit_stops"], raw["race_control"], calibration.fit_pace(generated))
    slow = calibration.neutralized_losses(*tables, calibration.VSC)
    found = calibration.loss_ratios(reference, calibration.VSC)
    if len(slow) < calibration.MIN_STOPS:
        assert found.empty
        return
    assert found.loc["race", "data"] == len(slow)
    assert found.loc["race", "ratio"] == pytest.approx(slow["loss_s"].median() / 20, abs=1e-6)
    assert found.loc["race", "ratio"] == pytest.approx(0.6, abs=0.2)


def without_errors(content):
    """The same file with every error at zero, so that nothing varies between scenarios."""
    if not isinstance(content, dict):
        return content
    return {k: 0.0 if k == "error" else without_errors(v) for k, v in content.items()}


def values_only(rates):
    """The value of each rate instead of its entry, also in those split by case."""
    return {
        name: rate["value"] if "value" in rate else values_only(rate)
        for name, rate in rates.items()
        if isinstance(rate, dict)
    }


@pytest.mark.parametrize("race", CIRCUITS)
def test_every_field_of_the_core_is_its_entry_in_the_config(race):
    config = files.load_config(race)
    lap, stop = config["lap_time"], config["pit_stop"]
    cars = list(lap["base"]["cars"])
    pace, wear, loss = lap["compound_pace"], lap["wear"], stop["typical_loss"]
    overtaking, neutral, rates = (
        config[name] for name in ("overtaking", "neutralized_laps", "neutralizations")
    )
    green_lap = neutral["green_lap"]["value"]
    # Compounds and track statuses in the order of the state.
    expected = {
        "laps": 20,
        "base": [lap["base"]["cars"][number]["value"] for number in cars],
        "fuel": lap["fuel"]["value"],
        "compound_pace": [0.0, pace["MEDIUM"]["value"], pace["HARD"]["value"]],
        "wear": [wear["SOFT"]["value"], wear["MEDIUM"]["value"], wear["HARD"]["value"]],
        "noise_persistence": lap["noise_persistence"]["value"],
        "noise_deviation": [lap["noise"]["cars"][number]["value"] for number in cars],
        "typical_loss": [loss[name]["value"] for name in ("green", "vsc", "safety_car")],
        "delay_median": stop["delay"]["median"]["value"],
        "delay_spread": stop["delay"]["spread"]["value"],
        "oldest_tyre": [lap["oldest_tyre"][name] for name in ("SOFT", "MEDIUM", "HARD")],
        "traffic_loss": config["traffic"]["loss"]["value"],
        "traffic_reach": config["traffic"]["reach"]["value"],
        "separation": overtaking["separation"]["value"],
        "overtake_midpoint": overtaking["midpoint"]["value"],
        "overtake_spread": overtaking["spread"]["value"],
        "status_changes": calibration.status_changes(values_only(rates)),
        "neutral_lap": [green_lap]
        + [green_lap * neutral["ratio"][name]["value"] for name in ("vsc", "safety_car")],
        "safety_car_gap": neutral["safety_car_gap"]["value"],
        "safety_car_kept": neutral["safety_car_kept"]["value"],
        "retirement": config["retirement"]["value"],
    }
    assert set(expected) == {field.name for field in fields(Parameters)}
    found = calibration.race_parameters(without_errors(config), 20, SEED, np.arange(3))
    for name, value in expected.items():
        value = np.broadcast_to(value, np.shape(getattr(found, name)))
        np.testing.assert_allclose(getattr(found, name), value, rtol=1e-12, err_msg=name)


@pytest.mark.parametrize("race", CIRCUITS)
def test_parameters_vary_with_the_errors_and_correlations_of_the_config(race):
    """Margin: 4 standard errors, 1 / sqrt(2 n) for a deviation and 1 / sqrt(n) for a correlation."""
    n = 4000
    config = files.load_config(race)
    lap, loss = config["lap_time"], config["pit_stop"]["typical_loss"]
    p = calibration.race_parameters(config, 20, SEED, np.arange(n))
    drawn = np.hstack([p.base, p.fuel, p.compound_pace[:, 1:], p.wear, p.typical_loss])
    drawn = np.column_stack([drawn, p.neutral_lap[:, 1:], p.overtake_midpoint])
    drawn = np.column_stack([drawn, np.log(p.overtake_spread)])
    entries = [*lap["base"]["cars"].values(), lap["fuel"]]
    entries += [lap["compound_pace"][name] for name in ("MEDIUM", "HARD")]
    entries += [lap["wear"][name] for name in ("SOFT", "MEDIUM", "HARD")]
    entries += [loss["green"], loss["vsc"], loss["safety_car"]]
    errors = np.array([entry["error"] for entry in entries])
    neutral, overtaking = config["neutralized_laps"], config["overtaking"]
    ratios = [neutral["ratio"][name]["error"] for name in ("vsc", "safety_car")]
    spread = overtaking["spread"]
    errors = np.append(errors, neutral["green_lap"]["value"] * np.array(ratios))
    errors = np.append(errors, [overtaking["midpoint"]["error"], spread["error"] / spread["value"]])
    assert (np.abs(drawn.std(axis=0) / errors - 1) < 4 / np.sqrt(2 * n)).all()
    correlation = np.eye(len(errors))
    for i, row in enumerate(lap["correlations"]["lower_triangle"]):
        correlation[i, : i + 1] = correlation[: i + 1, i] = row
    of_encounters = overtaking["correlations"]["lower_triangle"]
    correlation[-1, -2] = correlation[-2, -1] = of_encounters[2][1]
    assert (np.abs(np.corrcoef(drawn.T) - correlation) < 4 / np.sqrt(n)).all()

    # The traffic loss is never negative, so its lower tail is cut: only its median and its upper
    # deviation are those of the file (the error of a quantile is below 1.6 / sqrt(n) deviations),
    # and its correlation is a bit weaker.
    traffic = config["traffic"]["loss"]
    middle, upper = np.quantile(p.traffic_loss, stats.norm.cdf([0, 1]))
    margin = 4 * 1.6 / np.sqrt(n)
    assert abs(middle - traffic["value"]) < margin * traffic["error"]
    assert abs((upper - traffic["value"]) / traffic["error"] - 1) < margin
    found = np.corrcoef(p.traffic_loss, p.overtake_midpoint)[0, 1]
    assert found == pytest.approx(of_encounters[1][0], abs=0.1)
    # Limits of what cannot take any value.
    assert (p.traffic_loss >= 0).all()
    for fraction in (p.safety_car_kept, p.retirement, p.status_changes):
        assert ((fraction >= 0) & (fraction <= 1)).all()
    np.testing.assert_allclose(p.status_changes.sum(axis=-1), 1)


def test_multipliers_of_the_circuit_scale_only_the_starts_from_green():
    """Drawn once per scenario and never negative. The other parameters keep their draws."""
    config, n = files.load_config(CIRCUITS[0]), 4000
    config["neutralizations"].pop("circuit_multiplier", None)
    plain = calibration.race_parameters(config, 20, SEED, np.arange(n))
    several = {"vsc": {"value": 2.0, "error": 0.0}, "safety_car": {"value": 1.5, "error": 0.6}}
    config["neutralizations"]["circuit_multiplier"] = several
    scaled = calibration.race_parameters(config, 20, SEED, np.arange(n))
    before, after = plain.status_changes, scaled.status_changes
    for field in fields(Parameters):
        if field.name != "status_changes":
            old, new = getattr(plain, field.name), getattr(scaled, field.name)
            np.testing.assert_allclose(new, old, rtol=1e-9, atol=1e-12, err_msg=field.name)
    np.testing.assert_allclose(after[:, 1:], before[:, 1:], atol=1e-12)
    np.testing.assert_allclose(after[:, 0, 1:, 1], 2 * before[:, 0, 1:, 1], atol=1e-12)
    usable = before[:, 0, 4, 2] > 1e-4  # some common rates are drawn as 0
    times = after[usable, 0, 4, 2] / before[usable, 0, 4, 2]
    first = before[usable, 0, 1, 2]
    np.testing.assert_allclose(after[usable, 0, 1, 2], times * first, atol=1e-9)
    assert (times >= 0).all()
    # Margin: 4 standard errors. The cut at 0 is 2.5 deviations away and moves the mean by 0.001.
    assert abs(times.mean() - 1.5) < 4 * 0.6 / np.sqrt(usable.sum())
    assert abs(times.std() / 0.6 - 1) < 4 / np.sqrt(2 * usable.sum()) + 0.01


@pytest.mark.parametrize("race", CIRCUITS)
def test_core_runs_with_the_parameters_of_a_circuit(race):
    """E1 and E3 with the calibrated values, drawn once per scenario."""
    config = files.load_config(race)
    cars = len(config["lap_time"]["base"]["cars"])

    def run(scenarios, **changes):
        shape = (1, cars)
        start = State(
            H=0.2 * np.arange(cars)[None],
            c=np.full(shape, MEDIUM, dtype=np.int8),
            e=np.zeros(shape, dtype=np.int16),
            u=np.zeros(shape, dtype=np.int8),
            alive=np.ones(shape, dtype=np.int8),
            z=np.zeros(1, dtype=np.int8),
            z_age=np.zeros(1, dtype=np.int16),
            t=1,
        )

        def policy(state):
            return np.full(state.H.shape, 3 if state.t == 10 else 0)

        parameters = calibration.race_parameters(config, 20, SEED, scenarios)
        parameters = replace(parameters, **changes)
        return simulate(start, policy, parameters, SEED, scenarios)

    result = run(np.arange(6))
    assert np.isfinite(result.H).all() and len(np.unique(result.H[:, 0])) == 6
    np.testing.assert_array_equal(run(np.arange(6)).H, result.H)
    np.testing.assert_array_equal(run([4, 1]).H, result.H[[4, 1]])
    # Mean lap of the first car against the values of the file, well beyond their error, in a race on
    # a green track and without retirements.
    result = run(np.arange(6), status_changes=None, retirement=0.0)
    entry = config["lap_time"]["base"]["cars"]
    assert result.H[:, 0].mean() / 20 == pytest.approx(next(iter(entry.values()))["value"], abs=3)

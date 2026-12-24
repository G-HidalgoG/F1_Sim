"""Entry point. `data` downloads a race once, stores it, and builds its lap table, or downloads the
results and neutralizations of several seasons. `calibrate` fits the parameters of a circuit on them
and writes them in `configs/`. `race` simulates full races of a calibrated circuit."""

import argparse

import pandas as pd

from pitwall import calibration, monte_carlo
from pitwall.io import files, jolpica_source, openf1_source

YEAR = 2026
# Name of each circuit in OpenF1 and in Jolpica.
CIRCUITS = {
    "baku": ("Baku", "baku"),
    "hungaroring": ("Hungaroring", "hungaroring"),
    "las_vegas": ("Las Vegas", "vegas"),
    "madring": ("Madring", "madring"),
    "miami": ("Miami", "miami"),
    "shanghai": ("Shanghai", "shanghai"),
    "silverstone": ("Silverstone", "silverstone"),
    "spa": ("Spa-Francorchamps", "spa"),
    "spielberg": ("Spielberg", "red_bull_ring"),
    "suzuka": ("Suzuka", "suzuka"),
}

SEASONS = (2023, 2024, 2025, 2026)  # the first one is the first of OpenF1

# What a neutralization does is measured in the dry races of 2026 that had a safety car and no red
# flag, and in the calibrated ones, which had virtual safety cars.
SAFETY_CAR_RACES = ("baku", "las_vegas", "miami", "shanghai", "silverstone", "spa", "suzuka")

# Madring is out: the pattern of its hard tyres is not explained.
CALIBRATED = ("hungaroring", "spielberg")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    data = commands.add_parser("data", help="download a race and build its lap table")
    what = data.add_mutually_exclusive_group(required=True)
    what.add_argument("--circuit", choices=sorted(CIRCUITS))
    what.add_argument("--seasons", action="store_true", help="neutralizations and retirements")
    data.add_argument("--refresh", action="store_true", help="download it again")
    calibrate = commands.add_parser("calibrate", help="fit the parameters of a circuit")
    calibrate.add_argument("--circuit", choices=CALIBRATED, required=True)
    race = commands.add_parser("race", help="simulate full races from the grid of 2026")
    race.add_argument("--circuit", choices=CALIBRATED, required=True)
    race.add_argument("-N", type=int, default=10_000, help="number of races")
    race.add_argument("--seed", type=int, default=0)
    how = race.add_mutually_exclusive_group()
    how.add_argument("--scenario", type=int, help="show every lap of this one of the N races")
    how.add_argument(
        "--validate",
        action="store_true",
        help="compare with the real result, with the pace of the cars in the other races",
    )
    how.add_argument(
        "--stops",
        action="store_true",
        help="compare the stops with the real ones, and measure what it costs to know a "
        "neutralization one lap late",
    )
    args = parser.parse_args()
    if args.command == "race" and args.N < 1:
        parser.error("-N must be at least 1")
    if args.command == "race" and min(args.seed, args.scenario or 0) < 0:
        parser.error("--seed and --scenario cannot be negative")
    if args.command == "data" and args.seasons:
        run_seasons(args.refresh)
    elif args.command == "data":
        run_data(args.circuit, args.refresh)
    elif args.command == "calibrate":
        run_calibrate(args.circuit)
    elif args.validate:
        run_validation(args.circuit, args.seed, args.N)
    elif args.stops:
        run_stops(args.circuit, args.seed, args.N)
    else:
        run_race(args.circuit, args.seed, args.N, args.scenario)


def run_data(circuit, refresh):
    race = f"{YEAR}_{circuit}"
    if refresh or not files.has_raw(race):
        files.save_raw(race, download(*CIRCUITS[circuit]))
    raw = files.load_raw(race)
    table = calibration.build_lap_table(race, raw)
    files.save_lap_table(race, table)

    print(f"{race}: {len(table)} laps, {table['clean'].sum()} clean")
    print("\nLaps by track status:", table["track_status"].value_counts().to_dict())
    doubtful = table[table["tyre_doubtful"]].groupby("car")["lap"].agg(["min", "max", "size"])
    print("\nLaps with doubtful or missing tyres, per car:", doubtful.to_string(), sep="\n")
    times = calibration.check_official_times(table, raw["results"], raw["race_control"])
    print("\nD1, sum of laps against the official time:", times.to_string(index=False), sep="\n")
    order = calibration.check_positions(table, raw["jolpica_laps"], raw["results"])
    print("\nD2, laps with a different position:", len(order))
    if len(order):
        print(order.to_string(index=False))


def run_seasons(refresh):
    if refresh or not files.has_history():
        sources = {
            "sessions": openf1_source.load_season_sessions,
            "neutralizations": openf1_source.load_season_neutralizations,
            "results": jolpica_source.load_season_results,
        }
        files.save_history(
            {name: pd.concat([load(year) for year in SEASONS]) for name, load in sources.items()}
        )
    laps = calibration.season_laps(files.load_history())
    started = laps[laps["status"] != laps["before"]]
    print("Dry races without a red flag, per season:")
    print(laps.groupby("year")["race"].nunique().to_string())
    print("\nNeutralizations that cover the start of a lap (1 virtual, 2 safety car):")
    print(started[started["status"] > 0].groupby(["year", "status"]).size().to_string())
    print("\nRetirements:", laps.groupby("year")["retired"].sum().to_string(), sep="\n")
    for kind, found in calibration.circuit_rates(laps).items():
        verdict = "multipliers per circuit" if found["adopted"] else "common rate"
        print(f"\nRate of {kind} per circuit: spread {found['spread']:.3f}, {verdict}")
        gains = found["gains"]
        print(f"Gain in left-out seasons: {gains.sum():.3f}", gains.round(3).to_dict())
        print(found["table"].round(3).to_string())


def load_reference():
    """Lap table and raw tables of the races that tell what a neutralization does."""
    races = [f"{YEAR}_{circuit}" for circuit in (*SAFETY_CAR_RACES, *CALIBRATED)]
    return {race: (files.load_lap_table(race), files.load_raw(race)) for race in races}


def run_calibrate(circuit):
    race = f"{YEAR}_{circuit}"
    raw, table = files.load_raw(race), files.load_lap_table(race)
    parameters, fit, stops, vsc = calibration.calibrate(
        race,
        CIRCUITS[circuit][0],
        table,
        raw,
        calibration.safety_car_effect(load_reference()),
        calibration.season_laps(files.load_history()),
    )
    files.save_config(race, parameters)

    print(f"{race}: written in configs/\n", fit.parameters.round(4).to_string(), sep="\n")
    compounds = calibration.compare_compounds(fit, table, (10, 20, 30))
    print("\nTotal time of a stint against another compound:", compounds.round(2).to_string(), sep="\n")
    print("\nStops with a green track:", stops[stops["green"]].round(2).to_string(), sep="\n")
    print("\nStops under a VSC:", vsc.round(2).to_string(), sep="\n")
    print("\nDelay:", parameters["pit_stop"]["delay"])
    print(f"Noise kept per lap: {fit.persistence:.3f} +- {fit.persistence_error:.3f}")


def load_grid(circuit):
    """Rows of the race of this year in the results of the seasons, and those of all the others."""
    results = files.load_history()["results"]
    mine = results["date"].str.startswith(str(YEAR)) & (results["circuit_id"] == CIRCUITS[circuit][1])
    return results[mine], results[~mine]


def load_first_laps(without=None):
    """First lap of each stored race, for `calibration.fit_start`, except that of a circuit."""
    first_laps = {}
    for circuit in CIRCUITS:
        race = f"{YEAR}_{circuit}"
        if circuit == without or race not in files.stored_races():
            continue
        table = files.load_lap_table(race)
        times = table[table["lap"] == 1].set_index("car")["H"]
        places = calibration.starting_places(load_grid(circuit)[0])
        cars = pd.DataFrame({"place": places, "H": times})
        first_laps[race] = (cars, table.loc[table["clean"], "lap_time_s"].median())
    return first_laps


def load_race(circuit):
    """Race of a calibrated circuit, from its real grid, and the cars that are left out."""
    config = files.load_config(f"{YEAR}_{circuit}")
    result, _ = load_grid(circuit)
    places = calibration.starting_places(result)
    cars = list(config["lap_time"]["base"]["cars"])
    start = calibration.fit_start(load_first_laps())
    places, laps = places.loc[cars].rank(), int(result["laps"].max())
    race = monte_carlo.Race(config, laps, places, start, load_tyres(circuit))
    return race, sorted(set(result["driver_number"]) - set(cars))


def load_tyres(circuit):
    return monte_carlo.starting_tyres(files.load_raw(f"{YEAR}_{circuit}")["stints"])


def run_race(circuit, seed, n, scenario):
    race, left_out = load_race(circuit)
    cars = list(race.config["lap_time"]["base"]["cars"])
    print(f"{YEAR}_{circuit}: {race.laps} laps, {len(cars)} cars, seed {seed}")
    if left_out:
        print("Without clean laps to know their pace, so they do not race:", *left_out)
    if scenario is not None:
        print(monte_carlo.one_race(race, seed, scenario).round(3).to_string(index=False))
        return
    counts = monte_carlo.count_races(race, seed, n)
    table = monte_carlo.summary(counts, cars).sort_values("position")
    print(f"\n{n} races. Means with their standard error, probabilities with their 95% interval:")
    print(table.round(3).to_string())
    positions = pd.DataFrame(counts.position / n, cars, range(1, len(cars) + 1))
    low, high = monte_carlo.proportion_interval(counts.position, n)
    print(f"\nProbability of each position, with a 95% interval of +-{(high - low).max() / 2:.3f} at most:")
    print(positions.loc[table.index].round(3).to_string())
    laps = pd.Series(counts.stop_lap.sum(axis=0) / (n * len(cars)), name="stops per car")
    print("\nStops per car on each lap:", laps[laps > 0].round(3).to_dict())


def run_stops(circuit, seed, n):
    race, _ = load_race(circuit)
    name = f"{YEAR}_{circuit}"
    real, simulated = monte_carlo.compare_stops(
        race, files.load_lap_table(name), files.load_raw(name), seed
    )
    print(f"{name}: stops of the real race, and of simulated ones from its gaps after lap 1")
    print("together: pairs that started on the same compound and made their first stop on the same lap")
    print("neutralized: stops under a safety car or a VSC\n\nreal:", pd.Series(real).round(3).to_dict())
    for option, races in simulated.items():
        found = races.describe(percentiles=[0.025, 0.975]).loc[["count", "mean", "std", "2.5%", "97.5%"]]
        print(f"\nwith {option}:", found.round(3).to_string(), sep="\n")
    print(f"\nCost of knowing the track status one lap late, {n} races:")
    print(monte_carlo.cost_of_the_delay(race, seed, n).round(4).to_string())


def run_validation(circuit, seed, n):
    race_name = f"{YEAR}_{circuit}"
    config = files.load_config(race_name)
    result, others = load_grid(circuit)
    places = calibration.starting_places(result)
    tables = {race: files.load_lap_table(race) for race in files.stored_races() if race != race_name}
    pace = calibration.pace_in_races(tables)
    missing = sorted(set(places.index) - set(pace.index))
    if missing:
        raise ValueError(f"no pace in the other races for cars {missing}")
    config = calibration.with_other_pace(config, pace.loc[places.index])
    start = calibration.fit_start(load_first_laps(without=circuit))
    race = monte_carlo.Race(config, int(result["laps"].max()), places, start, load_tyres(circuit))
    final = result.set_index("driver_number")["position"]
    by_car, scores = monte_carlo.validate(race, final, others, seed, n)
    print(f"{race_name}: pace of the cars from {len(tables)} other races, {n} simulated races")
    print(pace.loc[places.index].round(3).to_string())
    print(f"\nFirst lap, from {start['races']} other races: deviation of {start['deviation']:.2f} ")
    print(f"places +- {start['error']:.2f}")
    print("\nReal position, 90% interval of the simulated ones, and scores (lower is better):")
    print(by_car.sort_values("real").round(3).to_string())
    inside = by_car["real"].between(by_car["low"], by_car["high"])
    print(f"\nInside the interval: {inside.sum()} of {len(inside)}")
    print("\nMean score against each reference:", scores.round(3).to_string(), sep="\n")


def download(openf1_name, jolpica_name):
    session = openf1_source.find_race(YEAR, openf1_name)
    race_round = jolpica_source.find_round(YEAR, jolpica_name)
    return {
        "laps": openf1_source.load_laps(session),
        "stints": openf1_source.load_stints(session),
        "gaps": openf1_source.load_gaps(session),
        "pit_stops": openf1_source.load_pit_stops(session),
        "race_control": openf1_source.load_race_control(session),
        "results": jolpica_source.load_results(YEAR, race_round),
        "jolpica_laps": jolpica_source.load_lap_times(YEAR, race_round),
    }


if __name__ == "__main__":
    main()

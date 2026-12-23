"""Entry point. `data` downloads a race once, stores it, and builds its lap table. `calibrate`
fits the parameters of a single car on it and writes them in `configs/`."""

import argparse

from pitwall import calibration
from pitwall.io import files, jolpica_source, openf1_source

YEAR = 2026
# Name of each circuit in OpenF1 and in Jolpica.
CIRCUITS = {
    "hungaroring": ("Hungaroring", "hungaroring"),
    "madring": ("Madring", "madring"),
    "spielberg": ("Spielberg", "red_bull_ring"),
}

# Madring is out: the pattern of its hard tyres is not explained.
CALIBRATED = ("hungaroring", "spielberg")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    data = commands.add_parser("data", help="download a race and build its lap table")
    data.add_argument("--circuit", choices=sorted(CIRCUITS), required=True)
    data.add_argument("--refresh", action="store_true", help="download it again")
    calibrate = commands.add_parser("calibrate", help="fit the parameters of a circuit")
    calibrate.add_argument("--circuit", choices=CALIBRATED, required=True)
    args = parser.parse_args()
    if args.command == "data":
        run_data(args.circuit, args.refresh)
    else:
        run_calibrate(args.circuit)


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


def run_calibrate(circuit):
    race = f"{YEAR}_{circuit}"
    raw, table = files.load_raw(race), files.load_lap_table(race)
    parameters, fit, stops, vsc = calibration.calibrate(race, table, raw)
    files.save_config(race, parameters)

    print(f"{race}: written in configs/\n", fit.parameters.round(4).to_string(), sep="\n")
    compounds = calibration.compare_compounds(fit, table, (10, 20, 30))
    print("\nTotal time of a stint against another compound:", compounds.round(2).to_string(), sep="\n")
    print("\nStops with a green track:", stops[stops["green"]].round(2).to_string(), sep="\n")
    print("\nStops under a VSC:", vsc.round(2).to_string(), sep="\n")
    print("\nDelay:", parameters["pit_stop"]["delay"])
    print(f"Noise kept per lap: {fit.persistence:.3f} +- {fit.persistence_error:.3f}")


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

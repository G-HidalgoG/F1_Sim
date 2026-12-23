"""Entry point. `data` downloads a race once, stores it, and builds its lap table."""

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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    data = commands.add_parser("data", help="download a race and build its lap table")
    data.add_argument("--circuit", choices=sorted(CIRCUITS), required=True)
    data.add_argument("--refresh", action="store_true", help="download it again")
    args = parser.parse_args()
    run_data(args.circuit, args.refresh)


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

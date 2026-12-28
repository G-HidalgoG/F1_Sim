"""Entry point. `data` downloads a race once, stores it, and builds its lap table, or downloads the
results and neutralizations of several seasons. `calibrate` fits the parameters of a circuit on them
and writes them in `configs/`. `race` simulates full races of a calibrated circuit. `compare` plays
races with the decision engines, or shows one of them lap by lap. `pitwall` follows a real race and
recommends an action on each lap. `explain` says what goes together with a car reaching a target, and
`story` tells one of the simulated races."""

import argparse
import time

import numpy as np
import pandas as pd

from pitwall import calibration, explain, monte_carlo, policies, story, tracking
from pitwall.engines import compare, rollout
from pitwall.io import files, jolpica_source, openf1_source

YEAR = 2026
# Name of each circuit in OpenF1 and in Jolpica.
CIRCUITS = {
    "austin": ("Austin", "americas"),
    "baku": ("Baku", "baku"),
    "catalunya": ("Catalunya", "catalunya"),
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
# flag, and in the first two calibrated ones, which had virtual safety cars.
REFERENCE_RACES = ("baku", "las_vegas", "miami", "shanghai", "silverstone", "spa", "suzuka")
REFERENCE_RACES += ("hungaroring", "spielberg")

# Dry races of 2026 without a red flag and with enough stops under a VSC to tell what one costs there,
# for the circuits that have too few of their own (`calibration.MIN_VSC_STOPS`).
VSC_RACES = ("hungaroring", "madring", "silverstone", "spa", "spielberg")

RACES = 160  # that each engine plays in a comparison, set with a trial (reports/engines.md)

# Madring is out: the pattern of its hard tyres is not explained.
CALIBRATED = ("hungaroring", "spielberg", "austin", "catalunya")

# Known limits accepted by the user, said on screen. The figures are those of `reports/`.
KNOWN_LIMITS = {
    "austin": """In Austin, M2 is not shown to beat the base policy: 0.17 points per race in 160 simulated races, with
a 95% interval from -0.11 to 0.46, which includes zero.""",
    "catalunya": """Catalunya is less reliable than the other circuits. The simulated cars stop too often, 2.69 times
against 2.18 in the real race, and the simulator is too sure of the final positions: they come true
70 to 73% of the times when it says 87 to 88%.""",
}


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
        help="compare the stops with the real ones, always with 200 races",
    )
    add_compare(commands)
    add_pitwall(commands)
    add_questions(commands)
    args = parser.parse_args()
    if args.command == "pitwall":
        run_pitwall(args, parser)
        return
    if args.command == "compare":
        run_compare(args, parser)
        return
    if args.command in ("explain", "story"):
        {"explain": run_explain, "story": run_story}[args.command](args, parser)
        return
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
        run_stops(args.circuit, args.seed)
    else:
        run_race(args.circuit, args.seed, args.N, args.scenario)


def add_compare(commands):
    parser = commands.add_parser("compare", help="play races with the decision engines")
    parser.add_argument("--circuit", choices=CALIBRATED, required=True)
    parser.add_argument("--seed", type=int, default=0, help="of the races that are played")
    parser.add_argument("--time", type=float, default=5.0, help="limit per decision, in seconds")
    parser.add_argument("--reality", choices=compare.REALITIES, default="calibrated")
    how = parser.add_mutually_exclusive_group()
    how.add_argument("--car", type=int, help="show one race of this car, lap by lap")
    how.add_argument(
        "--checks", action="store_true", help="X3 and X8: what the choice of M2 depends on"
    )
    parser.add_argument("--scenario", type=int, default=0, help="with --car, number of the race")
    parser.add_argument("--races", type=int, default=RACES, help="to compare the engines")
    others = [name for name in rollout.ENGINES if name != "M0"]
    parser.add_argument(
        "--engines", nargs="+", choices=others, default=others, help="to compare with M0"
    )


def add_pitwall(commands):
    parser = commands.add_parser("pitwall", help="follow a real race of 2026 with a car")
    parser.add_argument("--race", choices=CALIBRATED, required=True)
    parser.add_argument("--car", type=int, required=True, help="its number")
    parser.add_argument("--seed", type=int, default=0, help="of the simulations of M2")
    parser.add_argument("--time", type=float, default=5.0, help="limit per lap, in seconds")
    parser.add_argument("--repeat", type=int, metavar="LAP", help="take a saved decision again")


def add_questions(commands):
    asked = commands.add_parser("explain", help="what goes together with a car reaching a target")
    told = commands.add_parser("story", help="tell one of the simulated races in order")
    for parser in (asked, told):
        parser.add_argument("--circuit", choices=CALIBRATED, required=True)
        parser.add_argument("--car", type=int, required=True, help="number of the car")
        parser.add_argument("--seed", type=int, default=0)
        parser.add_argument(
            "--pace",
            choices=("race", "before"),
            default="race",
            help="pace of the cars in that race, or the one known before it",
        )
    asked.add_argument("--target", required=True, help="win, podium, points, or a position or better")
    asked.add_argument("-N", type=int, default=100_000, help="number of races")
    told.add_argument("--scenario", type=int, required=True, help="number of the race")
    told.add_argument("--all", action="store_true", help="also what does not affect the car")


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


def load_reference(circuits):
    """Lap table and raw tables of the races that tell what a neutralization does."""
    races = [f"{YEAR}_{circuit}" for circuit in circuits]
    return {race: (files.load_lap_table(race), files.load_raw(race)) for race in races}


def run_calibrate(circuit):
    race = f"{YEAR}_{circuit}"
    raw, table = files.load_raw(race), files.load_lap_table(race)
    effect = calibration.safety_car_effect(load_reference(REFERENCE_RACES))
    effect["vsc_loss"] = calibration.loss_ratios(load_reference(VSC_RACES), calibration.VSC)
    parameters, fit, stops, vsc = calibration.calibrate(
        race,
        CIRCUITS[circuit][0],
        table,
        raw,
        effect,
        calibration.season_laps(files.load_history()),
    )
    files.save_config(race, parameters)

    print(f"{race}: written in configs/\n", fit.parameters.round(4).to_string(), sep="\n")
    compounds = calibration.compare_compounds(fit, table, (10, 20, 30))
    print("\nTotal time of a stint against another compound:", compounds.round(2).to_string(), sep="\n")
    print("\nStops with a green track:", stops[stops["green"]].round(2).to_string(), sep="\n")
    print("\nStops under a VSC:", vsc.round(2).to_string(), sep="\n")
    print("\nVSC loss over the green one, per race:", effect["vsc_loss"].round(3).to_string(), sep="\n")
    print("Loss of a stop:", parameters["pit_stop"]["typical_loss"])
    print("\nDelay:", parameters["pit_stop"]["delay"])
    print(f"Noise kept per lap: {fit.persistence:.3f} +- {fit.persistence_error:.3f}")
    warn_easy_traffic(parameters)
    warn_known_limits(circuit)


def warn_known_limits(circuit):
    """Says on screen what is known to be less reliable in a circuit."""
    if circuit in KNOWN_LIMITS:
        print(f"\nWARNING: {KNOWN_LIMITS[circuit]}\n")


def warn_easy_traffic(config):
    """Says on screen when the data of a circuit show no loss behind another car."""
    loss = config["traffic"]["loss"]
    if loss["value"] <= 0:
        print(f"\nWARNING: the traffic loss of this circuit is {loss['value']:.2f} ± {loss['error']:.2f} s, zero or")
        print("negative: its data show no cost of following another car, and the simulator uses 0 or little")
        print("more. The advantage of M2 comes from the traffic, so here it will add little.\n")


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
    warn_easy_traffic(race.config)
    warn_known_limits(circuit)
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


def load_question(circuit, pace):
    """Race of a question, with the pace the cars had in it or, with `before`, that of the races run
    earlier, as the pitwall does, and the first lap of the other races. Also the cars left out."""
    if pace == "race":
        return load_race(circuit)
    raw, config, _ = load_before_race(f"{YEAR}_{circuit}")
    result, _ = load_grid(circuit)
    places = calibration.starting_places(result)
    places = places.loc[list(config["lap_time"]["base"]["cars"])].rank()
    start = calibration.fit_start(load_first_laps(without=circuit))
    tyres = monte_carlo.starting_tyres(raw["stints"])
    race = monte_carlo.Race(config, int(result["laps"].max()), places, start, tyres)
    return race, sorted(set(result["driver_number"]) - set(places.index))


PACE_USED = {
    "race": """Pace: that of the cars in this same race, so this is a hypothetical question and not a prediction.
What is drawn for a car is only how well its pace is known.""",
    "before": """Pace: that of the cars in the races run before this one. What is drawn for a car is how well it is
known and also how much it changes from one race to another.""",
}


SAME_RACE = "The parameters of the circuit come from this same race."


def open_question(args, parser):
    """Load the race of a question and say what has to be known to read the answer. It also returns what
    it has said, for the results file."""
    if args.seed < 0:
        parser.error("--seed cannot be negative")
    race, left_out = load_question(args.circuit, args.pace)
    cars = list(race.config["lap_time"]["base"]["cars"])
    if args.car not in cars:
        parser.error(f"--car must be one of {cars}")
    warn_easy_traffic(race.config)
    warn_known_limits(args.circuit)
    print(f"{YEAR}_{args.circuit}: {race.laps} laps, {len(cars)} cars, seed {args.seed}")
    if left_out:
        print("Without clean laps to know their pace, so they do not race:", *left_out)
    print(f"{PACE_USED[args.pace]}\n{SAME_RACE}\n")
    warned = {"known_limits": KNOWN_LIMITS.get(args.circuit), "pace": PACE_USED[args.pace]}
    return race, warned | {"parameters": SAME_RACE, "left_out": left_out}


def tell_race(race, args, scenario, everything=False):
    """One race lap by lap, to draw it, and what happens to the car in it."""
    drawn = story.picture(monte_carlo.one_race(race, args.seed, scenario), race.places)
    return {"race": drawn, "moments": story.tell(drawn, args.car, everything)}


def run_explain(args, parser):
    if args.N < 1:
        parser.error("-N must be at least 1")
    try:
        explain.target_position(args.target)
    except ValueError as error:
        parser.error(f"--target: {error}")
    race, warned = open_question(args, parser)
    found = explain.explain(race, args.car, args.target, args.N, args.seed)
    show_explanation(found, args)
    for one in found["races"]:
        one |= tell_race(race, args, one["scenario"])
    question = {name: getattr(args, name) for name in ("circuit", "car", "target", "pace", "seed")}
    name = f"explain_{args.circuit}_car{args.car}_{args.target}_{args.pace}_N{args.N}_seed{args.seed}"
    path = files.save_answer(name, question | {"warnings": warned | {"cause": CAUSE}} | found)
    print(f"\nSaved in {path.relative_to(files.ANSWERS_DIR.parents[1])}")


CAUSE = """This shows what goes together with the result, not what causes it. The cars react to the safety cars,
so a stop on a certain lap may only be the trace of a safety car."""


SHOWN = 20  # events of each kind


def show_explanation(found, args):
    chance = found["probability"]
    print(f"Car {args.car} reaches the target ({args.target}) in {found['reached']} of {found['n']} races:")
    print(f"{chance['value']:.2%}, with a 95% interval from {chance['low']:.2%} to {chance['high']:.2%}.")
    print(f"It finishes in {found['finished'] / found['n']:.1%} of all the races", end="")
    if found["reached"]:
        print(f" and in {found['finished_reached'] / found['reached']:.1%} of those that reach it", end="")
    print(".\nThe decisions are only compared among the races where it finishes.")
    if needed := found["races_needed"]:
        print(f"\nWARNING: fewer than {explain.ENOUGH} races reach the target. That needs", end=" ")
        most = f", between {needed['least']} and {needed['most']}" if "most" in needed else ""
        print(f"about {needed['value']}{most}." if most else f"at least {needed['least']}.")
    print("Main rivals, those that finish ahead of it most often:", *found["rivals"])
    if not found["reached"]:
        return
    print("\nEach event: how often it happens when the target is reached and in general, their ratio with its")
    print("95% interval, the races with both, and the difference in points. `~`: not clearly different from")
    print("chance.")
    events = found["events"][found["events"]["shown"]]
    for title, some in (
        ("LUCK", events[~events["decision"]]),
        ("DECISIONS", events[events["decision"]]),
    ):
        told = some[some["enough"]].sort_values("importance", ascending=False, kind="stable")
        print(f"\n{title}")
        if len(told):
            print(rates_text(told.head(SHOWN)))
        more, few = told.iloc[SHOWN:], len(some) - len(told)
        if len(more):
            print(f"And {len(more)} more in the file, {more['clear'].sum()} of them clearly different.")
        if few:
            print(f"Not shown, because there are too few races to tell: {few} events.")
    if len(found["pairs"]):
        pairs = found["pairs"].assign(event=lambda t: t["event"] + " + " + t["and"])
        print(f"\nPAIRS, both more frequent with the target\n{rates_text(pairs)}")
    print(f"\n{CAUSE}\n\nRaces to look at:")
    for one in found["races"]:
        print(f"- Race {one['scenario']}, {one['why']}.")
        print(f"  python main.py story --circuit {args.circuit} --car {args.car}", end="")
        print(f" --scenario {one['scenario']} --pace {args.pace} --seed {args.seed}")


def rates_text(rates):
    width = rates["event"].str.len().max()
    text = pd.DataFrame(
        {
            "": np.where(rates["clear"], " ", "~"),
            "event": rates["event"].str.ljust(width),
            "target": rates["with_target"].map("{:.1%}".format),
            "general": rates["in_general"].map("{:.1%}".format),
            "ratio": rates["ratio"].map("{:.2f}".format),
            "interval": rates["low"].map("{:.2f}".format) + " to " + rates["high"].map("{:.2f}".format),
            "races": rates["races"],
            "points": rates["importance"].map("{:.1f}".format),
        }
    )
    return text.to_string(index=False)


SIMULATED = "This is a simulated race, not a real one."


def run_story(args, parser):
    if args.scenario < 0:
        parser.error("--scenario cannot be negative")
    race, warned = open_question(args, parser)
    told = tell_race(race, args, args.scenario, args.all)
    print(f"{SIMULATED} Race {args.scenario}, car {args.car}:\n")
    for moment in told["moments"]:
        print(moment["text"])
    whole = "_all" if args.all else ""
    name = f"story_{args.circuit}_car{args.car}_race{args.scenario}_{args.pace}_seed{args.seed}{whole}"
    question = {name: getattr(args, name) for name in ("circuit", "car", "scenario", "all", "pace", "seed")}
    question |= {"simulated": True, "note": SIMULATED, "warnings": warned}
    path = files.save_answer(name, question | told)
    print(f"\nSaved in {path.relative_to(files.ANSWERS_DIR.parents[1])}")


def run_stops(circuit, seed):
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


def run_compare(args, parser):
    if not 0 <= args.seed <= compare.LAST_SEED or args.scenario < 0:
        parser.error("--seed must be between 0 and 2**32 - 2, and --scenario cannot be negative")
    if args.races < compare.PHASES * 2:
        parser.error(f"--races must be at least {compare.PHASES * 2}")
    if args.checks and args.reality != "calibrated":
        parser.error("--checks does not play races, so it cannot be used with another --reality")
    race, _ = load_race(args.circuit)
    warn_easy_traffic(race.config)
    warn_known_limits(args.circuit)
    print(f"{YEAR}_{args.circuit}: {race.laps} laps, seed {args.seed}, reality: {args.reality}")
    if args.car is not None:
        cars = list(race.places.index)
        if args.car not in cars:
            parser.error(f"--car must be one of {cars}")
        show_decisions(race, cars.index(args.car), args)
    elif args.checks:
        show_checks(race, args.seed, args.time)
    else:
        show_comparison(race, args)


def show_decisions(race, car, args):
    """One race with M2 and with the base policy, against the same rivals and the same randomness."""
    state, reality = compare.make_reality(race, args.seed, args.scenario, args.reality)
    if not state.alive[0, car]:
        print("The car retires on the first lap of this race: try another --scenario")
        return
    tables = rollout.believed_tables(race.config, race.laps)
    model = rollout.Model(race.config, race.laps, car, tables)
    engine_seed = compare.seed_of_engine(args.seed, args.scenario)
    model.prepare(engine_seed)
    rollout.two_stages(state, car, model, 0.0, engine_seed)  # to compile
    played = {
        name: compare.play(
            state, car, reality, rollout.ENGINES[name], model, args.time, engine_seed
        )
        for name in ("M2", "M0")
    }
    print(f"Car {args.car}, race {args.scenario}, on the grid: {race.places.iloc[car]:.0f}\n")
    print("Each row is the start of a lap. `M2` and `base` are what each one does in the same state.")
    print("`gain` is what M2 expects over the base, in points, and `best other` the best of the actions")
    print("other than the base, with its gain, also when it is not followed. The last columns are the")
    print("same race with the base policy alone.\n")
    print(compare.decision_table(played).to_string(index=False))
    told = list(played["M2"][1]["recommendation"])
    seconds = np.array([r.seconds for r in told])
    print(f"\nTime per decision: mean {seconds.mean():.2f} s, 95% {np.quantile(seconds, 0.95):.2f} s")
    print("Decisions with fewer scenarios than M2 asked for:", sum(not r.enough for r in told))
    old = sum(r.past_oldest for r in told)
    print("Recommendations that lead to tyres older than any in the data, on a green track:", old)
    for name, (result, laps) in played.items():
        end = f"position {result.position[0, car]}"
        if not result.finished[0, car]:
            end += " (retired)"
        value, stops = rollout.race_value(result, car)[0], compare.stops_of(laps)
        print(f"{name}: {end}, value {value:.1f}, stops: {', '.join(stops) or 'none'}")


def show_comparison(race, args):
    starts = compare.make_starts(race, args.seed, args.races)
    engines = ["M0", *(name for name in rollout.ENGINES if name in args.engines)]
    races = compare.compare(race, starts, args.reality, engines, args.seed, args.time)
    print(f"{len(starts)} races for each engine, up to {rollout.MOST * rollout.BLOCK} scenarios\n")
    print("Value of the final position minus that of M0, with its 95% interval:")
    print(compare.advantages(races).round(3).to_string(index=False))
    print("\nFinal position minus that of M0 (negative is better):")
    places = compare.advantages(races, "position").query("first_lap == 'all'")
    print(places.drop(columns=["better", "worse"]).round(3).to_string(index=False))
    if len(engines) > 2:
        print("\nM2 minus M1:")
        some = races[races["engine"] != "M0"]
        print(compare.advantages(some, reference="M1").round(3).to_string(index=False))
    print("\nPer decision:")
    print(compare.times_of(races).round(3).to_string())


def show_checks(race, seed, time_limit):
    tables, models = rollout.believed_tables(race.config, race.laps), {}

    def model_of(car):
        if car not in models:
            models[car] = rollout.Model(race.config, race.laps, car, tables)
        return models[car]

    starts = compare.make_starts(race, seed, 20)
    ratios = compare.variance_ratios(starts, model_of, seed)
    ratios = ratios.groupby("first_lap")[["same", "independent"]].mean()
    ratios["ratio"] = ratios["same"] / ratios["independent"]
    print("\nX3, variance of the difference between stopping and continuing, by block of scenarios:")
    print(ratios.round(4).to_string())
    changes = compare.calibration_changes(race, starts, model_of, seed, time_limit)
    print("\nX8, decisions of M2 that change when it takes one draw of the parameters as exact:")
    print(changes.groupby("first_lap")[["other_stop", "other_compound"]].mean().round(3).to_string())
    print("All:", changes[["other_stop", "other_compound"]].mean().round(3).to_dict())


def run_pitwall(args, parser):
    if not 0 <= args.seed <= compare.LAST_SEED:
        parser.error("--seed must be between 0 and 2**32 - 2")
    race = f"{YEAR}_{args.race}"
    if args.repeat is not None:
        repeat_decision(f"{race}_car{args.car}_seed{args.seed}", args, parser)
        return
    raw, config, earlier = load_before_race(race)
    cars = list(config["lap_time"]["base"]["cars"])
    if args.car not in cars:
        parser.error(f"--car must be one of {cars}")
    show_origins(race, args, config, earlier)
    warn_easy_traffic(config)
    warn_known_limits(args.race)
    follow_race(race, raw, config, cars.index(args.car), args)


def load_before_race(race):
    """Raw tables of a race, the file of its circuit with the pace of the cars in the races run before
    it, and those races."""
    raw = files.load_raw(race)
    start = raw["laps"]["date_start"].min()
    others = [name for name in files.stored_races() if name != race]
    earlier = [r for r in others if files.load_raw(r)["laps"]["date_start"].min() < start]
    pace = calibration.pace_in_races({name: files.load_lap_table(name) for name in earlier})
    cars = sorted(raw["results"]["driver_number"])
    if missing := sorted(set(cars) - set(pace.index)):
        raise ValueError(f"no pace in the earlier races for cars {missing}")
    return raw, calibration.with_other_pace(files.load_config(race), pace.loc[cars]), earlier


def show_origins(race, args, config, earlier):
    pace = config["lap_time"]["base"]["cars"][args.car]
    print(f"{race}, car {args.car}, seed {args.seed}\n")
    print("WARNING: the parameters of the circuit (fuel, tyres, pit loss, traffic, overtaking, noise, and")
    print("the level of the pace) come from this same race, because there is only one. How often there")
    print("are neutralizations and retirements comes from whole seasons, with later races. So this is not")
    print("a clean test.")
    if others := config["pit_stop"]["typical_loss"]["vsc"].get("from_races"):
        print(f"The pit loss under a VSC comes from other races, some run later: {', '.join(others)}.")
    print(f"Pace of each car before the start: from {len(earlier)} earlier races ({', '.join(earlier)}).")
    print("During the race, it is corrected with the clean laps already seen.")
    print(f"Pace of car {args.car} before the start: {pace['value']:.2f} ± {pace['error']:.2f} s\n")


def follow_race(race, raw, config, car, args):
    """One recommendation per lap, from the real state of the race on that lap."""
    laps, cars = int(raw["results"]["laps"].max()), list(config["lap_time"]["base"]["cars"])
    table = files.load_lap_table(race)  # the whole race: only for what the team did
    # The source may have an empty lap after the last one of the race: there is nothing to decide there.
    moments = tracking.decision_moments(raw, args.car).loc[:laps]
    mean = policies.mean_parameters(config, laps)
    tables = rollout.believed_tables(config, laps)
    seed = compare.seed_of_engine(args.seed, 0)

    def decide(lap):
        started = time.perf_counter()
        known = tracking.known_at(raw, moments[lap])
        seen = calibration.build_lap_table(race, known)
        tracked = tracking.track(known, seen, cars, args.car, lap, moments, mean)
        now = tracking.correct_pace(config, seen[seen["clean"]])
        model = rollout.Model(now, laps, car, tables)
        model.prepare(seed)
        left = args.time - (time.perf_counter() - started)
        advice = tracking.advise(tracked.state, car, model, left, seed)
        return tracked, now, model, advice, time.perf_counter() - started

    decide(moments.index[0])  # to compile
    print(LEGEND)
    rows, saved, seconds, predicted, missing, short = [], [], [], [], [], 0
    for lap in moments.index:
        tracked, now, model, advice, spent = decide(lap)
        real = tracking.real_action(table, args.car, lap)
        loss = mean.typical_loss[0, tracked.state.z[0]]
        out = tracking.after_pitting(tracked.state, car, loss, cars)
        rows.append(tracking.describe(tracked.state, car, advice, out, tracked.missing, real))
        print_row(rows[-1], header=len(rows) % 20 == 1)
        saved.append(tracking.pack(tracked.state, now, advice, out, tracked.missing))
        seconds.append(spent)
        found = tracking.predict(tracked.state, model, seed).assign(car=cars)
        predicted.append(found[tracked.state.alive[0] == 1])
        missing += tracked.missing
        short += not advice.calibrated.enough
    show_summary(pd.DataFrame(rows), seconds, short, args)
    pace = now["lap_time"]["base"]["cars"][args.car]
    print(f"Pace of car {args.car} at the end: {pace['value']:.2f} ± {pace['error']:.2f} s")
    show_tracking(raw["results"], pd.concat(predicted), pd.Series(missing, dtype=int))
    name = f"{race}_car{args.car}_seed{args.seed}"
    path = files.save_decisions(name, {"laps": laps, "config": config, "decisions": saved})
    print(f"\nDecisions saved in {path.relative_to(files.DECISIONS_DIR.parents[1])}. To repeat one:")
    print(f"python main.py pitwall --race {args.race} --car {args.car} --seed {args.seed} --repeat <lap>")


LEGEND = """Each row is the decision for the start of a lap, taken before the pit entry, when the car ends the
second sector of the previous lap: a stop on lap 20 enters the pits at the end of lap 19, and lap 20
is the first one on the new tyres. It always starts from the real race, not from the advice before.
`pos`, `ahead`, and `behind` (s) are estimated at the line. `if it pits` is the position in which the
car would come out if it stopped now, and the cars just ahead and just behind, from those gaps and the
mean pit loss, if no other car stops. RECOMMENDED is what M2 says with the calibrated traffic.
`advantage` is what it gains over the `second` option, in points, with the error of the simulation;
`~` marks one too small to count. M2 compares with the plan of the base policy and not with the second
option, so a marked action may leave that plan or follow it. `easy traffic` is what M2 says if
following and overtaking were easier, and `agree` tells if both say the same (`tyre`: both stop, but
for different tyres). `doubtful` are the cars with doubtful or missing data, whose place is an
estimate from the last that is known.
"""


def print_row(row, header):
    widths = (3, 3, 6, 6, 9, 10, 11, 11, 15, 10, 12, 15, 5, 10, 8)
    if header:
        print("  ".join(name.strip().ljust(width) for name, width in zip(row, widths)))
    print("  ".join(str(value).ljust(width) for value, width in zip(row.values(), widths)), flush=True)


def show_summary(rows, seconds, short, args):
    def stops(column):
        """Laps in a row with the same stop go together."""
        laps, action = rows["lap"], rows[column]
        block = ((action != action.shift()) | (laps.diff() != 1)).cumsum()
        found = []
        for _, some in laps[action != compare.ACTION_NAMES[0]].groupby(block):
            first, last = some.iloc[0], some.iloc[-1]
            found.append(f"{first}{f' to {last}' if last > first else ''} ({action[some.index[0]]})")
        return ", ".join(found) or "none"

    print("\nLaps with a recommended stop:", stops("RECOMMENDED"))
    print("Laps with a stop with easy traffic:", stops("easy traffic"))
    print("Real stops of the team:", stops("team did"))
    counts = rows["agree"].value_counts()
    print(f"Both models of traffic agree on {counts.get('yes', 0)} of {len(rows)} laps", end="")
    print(f"; they disagree on stopping on {counts.get('NO', 0)}, and only on the tyre on {counts.get('tyre', 0)}")
    stop, real = (rows[c] != compare.ACTION_NAMES[0] for c in ("RECOMMENDED", "team did"))
    back = stop & ~real & ~stop.shift(-1, fill_value=True)
    print("Recommended stops taken back on the next lap, without a stop of the team:", int(back.sum()))
    print(f"Laps where M2 asked for more scenarios than it could use: {short} of {len(rows)}. There, the")
    print("guarantee of its selection does not hold.")
    print(f"Time per lap, everything included: mean {np.mean(seconds):.2f} s, ", end="")
    print(f"95% {np.quantile(seconds, 0.95):.2f} s, limit {args.time:g} s")


def show_tracking(results, predicted, missing):
    """How often the predicted positions came true, and the cars whose data were not complete."""
    final = predicted["car"].map(results.set_index("driver_number")["position"])
    inside = final.between(predicted["low"], predicted["high"])
    print(f"Final position of all the cars, predicted on each lap: inside its interval {inside.mean():.0%}")
    print(f"of the times; the simulator said {predicted['said'].mean():.0%}")
    laps = ", ".join(f"car {car}: {n}" for car, n in missing.value_counts().items()) or "none"
    print("Laps with doubtful or missing data of a car, also while it is in the pits:", laps)


def repeat_decision(name, args, parser):
    try:
        saved = files.load_decisions(name)
    except FileNotFoundError as error:
        parser.error(str(error))
    decisions = {decision["lap"]: decision for decision in saved["decisions"]}
    if args.repeat not in decisions:
        parser.error(f"--repeat must be a lap between {min(decisions)} and {max(decisions)}")
    decision, config, laps = decisions[args.repeat], saved["config"], saved["laps"]
    car = list(config["lap_time"]["base"]["cars"]).index(args.car)
    state, now = tracking.unpack(decision, config)
    model = rollout.Model(now, laps, car, rollout.believed_tables(config, laps))
    seed = compare.seed_of_engine(args.seed, 0)
    advice, same = tracking.repeat(decision, car, model, seed)
    table = files.load_lap_table(f"{YEAR}_{args.race}")
    real = tracking.real_action(table, args.car, args.repeat)
    out, missing = decision["after_pitting"], decision["doubtful"]
    print_row(tracking.describe(state, car, advice, out, missing, real), header=True)
    print("\nThe same as the saved decision, to the last digit:", "yes" if same else "NO")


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

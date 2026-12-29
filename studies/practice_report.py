"""Entry point of the study: `python -m studies.practice_report` prints every number of
`reports/practice.md` and draws its charts. `--download` gets the missing data first."""

import argparse

import matplotlib
import numpy as np
import pandas as pd

import main as simulator
from pitwall.io import files
from studies import practice, practice_data

matplotlib.use("Agg")
from matplotlib import pyplot as plt

CHARTS = files.DATA_DIR.parent / "reports" / "practice"
NO_PACE = "melbourne"  # no car has enough clean laps in the race: its tyres are doubtful
METHODS = ["a", "b", "b20", "c", "d"]
NAMES = {
    "a": "a. Pace used now",
    "b": "b. Practice alone",
    "b20": "b20. Practice, 20/60/20",
    "c": "c. Both together",
    "d": "d. Both, shift per team",
}
INK, SOFT, BLUE, GRAY = "#1f2328", "#d9dce1", "#2a6fbb", "#8a929c"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true")
    races = practice_data.dry_races(simulator.CIRCUITS)
    if parser.parse_args().download:
        practice_data.download_practice(races)
        practice_data.download_extra(simulator.download)
    races = races[races["race"] != NO_PACE]
    pd.set_option("display.width", 200)
    runs = load_runs()
    weekends = []
    for race in races["race"]:
        teams = practice_data.load_drivers(race)["team_name"]
        table = practice_data.load_lap_table(race)
        weekends.append(practice.weekend(race, runs[runs["race"] == race], table, teams))
    show_counts(runs, weekends)
    show_variation(weekends)
    rows = practice.test_paces(weekends)
    show_paces(rows)
    show_noise(practice.test_noise(weekends))
    teams = show_teams(weekends)
    CHARTS.mkdir(parents=True, exist_ok=True)
    draw_differences(rows)
    draw_teams(teams)


def load_runs() -> pd.DataFrame:
    """Long runs of every practice, with their race and session."""
    found = []
    sessions = practice_data.load_sessions()
    for row in sessions[sessions["race"] != NO_PACE].itertuples():
        laps = practice.long_runs(**practice_data.load_practice(row.race, row.session))
        found.append(laps.assign(race=row.race, session=row.session))
    return pd.concat(found, ignore_index=True)


def show_counts(runs, weekends):
    drivers = pd.concat([practice_data.load_drivers(w.race).assign(race=w.race) for w in weekends])
    drivers = drivers.rename_axis("car").reset_index()
    runs = runs.merge(drivers, on=["race", "car"], how="left")
    stint = ["race", "session", "car", "run"]
    print("\n== Long runs: laps by race and session ==")
    laps = runs.pivot_table(index="race", columns="session", values="lap", aggfunc="count")
    cars = runs.pivot_table(index="race", columns="session", values="car", aggfunc="nunique")
    order = [w.race for w in weekends]
    print(laps.join(cars.add_suffix("_cars")).reindex(order).to_string())
    for name in ("session", "team_name", "name_acronym"):
        counts = runs.groupby(name).agg(laps=("lap", "size"), weekends=("race", "nunique"))
        counts["runs"] = runs.drop_duplicates(stint).groupby(name).size()
        print(f"\n{counts.to_string()}")
    print("total", len(runs), "laps,", len(runs.drop_duplicates(stint)), "runs")
    truth = {w.race: (len(w.pace), len(w.pace.index.intersection(w.practice.index))) for w in weekends}
    print("\ncars with a true pace, and with practice too:", truth)


def show_variation(weekends):
    print("\n== PR6: practice against the race ==")
    found = practice.practice_against_race(weekends)
    for measure, group in found.groupby("measure"):
        mean, error = practice.mean_and_error(group["log_ratio"])
        practised, race = group[["practice", "race_value"]].median()
        print(
            f"{measure}: {len(group)} races, median {practised:.3f} s against {race:.3f} s, "
            f"log ratio {mean:.3f} ± {error:.3f} (ratio {np.exp(mean):.2f})"
        )
    tables = [practice.source_errors(weekends, i) for i in range(len(weekends))]
    variances = practice.shift_variances(tables)
    weights = pd.Series({s: 1 / v for s, v in variances["session"].items()})
    print("variances with all the races:", variances)
    print("weights:", (weights / weights.sum()).round(3).to_dict())


def show_paces(rows):
    print("\n== PR1 to PR3 and PR5: pace ==")
    by_race = rows.groupby(["race", "method"], sort=False)
    print(by_race["miss"].mean().unstack()[METHODS].round(3).to_string())
    print("cars:", rows[rows["method"] == "a"].groupby("race", sort=False).size().to_dict())
    for method in METHODS:
        mine = rows[rows["method"] == method]
        miss = practice.mean_and_error(mine.groupby("race")["miss"].mean())
        inside = practice.mean_and_error(mine.groupby("race")["inside"].mean())
        print(
            f"{method}: error {miss[0]:.3f} ± {miss[1]:.3f}, inside {inside[0]:.3f} ± {inside[1]:.3f}, "
            f"half width {practice.Z90 * mine['error'].mean():.3f}"
        )
    for one, other in (("b", "a"), ("b20", "a"), ("c", "a"), ("d", "a"), ("d", "c"), ("b", "b20")):
        tell(f"{one} - {other}", *practice.difference(rows, one, other))


def tell(name, gap, mean, error):
    print(
        f"{name}: {mean:+.4f} ± {error:.4f} ({mean / error:+.1f} errors), better in "
        f"{(gap < 0).sum()} of {len(gap)}, smallest seen {2.8 * error:.3f}"
    )


def show_noise(rows):
    print("\n== PR4 and PR5: noise of each driver ==")
    for method, mine in rows.groupby("method"):
        miss = practice.mean_and_error(mine.groupby("race")["miss"].mean())
        sums = mine.groupby("race")[["inside", "laps"]].sum()
        inside = practice.mean_and_error(sums["inside"] / sums["laps"])
        print(f"{method}: log error {miss[0]:.3f} ± {miss[1]:.3f}, laps inside {inside[0]:.3f} ± {inside[1]:.3f}")
    tell("driver - common", *practice.difference(rows, "driver", "common"))
    tell("driver_runs - common", *practice.difference(rows, "driver_runs", "common"))
    tell("driver_runs - driver", *practice.difference(rows, "driver_runs", "driver"))


def show_teams(weekends):
    print("\n== PR7: shift of each team, with all the races ==")
    tables = [practice.source_errors(weekends, i) for i in range(len(weekends))]
    teams = practice.team_shifts(weekends, practice.shift_variances(tables))
    teams["errors"] = teams["mean"] / teams["error"]
    teams["clear"] = teams["errors"].abs() > 2.8
    print(teams.sort_values("mean").round(3).to_string())
    return teams


def _axes(height):
    figure, axes = plt.subplots(figsize=(7.5, height), layout="constrained")
    axes.spines[["top", "right", "left"]].set_visible(False)
    axes.spines["bottom"].set_color(SOFT)
    axes.tick_params(length=0, colors=INK)
    axes.grid(axis="x", color=SOFT, linewidth=0.6)
    axes.set_axisbelow(True)
    axes.axvline(0, color=INK, linewidth=1)
    return figure, axes


def draw_differences(rows):
    figure, axes = _axes(3.0)
    shown = ["b20", "b", "c", "d"][::-1]
    for y, method in enumerate(shown):
        gap, mean, error = practice.difference(rows, method, "a")
        axes.scatter(gap, np.full(len(gap), y), s=22, color=GRAY, alpha=0.55, linewidths=0)
        axes.errorbar(mean, y, xerr=2 * error, fmt="o", color=BLUE, ms=8, lw=2)
    axes.set_yticks(range(len(shown)), [NAMES[m] for m in shown])
    axes.set_ylim(-0.6, len(shown) - 0.4)
    axes.set_xlabel("Error of the pace minus that of the pace used now (s per lap). Left is better")
    axes.set_title("Each gray dot is a race; blue, the mean ± 2 errors", loc="left", fontsize=10)
    figure.savefig(CHARTS / "error.png", dpi=150)
    plt.close(figure)


def draw_teams(teams):
    teams = teams.sort_values("mean", ascending=False)
    figure, axes = _axes(4.2)
    for y, row in enumerate(teams.itertuples()):
        axes.scatter(row.raw, y, s=26, facecolors="white", edgecolors=GRAY, zorder=3)
        axes.errorbar(row.mean, y, xerr=2.8 * row.error, fmt="o", color=BLUE, ms=7, lw=2)
    axes.set_yticks(range(len(teams)), teams.index)
    axes.set_xlabel("Race pace minus practice pace, against the average team (s per lap)")
    axes.set_title(
        "Left: faster in the race than in practice. Blue: pulled mean ± 2.8 errors; white: plain mean",
        loc="left",
        fontsize=9,
    )
    figure.savefig(CHARTS / "teams.png", dpi=150)
    plt.close(figure)


if __name__ == "__main__":
    main()

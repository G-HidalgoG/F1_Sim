"""What has to happen for a car to reach a target: how often each event of luck and each decision
happens in the simulated races that reach it, against all of them, and which of those races to look at
(specs/questions.md). It shows what goes together with the result, not what causes it."""

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from numba import njit, prange

from pitwall import calibration, monte_carlo, track
from pitwall.car import normal_quantile
from pitwall.core_numba import simulate
from pitwall.monte_carlo import BATCH, proportion_interval
from pitwall.rng import TRACK, uniform
from pitwall.state import ACTION_COMPOUND, NO_STOP, SAFETY_CAR, VSC, positions
from pitwall.story import ordinal

TARGETS = {"win": 1, "podium": 3, "points": 10}
MAIN_RIVALS = 8
MOST_STOPS = 6  # the last number of stops counted holds for more
LAPS_TOGETHER = 5  # laps of a stop that count as the same event
ENOUGH = 1000  # races that reach the target: with fewer, there is a warning
EXPECTED = 10  # an event with fewer expected races is not judged
PAIR_RACES = 100  # that reach the target, for a pair to be shown
PAIRS = 10  # shown
CANDIDATES = 10_000  # races that reach the target, looked at to find the typical ones
TYPICAL, AT_RANDOM = 3, 2
LAST_LAP = 128  # room for the lap of a stop: no race is longer
DOUBT = 0.05  # of taking any event for clear without a reason

LAP_1, ON_TRACK, RETIREMENTS, PACE, DECISIONS = "lap 1", "track", "retirements", "pace", "decisions"


@dataclass(frozen=True)
class Event:
    group: str
    car: int | None  # None if it is of the whole track
    text: str
    question: str | None  # that it answers; only one event of each question happens in a race


@dataclass
class Tally:
    """Counts of races, and `pairs` of those with each pair of events: in the diagonal, with each one. `both` is for the races that finish and reach the target."""

    counts: dict = field(
        default_factory=lambda: dict.fromkeys(("all", "target", "finish", "both"), 0)
    )
    pairs: dict = field(
        default_factory=lambda: dict.fromkeys(("all", "target", "finish", "both"), 0)
    )
    ahead: np.ndarray | int = 0  # races where each rival finishes ahead of the car
    stop_laps: dict = field(default_factory=lambda: dict.fromkeys(("finish", "both"), 0))
    reached: list = field(default_factory=list)  # numbers of the races that reach the target


@dataclass
class Observed:
    """What happened in some races: `happened` has one column per event."""

    happened: np.ndarray  # (N, E) bool
    position: np.ndarray  # (N, C)
    finished: np.ndarray  # (N,) of the car
    stop_lap: np.ndarray  # (N, MOST_STOPS): 0 without that stop


def target_position(target) -> int:
    """`win`, `podium`, `points`, or a position: that one or better."""
    if str(target) in TARGETS:
        return TARGETS[str(target)]
    if not str(target).isdecimal() or int(target) < 1:
        raise ValueError(f"the target must be {', '.join(TARGETS)}, or a position from 1")
    return int(target)


def explain(
    race, car: int, target, n: int, seed: int = 0, batch: int = BATCH, progress=None
) -> dict:
    """Simulate `n` races and compare those where `car` finishes in the `target` position or better with
    all of them. `progress` is called after each batch with the races done."""
    cars = list(race.config["lap_time"]["base"]["cars"])
    wanted, limits = target_position(target), pace_limits(race, seed, min(n, BATCH))
    events, tally = event_list(cars, car, race.laps), Tally()
    for first in range(0, n, batch):
        scenarios = np.arange(first, min(first + batch, n))
        add(
            tally,
            observe(race, car, events, limits, seed, scenarios),
            cars.index(car),
            wanted,
            scenarios,
        )
        if progress:
            progress(int(scenarios[-1]) + 1)
    order = np.argsort(-np.asarray(tally.ahead), kind="stable")
    rivals = [cars[i] for i in order if cars[i] != car][:MAIN_RIVALS]
    table = event_table(events, tally)
    table["shown"] = [event.car in (None, car, *rivals) for event in events]
    reached = np.concatenate(tally.reached)
    return {
        "n": n,
        "reached": len(reached),
        "finished": tally.counts["finish"],
        "finished_reached": tally.counts["both"],
        "probability": interval(len(reached), n),
        "races_needed": races_needed(len(reached), n),
        "rivals": rivals,
        "ahead": {cars[i]: tally.ahead[i] / n for i in order if cars[i] != car},
        "events": table,
        "pairs": pair_table(events, table, tally),
        "stop_laps": stop_laps(tally),
        "scenarios": reached,
        "races": races_to_show(
            race, car, events, limits, seed, reached, rivals, table["with_target"]
        ),
    }


# Events


def event_list(cars, car: int, laps: int) -> list[Event]:
    """The events, in the order of the columns of `observe`."""
    found = [Event(LAP_1, car, f"{ordinal(i + 1)} after lap 1", "place") for i in range(len(cars))]
    for name in ("safety car", "VSC"):
        for third in range(3):
            first, last = _laps_of_third(third, laps)
            text = f"{name} starts on laps {first} to {last}"
            found.append(Event(ON_TRACK, None, text, f"{name} {third}"))
    found.append(Event(ON_TRACK, None, "no safety car and no VSC", None))
    rivals = [other for other in cars if other != car]
    found += [Event(RETIREMENTS, other, f"car {other} retires", f"out {other}") for other in rivals]
    for other in cars:
        for third in ("fastest", "slowest"):
            text = f"car {other} in the {third} third of its pace"
            found.append(Event(PACE, other, text, f"pace {other}"))
    for number in range(MOST_STOPS + 1):
        text = (
            f"{number}{' or more' if number == MOST_STOPS else ''} stop{'' if number == 1 else 's'}"
        )
        found.append(Event(DECISIONS, car, text, "stops"))
    for stop in range(MOST_STOPS):
        for block in range(laps // LAPS_TOGETHER + 1):
            first = max(block * LAPS_TOGETHER, 1)
            text = f"{ordinal(stop + 1)} stop on laps {first} to {(block + 1) * LAPS_TOGETHER - 1}"
            found.append(Event(DECISIONS, car, text, f"lap {stop}"))
    for stop in range(MOST_STOPS):
        for name in calibration.COMPOUNDS:
            text = f"{ordinal(stop + 1)} stop for {name.lower()}s"
            found.append(Event(DECISIONS, car, text, f"compound {stop}"))
    return found


def pace_limits(race, seed: int, n: int) -> np.ndarray:
    """Limits of the thirds of the pace drawn for each car, (2, C), from the first `n` races."""
    base = calibration.race_parameters(race.config, race.laps, seed, np.arange(n)).base
    return np.quantile(_relative(base), [1 / 3, 2 / 3], axis=0)


def _relative(base):
    """The paces of a race are drawn together, so each one counts against the mean of all."""
    return base - base.mean(axis=1, keepdims=True)


def _laps_of_third(third, laps):
    numbers = np.arange(1, laps + 1)
    mine = numbers[(numbers - 1) * 3 // laps == third]
    return mine[0], mine[-1]


def observe(race, car, events, limits, seed, scenarios) -> Observed:
    """Simulate some races, and see which events happen in each one."""
    state, policy, parameters = monte_carlo.set_up(race, seed, scenarios)
    n, cars = state.H.shape
    ours, laps = list(race.config["lap_time"]["base"]["cars"]).index(car), race.laps
    marks = np.zeros((n, cars, laps + 1), np.int8)
    result = simulate(state, policy, parameters, seed, scenarios, stops=marks)
    status, fitted = follow_track(state, policy, parameters, seed, scenarios, ours)
    each = np.arange(n)

    places = positions(state.H, state.alive)[:, ours] - 1
    pace = _relative(parameters.base)
    pace = np.stack([pace <= limits[0], pace >= limits[1]], axis=2).reshape(n, -1)

    made = marks[:, ours].astype(bool)
    number = made.sum(axis=1)
    stop_lap, compound = np.zeros((2, n, MOST_STOPS), np.int64)
    race_i, lap = np.nonzero(made)
    which = made.cumsum(axis=1)[race_i, lap] - 1
    counted = which < MOST_STOPS
    race_i, lap, which = race_i[counted], lap[counted], which[counted]
    stop_lap[race_i, which], compound[race_i, which] = lap, fitted[race_i, lap]

    by_lap = np.zeros((n, MOST_STOPS, laps // LAPS_TOGETHER + 1), bool)
    by_lap[race_i, which, lap // LAPS_TOGETHER] = True
    by_compound = np.zeros((n, MOST_STOPS, len(calibration.COMPOUNDS)), bool)
    by_compound[race_i, which, compound[race_i, which]] = True
    after_lap_1, stops = np.zeros((n, cars), bool), np.zeros((n, MOST_STOPS + 1), bool)
    after_lap_1[each, places], stops[each, np.minimum(number, MOST_STOPS)] = True, True
    columns = [
        after_lap_1, track_starts(status), ~status[:, 1:].any(axis=1)[:, None],
        np.delete(~result.finished, ours, axis=1), pace, stops,
        by_lap.reshape(n, -1), by_compound.reshape(n, -1),
    ]  # fmt: skip
    happened = np.concatenate(columns, axis=1)
    if happened.shape[1] != len(events):
        raise ValueError("the events are not those of this race")
    return Observed(happened, result.position, result.finished[:, ours], stop_lap)


def track_starts(status) -> np.ndarray:
    """Whether a safety car, and a VSC, starts in each third of the race, (N, 6)."""
    laps = status.shape[1] - 1
    starts = np.zeros((len(status), 6), bool)
    for kind, name in enumerate((SAFETY_CAR, VSC)):
        race, lap = np.nonzero((status[:, 1:] == name) & (status[:, :-1] != name))
        starts[race, 3 * kind + lap * 3 // laps] = True  # `lap` starts from 0 here
    return starts


def follow_track(state, policy, parameters, seed, scenarios, car):
    """Track status of each lap, (N, T + 1), as in `monte_carlo.track_statuses`, and the compound that the
    policy fits to `car` on each lap, or `NO_STOP`, while it is in the race. The policy does not look at
    the times, so nothing has to be simulated."""
    shape = (len(scenarios), parameters.laps + 1)
    status, fitted = np.zeros(shape, np.int8), np.full(shape, NO_STOP, np.int8)
    changes = np.ascontiguousarray(parameters.status_changes, dtype=float)
    tyres = tuple(np.array(x[:, car], np.int64) for x in (state.c, state.e, state.u))
    _follow_track(
        status, fitted, state.z.astype(np.int64), state.z_age.astype(np.int64), state.t, changes,
        np.uint64(seed), np.array(scenarios, np.int64), policy.actions, policy.plan[:, car], *tyres,
    )  # fmt: skip
    return status, fitted


@njit(parallel=True)
def _follow_track(
    status, fitted, z0, z_age0, first_lap, changes, seed, scenarios, actions, plan, c0, e0, u0
):
    for n in prange(len(scenarios)):
        z, z_age, c, e, u = z0[n], z_age0[n], c0[n], e0[n], u0[n]
        for t in range(first_lap, status.shape[1]):
            status[n, t] = z
            age, span = min(e, actions.shape[3] - 1), min(z_age, actions.shape[6] - 1)
            new = ACTION_COMPOUND[actions[plan[n], t, c, age, u, z, span]]
            if new != NO_STOP:
                if new != c:
                    u = 1
                c, e = np.int64(new), 0
                fitted[n, t] = new
            e += 1
            w = uniform(seed, scenarios[n], 0, t + 1, TRACK)
            after = track.next_status(w, z, z_age + 1, changes[n])
            z, z_age = after, z_age + 1 if after == z else 0


# Counts


def add(tally: Tally, seen: Observed, ours: int, wanted: int, scenarios) -> None:
    """Add some races to the counts."""
    reached = seen.position[:, ours] <= wanted
    groups = {"all": np.ones(len(reached), bool), "target": reached, "finish": seen.finished}
    groups["both"] = reached & seen.finished
    for name, group in groups.items():
        some = seen.happened[group].astype(np.float32)  # exact: at most `BATCH` in each cell
        tally.pairs[name] = tally.pairs[name] + np.rint(some.T @ some).astype(np.int64)
        tally.counts[name] += int(group.sum())
    tally.ahead = tally.ahead + (seen.position < seen.position[:, [ours]]).sum(axis=0)
    for name in tally.stop_laps:
        of_group = seen.stop_lap[groups[name]]
        counted = [np.bincount(column, minlength=LAST_LAP) for column in of_group.T]
        tally.stop_laps[name] = tally.stop_laps[name] + np.array(counted)
    tally.reached.append(np.asarray(scenarios)[reached].astype(np.int64))


def compare(both, event, target, n, looked=None) -> pd.DataFrame:
    """Rates of some events with the target and in general, from the counts of races with both, with the
    event, with the target, and of all of them.

    `clear` corrects the 5% of being wrong by the number of events `looked` at: by default, those that
    can be judged. An event that never comes with the target gets the interval of half a race, but
    whether it is clear comes from the exact probability of that.
    """
    both, event, target, n = np.broadcast_arrays(
        *(np.asarray(x, float) for x in (both, event, target, n))
    )
    with np.errstate(divide="ignore", invalid="ignore"):
        rate, general, reach = both / target, event / n, target / n
        expected = event * reach
        enough = expected >= EXPECTED
        p11 = np.maximum(both, 0.5) / n
        lift = p11 / (general * reach)
        variance = (1 / p11 - 1 / general - 1 / reach + 2 * lift - 1) / n
        error, middle = np.sqrt(np.maximum(variance, 0)), np.log(lift)
        ratio = rate / general
        low = np.where(both > 0, np.exp(middle - 1.96 * error), 0.0)
        high = np.exp(middle + 1.96 * error)
    judged = enough & (event < n) & (target < n)
    looked = max(int(judged.sum()), 1) if looked is None else looked
    limit = normal_quantile(1 - DOUBT / (2 * looked))
    clear = judged & (np.abs(middle) > limit * error)
    # Without any race with both, how likely that would be by chance is known.
    by_chance = np.exp(target * np.log1p(-np.minimum(general, 0.999999)))
    clear = np.where(both == 0, judged & (by_chance < DOUBT / (2 * looked)), clear)
    return pd.DataFrame(
        {
            "with_target": rate,
            "in_general": general,
            "ratio": ratio,
            "low": low,
            "high": high,
            "races": both.astype(np.int64),
            "importance": 100 * np.abs(rate - general),
            "enough": enough,
            "clear": clear,
        }
    )


def event_table(events, tally) -> pd.DataFrame:
    """One row per event. The decisions are only compared among the races where the car finishes."""
    decision = np.array([event.group == DECISIONS for event in events])

    def of(source, all_races, finishing):
        return np.where(decision, source[finishing], source[all_races])

    single = {name: np.diag(matrix) for name, matrix in tally.pairs.items()}
    rates = compare(
        of(single, "target", "both"),
        of(single, "all", "finish"),
        of(tally.counts, "target", "both"),
        of(tally.counts, "all", "finish"),
    )
    names = pd.DataFrame(
        {
            "group": [event.group for event in events],
            "car": pd.array([event.car for event in events], dtype=object),
            "event": [event.text for event in events],
            "decision": decision,
        }
    )
    return pd.concat([names, rates], axis=1)


def pair_table(events, table, tally) -> pd.DataFrame:
    """The pairs of events, both clearly more frequent with the target, that happen most often with it."""
    chosen = table["shown"] & table["clear"] & (table["ratio"] > 1)
    useful = np.flatnonzero(chosen)
    if tally.counts["target"] < ENOUGH:
        useful = useful[:0]
    rows = []
    for place, i in enumerate(useful):
        for j in useful[place + 1 :]:
            one, other = events[i], events[j]
            if (one.group, one.car) == (other.group, other.car):
                continue  # they would say almost the same
            finishing = DECISIONS in (one.group, other.group)
            reach, whole = ("both", "finish") if finishing else ("target", "all")
            both = tally.pairs[reach][i, j]
            if both >= PAIR_RACES:
                general = tally.pairs[whole][i, j]
                names = {"event": one.text, "and": other.text}
                rows.append((names, both, general, tally.counts[reach], tally.counts[whole]))
    if not rows:
        return pd.DataFrame()
    names, *counts = zip(*rows)
    pairs = pd.concat([pd.DataFrame(list(names)), compare(*counts)], axis=1)
    order = pairs.sort_values("with_target", ascending=False, kind="stable")
    return order.head(PAIRS).reset_index(drop=True)


def stop_laps(tally) -> pd.DataFrame:
    """How often each stop is made on each lap, with the target and in general, among the races where the
    car finishes."""
    stop, lap = np.nonzero(tally.stop_laps["finish"][:, 1:])
    both, all_ = (tally.stop_laps[name][stop, lap + 1] for name in ("both", "finish"))
    rates = {
        "with_target": both / max(tally.counts["both"], 1),
        "in_general": all_ / max(tally.counts["finish"], 1),
    }
    return pd.DataFrame({"stop": stop + 1, "lap": lap + 1} | rates)


def interval(times, n) -> dict:
    low, high = proportion_interval(times, n)
    return {"value": times / n, "low": float(low), "high": float(high)}


def races_needed(reached: int, n: int) -> dict | None:
    """Races to have `ENOUGH` that reach the target, with the range that the interval gives; only the
    `least` one if none has reached it. None if there are enough."""
    if reached >= ENOUGH:
        return None
    low, high = proportion_interval(reached, n)
    least = int(np.ceil(ENOUGH / high))
    if not reached:
        return {"least": least}
    return {
        "value": int(np.ceil(ENOUGH * n / reached)),
        "least": least,
        "most": int(np.ceil(ENOUGH / low)),
    }


# Races to look at


def races_to_show(race, car, events, limits, seed, reached, rivals, share) -> list[dict]:
    """The most typical races among those that reach the target, by the rule of the spec, and others at
    random, with the reason of each one. `share` is how often each event happens with the target."""
    if not len(reached):
        return []
    candidates = reached[:CANDIDATES]
    happened = observe(race, car, events, limits, seed, candidates).happened
    used = [i for i, event in enumerate(events) if event.car in (None, car, *rivals)]
    score = typical_scores([events[i] for i in used], happened[:, used])
    order = most_typical(score, candidates)
    found = []
    for rank, i in enumerate(order, 1):
        facts = [
            f"{events[j].text}, as in {share[j]:.0%}"
            for j in np.flatnonzero(happened[i])
            if events[j].question in ("place", "stops", "lap 0")
        ]
        why = f"typical, number {rank}: {'; '.join(facts)} of the races that reach the target"
        found.append({"scenario": int(candidates[i]), "why": why, "score": float(score[i])})
    others = np.setdiff1d(reached, candidates[order])
    random = np.random.default_rng([seed, len(reached)])
    for number in random.choice(others, min(AT_RANDOM, len(others)), replace=False):
        why = f"at random, among the other {len(others)} races that reach the target"
        found.append({"scenario": int(number), "why": why, "score": None})
    return found


def most_typical(score, numbers) -> np.ndarray:
    """The rows with the highest score; if level, the lowest number first. Rounding does not count."""
    return np.lexsort((numbers, -score.round(12)))[:TYPICAL]


def typical_scores(events, happened) -> np.ndarray:
    """How common is what happened in each race among all the races given: for each question, how often
    they give the same answer, averaged over the questions of a group and then over the groups."""
    share, questions = happened.mean(axis=0), {}
    for i, event in enumerate(events):
        if event.question is not None:
            questions.setdefault((event.group, event.question), []).append(i)
    groups = {}
    for (group, _), columns in questions.items():
        mine = happened[:, columns]
        none = ~mine.any(axis=1) * (1 - share[columns].sum())  # none of its events happened
        groups.setdefault(group, []).append(mine @ share[columns] + none)
    return np.mean([np.mean(answers, axis=0) for answers in groups.values()], axis=0)

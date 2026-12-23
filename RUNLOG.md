# RUNLOG

## Current State
<!-- Rewrite on closing each block; keep under ~30 lines. Remove superseded decisions and resolved risks. A block is `done` only after its review passes and the user approves it. -->
- **Blocks:** 1 to 4: done. 5 to 12: todo. Hungary and Spielberg are calibrated in `configs/`, and the core uses `car.py`.
- **Spec change (2026-12-23):** OpenF1 replaces FastF1, which now needs an F1TV subscription; Jolpica gives the first lap, missing times, and checks. Single-car functions are decorated with `@njit`.
- **Active decisions:** no more changes to the single-car model of Block 4.
- **Madring:** its hard tyres leave residuals of about +0.35 s near 7 laps of age and +0.55 s near 47, also with one effect per lap, and the line does not beat no degradation there.
- **Lapped cars:** the simulator does not model lapping, which costs a car about 1.3 s each time (median of the three races), so their simulated total time would be too low.
- **Open risks:** None of the three races (Hungary, Spielberg, and Madring 2026) had a safety car, only VSCs, so they cannot give the pit loss or the pace under a safety car; Block 5 needs another source. The simulated 90% intervals really cover about 80% (C2: 41 of 52 left-out stints in Hungary and 39 of 49 in Spielberg), so the simulator is too sure of its times: revisit it in Block 6 with real races. Its test is a strict expected failure: if it ever passes, `./check.sh` fails and the mark must be removed. The data cannot tell which compound is better, in either circuit: every difference in total time is within 1.6 errors of zero, so a recommended compound may depend on noise. The minimum of 10 clean laps for a car to have its own noise matters a lot for car 44 in Hungary: it has 12, so it keeps its own deviation of 0.215 s, but with a minimum of 13 it would take that of all the cars, 0.520 s. The pit loss under VSC comes from 5 stops per race, and there are few clean laps on softs in Spielberg (56). The core uses the green lap time also under a VSC or a safety car, until Block 5, where E1 to E4 must be repeated with its new draws. `torch` 2.16.0 conflicts with `cupy-cuda13x[ctk]` 14.3.0 (`nvidia-cublas`), so the `network` group is not in `pyproject.toml`; solve it before Block 9. `specs/engines.md` is revisited before Block 8 and `specs/pitwall.md` before Block 11.

## Log
Append one entry per closed block or fix: a heading plus 4 brief lines in plain language. When the log exceeds ~15 entries, move the oldest to `RUNLOG_ARCHIVE.md`, after making sure any decision still in force is in Current State.

### Entry Format
- **Date / Block:** [YYYY-MM-DD — Block X or Fix: name]
- **Touched:** [files created or modified]
- **Check:** [`./check.sh` result]
- **Assumed:** [decisions or assumptions made]
- **Risks:** [what could fail or needs attention next]

---

- **Date / Block:** 2026-12-23 — Setup
- **Touched:** `SPEC.md`, `specs/`, `docs/`, `Rules.md` (rules 13 to 26), `check.sh`, `.gitignore`, `RUNLOG.md`, `.claude/skills/optimize-for-gpu/` (third party, reviewed; see its `ORIGIN.md`)
- **Check:** `bash -n check.sh` passes. Not run: there is no code yet.
- **Assumed:** the default decisions in section 1 of `SPEC.md`.
- **Risks:** the models are not calibrated; the margins of C1 and C2 are set with the user after seeing the first fit.

- **Date / Block:** 2026-12-23 — Block 1: Validate libraries and data
- **Touched:** `pyproject.toml`, `pitwall/__init__.py`, `pitwall/io/` (`__init__.py`, `openf1_source.py`, `jolpica_source.py`), `tests/test_environment.py`, `reports/environment.md`, `specs/data.md` (laps without a stint)
- **Check:** `./check.sh` passes. The `internet` and `gpu` tests, run apart, pass too; after the review fixes only `./check.sh` and `internet` were run again.
- **Assumed:** exact versions pinned; CUDA libraries come from PyPI; 1 s pause between Jolpica pages, and on a 429 it waits for `Retry-After` and retries up to 5 times (1 s if the header is missing); "mostly present" means over 95% of sector times and gaps.
- **Risks:** both data sources are free public services and may change or limit requests; Block 3 stores the data on disk. Hitting Jolpica's hourly limit can mean a long silent wait. Three laps belong to no stint (car 77 lap 14, car 11 lap 49, car 81 lap 56): Block 3 must keep those rows, without compound or age.

- **Date / Block:** 2026-12-23 — Block 2: Contract and minimal core
- **Touched:** `pitwall/state.py`, `pitwall/rng.py`, `pitwall/core.py`, `tests/test_state.py`, `tests/test_rng.py`, `tests/test_core.py`, `specs/state.md` (approved text in Functions)
- **Check:** `./check.sh` passes (31 tests, E1 to E5 among them). The `gpu` test of the random numbers, run apart, passes too: same numbers as on the CPU; after the review fixes only `./check.sh` was run again.
- **Assumed:** Philox4x32-10, checked against its published answers; uniforms are never exactly 0 or 1. Times are constant, so `advance_lap` does not use `seed` or `scenarios` yet, and E1 to E4 get their randomness from a test policy that draws its actions. The track status and retirements do not change until Block 5. `advance_lap` rejects actions outside the list, also for retired cars.
- **Risks:** E1 to E4 must be repeated when the core draws its own random numbers (Blocks 4 and 5). Ordering retired cars by `H` assumes that more race time means more laps completed; it stops working if `H` is ever stored relative to the leader (an option in `specs/compute.md`).

- **Date / Block:** 2026-12-23 — Block 3: Lap table
- **Touched:** `main.py`, `pitwall/calibration.py`, `pitwall/io/files.py`, `pitwall/io/openf1_source.py` (gaps as text, pause between requests), `tests/test_data.py`
- **Check:** `./check.sh` passes (68 tests). D1 to D3 pass for Hungary, Spielberg, and Madring 2026: 0.000 s of difference in the 55 cars with an official time, no different positions, and no clean lap under a flag. The 11 retired cars have no official time and are not checked in D1. The `internet` tests, run apart, passed before the review fixes and were not run again; `gpu` was not run.
- **Assumed:** the clean lap, doubtful tyres, and `data` command decisions, now in `SPEC.md` and `specs/data.md`. After the review, no lap is clean if a car still running has no valid `H` at its start or end; a car counts as running up to the last lap it completed in the Jolpica results. This does not change the clean laps of the three races. A yellow flag in the pit lane does not affect the track status. Laps get a 0.5 s margin when placing messages, because `date_start` is off by up to 0.45 s. Races with a red flag are rejected. Clean laps: 652 of 1,432 in Hungary, 650 of 1,342 in Spielberg, 598 of 1,109 in Madring.
- **Risks:** D1 to D3 run on the local copy in `data/`, which is not in git: without it they are skipped, not failed. Few clean laps on softs in Madring (49) and Spielberg (77). Lapped cars as traffic are not detected, as they are out of scope.

- **Date / Block:** 2026-12-24 — Block 4: Single car
- **Touched:** `pitwall/car.py`, `pitwall/calibration.py`, `pitwall/core.py`, `pitwall/state.py` (new field `r` and parameters), `pitwall/rng.py` (new use for the parameters), `pitwall/io/files.py`, `main.py` (`calibrate` command), `configs/`, `reports/car.md`, `SPEC.md`, `specs/state.md`, `specs/car.md`, `specs/data.md` (approved text), `tests/test_car.py`, `tests/test_calibration.py`, `tests/test_core.py`, `tests/test_state.py`, `tests/test_data.py`
- **Check:** `./check.sh` passes: 118 tests, and the 2 of C2 fail as expected. Nine deliberate errors in `race_parameters` or in a config, each in a scratch copy, make the tests fail. The `gpu` tests of `car.py` and `rng.py`, run apart before the review fixes, passed; the `internet` tests were not run.
- **Assumed:** the numbers chosen by hand, listed with their reasons in `reports/car.md`. C3 is accepted as inconclusive. After the review, an unknown pit loss goes through `race_parameters` as a missing value with no error; the drawn parameters are the same up to rounding. `calibration.calibrate` builds the whole content of a config, so that the command and the test share it. Madring is not calibrated. Clean laps with the new rules: 609 in Hungary, 558 in Madring, 593 in Spielberg. The log-normal delay, the parabola, and the constant noise per stint were tried and dropped.
- **Risks:** the 90% intervals cover about 80%; the data cannot tell which compound is better; the minimum of 10 clean laps changes the noise of car 44 in Hungary a lot; the pit loss under a VSC comes from 5 stops per race, and there is none under a safety car.

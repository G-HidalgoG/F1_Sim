# SPEC — F1 Simulator and Pitwall (version 2)

> Active execution contract. Do not modify scope, files, or dependencies without prior approval.
> Link to planning notes using repo-relative paths only (never `[[wikilinks]]`).

## 1. Scope & Done Criteria
- **Goal:** a single core that simulates a race from any state to the end. It is used to run full races (Monte Carlo), a pitwall that recommends one action on each lap, and questions about a race: what has to happen, and what if.
- **Done criteria:** `main.py` simulates a full race with its report, and replays a past 2026 race giving a recommendation on each lap within the time limit, without using future data.
- **Out of scope:** rain, red flags, sprints, lapped cars as traffic, qualifying and practice, and simulation within the lap.

Default decisions, to be confirmed on approval:
- **Actions:** continue, or pit and fit soft, medium, or hard. The list can be extended.
- **Engine objective:** points for the final position plus a small term per position.
- **Calibration:** one 2026 circuit first, then two different ones.
- **Time limit per decision:** 5 s at the 95th percentile, excluding compilation, on the laptop (RTX 5070 with 8 GB, 32 GB of RAM, Linux Mint).

## 2. Allowed Baseline & Minimal File Tree
Workflow files allowed by default (do not flag in audits): `AGENTS.md`, `Rules.md`, `01_Discovery.md`, `02_Change.md`, `templates/`, `agents/`, `RUNLOG.md`, `RUNLOG_ARCHIVE.md`, `check.sh`, `.gitignore`, `README.md`, `.claude/skills/`, `specs/`, and `docs/`.

```text
main.py                    # entry point: data, race, calibrate, compare, pitwall, explain, story, whatif, ui
pyproject.toml
configs/                   # parameters per circuit and grid, in YAML, with their origin, and known limits
reports/                   # short results in Markdown
pitwall/
  state.py                 # state and actions
  rng.py                   # random numbers by key
  car.py                   # lap time and pit stop
  track.py                 # traffic, overtaking, neutralizations, retirements
  core.py                  # NumPy reference
  core_numba.py            # parallel CPU
  core_gpu.py              # GPU
  calibration.py           # from lap table to parameters
  monte_carlo.py           # full races and summary
  policies.py              # single-car table and rivals
  tracking.py              # from race data to state
  explain.py               # what goes together with reaching a target
  story.py                 # one race told in order
  whatif.py                # plans of a car against the real one
  engines/
    rollout.py             # M0, M1, and M2
    network.py             # M3 and M4
    tree.py                # M5
    compare.py             # comparison between engines
  io/
    openf1_source.py       # OpenF1 adapter, main source
    jolpica_source.py      # Jolpica adapter: checks and missing times
    live.py                # live adapter
    files.py               # YAML, local tables, and reports
    races.py               # a stored race, ready to simulate or to follow
ui/                        # visual interface: it imports from pitwall/, never the other way round
  server.py                # local server, only on 127.0.0.1
  tabs.py                  # list of tabs: one line for each one
  catalog.py               # circuits, drivers, and limits, read from the files
  options.py               # checks of the values received
  answers.py               # what each tab calculates
  gaps.py                  # gaps of a simulated race, read from the simulator
  jobs.py                  # one calculation at a time
  store.py                 # results, with the fingerprint of the config and the code
  static/                  # page: style.css is the whole look, page.css the layout, tabs/ one file per tab, panels/ one per panel of the pitwall
  fonts/                   # two open fonts, with their licenses
tests/                     # test_<module>.py, and test_environment.py
```

Ignored by git: `data/`, `models/`, and `results/`.

## 3. Modules & Contracts
Keep one thin entry point: `main.py`.

`python main.py data --circuit <circuit>` downloads a race if it is not stored, builds its lap table, and prints the D1 and D2 checks. `python main.py data --seasons` does the same with the neutralizations and retirements of 2023 to 2026, with the circuit of each race, and prints how many there are per season and the check of the rates per circuit (`specs/race.md`). `--refresh` downloads them again. `main.py` holds the name of each circuit in both sources.

`python main.py calibrate --circuit <circuit>` fits the parameters of a stored race, those of a single car and those of a race with rivals, and writes them in `configs/`, with their unit, origin, error, and correlations. If the check of the rates per circuit favours them, it also writes the multipliers of the circuit. It also needs the seasons and the reference races listed in `main.py`: nine for what a neutralization does (seven with a safety car, plus Hungary and Spielberg), and five for the pit loss under a VSC of the circuits with fewer than 5 stops of their own (Hungary, Madring, Silverstone, Spa, and Spielberg). The calibrated circuits are Hungary, Spielberg, Austin, and Catalunya. A circuit is accepted only if C1 passes, no parameter is missing or stuck at a limit, and `race`, `compare`, and `pitwall` run in full. These files are not edited by hand.

`python main.py race --circuit <circuit>` simulates `-N` races from the real grid with the file of the circuit and prints, per car, the probability of each position, the means with their error, and the stops. The cars without clean laps in that race are not in the file and do not race. `--scenario <number>` prints every lap of one race instead, and `--validate` compares with the real result, with the pace of the cars from the other stored races (`specs/monte_carlo.md`). `--stops` compares the stops with those of the real race (P4), with 200 races (`specs/policies.md`). `--seed` changes the random numbers. It needs the stored races and the seasons.

`python main.py compare --circuit <circuit>` compares the engines M1 and M2 with the base policy, M0, in 160 simulated races, and prints the difference of the mean value with its interval, the same in places, M2 against M1, and the time per decision (`specs/engines.md`). `--reality easy_traffic` and `--reality wider_errors` change what really happens, but not what the engine believes. `--car <number>` prints instead one race lap by lap with M2, next to the same race with the base policy; `--scenario <number>` chooses the race. `--checks` prints X3 and X8. `--races`, `--engines`, and `--time` change the number of races, the engines, and the time limit per decision. `--seed`, between 0 and 2^32 - 2, changes the races. It needs the same data as `race`.

`python main.py pitwall --race <circuit> --car <number>` follows the stored race of 2026 of one of the calibrated circuits with one car, and prints one row per lap: position, gaps, tyre and age, track status, the position in which the car would come out if it stopped, the action that M2 recommends, its advantage with its error, the second option, what M2 says with easy traffic, whether both agree, what the team did, and the cars with doubtful data. It says on screen that the parameters of the circuit come from the same race. `--time` is the limit per lap and `--seed`, between 0 and 2^32 - 2, changes the simulations. The decisions are saved in `results/pitwall/`, and `--repeat <lap>` takes one of them again and says whether it gives the same. It needs the stored races.

`python main.py explain --circuit <circuit> --car <car> --target <target>` simulates `-N` races (100,000 by default) from the real grid, and compares those where the car reaches the target (`win`, `podium`, `points`, or a position or better) with all of them: how often each event of luck and each decision happens in both, their ratio with its interval, and the most common pairs. It warns when fewer than 1,000 races reach the target. It says on screen that this shows what goes together with the result, not what causes it. It saves the numbers of the races that reach the target, and shows 5 of them: the 3 most typical ones, chosen by a fixed rule, and 2 at random, with the reason of each one.

`python main.py story --circuit <circuit> --car <car> --scenario <number>` tells one of those races in order, in short sentences: the start, every position the car gains or loses, to whom and why, its stops, the safety cars and VSCs, the stops and retirements of the rivals close to it, and the result. `--all` tells the whole race. It is the race that `explain` counted if `--seed` and `--pace` are the same. It says on screen that it is a simulated race.

`python main.py whatif --circuit <circuit> --car <car> --from-lap <lap> --plan "20:H,38:M"` compares a plan of the car with what it really did, from the real state at that lap or from the grid, with the same random numbers, in `-N` races (20,000 by default). `--rivals` chooses whether the rivals follow their policy (`policy`) or their real stops (`real`), and `--track` whether the neutralizations are drawn (`drawn`) or those of the race (`real`), with one status per lap for all the cars. By default both are `real` with `--pace race`, and `policy` and `drawn` with `--pace before`. `--search` tries every plan of one or two stops instead, orders them by the probability of the `--target`, and repeats the best 20 with new random numbers. The full search always draws the neutralizations: the real ones are only used for the 20 best plans and for a plan given by hand. The 20 best plans and a plan given by hand are repeated with the easy traffic, and those that depend on the traffic model are marked.

In the three, `--pace race` (the default) uses the pace of the race itself and `--pace before` the one known before it, and the screen says which. `--seed` changes the random numbers. The answers are saved as JSON in `results/questions/`. They need the same data as `race` and `pitwall` (`specs/questions.md`).

`python main.py ui` opens the visual interface in the browser: what has to happen, full races, and the pitwall of a past race, on one lap chart (`specs/ui.md`). `--port` changes the port, and `--no-browser` only starts the server. The results are stored in `results/ui/`.

If the traffic loss of a circuit is zero or negative, the circuit is accepted, but its report and `calibrate`, `race`, `compare`, and `pitwall` say that M2 will add little there. The same commands say the known limits of a circuit: that Catalunya is less reliable, and that in Austin M2 is not shown to beat the base policy.

Specs, one per area. Open only the ones the block asks for:
- [State](./specs/state.md) — common contract: state, actions, interface, and randomness. It prevails over the others.
- [Data](./specs/data.md) — sources, cleaning, and calibration.
- [Car](./specs/car.md) — lap time and pit stop.
- [Race](./specs/race.md) — rivals, traffic, overtaking, and neutralizations.
- [Compute](./specs/compute.md) — NumPy, Numba, GPU, and timing.
- [Monte Carlo](./specs/monte_carlo.md) — full races and validation.
- [Policies](./specs/policies.md) — base policy and rivals.
- [Engines](./specs/engines.md) — decision engines and their comparison.
- [Pitwall](./specs/pitwall.md) — race tracking and recommendation.
- [Questions](./specs/questions.md) — what has to happen, and what if.
- [Visual interface](./specs/ui.md) — layout, tabs, structure, and tests.

| Module | Type (logic / I/O) | Input | Output |
| --- | --- | --- | --- |
| `pitwall/rng.py` | logic | seed, scenario, car, lap, use | uniform |
| `pitwall/car.py` | logic | compound, age, lap, parameters | seconds |
| `pitwall/track.py` | logic | gaps, arrival times, track, parameters | seconds and events |
| `pitwall/core*.py` | logic | state, policy, parameters, seed | result |
| `pitwall/calibration.py` | logic | lap table | parameters with their error |
| `pitwall/monte_carlo.py` | logic | state, parameters, N | counts |
| `pitwall/policies.py` | logic | parameters | action table |
| `pitwall/engines/*` | logic | state, car, model, time, seed | recommendation |
| `pitwall/tracking.py` | logic | raw tables of a race, moment, car, parameters | state, corrected pace, recommendation with both models of traffic, and position after pitting |
| `pitwall/explain.py` | logic | race, car, target, N, seed | counts and ratios of the events, and the races to look at |
| `pitwall/story.py` | logic | every lap of a race, car | the moments of the race, as data and as text |
| `pitwall/whatif.py` | logic | state, car, plans, rivals, parameters, seed | comparison with the real plan, and plans in order |
| `pitwall/io/*` | I/O | network or disk | tables and files |
| `ui/*` | entry point | requests of the page | results of the other modules, as JSON |

`car.py`, `track.py`, and `rng.py` are single-car functions, written once, decorated with `@njit`, and called the same way by every version of the core. The fallback, if Block 1 shows that this fails, is in `specs/compute.md`.

## 4. Dependencies & Adapters
- **Approved libraries (closed list):** `numpy` (pinned to 2.4.6: `numba-cuda` 0.30.4 uses `np.row_stack`, missing in NumPy 2.5), `scipy`, `numba` — computation; `pandas`, `pyarrow` — local tables; `pyyaml` — parameters; `matplotlib` — plots; `pytest`, `ruff` — checks. Optional group `gpu`: `numba-cuda`, `cupy`. Optional group `network`: `torch`.
- **External APIs/SDKs:** OpenF1 (`requests`), main source — `io/openf1_source.py`; Jolpica (`requests`), checks and missing times — `io/jolpica_source.py`; live source, to be decided — `io/live.py`.

## 5. Blocks
Build one block at a time, in the order they are listed (Block 13 goes between 5 and 6, and Blocks 15 and 14, in that order, between 8 and 9), unless the user asks to run independent blocks in parallel. The codes (E1, D1...) are the tests described in each `specs/` file.

### Block 1 — Validate libraries and data
- **Goal:** confirm what the spec takes for granted before building on it.
- **Depends on:** none
- **Context:** `specs/data.md`, `specs/compute.md`
- **Files:** `pyproject.toml`, `pitwall/__init__.py`, `pitwall/io/__init__.py`, `pitwall/io/openf1_source.py`, `pitwall/io/jolpica_source.py`, `tests/test_environment.py`, `reports/environment.md`
- **Done when:** the report says, with evidence, whether: OpenF1 gives laps, sectors, compound, age, gaps, pit stops, and race control messages for the 2026 Hungarian race; how many laps Jolpica has for it, whether they match OpenF1, and whether it covers the missing times; an `@njit` function that calls another one gives the same integers called from Python, in parallel on the CPU, and from a `numba-cuda` kernel, or else the fallback in `specs/compute.md` does; CuPy works. A GPU failure is noted and does not block.
- **Parallel subtasks (optional):** none

### Block 2 — Contract and minimal core
- **Goal:** state, actions, randomness, and `advance_lap` with constant times.
- **Depends on:** 1
- **Context:** `specs/state.md`
- **Files:** `pitwall/state.py`, `pitwall/rng.py`, `pitwall/core.py`, `tests/test_state.py`, `tests/test_rng.py`, `tests/test_core.py`
- **Done when:** E1 to E5.
- **Parallel subtasks (optional):** none

### Block 3 — Lap table
- **Goal:** download, clean, and store the chosen races.
- **Depends on:** 1
- **Context:** `specs/data.md`, `pitwall/io/`
- **Files:** `pitwall/io/openf1_source.py`, `pitwall/io/jolpica_source.py`, `pitwall/io/files.py`, `pitwall/calibration.py`, `main.py`, `tests/test_data.py`
- **Done when:** D1 to D3.
- **Parallel subtasks (optional):** none

### Block 4 — Single car
- **Goal:** calibrated lap time and pit stop. Do not go further until it matches real data.
- **Depends on:** 2, 3
- **Context:** `specs/state.md`, `specs/data.md`, `specs/car.md`
- **Files:** `pitwall/car.py`, `pitwall/calibration.py`, `pitwall/core.py`, `pitwall/state.py`, `pitwall/rng.py`, `pitwall/io/files.py`, `main.py`, `configs/`, `tests/test_car.py`, `tests/test_calibration.py`, `tests/test_core.py`, `tests/test_state.py`, `tests/test_data.py`, `reports/car.md`
- **Done when:** D4 and C1 to C4.
- **Parallel subtasks (optional):** none

### Block 5 — Race with rivals
- **Goal:** traffic, overtaking, neutralizations, and retirements, in the NumPy reference.
- **Depends on:** 4
- **Context:** `specs/state.md`, `specs/car.md`, `specs/race.md`, and the "What is calibrated" section of `specs/data.md`
- **Files:** `pitwall/track.py`, `pitwall/core.py`, `pitwall/calibration.py`, `configs/`, `tests/test_track.py`, `tests/test_race.py`, `reports/race.md`, `pitwall/state.py`, `main.py`, `pitwall/io/openf1_source.py`, `pitwall/io/jolpica_source.py`, `pitwall/io/files.py`, `tests/test_calibration.py`, `tests/test_data.py`
- **Done when:** R1 to R7. R1 checks that pitting costs positions.
- **Parallel subtasks (optional):** none

### Block 13 — Neutralization rate per circuit
- **Goal:** multipliers per circuit for safety cars and VSCs, or a measured reason to keep the common rate. A negative result also closes it.
- **Depends on:** 5. To be built before Block 6.
- **Context:** `specs/race.md`, `specs/data.md`
- **Files:** `pitwall/calibration.py`, `pitwall/io/openf1_source.py`, `pitwall/io/files.py`, `main.py`, `configs/`, `tests/test_track.py`, `tests/test_calibration.py`, `tests/test_race.py`, `reports/race.md`
- **Done when:** R8 and R9 pass, R6 still passes, and the report gives, for each kind of event, the spread `s`, the gains, the decision, and the weight and multiplier of each circuit.
- **Parallel subtasks (optional):** none

### Block 6 — Numba and full races
- **Goal:** parallel CPU core and Monte Carlo report. First use finished.
- **Depends on:** 5, 13
- **Context:** `specs/state.md`, `specs/compute.md`, `specs/monte_carlo.md`
- **Files:** `pitwall/core_numba.py`, `pitwall/monte_carlo.py`, `pitwall/calibration.py`, `pitwall/io/jolpica_source.py`, `pitwall/io/files.py`, `main.py`, `tests/test_numba.py`, `tests/test_monte_carlo.py`, `tests/test_track.py`, `reports/timings.md`, `reports/validation.md`
- **Done when:** N1 to N3 and M1 to M3.
- **Parallel subtasks (optional):** none

### Block 7 — GPU
- **Goal:** GPU core and a measured criterion for when to use it. It can be postponed: no block depends on it.
- **Depends on:** 6
- **Context:** `specs/state.md`, `specs/compute.md`, `reports/environment.md`, and the skill `.claude/skills/optimize-for-gpu/SKILL.md`
- **Files:** `pitwall/core_gpu.py`, `tests/test_gpu.py`, `reports/timings.md`
- **Done when:** N4 and a table of times against Numba for several N.
- **Parallel subtasks (optional):** none

### Block 8 — Base policy and rivals
- **Goal:** single-car table, and the policy of the rivals in full races.
- **Depends on:** 6
- **Context:** `specs/state.md`, `specs/policies.md`, `specs/monte_carlo.md`, and the "Tests" section of `specs/race.md`
- **Files:** `pitwall/policies.py`, `pitwall/core_numba.py`, `pitwall/monte_carlo.py`, `main.py`, `tests/test_policies.py`, `tests/test_numba.py`, `tests/test_monte_carlo.py`, `tests/test_race.py`, `reports/race.md`, `reports/validation.md`, `reports/timings.md`
- **Done when:** P1 to P5; N1, N2, M1, and M2 still pass with the new table; and R6 and M3 are repeated with this policy instead of the provisional one, without changing their margins or adjusting anything afterwards.
- **Parallel subtasks (optional):** none

### Block 15 — Track status known before deciding
- **Goal:** the policies know the status of the lap about to run, in both cores and in the table.
- **Depends on:** 8. To be built before Block 14.
- **Context:** `specs/state.md`, `specs/policies.md`, `specs/race.md`, `specs/monte_carlo.md`
- **Files:** `pitwall/state.py`, `pitwall/core.py`, `pitwall/core_numba.py`, `pitwall/policies.py`, `pitwall/monte_carlo.py`, `main.py`, `tests/test_core.py`, `tests/test_race.py`, `tests/test_numba.py`, `tests/test_policies.py`, `tests/test_monte_carlo.py`, `reports/race.md`, `reports/validation.md`, `reports/timings.md`
- **Done when:** E6 passes; E1 to E4, N1, N2, R1 to R7, R9, P1 to P3, M1, and M2 still pass; the two checks against the code of Block 8 hold; and P4, R6, M3, and the times are repeated, without changing their margins or adjusting anything afterwards.
- **Parallel subtasks (optional):** none

### Block 14 — Rollout engines
- **Goal:** engines M0, M1, and M2, and comparison between engines. A well-measured negative result also closes it.
- **Depends on:** 15. To be built before Block 9.
- **Context:** `specs/state.md`, `specs/policies.md`, `specs/engines.md`
- **Files:** `pitwall/engines/__init__.py`, `pitwall/engines/rollout.py`, `pitwall/engines/compare.py`, `main.py`, `tests/test_rollout.py`, `tests/test_compare.py`, `reports/engines.md`
- **Done when:** X1 to X4, X8, and the comparison of M0, M1, and M2 in Hungary and Spielberg, with its intervals and the two other realities.
- **Parallel subtasks (optional):** none

### Block 9 — Neural network engines
- **Goal:** M3 and M4, compared with M2 at equal compute time. Experiment: a well-measured negative result also closes it.
- **Depends on:** 14
- **Context:** `specs/state.md`, `specs/compute.md`, `specs/engines.md`
- **Files:** `pitwall/engines/network.py`, `tests/test_network.py`, `reports/network.md`
- **Done when:** X5 and X6, and the comparison with M2 with its interval.
- **Parallel subtasks (optional):** none

### Block 10 — Tree search
- **Goal:** M5, compared with M2 at equal compute time. Same closing criterion as Block 9.
- **Depends on:** 14
- **Context:** `specs/state.md`, `specs/engines.md`
- **Files:** `pitwall/engines/tree.py`, `tests/test_tree.py`, `reports/tree.md`
- **Done when:** X7, and the comparison with M2 with its interval.
- **Parallel subtasks (optional):** none

### Block 11 — Pitwall with a past race
- **Goal:** follow a past race lap by lap and give recommendations. Second use finished.
- **Depends on:** 14
- **Context:** `specs/state.md`, `specs/data.md`, `specs/engines.md`, `specs/pitwall.md`
- **Files:** `pitwall/tracking.py`, `pitwall/io/files.py`, `main.py`, `tests/test_tracking.py`, `reports/pitwall.md`
- **Done when:** W1 to W4.
- **Parallel subtasks (optional):** none

### Block 12 — Live pitwall
- **Goal:** replace the source with a live one. Show the age of the latest data, which only makes sense live. The source is chosen beforehand with `02_Change.md`.
- **Depends on:** 11
- **Context:** `specs/state.md`, `specs/pitwall.md`
- **Files:** `pitwall/io/live.py`, `main.py`, `tests/test_live.py`
- **Done when:** W5.
- **Parallel subtasks (optional):** none

### Block 16 — What has to happen
- **Goal:** `explain`: say what goes together with a car reaching a target, with its errors. `story`: tell one of those races.
- **Depends on:** 11, 15
- **Context:** `specs/state.md`, `specs/monte_carlo.md`, `specs/questions.md`
- **Files:** `pitwall/explain.py`, `pitwall/story.py`, `pitwall/io/files.py`, `main.py`, `tests/test_explain.py`, `tests/test_story.py`, `reports/questions.md`
- **Done when:** Q1 to Q6 and Q15 to Q17; the report has one example per circuit; and `race` and `pitwall` print the same as before.
- **Parallel subtasks (optional):** none

### Block 17 — What if
- **Goal:** `whatif`: compare a plan with the real one, and find the best plans, with their errors and whether they depend on the traffic model.
- **Depends on:** 16
- **Context:** `specs/state.md`, `specs/policies.md`, `specs/engines.md`, `specs/pitwall.md`, `specs/questions.md`
- **Files:** `pitwall/whatif.py`, `main.py`, `tests/test_whatif.py`, `reports/questions.md`
- **Done when:** Q7 to Q14; the report has one plan and one search per circuit, with their times; and `race` and `pitwall` print the same as before.
- **Parallel subtasks (optional):** none

### Block 18 — Visual interface
- **Goal:** `ui`: the answers of `explain`, `story`, `race`, and `pitwall` in the browser, without new models.
- **Depends on:** 16
- **Context:** `specs/ui.md`, `specs/questions.md`, `specs/pitwall.md`
- **Files:** `ui/`, `tests/test_ui.py`, `main.py`, `pitwall/io/races.py`, `pitwall/io/files.py`, `pitwall/io/openf1_source.py`, `pitwall/tracking.py`, `pitwall/monte_carlo.py`, `pitwall/story.py`, `configs/known_limits.yaml`, `pyproject.toml`, `README.md`
- **Done when:** U1 to U15; each tab has been opened in a browser and corrected; and the other commands print the same as before.
- **Parallel subtasks (optional):** none

Blocks 9 and 10 are independent of each other and can run in parallel. Blocks 16 and 17 do not depend on 7, 9, 10, or 12, nor these on them.

## 6. Final Smoke Test
- **Run:** `python main.py race --circuit <circuit> -N 10000` and `python main.py pitwall --race <circuit> --car <number>`
- **Expected:** the first gives a report with probabilities per position that add up to 1. The second goes through every lap with one recommendation per lap, within the time limit. Once Block 12 is done, the second is repeated with the live source.

# RUNLOG

## Current State
<!-- Rewrite on closing each block; keep under ~30 lines. Remove superseded decisions and resolved risks. A block is `done` only after its review passes and the user approves it. -->
- **Blocks:** 1 and 2: done. 3 to 12: todo.
- **Spec change (2026-12-23):** OpenF1 replaces FastF1, which now needs an F1TV subscription; Jolpica gives the first lap, missing times, and checks. Single-car functions are decorated with `@njit`.
- **Active decisions:** none outside `SPEC.md` and `specs/`.
- **Open risks:** E1 to E4 must be repeated in Blocks 4 and 5, when the core draws its own random numbers; today their randomness comes from a test policy. Data was checked with one race only (Hungary 2026). `torch` 2.16.0 conflicts with `cupy-cuda13x[ctk]` 14.3.0 (`nvidia-cublas`), so the `network` group is not in `pyproject.toml`; solve it before Block 9. `specs/engines.md` is revisited before Block 8 and `specs/pitwall.md` before Block 11.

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

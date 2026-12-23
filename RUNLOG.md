# RUNLOG

## Current State
<!-- Rewrite on closing each block; keep under ~30 lines. Remove superseded decisions and resolved risks. A block is `done` only after its review passes and the user approves it. -->
- **Blocks:** 1: in progress, its files are not committed yet. 2 to 12: todo.
- **Spec change (2026-12-23):** OpenF1 replaces FastF1, which now needs an F1TV subscription; Jolpica gives the first lap, missing times, and checks. Single-car functions are decorated with `@njit`.
- **Active decisions:** none outside `SPEC.md`.
- **Open risks:** availability of 2026 data and GPU support, both checked in Block 1. `specs/engines.md` is revisited before Block 8 and `specs/pitwall.md` before Block 11.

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

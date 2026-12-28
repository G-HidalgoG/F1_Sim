# Core Rules

Follow these rules strictly on every task. They apply regardless of programming language or AI provider.

## Architecture & Modularity

1. **Separate I/O from logic:** Do not put I/O operations (disk, database, network, terminal/CLI) inside business logic or data transformation functions. Keep orchestration between I/O and logic in a thin entry point only.
2. **Single responsibility (~45-line alert):** Keep each function focused on one responsibility. If a function exceeds ~45 lines or 3 levels of nesting, extract independent steps or briefly justify why keeping it together is clearer. Do not create artificial single-use micro-functions.
3. **Simple explicit contracts:** Communicate between modules through explicit inputs and outputs using a single entry point per module as defined in `SPEC.md`. Use plain functions or classes; do not access another module's internals or shared global state.
4. **No premature abstractions:** Do not introduce wrappers, factories, layers, or generic configuration for problems not present in `SPEC.md`.
5. **Contained adapters:** Isolate external services, APIs, SDKs, or unfamiliar/fragile integrations in one small adapter module with a clear input/output interface and a 2-line summary of what it does inside. Do not scatter its calls across the codebase, and do not wrap core approved libraries listed in `SPEC.md`.

## Scope, Autonomy & Transparency

6. **Closed contract (`SPEC.md`):** Do not create new files, change the directory structure, or add dependencies outside `SPEC.md` without prior approval.
7. **Scoped edits only:** Modify only the requested block. Do not refactor or clean up unrelated code.
8. **Autonomy by impact:** Decide internal implementation details independently (local names, small helpers, standard error handling) and note relevant choices in `RUNLOG.md`. Ask before proceeding only when ambiguity affects architecture, scope, file structure, dependencies, module interfaces, or trade-offs with significant cost or risk.
9. **Traceable `RUNLOG.md`:** On closing each block, rewrite **Current State** (block status, active decisions, open risks) so a new session can continue from it, and append 4 brief lines to the log in plain language:
   - **Touched:** files created or modified.
   - **Check:** `./check.sh` result.
   - **Assumed:** decisions or assumptions made.
   - **Risks:** what could fail or needs attention next.

## Safety Brakes & Verification

10. **Stop after 2 failures:** If the same error or test fails twice in a row, stop immediately and ask for review. Do not loop on speculative patches.
11. **Secrets & privacy:** Never hardcode credentials, API keys, or tokens, commit `.env` files, or write sensitive data or raw dumps into code or logs.
12. **Mandatory gate:** Never mark a task complete until `./check.sh` passes cleanly and `git status` shows no stray or temporary files (e.g., `fix_v2.py`, debug dumps).

## Project Rules — F1

### Model
13. **One owner per quantity:** Accumulated time is updated; order and gaps are computed from it and never stored.
14. **A single lap time function** for planning, simulating, and deciding.
15. **Parameter origin:** Every parameter in `configs/` states its unit and origin: `data`, `paper`, or `assumption`. Never add quantities with different units.
16. **No patches:** When something behaves oddly, first reproduce it with the smallest possible test. Do not add a constant to hide it. The undercut and chain reactions are never coded as rules.

### Tests & Compute
17. **Effects in a full race:** Each physical effect has a test that increases it and checks that the result changes in the expected direction.
18. **Statistical tests:** They fix the seed, sample size, and margin, and explain where the margin comes from.
19. **Readable reference:** The NumPy version is not optimized. The others are compared against it. Compiled cores may exceed ~45 lines if splitting the function hurts clarity or measured time.
20. **Measure before optimizing:** Report times without compilation and with the machine they were measured on.

### Engines
21. **No looking ahead:** An engine never uses the random numbers of the race it is playing, nor data from after the current lap.
22. **Fair comparison:** Same compute time and same scenarios. Do not claim one engine is better without the interval of the difference.

### Git
23. **`main` always works:** `./check.sh` passes on `main` at every commit. Each new block is built in its own branch, created from `main`, and never directly on `main`. Exceptions: Blocks 16 and 17 are both built in `questions`, and Block 18 in `ui`, created from `questions`.
24. **Commit and push:** When a block is ready for review, commit it and push it to its own branch, without asking again; do the same with the corrections of the review and the closing edits. This prevails over the "without committing" of `agents/builder.md`. Outside a block, commit only a fix or a spec change that the user has approved. Before each push, `./check.sh` must pass (except for spec-only changes) and `git status` must show no stray files. Never use `--force`, create remotes, or rewrite pushed commits. If the push fails, report it and stop.
    - **Merge only with approval:** Merge a branch into `main`, and push `main`, only when the user approves that block. Being ready, or having passed its review, is not an approval. If `main` has moved, first merge `main` into the branch and run `./check.sh` again there.
25. **Messages:** One short line saying what was done, e.g. `Block 3: lap table`. No signatures or co-authors.

### Language
26. **English only in the repository:** Code, names, comments, docs, reports, `RUNLOG.md`, and commit messages are in English. In chat, reply in the language the user writes in.

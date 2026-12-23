# Lessons from f1_sim for version 2

`f1_sim` is not reused: version 2 is written from scratch. This document records what worked, what failed, and what to require so that it does not happen again.

It is organized by `specs/` file. When building a block, reading **Root causes** and that block's section is enough. It is supporting material: if anything differs from `specs/`, `specs/` prevails.

The errors were verified by reading or running the code, except those marked (*), which come from the project's documentation. The figures are for the Hungaroring with the original configuration.

## Root causes

**1. The same data stored in two places.** Accumulated time was kept in one place, and order and gaps in another. The pit stop only changed the first, which nothing read. Result: pitting cost no positions. With tactics disabled, 40 races with a loss of 21 s and with one of 500 s came out identical.
→ Each quantity has a single owner. Everything else is computed from it.

**2. Symptoms were patched.** With free pit stops, cars pitted at absurd moments. Margins, ramps, caps, cooldowns, and biases were added without looking for the cause.
→ When something behaves oddly, first explain it with a minimal test. No constant is added without that explanation.

**3. Tests checked parts, not behaviour.** There were 13 test files. One verified that the pit function returned the correct loss; none verified that the loss changed the race.
→ Each physical effect needs a full-race test: if I increase it, the result changes in the expected direction.

**4. The planner and the race used different models.** The planner knew the soft is faster; the race did not.
→ A single lap time function, used by everyone.

**5. Parameters that looked like data but were assumptions.** Many constants were chosen by hand and mixed with the calibrated ones.
→ Every parameter carries its origin: data, paper, or assumption. Assumptions are listed separately.

**6. Broken tests nobody noticed.** `test_fase7.py` and `test_fase12.py` fail with the delivered code: the behaviour was changed and they were not reviewed.
→ `check.sh` runs the tests when closing each block.

## For specs/state.md

Keep:
- Master seed with independent generators per replica: same result with one or several processes.
- Separate generators per subsystem.

Fix:
- Within each subsystem, numbers were consumed in order, so a different decision shifted the following ones. Identify them by scenario, car, lap, and type of draw.
- The race could only begin at the start. It must be able to begin from any state.
- Some state classes were defined and never used. Do not create unused structures.

Tests:
- Order and gaps always match the accumulated time.
- Simulating the whole race, or stopping halfway and resuming from the saved state, gives the same result.
- Changing one car's action does not change the draws of the others.

## For specs/data.md

Keep:
- The driver list comes from the entry list, not from who set a time.
- Warn when a parameter is estimated from few samples.
- Compare qualifying pace with race pace.

Fix:
- Base pace came from qualifying. It must come from race pace.
- Degradation claimed to remove the fuel effect and did not, so it came out lower than the real one.
- Negative slopes were discarded, which shifts the median upwards.
- The tyre window was estimated from stint length, which depends on strategy.
- The green track filter accepted laps with a partial yellow flag.
- Overtaking was fitted with lap time differences, without the real gap. FastF1 gives the crossing time at the line and at each sector, and the gap comes from there.

Tests:
- Recover known parameters from data simulated with them.

## For specs/car.md

Keep:
- Lap time as a sum: base, fuel, tyre, traffic, and noise.
- Pit stop time with a physical minimum and a long tail towards slow stops.

Fix:
- Three-phase degradation with a cliff. A medium went from losing 1.2 s per lap at 20 laps to 11.7 s at 25. Start from a line or parabola per compound, fitted to real stints, and add the cliff only if the data calls for it.
- The scale per circuit affected the linear part, not the cliff.
- The pace advantage of each compound is missing.
- Aggressiveness aged the tyre in two ways at once.
- Dirty air, measured in seconds, was added to tyre age, measured in laps. Watch the units.

Tests:
- The time per lap of a real stint falls within the simulated range.
- With new tyres, soft faster than medium and medium faster than hard.

## For specs/race.md

Keep:
- Overtaking probability that grows with the pace difference and depends on the circuit.
- Resolve overtakes in a fixed order.
- Distinguish mechanical retirements from crashes, and let each one neutralize the race.

Fix:
- The leader received maximum dirty air because its gap is 0. A car with nobody ahead has no gap.
- Dirty air jumped suddenly below 1 s.
- Under VSC the pace did not drop. Cars must go slower and keep the gaps.
- There was no full safety car, which bunches up the cars.
- The model used DRS. It does not exist in 2026; there is Overtake Mode. Earlier data cannot be used as is for overtaking.
- The crash probability was calibrated for about 40 attempts per race and applied to hundreds (*). Calibrate with the number of times the code evaluates it.

Tests:
- Increasing the pit loss costs positions.
- Overtakes, retirements, and neutralizations per race, compared with real races.

## For specs/policies.md and specs/engines.md

Keep:
- The single-car planner: try combinations of compounds and laps with accumulated cost. It is useful to cross-check the base policy table.
- Sensitivity to bringing the stop forward or delaying it a few laps.

Fix:
- The in-race decision converted seconds into positions with a fixed rule of 1 s per position. It must simulate the race with its rivals.
- Undercut and domino effect were hand-written rules. In version 2 they are not coded: they must appear on their own if the tyre, traffic, and pit stop models are correct.
- Driver aggressiveness decided pace, compound, and pit stops at once. Separate it or remove it.
- Already known errors (*): multi-stop plans truncated to one stop, all cars pitting at once, and repeated stops due to a misclassification.

Tests:
- An undercut with very worn tyres gains time; with fresh tyres it does not.
- A multi-stop plan executes every stop and respects the compound rule.

## For specs/monte_carlo.md

Keep:
- Store only position frequencies, not every race.
- Export summaries per batch to inspect pit stops and positions.

Fix:
- A race took about 0.08 s on one core. That is slow for the pitwall: simulate many races at once instead of one by one.

Tests:
- Same result with one or several processes.
- Time per batch, measured on the reference machine.

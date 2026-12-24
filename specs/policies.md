# Policies

A policy receives the state and returns one action per car. It is queried on every lap of every simulation, so it must be very cheap.

## Single-car table

Computed before the race, with backward recursion:

$$V_t(s)=\max_a\sum_{z'}P(z'\mid z,z_{age})\Big\{-\text{mean time}(s,a,z')+V_{t+1}(s')\Big\}$$

with $s=(c,e,u,z,z_{age})$. $z$ is the status of the previous lap, the only one known when deciding, and $z'$ that of the lap about to run, which sets its time and the pit loss. The final reward is 0 if two compounds have been used and a very large penalty otherwise.

- It uses the lap time function in `specs/car.md` and the probabilities of `z` in `specs/race.md`.
- It uses the values of `configs/`, without drawing them.
- Continuing is not allowed on the lap that would first take a tyre past `oldest_tyre`. A car that is already past it, in a state taken from a real race, may continue, with the same straight line as the core.
- It is stored as an array of actions. Querying it means reading one cell, and it works the same on CPU and GPU.
- One table per car is not needed: the base pace adds equally to every action and does not change the decision.

**Known limit.** A real team sees a neutralization during the lap before; here it is known one lap late. The table, the rivals, and the engines react too little to a VSC, which lasts one more lap only 27% of the time. A safety car always lasts a second lap, so it matters less there. Block 8 measures what the delay costs (P5), and the user decides before Block 14 whether to fix it.

**Known limit.** The table is computed for a car alone, so it does not know that the gaps close behind a safety car. There it may stop one lap too late: a car that stops earlier recovers its loss while the gaps close. In P5, knowing about the safety car one lap earlier makes the result of the table worse, by 0.28 s per race in both circuits.

## Rivals' policy

It is part of the simulator, not of the engine. Three options, from simplest to most complex:

1. Single-car table. This is the proposal to start with.
2. Several tables, each computed with one draw of the parameters, with their errors and correlations and a seed of its own: teams do not agree on which compound is better either. Each rival follows one of 50 tables (assumption), chosen per scenario with the draw of the plan (`specs/state.md`). Nothing is fitted to the stops.
3. Rivals that respond to what our car does.

Our car always follows the table with the mean parameters.

**Which one is used.** Among the pairs of cars that started on the same compound and made their first stop on green, the share that stopped on the same lap. The real share is compared with that of 200 races simulated with option 1 from the real gaps and compounds after lap 1, in Hungary and Spielberg. Option 2 is used only if, in either circuit, the real share is lower than the simulated mean by more than 2 errors. The error is the deviation of the share between simulated races, because the real one is a single race. Then the real share must be inside the central 95% of option 2 in both circuits; if it is not, it is reported and nothing is tuned.

**Result (2026-12-24):** option 2 is used. With option 1, 95% of the pairs in Hungary and 100% in Spielberg make their first stop on the same lap, against 3.8% and 14.2% in the real races. The real share is also below the central 95% of option 2 in both circuits (5.8% to 76.2% and 24.9% to 100%). It is reported and nothing was tuned.

**Known limit.** The rivals still stop on the same lap too often, because they do not react to each other.

## Tests

- **P1.** For a single car without randomness, the table gives the same total time as trying every strategy that respects the limit of tyre age in a short race.
- **P2.** With randomness, with the values of `configs/`, one car, and no retirements, the mean of the simulations that follow the table matches $V_1$ within the error.
- **P3.** The table always satisfies the two-compound rule.
- **P4.** Report of the shared stops, with the option chosen, and of the share of stops under a neutralization, real and simulated.
- **P5.** Report of what it costs to react one lap late, separately for the safety car and the VSC: seconds and final positions, per race and per race that has one, with their errors, in Hungary and Spielberg. The same car runs the same scenarios twice, with and without knowing the status of the lap about to run; the rivals never know it. Knowing it, the table chooses the action after seeing $z'$. The status does not depend on the actions, so it can be computed beforehand from its key and the core does not change. This is only for the measurement: no policy or engine uses it.

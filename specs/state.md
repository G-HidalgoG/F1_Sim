# State and core interface

Common contract. Every block that uses the core loads it.

## Sizes

- $N$: number of scenarios simulated at once.
- $C$: number of cars. In 2026 there are 22. The number is never written in the code.
- $T$: number of laps.

## State at the start of lap t

| Name | Shape | Type | Unit | What it is |
|---|---|---|---|---|
| `H` | N, C | float64 | s | Accumulated race time |
| `c` | N, C | int8 | | Compound: 0 soft, 1 medium, 2 hard |
| `e` | N, C | int16 | laps | Tyre age |
| `u` | N, C | int8 | | 1 if two compounds have already been used |
| `r` | N, C | float64 | s | Current noise of the car's lap time, 0 by default at the start |
| `alive` | N, C | int8 | | 1 if still in the race |
| `z` | N | int8 | | Track on lap `t`: 0 green, 1 VSC, 2 safety car |
| `z_age` | N | int16 | laps | Laps the track had already spent in `z` before lap `t` |
| `t` | one | int | laps | Lap about to start |

`H` is the only quantity that sets positions. The order comes from sorting `H`; the gap is the difference between two consecutive cars. **They are not stored.** The first car has no gap: it is handled separately, not with a 0.

`r` is updated once per lap and car, with one draw (`specs/car.md`), and continues through pit stops. It is part of the state because the noise of a lap depends on that of the previous one: without it, stopping and resuming would not give the same race.

## Actions

One integer per car: 0 continue; 1, 2, and 3 pit and fit soft, medium, or hard.

The decision is made at the start of lap $t$. If the car pits, the new tyre runs lap $t$ with age 0 and the loss is added to that lap. The set of actions is an extensible list; the core does not assume there are four.

The track status of lap $t$ is drawn at the end of lap $t-1$, so it is part of the state and every policy knows it. That of lap $t+1$ is not known. All the cars decide at the same time, from the same state: none sees what another one is about to do. A state taken from a real race holds the real status.

## Functions

```python
advance_lap(state, actions, parameters, seed, scenarios) -> state

simulate(state, policy, parameters, seed, scenarios,
         car=None, action=None) -> result
```

- `simulate` runs from `state.t` to $T$. If `car` and `action` are given, that action is forced on the first lap and `policy` decides afterwards.
- `result` contains, per scenario and car: final position, final `H`, and whether it finished.
- A state with N = 1 can be repeated for N scenarios. This is how a simulation starts from the real race.
- Parameters are drawn once per scenario, with their errors and correlations. This accounts for them not being known exactly. The noise, the delay of the stops, the separation, the traffic reach, and the green lap are taken as exact.
- A stop with a track status whose loss is not known is an error. Tyres older than any in the clean laps of the data give a warning.
- `scenarios` is an array with the N scenario numbers. `policy(state)` returns the actions, with shape (N, C). If the starting state has one scenario, it is repeated for all of them before the policy sees it.
- Laps go from 1 to $T$. When the race ends, `state.t` is $T+1$.
- Final positions: cars still in the race first, by `H` from lowest to highest; then retired cars, from highest to lowest `H`. Equal times are ordered by car index.
- The compiled core has the same `simulate`, and its `policy` must be an `ActionTable` (`core_numba.py`): an array `actions[plan, lap, compound, age, u, z, z_age]` with the action of each state, and an optional `plan`, (N, C), that says which plan each car follows in each scenario. The last age and the last `z_age` of the table hold for the older ones. An `ActionTable` is also a `policy(state)`, so the reference accepts the same object.
- `core_numba.simulate` accepts an optional `stops`, an int8 array of zeros, (N, C, T + 1), where it marks the lap of each stop. The compiled core has no `advance_lap`: to look at a race lap by lap, use the reference.

## Random numbers

Each number is computed from its key, not drawn from a sequence:

$$\omega=\text{uniform}(\text{seed},\ \text{scenario},\ \text{car},\ \text{lap},\ \text{use})$$

`use` is a fixed integer per type of draw: track, pace, pit stop, retirement, overtaking, and parameters. For overtaking, the key also includes the rival. For parameters, the number of the parameter takes the place of the car, and the lap is 0.

Lap 1 is not run by the core, so its pace draw gives the variation of the start, and its retirement draw, the cars that retire on it. The pit stop draw of lap 0 chooses the plan of each car.

Consequences the design needs:
- Two actions simulated with the same seed and scenario live the same race, except for what the action changes.
- The result does not depend on the number of processes or the order of computation.
- It is the same on CPU and GPU, because it only uses integers.

Use a counter-based generator, such as Philox. The distribution of $\omega$ does not depend on the action.

## Tests

- **E1.** With the same input, two runs give exactly the same result.
- **E2.** Simulating to the end gives the same result as stopping at any lap, saving the state, and resuming.
- **E3.** The results of a scenario do not change when more scenarios are simulated.
- **E4.** Changing one car's action does not change the random numbers of the others.
- **E5.** The uniforms pass a test of mean, variance, and correlation between neighbouring keys.
- **E6.** The status that a policy sees on a lap is the one that sets the times and pit losses of that lap, in both cores.

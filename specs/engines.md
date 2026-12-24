# Decision engines

## Interface

```python
decide(state, car, model, time_limit, seed) -> recommendation
```

`model(seed, scenarios)` returns the parameters and the policy of all the cars: what the engine believes. The parameters of its scenarios are drawn once, before the race, and used again on every lap; that time does not count as decision time.

`recommendation` holds the action, the estimated advantage over the base policy, its error, the value of each action, the time used, and whether, on a green track, the action followed by the base takes our car past `oldest_tyre`. The error is only that of the simulation: it says nothing about the errors of the calibration. Every engine returns the same, so they are swapped with an argument.

An action after which the two-compound rule can no longer be met is not considered.

`decide` also accepts an optional `objective`, a function of the result and the car that gives one value per scenario. By default it is the $G$ of the next section; X1 uses the race time instead.

What the engine believes is its own. It has 50 tables for the rivals, drawn as those of `specs/policies.md` but with its own fixed seed, and it draws which one each rival follows in every scenario. Our car follows the table with the mean parameters. The engine receives the state without the noise of each car (`r`), which nobody sees on the pitwall, and starts it from 0.

## Objective

Maximize the mean of

$$G=\text{points}(\text{final position})+\lambda\,(C-\text{final position})$$

The second term prevents every decision from being equal outside the points. Proposal: $\lambda=0.1$, an assumption to be reviewed.

## Engines

| Engine | Idea | Block |
|---|---|---|
| M0 | Follow the base policy. It is the reference | 14 |
| M1 | Rollout: simulate each action with the same scenarios and choose the one with the highest mean | 14 |
| M2 | M1 with two-stage selection, not departing from the base unless the advantage exceeds the noise | 14 |
| M3 | M2 simulating only a few laps; a network estimates the rest | 9 |
| M4 | M2 using as base a network trained to imitate M2 | 9 |
| M5 | Tree search, looking at several consecutive decisions | 10 |

### M1 and M2

For each action $a$, simulate from the current state with $a$ forced and the base policy afterwards. The difference between two actions is computed scenario by scenario. M2 follows the procedure below, with $\delta$ the smallest difference that matters and $\alpha$ the probability of failure:

1. All actions are simulated on $n$ blocks of common scenarios.
2. $S^2$, the variance of the difference, is computed for each pair of actions.
3. $h$ is the $1-\alpha/(|A|-1)$ quantile of Student's $t$ with $n-1$ degrees of freedom.
4. Simulate up to $N=\max(n,\ h^2S^2/\delta^2)$ blocks, with the largest $S^2$, and choose the action with the highest mean.
5. Execute it only if its advantage over the base exceeds both $\delta$ and $h\,S/\sqrt{N}$, with the $S$ of that pair. Otherwise, execute the base. More scenarios do not reduce the errors of the model, so an advantage smaller than $\delta$ is never followed.

Values, all assumptions: $\delta=0.1$, one position outside the points; $\alpha=0.05$; $n=20$ blocks of 100 scenarios.

$G$ takes few values, so the selection works with means of blocks of scenarios.

If there is not enough time for the computed $N$, use as many as fit and warn that the guarantee does not hold.

M1 and M2 have the same limits: the time, and 4,000 scenarios per action. In the comparison the scenarios are the limit that acts, so the result does not depend on the speed of the machine. When M2 asks for more, it warns as with the time. Scenarios are added 2,000 at a time, so a decision of M2 uses 2,000 or 4,000 per action and not the exact $N$ of step 4: unless a limit acts, they are never fewer than $N$ asks for. $S$ in step 5 is that of the first stage, the one that decided $N$.

### M3: network as value

Simulate $m$ laps and let the network estimate the rest.

- **Input**: lap, track and, per car in race order, gap, compound, age, compound flag, and relative base pace. Our car is marked.
- **Output**: probability of each final position. $G$ is computed from it whatever the objective, without retraining.
- **Data**: from the simulator, with random actions mixed in so that the network sees states the base never reaches.
- **Split** between training and test by whole races, never by individual laps.

The network's error adds to the simulation error and does not decrease with more scenarios. That is why $Q$ of M3 is measured against $Q$ of M2 with large $N$.

### M4: network as policy

It is trained with decisions from M2. M2 is then run with that network as base. The cost of querying the network on every simulated lap is compared with the improvement.

### M5: tree search

The search is over sequences of actions, not over states, because the next state is random and almost never repeats. Each leaf is evaluated with a batch of simulations of the base policy. The number of decisions it looks ahead is limited.

## How they are compared

1. A fixed collection of starting states, taken from simulated races where every car follows its policy, ours the base one: 160 per circuit, at the start of lap 2 and after 1/4, 1/2, and 3/4 of the race, with the cars taking turns. Races where our car has already retired are skipped. Real states are added in Block 11.
2. From each one, the engine plays the race to the end, deciding on every lap. Rivals and randomness are the same for all engines.
3. Same compute time per decision.
4. Report the mean of $G$ minus that of M0, with its interval, and the time per decision.
5. Repeat M2 against M0 with two other realities, while the engine keeps believing the calibrated model. An engine that only wins when its model is perfect is no use on the pitwall.
   - **Easy traffic:** no traffic loss, and the midpoint of overtaking 2 errors lower. If the advantage disappears here, it is reported as depending on the traffic model, which is known to hold cars too close together.
   - **Wider errors:** noise and errors of the parameters 1.28 times larger, which is what turns a normal interval that covers 80% into one that covers 90%.

   In both, the races start from the same states and the rivals follow the same tables as in the calibrated reality. The spread of the duration of the stops is not widened.
6. The number of races and the time per decision are set with a trial that is not part of the result, before seeing any comparison.

The seed of the race that acts as reality and the one the engine uses to simulate are different. If they match, the engine sees the future. The 50 tables of the rivals have a fixed seed and are the same in every race. The seed of the race draws its parameters and which of those tables each rival follows. The engine knows neither the parameters, nor the tables, nor who follows each one: it draws its own. The seed of a race is between 0 and 2^32 - 2, and that of an engine is always above, and different in each race.

## Result of Block 14

M2 gains 0.65 points per race over M0 (95% interval: 0.34 to 0.95) in 320 races of Hungary and Spielberg. With easy traffic the advantage disappears (-0.01, from -0.20 to 0.19), so it depends on the traffic model. With wider errors, 0.32 is left (0.02 to 0.61). M2 is not shown to be better than M1 (0.04, from -0.04 to 0.12). Details in `reports/engines.md`.

## Tests

- **X1.** Without rivals and with time as the objective, M1 with large $N$ is no worse than the optimal table.
- **X2.** With two actions of equal value, M2 departs from the base at most with the set frequency.
- **X3.** With the same scenarios, the variance of the difference is smaller than with independent scenarios. The ratio is reported.
- **X4.** The engine and reality do not share random numbers. The engine does not know the table each rival follows, the parameters drawn for the race, or the noise of the cars: if they change, it receives exactly the same in its first decision, and none of its tables is one of the real ones.
- **X5.** The network predicts better than the frequencies by position and lap, on races it has not seen.
- **X6.** Report of the difference between $Q$ of M3 and M2, by race phase.
- **X7.** In a small case with a known solution, where two coordinated decisions are needed, M5 finds it.
- **X8.** Report of how much the choice depends on the calibration: in 20 starting states, M2 decides again with each of 20 single draws of the parameters. It gives how often that changes whether to stop, and how often only the compound.

# Decision engines

## Interface

```python
decide(state, car, parameters, time_limit, seed) -> recommendation
```

`recommendation` holds the action, the estimated advantage over the base policy, its error, the value of each action, and the time used. Every engine returns the same, so they are swapped with an argument.

## Objective

Maximize the mean of

$$G=\text{points}(\text{final position})+\lambda\,(C-\text{final position})$$

The second term prevents every decision from being equal outside the points. Proposal: $\lambda=0.1$, an assumption to be reviewed.

## Engines

| Engine | Idea | Block |
|---|---|---|
| M0 | Follow the base policy. It is the reference | 8 |
| M1 | Rollout: simulate each action with the same scenarios and choose the one with the highest mean | 8 |
| M2 | M1 with two-stage selection, not departing from the base unless the advantage exceeds the noise | 8 |
| M3 | M2 simulating only a few laps; a network estimates the rest | 9 |
| M4 | M2 using as base a network trained to imitate M2 | 9 |
| M5 | Tree search, looking at several consecutive decisions | 10 |

### M1 and M2

For each action $a$, simulate from the current state with $a$ forced and the base policy afterwards. The difference between two actions is computed scenario by scenario. M2 follows the procedure below, with $\delta$ the smallest difference that matters and $\alpha$ the probability of failure:

1. All actions are simulated on $n$ blocks of common scenarios.
2. $S^2$, the variance of the difference, is computed for each pair of actions.
3. $h$ is the $1-\alpha/(|A|-1)$ quantile of Student's $t$ with $n-1$ degrees of freedom.
4. Simulate up to $N=\max(n,\ h^2S^2/\delta^2)$ blocks, with the largest $S^2$, and choose the action with the highest mean.
5. Execute it only if its advantage over the base exceeds $h\,S/\sqrt{N}$, with the $S$ of that pair. Otherwise, execute the base.

$G$ takes few values, so the selection works with means of blocks of scenarios.

If there is not enough time for the computed $N$, use as many as fit and warn that the guarantee does not hold.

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

1. A fixed collection of starting states, taken from simulated and real races.
2. From each one, the engine plays the race to the end, deciding on every lap. Rivals and randomness are the same for all engines.
3. Same compute time per decision.
4. Report the mean of $G$ minus that of M0, with its interval, and the time per decision.
5. Repeat with the simulator that acts as reality changed on purpose: degradation, overtaking, or rivals different from what the engine believes. An engine that only wins when its model is perfect is no use on the pitwall.

The seed of the race that acts as reality and the one the engine uses to simulate are different. If they match, the engine sees the future.

## Tests

- **X1.** Without rivals and with time as the objective, M1 with large $N$ is no worse than the optimal table.
- **X2.** With two actions of equal value, M2 departs from the base at most with the set frequency.
- **X3.** With the same scenarios, the variance of the difference is smaller than with independent scenarios. The ratio is reported.
- **X4.** The engine and reality do not share random numbers.
- **X5.** The network predicts better than the frequencies by position and lap, on races it has not seen.
- **X6.** Report of the difference between $Q$ of M3 and M2, by race phase.
- **X7.** In a small case with a known solution, where two coordinated decisions are needed, M5 finds it.

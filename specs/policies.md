# Policies

A policy receives the state and returns one action per car. It is queried on every lap of every simulation, so it must be very cheap.

## Single-car table

Computed before the race, with backward recursion:

$$V_t(s)=\max_a\Big\{-\text{mean time}(s,a)+\sum_{z'}P(z'\mid z)\,V_{t+1}(s')\Big\}$$

with $s=(c,e,u,z)$. The final reward is 0 if two compounds have been used and a very large penalty otherwise.

- It uses the lap time function in `specs/car.md` and the probabilities of `z` in `specs/race.md`.
- `z_age` is added to $s$ only if the probabilities of `z` depend on it noticeably.
- It is stored as an array of actions. Querying it means reading one cell, and it works the same on CPU and GPU.
- One table per car is not needed: the base pace adds equally to every action and does not change the decision.

## Rivals' policy

It is part of the simulator, not of the engine. Three options, from simplest to most complex:

1. Single-car table. This is the proposal to start with.
2. Table with random variation: sometimes they bring the stop forward or delay it. The variation is fitted with real pit stops.
3. Rivals that respond to what our car does.

If everyone uses the table without variation, many will pit on the same lap. This is a known limitation; it is corrected with option 2, not with new constants.

## Tests

- **P1.** For a single car without randomness, the table gives the same total time as trying every strategy in a short race.
- **P2.** With randomness, the mean of the simulations that follow the table matches $V_1$ within the error.
- **P3.** The table always satisfies the two-compound rule.

# Rollout engines (Block 14)

**Result: M2 beats the base policy when its model of traffic is right, and the advantage disappears when it is not.** In the calibrated reality, M2 gains 0.65 points per race over M0 (95% interval: 0.34 to 0.95). With easy traffic, it gains -0.01 (-0.20 to 0.19). By the rule of `specs/engines.md`, the advantage is reported as depending on the traffic model, which is known to hold cars too close together. M2 is not shown to be better than M1: 0.04 points (-0.04 to 0.12). Nothing was adjusted after seeing the results.

Run on 2026-12-24 with `python main.py compare --circuit <circuit>`, seed 0, and `--reality easy_traffic` or `--reality wider_errors` for the other realities. The races were run in parts of 16, several at the same time, with the same functions. The first 8 races of Hungary, repeated with the command, give the same numbers.

## What is compared

- **M0:** the base policy, the table with the mean parameters. It is the reference.
- **M1:** simulates each action with the same scenarios and takes the highest mean.
- **M2:** the same, but it only leaves the base if the advantage is larger than the noise and than 0.1 points.
- **Value of a race:** points of the final position, plus 0.1 per place.
- **Races:** 160 per circuit. Each of the 20 cars has two races from the start of each of laps 2, 19, 36, and 53, which are the start and the quarters of the race. Until then every car follows its policy, ours the base one. From there the engine decides on every lap to the end. All the engines play the same 160 races, against the same rivals and the same randomness.
- **Interval:** 95%, with Student's t, of the mean of the differences race by race.

## What the engine does not know (X4)

| | The race | The engine |
|---|---|---|
| Seed | Between 0 and 2^32 - 2 | Always above, and different in each race |
| Parameters | One draw | 4,000 draws of its own |
| Table of each rival | One of 50, drawn with the seed of the race | One of its own 50 tables, drawn in each scenario |
| Noise of the lap time of each car | Its own | Not seen: it starts from 0 |

The tests check that both never ask for the same random number; that with other tables for the rivals and other parameters in the race, the engine receives exactly the same on the first lap; and that none of its tables is one of the real ones. The engine does know the calibrated values and their errors: it is right on average, which a real pitwall would not be. That is why there are two other realities.

## Budget, set before the comparison

A trial of 24 races in Hungary with another seed, 987654, which are not in the result. It only printed spreads and times, not which engine was better.

| What | Trial | Decision |
|---|---|---|
| Deviation of the difference between M2 and M0 | 3.3 points per race | 160 races per circuit: an error of about 0.26 in each one and 0.18 in both |
| Time per decision with up to 4,000 scenarios per action | M1 0.22 s, M2 0.19 s on average | 4,000 scenarios at most, for both |
| Decisions where M2 asks for more than 4,000 | 47% | Accepted: more scenarios would mean fewer races |

M1 and M2 have the same limits: 5 s and the same 4,000 scenarios. The scenarios are the limit that acts, so the result does not depend on the speed of the machine.

## Results

Mean of the value of the race minus that of M0, in points, with its 95% interval. "Better" and "worse" count the races; in the rest, the car finishes in the same place.

### Calibrated reality

| Circuit | Engine | Races | Difference | Interval | Better | Worse |
|---|---|---|---|---|---|---|
| Hungary | M1 | 160 | 0.52 | 0.09 to 0.95 | 32 | 13 |
| Hungary | M2 | 160 | 0.55 | 0.14 to 0.96 | 29 | 10 |
| Spielberg | M1 | 160 | 0.69 | 0.24 to 1.14 | 26 | 14 |
| Spielberg | M2 | 160 | 0.74 | 0.28 to 1.20 | 24 | 9 |
| Both | M1 | 320 | 0.60 | 0.29 to 0.92 | 58 | 27 |
| Both | M2 | 320 | 0.65 | 0.34 to 0.95 | 53 | 19 |

M2 minus M1: 0.04 in Hungary (-0.11 to 0.18), 0.05 in Spielberg (-0.01 to 0.11), and 0.04 in both (-0.04 to 0.12).

In places, M2 finishes 0.23 better in Hungary (0.10 to 0.36) and 0.21 in Spielberg (0.07 to 0.34).

### Other realities, M2 minus M0

| Circuit | Calibrated | Easy traffic | Wider errors |
|---|---|---|---|
| Hungary | 0.55 (0.14 to 0.96) | 0.03 (-0.25 to 0.32) | 0.15 (-0.20 to 0.50) |
| Spielberg | 0.74 (0.28 to 1.20) | -0.05 (-0.32 to 0.23) | 0.49 (0.01 to 0.97) |
| Both | 0.65 (0.34 to 0.95) | -0.01 (-0.20 to 0.19) | 0.32 (0.02 to 0.61) |

- **Easy traffic:** the advantage disappears in both circuits. Race by race, it is 0.52 ± 0.24 points lower than in the calibrated reality in Hungary and 0.78 ± 0.23 in Spielberg (one standard error).
- **Wider errors:** about half of the advantage is left. The interval includes 0 in Hungary and almost touches it in Spielberg.

### By the lap when the engine takes the car

M2 minus M0, both circuits, 80 races in each row.

| From lap | Calibrated | Easy traffic | Wider errors |
|---|---|---|---|
| 2 | 1.33 (0.56 to 2.10) | 0.24 (-0.24 to 0.72) | 0.98 (0.21 to 1.75) |
| 19 | 1.33 (0.53 to 2.13) | -0.08 (-0.47 to 0.31) | 0.50 (-0.33 to 1.33) |
| 36 | -0.07 (-0.54 to 0.40) | -0.18 (-0.67 to 0.30) | -0.21 (-0.53 to 0.12) |
| 53 | 0.00 (no race changed) | 0.00 (no race changed) | 0.00 (no race changed) |

The advantage comes from the first half of the race. From lap 36 on, none is seen. These rows are a description: there are many of them and they were not corrected for it.

### Decisions

| Calibrated reality | M1 | M2 |
|---|---|---|
| Decisions that leave the base | 4.0% Hungary, 5.0% Spielberg | 2.0% Hungary, 1.7% Spielberg |
| Races with some decision that leaves the base | 74% and 78% | 56% and 49% |
| Scenarios per action, mean | 4,000 | 2,812 and 2,740 |
| Decisions with fewer scenarios than M2 asked for | does not apply | 30% and 26% |
| Decisions that lead to tyres older than any in the data | 0.3% and 1.2% | 0.0% and 0.8% |

M2 gets the same as M1 leaving the base about half as often. In the 26% to 30% of decisions that ask for more scenarios than the cap, the guarantee of the two stages does not hold; when M2 leaves the base there, it still has to pass both thresholds.

### Time per decision

On an i7-14700HX with 28 threads and nothing else running, in the race of Hungary below: M2 0.22 s on average and 0.39 s in the 95% quantile. During the comparison, with four runs at the same time of 6 threads each, 0.44 s on average and 3.1 s at most, so the limit of 5 s never acted. The whole command for one circuit and one reality with M1 and M2 takes about an hour with the machine free, estimated from 8 races in 2 min 38 s.

## Tests

- **X1:** passes. Alone and against the clock, M1 is no worse than the optimal table in 40 races; with a bad base, it finds the better action.
- **X2:** passes. With two equal actions, M2 leaves the base no more often than the set 5%, within the noise of 300 decisions. The selection alone, with 2,000 cases, also does.
- **X3:** passes. Ratio between the variance of the difference with the same scenarios and with independent ones, 5 states in each phase:

| From lap | Hungary | Spielberg |
|---|---|---|
| 2 | 0.27 | 0.17 |
| 19 | 0.16 | 0.31 |
| 36 | 0.27 | 0.20 |
| 53 | 0.45 | 0.40 |

- **X4:** passes, extended as in the table above.
- **X8:** in 20 states of each circuit, M2 decides again taking as exact each of 20 draws of the parameters. Stopping or not changes in 1.8% of the decisions in both circuits. Only the compound changes in 1.0% in Hungary and 6.8% in Spielberg, almost all of it from lap 19 (27% there). Most states are probably far from a stop, where the choice is easy.

Sixteen deliberate errors, each in a scratch copy, make the tests fail.

## One race, lap by lap

`python main.py compare --circuit hungaroring --car 63 --seed 0 --scenario 0` was the first race tried, not a chosen one, and M2 does worse in it. Car 63 is 10th after the first lap. M2 leaves the base once: it stops for softs on lap 7, for an expected advantage of 0.27 ± 0.05 points. It finishes 8th (5.2) with stops on laps 7, 28, and 51; the base policy finishes 7th (7.3) with stops on laps 24 and 49. The ± is only the error of the simulation.

## Limits

- The engine knows the calibrated values and their errors, so it is right on average. The two other realities are the only check of what happens when it is not.
- The advantage is measured inside the simulator, against rivals that do not react. It says nothing yet about a real race; that is Block 11.
- The base policy and the engines share the known limits of the simulator, such as not knowing that the gaps close behind a safety car (`specs/policies.md`).
- One seed, two circuits, and the calibration of a single race for each one.

## Numbers chosen by hand

| Number | Value | Reason |
|---|---|---|
| Value of a place outside the points | 0.1 | From the spec |
| Smallest advantage, risk, first stage | 0.1, 0.05, 20 blocks of 100 | From the spec |
| Most scenarios per action | 4,000 | Trial |
| Races per circuit | 160 | Trial |
| Time limit | 5 s | High enough not to act, so that the result can be repeated |
| Laps where the engine takes the car | 2, 19, 36, 53 | Start and quarters of the race |
| Tables of the engine | 50 and that of the mean | As many as the rivals have |

## Austin and Catalunya

Run on 2026-12-24, only in the calibrated reality, with 160 races per circuit, seed 0, and the same limit of 4,000 scenarios. The races ran in parts of 8, several at the same time, with the functions of the command and a time limit of 60 s so that the clock did not act. The first 8 races of each circuit, run with the command, gave the same differences. Catalunya was run again on 2026-12-28, in the same way, because leaving out the repair of car 23 changed its delay (`reports/car.md`). The figures here are the new ones, and the interval of both circuits together is worked out from those of each one.

| Circuit | Engine | Races | Difference with M0 | Interval | Better | Worse |
|---|---|---|---|---|---|---|
| Austin | M1 | 160 | 0.19 | -0.08 to 0.46 | 18 | 17 |
| Austin | M2 | 160 | 0.17 | -0.11 to 0.46 | 14 | 10 |
| Catalunya | M1 | 160 | 0.43 | 0.05 to 0.81 | 39 | 22 |
| Catalunya | M2 | 160 | **0.48** | **0.15 to 0.81** | 33 | 10 |
| Both | M2 | 320 | 0.33 | 0.11 to 0.54 | 47 | 20 |

- **In Austin M2 is not shown to beat the base policy.** The interval includes zero, and `calibrate`, `race`, `compare`, and `pitwall` say so on screen.
- **In Catalunya it gains, although its traffic loss is almost zero** (0.10 ± 0.20 s). That loss is only one part of the traffic model: cars are also held behind the ones they cannot pass. Which part gives the gain was not measured.
- **M2 minus M1:** -0.02 in Austin (-0.19 to 0.16) and 0.05 in Catalunya (-0.18 to 0.28): it is not shown to be better than M1 in either. Before leaving out the repair, it was in Catalunya (0.24, from 0.03 to 0.44), so that difference is not solid.
- The two other realities, easy traffic and wider errors, were not run for these circuits, so it is not known if the gain of Catalunya depends on the traffic model, as in Hungary and Spielberg.

# Single car: calibration

Races: Hungary (`2026_hungaroring`) and Spielberg (`2026_spielberg`). Values are ± one standard error. All the parameters, with their correlations, are in `configs/`, written by `python main.py calibrate --circuit <circuit>`.

Madring is not calibrated: the pattern of its hard tyres is not explained, and the straight line does not predict better there than no degradation.

## Method

Degradation is a straight line. The parabola did not predict better by more than the noise in any race. The fit has two steps:

1. Compounds and wear, with one effect per lap common to all the cars. With a straight fuel line instead, part of what happened to every car on a lap ended up in the wear.
2. With those fixed, the base pace of each car and the straight fuel line. The errors include those of step 1.

Errors are grouped by stint, with the CR2 correction for few groups. The residuals of a car with one stint say nothing about its own error, so that part comes from the noise model. The error of the fuel is too small if something affects every car on the same lap: in generated races with shared effects of 0.15 s, 13% in Hungary and 22% in Spielberg.

## Parameters

| | Hungary | Spielberg |
|---|---|---|
| Fuel (s/lap) | 0.0506 ± 0.0035 | 0.0348 ± 0.0018 |
| New medium against soft (s) | 0.14 ± 0.32 | -0.39 ± 0.30 |
| New hard against soft (s) | -0.17 ± 0.25 | -0.43 ± 0.28 |
| Wear, soft (s/lap) | 0.059 ± 0.014 | 0.036 ± 0.023 |
| Wear, medium (s/lap) | 0.063 ± 0.018 | 0.064 ± 0.009 |
| Wear, hard (s/lap) | 0.083 ± 0.007 | 0.069 ± 0.004 |
| Pit loss, green (s) | 22.47 ± 0.86 (8 stops) | 21.71 ± 0.19 (9 stops) |
| Pit loss, VSC (s) | 11.9 ± 1.1 (5 stops) | 13.0 ± 0.8 (5 stops) |

Correlation of the fuel with the wear of soft, medium, and hard: 0.36, 0.24, and 0.50 in Hungary; 0.27, 0.24, and 0.34 in Spielberg.

## Total time of a stint against another compound

Seconds, with new tyres at the start. Negative means that the first compound is faster. An asterisk marks the lengths with ages that one of the two never reaches in the clean laps.

| | Laps | Hungary | Spielberg |
|---|---|---|---|
| Medium - soft | 10 | 1.6 ± 2.4 | -2.6 ± 2.0 |
| | 20 | 3.6 ± 3.1 | -2.4 ± 2.4 |
| | 30 | 6.0 ± 4.0 * | 0.5 ± 4.1 * |
| Hard - soft | 10 | -0.6 ± 2.0 | -2.8 ± 1.9 |
| | 20 | 1.1 ± 3.1 | -2.3 ± 2.3 |
| | 30 | 5.3 ± 4.1 | 1.5 ± 3.9 * |
| Hard - medium | 10 | -2.2 ± 2.7 | -0.2 ± 0.8 |
| | 20 | -2.4 ± 3.7 | 0.1 ± 1.2 |
| | 30 | -0.7 ± 4.0 * | 1.0 ± 2.1 * |

No difference is larger than 1.6 errors: the data do not say which compound is better.

## Pit stop

- **Green loss:** lap that enters the pits plus lap that leaves them, minus their expected times. Only stops with a green track and more than 2.5 s to the car ahead before, during, and after, because traffic is a different parameter. With all the green stops it is 22.51 ± 0.29 s in Hungary (31) and 22.30 ± 0.21 s in Spielberg (33).
- **VSC loss:** with 5 stops or more; with fewer, see Austin and Catalunya, below. The same, against the cars that did not stop and were within 8 s on the track (assumption). Only stops made entirely under the VSC. It depends on how much of the VSC was left, so the error of the mean hides a real spread of 8 to 15 s.
- **Safety car:** not calibrated, there was none.
- **Delay:** from the time in the pit lane of all the stops, except those with a penalty served (car 55 lap 43 in Hungary, car 14 lap 49 in Spielberg) and the repairs, longer in the pit lane than a normal green lap (none in these two races).

| Log-logistic | Hungary (44 stops) | Spielberg (40 stops) |
|---|---|---|
| Median (s) | 0.88 ± 0.47 | 0.54 ± 0.16 |
| Spread | 0.32 ± 0.09 | 0.45 ± 0.17 |
| Delays over 10 s | 0.04% of the stops | 0.13% of the stops |

A log-normal fitted equally well and was dropped. The delays over 10 s are an extrapolation: the slowest real stop was about 4 s above the mean.

## Noise

Each lap keeps a fraction of the noise of the previous one: 0.55 ± 0.06 in Hungary (472 pairs of consecutive clean laps) and 0.56 ± 0.08 in Spielberg (479). A constant term per stint was ruled out, because the correlation between the residuals of a stint fades with the laps between them:

| Laps apart | 1 | 2 | 5 | 10 |
|---|---|---|---|---|
| Hungary | 0.52 | 0.27 | 0.05 | -0.01 |
| Spielberg | 0.54 | 0.40 | 0.08 | -0.25 |

The deviation is per car. Cars with fewer than 10 clean laps take that of all the cars (assumption): car 27 in Hungary, and cars 18 and 55 in Spielberg.

## Tests

- **D4: passed.** The fit recovers known parameters and the persistence of the noise, and its errors match the real spread over 200 generated races.
- **C1: passed.** On stints left out of the fit, the mean absolute error falls from 0.753 to 0.437 s in Hungary (gain of 0.316 ± 0.057) and from 0.550 to 0.347 s in Spielberg (0.203 ± 0.025). The margin is that the gain exceeds the noise, taken as 2 errors.
- **C2: failed in both races, accepted by the user as a known limit.** The 90% intervals really cover about 80%. The test keeps its margin and is marked as an expected failure. It is revisited in Block 6 with real races. See below.
- **C3: inconclusive, not passed, accepted by the user as a known limit of the data.** The order of the new compounds cannot be measured: every difference is within 1.6 errors of zero.
- **C4: passed.** The real quantiles of 10, 25, 50, 75, and 90% are within the 99% of the simulated samples with the same number of stops. The parameters come from the same stops, so it is not a demanding test.

## C2: total time

Margin, set before seeing the result: of the stints left out of the fit, the share whose total time is inside the simulated 90% interval must be within 2 binomial errors of 90%, in each race. A stint is the total of its clean laps, predicted by a fit that does not use it. There are 10,000 scenarios. Each one draws the parameters of the lap time with their errors and correlations, and the noise lap by lap from the start of the race.

| | Stints | Inside | Allowed | Result |
|---|---|---|---|---|
| Hungary | 52 | 41 (78.8%) | 81.7 to 98.3% | **failed** |
| Spielberg | 49 | 39 (79.6%) | 81.4 to 98.6% | **failed** |

With independent noise and exact parameters they were 46% and 41%.

Subtracting the effect shared by all the cars on each lap, which does not count as a pass: 43 (82.7%) and 41 (83.7%).

Cars that finished without being lapped (computed once, not part of the test): all 15 are inside, over their clean laps and their stops without traffic. It says little, because the errors of the stints of a car partly cancel and the intervals are wide.

| Race | Car | Laps | Real - simulated mean (s) | Simulated 90% interval (s) |
|---|---|---|---|---|
| Hungary | 1 | 28 | 2.1 | -12.9 to 12.9 |
|  | 3 | 42 | -0.6 | -10.5 to 10.6 |
|  | 6 | 54 | -5.1 | -18.6 to 18.8 |
|  | 12 | 38 | -1.3 | -18.2 to 18.3 |
|  | 16 | 30 | -2.6 | -12.0 to 12.1 |
|  | 44 | 12 | -1.6 | -8.3 to 8.2 |
|  | 63 | 35 | 0.4 | -8.6 to 8.6 |
| Spielberg | 1 | 24 | -1.5 | -9.5 to 9.6 |
|  | 3 | 39 | 0.2 | -9.6 to 9.7 |
|  | 6 | 25 | -2.0 | -10.6 to 10.9 |
|  | 12 | 37 | -1.1 | -9.5 to 9.4 |
|  | 16 | 33 | -0.8 | -8.0 to 8.1 |
|  | 44 | 21 | -7.3 | -13.0 to 12.6 |
|  | 63 | 61 | -0.1 | -9.0 to 9.0 |
|  | 81 | 36 | 0.4 | -16.5 to 16.4 |

Possible reasons, none of them corrected, by decision of the user:

1. **The deviation of the noise is taken as exact.** For a stint left out, that of its car comes from its other stints, sometimes a few laps. With the deviation of the whole fit, which has seen the stint and therefore does not count, 43 and 40 stints would be inside.
2. **The model has nothing for a car whose pace or wear changes from one stint to another.** In Hungary, cars 14 and 81 miss upwards in one stint and downwards in another.
3. **Effects shared by all the cars on a lap** are not in the model. They matter more in Spielberg.

With 1 or 3 corrected, the share would still be only 82 to 84%.

## Numbers chosen by hand

They do not come from the data, unless the reason says so. None was tuned to make a test pass.

**Which laps and stops are used**

| Number | Use | Reason |
|---|---|---|
| 2.5 s | Minimum gap to the car ahead, at both ends of a clean lap and around a stop without traffic | From `specs/data.md`: beyond it, traffic should matter little. Reviewed when fitting traffic |
| 5 laps | Completed laps before a retirement that are not clean | Set by the user, so that the rule does not look at the lap time. A failing car was seen slowing down over its last 4 laps (car 11 in Madring) |
| 0.5 s | Margin when placing race control messages in a lap | The start times of the source are off by up to 0.45 s |
| 8 s | Distance on track to the cars that a stop under a VSC is compared with | They must meet the VSC at the same time and place. It was the first value tried, and it leaves 1 to 5 cars per stop |

**Fit**

| Number | Use | Reason |
|---|---|---|
| 5 stops | Below this, the VSC loss of a circuit is its green loss times the ratio of other races | An assumption set by the user. Hungary and Spielberg have exactly 5 and keep their own values |
| 10 clean laps | Below this, a car takes the noise deviation of all the cars | With fewer laps, its own deviation is hardly known. Set before running C2. It matters a lot for car 44 in Hungary, with 12 clean laps: 0.215 s of its own, against 0.520 s with a minimum of 13 |
| 0.95 | Highest noise persistence that is searched | Only a limit of the search: the values found are near 0.55 |
| 0.05 s | Half width of each time in the pit lane when fitting the delay | Some times of the source are rounded to 0.1 s |
| 0.02 | Step to each side when measuring how the residuals change with the persistence, for its error | Small against the 0 to 0.95 searched. With 0.01 or 0.04, the error is the same to 4 decimals |
| 1e-8 | Below this, a direction of a stint counts as fitted exactly, and is left out of the errors | Only separates zero from rounding. From 1e-10 to 1e-4, the errors do not change |
| 4 pairs | Starting points of the search for the delay (the logarithms of the room below the fastest stop, -2 and 0, and of the spread, -1.5 and -0.5) | The search can stop at a worse solution: in Hungary, one of the pairs alone does. With 9 other pairs, the result is the same to 3 decimals |
| 200 | Repetitions for the errors of the delay | Enough for an error known within about 5%, in a few seconds |
| 0 s | Noise at the start of the race | Set by the user. It is the mean, and it is forgotten in a few laps |

**Margins and sizes of the tests**

| Number | Use | Reason |
|---|---|---|
| 2 errors | Margin of C1 | The user asked for "more than the noise"; 2 errors is the usual reading, about 95% |
| 90% and 2 binomial errors | Interval and margin of C2 | The interval comes from `specs/car.md`; the user set the margin before seeing the result |
| 99%, and quantiles 10, 25, 50, 75, and 90 | C4 | With 5 quantiles, a correct model fails about once in 20 or more |
| 4 errors | D4, noise, and parameter draws | They check many values at once, and a correct model must not fail by chance |
| 0.02, 5%, and 25% | D4: bias of the persistence, bias of the deviation, and error of the persistence | These estimates keep a small bias. In a trial they were off by up to 0.006, 1%, and 7% |
| 0.35 s and 0.5 | D4: deviation and persistence of the generated noise | Round values close to the real ones |
| 0.05, with 20,000 stops | Recovery of a known median and spread of the delay | The errors with that many stops are near 0.01 |
| 5 s | Recovery of a known VSC loss of 20 s | Loose: without noise, all the stops give 20.0 s |
| 2,000 | Simulated samples in C4 | Leaves about 10 samples beyond each end of the 99% |
| 4,000 | Scenarios in the test of the errors and correlations of `configs/` | Makes its margin of 4 errors 4.5% of each deviation, and 0.06 in the correlations |
| 1.1 units of the last digit | Difference allowed between `configs/` and a new fit | Another machine may round the last digit differently |
| 20,000 | Draws in the test of the parameter draws | Makes its margin of 4 errors 0.03 deviations |
| 200 and 10,000 | Generated races in D4, and scenarios in C2 | In D4, variances are known within 10%. In C2, the ends of the interval are known within about 2% of the deviation |
| 10, 20, and 30 laps | Lengths in the comparison between compounds | Asked for by the user |

The coefficients of `normal_quantile` in `pitwall/car.py` are not chosen: they are those of the published algorithm (AS 241, Wichura, 1988).

## Austin and Catalunya

Calibrated on 2026-12-24 with the same method and two changes approved by the user: the pit loss under a VSC and, on 2026-12-28 and after seeing the results, leaving out the repairs. No number was adjusted.

**A circuit is accepted if** C1 passes, no parameter is missing or stuck at a limit, and `race`, `compare`, and `pitwall` run in full. Both are accepted.

| | Austin | Catalunya |
|---|---|---|
| Clean laps: soft, medium, hard | 153, 77, 258 | 29, 103, 341 |
| Cars that cannot race (no clean laps) | 87 | 18 |
| **C1**, gain over no degradation (s) | **0.187 ± 0.055: passes** (3.4 errors) | **0.454 ± 0.047: passes** (9.7 errors) |
| **C2**, stints inside the 90% interval | **33 of 42 (78.6%): fails** (minimum 80.7%) | **passes** (52 stints) |
| C4, quantiles of the delay | passes | passes, without the repair of car 23, below |
| Fuel (s/lap) | 0.0574 ± 0.0085 | 0.0550 ± 0.0023 |
| New medium against soft (s) | 0.07 ± 0.20 | 0.07 ± 0.30 |
| New hard against soft (s) | -0.03 ± 0.20 | 0.63 ± 0.25 |
| Wear, soft (s/lap) | 0.064 ± 0.013 | 0.161 ± 0.025 |
| Wear, medium (s/lap) | 0.067 ± 0.011 | 0.162 ± 0.013 |
| Wear, hard (s/lap) | 0.052 ± 0.014 | 0.105 ± 0.007 |
| Oldest soft, medium, and hard (laps) | 27, 24, 40 | 14, 25, 30 |
| Noise kept per lap | 0.42 ± 0.12 | 0.50 ± 0.06 |
| Pit loss, green (s) | 21.79 ± 0.31 (11 stops) | 24.55 ± 0.45 (10 stops) |
| Pit loss, VSC (s), from the ratio | 10.6 ± 1.1 | 12.0 ± 1.3 |
| Pit loss, safety car (s) | 12.4 ± 0.9 | 13.9 ± 1.0 |
| Delay, median and spread | 0.92 ± 0.21, 0.51 ± 0.15 | 1.23 ± 0.28, 0.39 ± 0.10 |

C2 in Austin is accepted as a known limit, as in Hungary and Spielberg, and its test expects the failure.

### Pit loss under a VSC, from other races

With fewer than 5 usable stops under a VSC, a circuit takes the mean ratio of other races times its own green loss, with the errors of both. It is the method of the safety car: per race, the median loss under the VSC over that of the green stops, with 3 stops of each kind or more, and each race counts the same.

| Race | Ratio | Stops under a VSC |
|---|---|---|
| Hungary | 0.536 | 5 |
| Madring | 0.386 | 9 |
| Silverstone | 0.608 | 3 |
| Spa | 0.347 | 4 |
| Spielberg | 0.560 | 5 |
| **Mean** | **0.488 ± 0.051** | 26 |

All the dry races of 2026 without a red flag were looked at. Baku, Las Vegas, Miami, Shanghai, and Suzuka had no VSC. Austin has 1 usable stop, and Catalunya, Singapore, and Yas Marina 2, fewer than 3. Lusail has none. In Melbourne the source places most stints one lap early, so its pace cannot be fitted. These four last races were downloaded only to look at them and are not stored in `data/`, because that would change the pace of the cars in `race --validate` and `pitwall`.

**Both circuits lost more than the ratio says in their own few stops:** 14.9 s in Austin (1 stop) against 10.6, and 19.4 and 17.7 s in Catalunya against 12.0. They are too few to tell, but if they are right, the simulator makes a stop under a VSC too cheap there. Counting also the races with 1 or 2 stops, nine in all, the ratio would be 0.54.

### Strange parameters

- **Repair in Catalunya:** car 23 was 13 minutes (777.7 s) in the pits and went on. A stop longer in the pit lane than a normal green lap of the circuit is a repair, not a pit stop, so it is left out of the pit loss and the delay, in every circuit. It is the only one in the twelve stored races: the next longest stop is 47.1 s, about half a lap. When it counted, the spread of the delay was 0.57 and C4 failed. The files of the other three circuits do not change by a single byte.
- **Traffic loss in Catalunya:** 0.10 ± 0.20 s, positive but not told apart from zero. Even so, M2 gains there (`reports/engines.md`).
- **Hard tyres in Austin:** their wear is almost the same thing as the fuel for the data (correlation 0.90), so neither is well known alone.
- **Noise of car 14 in Austin:** 1.22 s. The others are between 0.24 and 0.56 s.
- **Softs in Catalunya:** 29 clean laps, none older than 14 laps. The softs and mediums wear twice as fast as in the other circuits.
- **Base pace with few laps:** cars 18, 43, and 63 in Austin (5, 8, and 7) and 27, 77, and 87 in Catalunya (1, 5, and 3). They take the noise of all the cars.

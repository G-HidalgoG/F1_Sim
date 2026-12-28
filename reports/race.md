# Race with rivals: calibration and tests

Values are ± one standard error. All of them are in `configs/`, written by `python main.py calibrate --circuit <circuit>`. Before it, the data have to be stored: `python main.py data --circuit <circuit>` for each race and `python main.py data --seasons`.

## Safety car

**Races used.** 11 races of 2026 had a safety car. Seven were dry and had no red flag: Baku, Las Vegas, Miami, Shanghai, Silverstone, Spa, and Suzuka. Left out: Monaco, Monza, and Mexico City (red flag), and Kuala Lumpur (rain). In Miami it only rained after the end.

**Lap tables.** D1 to D3 pass in the seven races. In five cars, D1 needs a penalty decided after the race, which is not in its messages and was taken from the news: Bortoleto in Baku (10 s), Hadjar in Las Vegas (10 s), Verstappen and Leclerc in Miami (5 and 20 s), and Sainz in Silverstone (one lap). They are listed in `tests/test_data.py`. `python main.py data` does not know them and shows those differences.

**Pit loss.** Per race, the median loss of the stops under the safety car over the median of its green stops. A stop is compared with the cars within 8 s that did not stop, as under a VSC. A race needs 3 stops of each kind, so four of the seven count:

| Race | Ratio | Stops under the safety car |
|---|---|---|
| Shanghai | 0.56 | 4 |
| Silverstone | 0.64 | 5 |
| Spa | 0.61 | 5 |
| Suzuka | 0.46 | 3 |
| **Mean** | **0.567 ± 0.039** | 17 |

Baku has only 2 green stops, Miami 2 stops under the safety car, and in Las Vegas nearly everybody stopped, so there is nobody to compare with. Baku would give 0.56. Comparing with the cars within 20 s, the four races give 0.64 on average.

**Lap time.** Median of the laps run entirely behind the safety car over the expected ones, per race: 1.39 to 1.56 in the seven races, mean **1.470 ± 0.024**.

**Applied to the circuits**

| | Hungary | Spielberg |
|---|---|---|
| Pit loss, green (s) | 22.5 ± 0.9 | 21.7 ± 0.2 |
| Pit loss, VSC (s), own data | 11.9 ± 1.1 | 13.0 ± 0.8 |
| Pit loss, safety car (s) | 12.7 ± 1.0 | 12.3 ± 0.9 |
| Lap under a VSC (s) | 115.5 | 97.8 |
| Lap behind the safety car (s) | 125.9 | 106.6 |

**Gaps.** What exceeds 1.51 ± 0.27 s shrinks in one lap to a fraction of 0.05 ± 0.13 (291 gaps between cars on the lead lap). The gaps close almost at once.

**No lap behind the safety car is faster than a green one.** All the gaps ahead of a car close at the same time, so without a limit a car 200 s behind would regain them in one lap, with a negative lap time. With it, that car catches up over several laps. The limit is the median clean lap of the circuit, `green_lap`, and it is an assumption, approved by the user: in the seven races, the fastest lap behind the safety car was 0.996 times the expected green one.

**VSC lap time.** 1.348 ± 0.007 times the green one, from what 7 VSCs of four races cost while they lasted. The literature uses 1.4 for a VSC and 1.6 for the safety car.

## How often things happen

Dry races without a red flag, from 2023 to 2026. Neutralizations counted are those that cover the start of a lap.

| Season | Races | VSC per race | Safety cars per race | Retirements per race |
|---|---|---|---|---|
| 2023 | 17 | 0.24 | 0.59 | 2.2 |
| 2024 | 19 | 0.16 | 0.47 | 1.7 |
| 2025 | 21 | 0.48 | 0.57 | 1.9 |
| 2026 | 16 | 0.88 | 0.50 | 3.8 |

**A car that stops in the last 10% of the race also counts as retired.** The results classify it with a number, so only its status tells it from a lapped car. Until 2026-12-24 these cars were not counted: the rate was 0.0030 per car and lap, and 3.4 per race in 2026. In two cars of earlier seasons (Australia 2024 and Canada 2025) the source gives a status of finished with fewer laps than the leader; they are not counted, and those seasons do not set the rate.

**Earlier seasons are only used where 2026 agrees with them.** Safety cars, and how long each neutralization lasts, come from the four seasons. How often a VSC starts and a car retires come only from 2026: that season had about three times as many VSCs per race as the mean of the other three, and twice as many retirements.

The probabilities depend on the laps spent in each status:

| Per lap | Probability |
|---|---|
| Safety car, first lap after the start or a restart | 0.094 ± 0.025 |
| Safety car, later | 0.0064 ± 0.0013 |
| VSC | 0.016 ± 0.004 |
| End of a VSC, after 1 lap / later | 0.70 / 1.00 |
| VSC that becomes a safety car | 0.026 ± 0.026 |
| End of a safety car, after 1 / 2 / 3 / more laps | 0 / 0.28 / 0.48 / 0.57 |
| Retirement, per car | 0.0034 ± 0.0004 |

## Rate per circuit

**Decision: the common rate stays, for the VSC and for the safety car.** The data show no difference between circuits, so `configs/` has no multipliers and its values do not change. The code that fits, checks, and applies them stays, and decides again whenever the seasons are downloaded.

The 73 dry races without a red flag, at 25 circuits. Only neutralizations that start from green count.

| | VSC | Safety car |
|---|---|---|
| Events | 31 | 38 |
| Spread `s` between circuits | 0 | 0 |
| Largest `s` the data allow (95%, one-sided) | 0.46 | 0.67 |
| Gain leaving out 2023 / 2024 / 2025 / 2026 | 0.000 / 0.000 / 0.000 / 0.000 | 0.000 / 0.000 / -0.015 / 0.000 |
| Total gain | 0.000 | -0.015 |
| Adopted | No | No |

- **A gain of 0 is not a tie by chance:** without that season, `s` is also 0, so both versions are the same. The exception is the safety car without 2025, with `s` = 0.23, and it predicts 2025 slightly worse than the common rate.
- **Checked in another way:** if all the circuits were equal, differences as large as the real ones would appear in 94% (VSC) and 53% (safety car) of the cases (chi-squared statistic, 20,000 simulated histories).
- **It does not prove that the circuits are equal.** With 600 simulated histories per case, on the real calendar, a multiplier is adopted this often (± 2 points at most):

| Real spread | VSC | Safety car |
|---|---|---|
| 0 | 12% | 10% |
| 0.5 | 31% | 41% |
| 1 | 72% | 81% |

They are close to those of `specs/race.md`, although two of the six (10% against 13%, and 31% against 36%) are 2 to 3 errors lower. That study is not stored, so the reason is not known. A spread of 1 can be ruled out; one of 0.4 cannot.

**Events and expected events per circuit.** With `s` = 0, every circuit has a weight of 0 and a multiplier of 1, for both kinds.

| Circuit | VSC | Expected | Safety car | Expected |
|---|---|---|---|---|
| Austin | 2 | 1.7 | 1 | 2.0 |
| Baku | 0 | 1.5 | 4 | 1.9 |
| Catalunya | 2 | 2.0 | 1 | 2.1 |
| Hungaroring | 1 | 2.2 | 0 | 2.2 |
| Imola | 1 | 0.6 | 1 | 1.1 |
| Interlagos | 1 | 0.5 | 1 | 0.7 |
| Jeddah | 0 | 0.7 | 3 | 1.4 |
| Las Vegas | 2 | 1.4 | 3 | 1.9 |
| Lusail | 1 | 1.7 | 5 | 2.2 |
| Madring | 1 | 0.9 | 0 | 0.5 |
| Melbourne | 3 | 1.0 | 0 | 1.1 |
| Mexico City | 1 | 0.8 | 1 | 1.1 |
| Miami | 3 | 1.7 | 2 | 2.1 |
| Monte Carlo | 1 | 0.6 | 0 | 0.7 |
| Montreal | 0 | 0.8 | 2 | 1.1 |
| Monza | 0 | 0.8 | 0 | 1.2 |
| Sakhir | 1 | 0.8 | 1 | 1.5 |
| Shanghai | 1 | 1.4 | 2 | 1.5 |
| Silverstone | 0 | 1.0 | 2 | 0.9 |
| Singapore | 3 | 1.9 | 1 | 2.2 |
| Spa-Francorchamps | 1 | 0.9 | 1 | 1.2 |
| Spielberg | 3 | 2.1 | 2 | 2.5 |
| Suzuka | 0 | 1.4 | 2 | 1.4 |
| Yas Marina Circuit | 2 | 1.8 | 0 | 2.0 |
| Zandvoort | 1 | 0.7 | 3 | 1.4 |

**Known limit.** The races with a red flag or on wet tyres are left out, and they are not spread evenly, so a circuit can look calmer than it is.

**R8 and R9: passed.** In generated histories of 200 circuits with a spread of 0.5, the fit recovers it and its errors are the real ones. With no spread, the weight is as low as chance gives. The gain of a season does not depend on its own events in the fit. In full races, a safety car multiplier of 3 gives more safety cars.

## Traffic and overtaking

Both are fitted together, by maximum likelihood, on each car and the one ahead. A car that ends a lap within 1 s behind another hides its real pace, so that lap only says that it was fast enough to get there and did not pass.

| | Hungary | Spielberg |
|---|---|---|
| Traffic, just behind (s per lap) | 0.35 ± 0.21 | 0.26 ± 0.19 |
| Margin with probability 1/2 of passing (s) | 1.46 ± 0.33 | 0.74 ± 0.15 |
| Spread of that margin (s) | 0.35 ± 0.12 | 0.18 ± 0.13 |
| Separation (s) | 0.52 | 0.51 |
| Passes, pairs | 28, 746 | 29, 725 |

- **The reach of the traffic is an assumption: 2.5 s, the gap of a clean lap.** It is not the best fit: 8 s, the longest tried, gains about 4 in the logarithm of the likelihood in both circuits. But the base pace already takes the laps beyond 2.5 s as free of traffic, and in Hungary 1 s also fits better than 2.5, so the data do not give a clear value. The midpoint hardly depends on it (1.45 to 1.49 s in Hungary, 0.73 to 0.76 s in Spielberg); the traffic loss does, from 0.87 s with a reach of 1 s to 0.21 s with 8 s in Hungary.
- **Overtake Mode:** letting the midpoint change within 1 s does not improve the prediction (twice the gain of the logarithm of the likelihood: 1.63 in Hungary and 1.95 in Spielberg; 3.84 would be needed). It is not added.
- **Overtaking does not transfer between circuits.** With the values fitted on the seven other races, the simulation gives 69 overtakes in Hungary and 53 in Spielberg, against 41 and 39 real ones.
- **Known bias:** on races generated with the values of each circuit, the fit gives too much traffic loss, by 0.26 ± 0.03 s in Hungary and 0.08 ± 0.02 s in Spielberg. The midpoint comes out at 1.40 s instead of 1.46, and at 0.61 s instead of 0.74. In Hungary the bias of the loss is as large as its error, so its value there is hardly known. It is not corrected.
- **The separation is the median gap of the held cars**, although the simulator uses it as a minimum. Half of the real held cars end closer: 5% of them under 0.19 s in Hungary and 0.32 s in Spielberg.

## Tests

- **R1 to R5 and R7: passed**, with invented parameters. Undercut (R5), probability of getting ahead by stopping one lap before the other car, against stopping on the same lap: from 8% to 72% with tyres 25 laps old, and from 8% to 16% with tyres 2 laps old.
- **E1 to E4: passed again** with every random draw.
- **R6: passed, with the limits below.**

| R6: 2026 races out of the fit | Real | Simulated |
|---|---|---|
| VSCs, first and second half | 7 and 7 | 7.5 ± 3.0 and 7.4 ± 3.0 |
| Safety cars | 4 and 4 | 5.3 ± 2.2 and 5.3 ± 2.2 |
| Neutralized laps | 26 and 24 | 26.5 ± 9.1 and 27.1 ± 9.8 |
| Retirements | 33 and 28 | 30.2 ± 5.9 and 31.9 ± 5.7 |

The halves take the 16 dry races of 2026 alternately; the rates come from all the other races, those of 2023 to 2025 included.

| R6: races of the fit | Hungary | Spielberg |
|---|---|---|
| Overtakes, real | 41 | 39 |
| Overtakes, simulated (95% interval) | 34 (18 to 70) | 28 (11 to 59) |
| Passes on odd laps, fitted on the even ones: real, predicted | 14, 17.5 | 9, 13.9 |
| Passes on even laps, fitted on the odd ones: real, predicted | 14, 15.8 | 20, 16.9 |
| Stops per car, real | 2.05 | 1.86 |
| Stops per car, simulated | 1.87 | 1.81 |

1. **Overtakes are not compared with a race out of the fit.** There is only one race per circuit in 2026, and the values do not transfer. Laps out of the fit replace it.
2. **Repeated in Block 15**, where the cars know the track status before deciding, with the same margins. In Block 8, one lap late, the simulated overtakes were 30 and 25, and the stops 1.80 and 1.79: both are slightly closer to the real ones now. With the provisional policy they were 37 and 38, and 2.07 and 2.04. The table is computed with the wear and the pit loss of the same race. The neutralizations and retirements of the first table came out identical, as they should.
3. **Retirements support using only 2026.** With the rate of the four seasons, clearly lower, one of the halves is 3.2 deviations away and the test fails.
4. **Yellow flags:** the real overtakes leave out the laps with a yellow flag, and the simulator has none. On both sides, the lap of a stop and the next one do not count.

## Policy of the rivals (P4)

**Decision: each rival follows one of 50 tables, drawn with the errors of the parameters** (option 2 of `specs/policies.md`). With a single table, cars that start on the same compound stop on the same lap much more often than the real ones. **But option 2 does not match both real races:** the real share is inside its central 95% in Hungary and below it in Spielberg. As agreed, it is reported and nothing was tuned. Repeated in Block 15, where the cars know the track status before deciding; the rule gave the same option.

`python main.py race --circuit <circuit> --stops`: 200 races, seed 0, from the real gaps and tyres after lap 1, with the 20 cars of each file.

| First stops on the same lap | Hungary | Spielberg |
|---|---|---|
| Real | 3.8% (4 of 106 pairs) | 14.2% (15 of 106) |
| One table: mean ± deviation between races | 95.2 ± 4.6% | 100 ± 0% |
| 50 tables: mean (central 95%) | 15.4% (0 to 33.3) | 51.3% (33.4 to 100) |
| 50 tables in Block 8, one lap late | 18.8% (5.8 to 76.2) | 42.5% (24.9 to 100) |

They are the pairs of cars that started on the same compound and both made their first stop on green. The simulated races without any such pair are left out: 36 to 52 of the 200, depending on the case. They were 11 to 23 in Block 8: now more first stops are made under a neutralization, and those do not count. A small part of any difference with Block 8 comes from lap 2: it was green in both real races, so now it is green in all the simulated ones, and before about 11% of them had a neutralization on it.

| Other figures, real and simulated with 50 tables | Hungary | Spielberg |
|---|---|---|
| Stops under a safety car or a VSC, real | 16.3% | 12.2% |
| The same, simulated (central 95%) | 29.3% (0 to 90) | 26.2% (0 to 91) |
| Stops per car, real | 2.15 | 2.05 |
| The same, simulated (central 95%) | 1.86 (1.55 to 2.50) | 1.83 (1.55 to 2.40) |

- **Why they still coincide too much:** the tables only differ by the errors of the parameters. The rivals do not look at the cars around them, and all of them know the same parameters of the circuit. The real cars also react to each other.
- **They stop under a neutralization twice as often as in Block 8** (14% then), because they no longer miss its first lap. The mean is above the real share in both circuits, but one race says little: the central 95% goes from 0 to 90%.
- **They stop a bit less than the real ones on average**, but now the real stops per car are inside the central 95% in both circuits; in Block 8 they were above it. These figures count the 20 cars of the file; R6 counts the 22 of the race.
- **Status of a real stop:** the one when the car enters the pits, from the time of its exit and its time in the pit lane. A yellow flag counts as green, because the simulator has none.

## What it cost to know a neutralization one lap late (P5)

**A record of Block 8.** Since Block 15 every car knows the status of the lap about to run, so there is no delay left to measure and the code is gone; it is in the commit of Block 8 (`8538de3`). The figures were not repeated. They are for one car that knows it while the others do not, so they do not say what the change gives to all of them.

**A VSC costs time and positions; a safety car does not.** Every car takes its turn in the same 4,000 races, with the table of the mean parameters and with one that knows the status of the lap about to run. The rivals never know it. Positive means that knowing it late costs.

| | Hungary, seconds | Hungary, positions | Spielberg, seconds | Spielberg, positions |
|---|---|---|---|---|
| **VSC**, per race | +1.12 ± 0.07 | +0.076 ± 0.007 | +0.73 ± 0.05 | +0.038 ± 0.006 |
| VSC, per race with one | +2.10 ± 0.10 | +0.184 ± 0.010 | +1.43 ± 0.07 | +0.117 ± 0.008 |
| **Safety car**, per race | -0.28 ± 0.03 | -0.031 ± 0.004 | -0.28 ± 0.02 | -0.040 ± 0.004 |
| Safety car, per race with one | -0.57 ± 0.05 | -0.064 ± 0.008 | -0.57 ± 0.05 | -0.082 ± 0.008 |
| **Both**, per race | +0.84 ± 0.07 | +0.036 ± 0.008 | +0.51 ± 0.05 | +0.007 ± 0.006 |
| Both, per race with one | +1.22 ± 0.09 | +0.074 ± 0.010 | +0.80 ± 0.07 | +0.033 ± 0.008 |

The seconds are those of the cars that finish. In the simulation, 66% of the races have a VSC and 48 to 49% a safety car.

- **Why knowing about a safety car makes it worse.** It is not an error of the calculation: a car alone gained what the tables said, for the three cases, and with the safety car that is only 0.07 s per race. But the table does not know that the gaps close behind a safety car. For a car alone, stopping one lap later there costs nothing and leaves newer tyres, so when it knows that the safety car stays, it waits. In a race, the one that stops earlier recovers its loss while the gaps close. In a check with 1,200 races, most of the loss came from cars that waited one more lap.
- **So the safety car figure measures the limit of the table more than the delay.** An engine that simulates the other cars could use that knowledge better. This does not tell how much.
- **With a VSC**, a car alone gains 1.77 s per race in Hungary and 1.12 s in Spielberg. In the race it keeps about two thirds of it.

## Too many cars close together

**The comparison.** The first figures, 28% and 26% against 18% and 16%, mixed the stops of a test policy and drawn neutralizations with the real ones, and cannot be reproduced. In the comparison below, the simulator starts from the real gaps after lap 1 and repeats the real stops, compounds, VSCs, and retirements. Both sides count the same cars and laps: green, without a pit entry or exit. 60 scenarios.

| Gaps under 1 s | Hungary | Spielberg |
|---|---|---|
| Real | 16.6% | 14.5% |
| Simulated (95% interval) | 29.0% (23.6 to 34.1) | 24.1% (19.8 to 28.7) |
| Difference, points | 12.4 | 9.6 |
| Gaps from 0.5 to 0.75 s, real and simulated | 6.5%, 25.6% | 6.2%, 20.2% |

The difference is real. It does not come from the two errors of the core that the review found: before correcting them, it was 12.9 and 9.8 points.

**Where it appears.** Simulating from the real state of each lap, a third (Hungary) and a fifth (Spielberg) of the difference is there after a single lap, and it then builds up. Starting from lap 10, 20, or 30 does not avoid it.

- **Cars that are 1.5 to 2 s behind get close too easily:** in one lap, 5% of the real ones end within 1 s, against about 20% of the simulated ones.
- **Cars that are close stay close for too long:** from one lap to the next, 69% (Hungary) and 62% (Spielberg) of the real gaps under 1 s are still under 1 s, against 78% and 76%.

**How much each cause explains**, as a part of the difference. They overlap and cannot be added.

| Cause | Hungary | Spielberg | Does it predict laps out of the fit better? |
|---|---|---|---|
| Reach of the traffic, 1 to 8 s | -5 to 5% | -12 to 7% | No |
| Fade of the traffic | -4 to 4% | -4 to 4% | No |
| Limit of a clean lap, 1.5 to 4 s | -5 to 3% | -13 to 5% | 1.5 s does, by 1.5 and 2 errors |
| Traffic by the gap at the end of the lap | 10% | 20% | By 2.2 and 2.2 errors leaving out laps, and 2.2 and 0.2 leaving out cars. But races generated without this effect give part of that gain too |
| Gap of a held car drawn, by its distance at the start | 27% | 45% | By 3.0 and 0.9 errors leaving out laps, and 2.2 and 1.3 leaving out cars |
| Order of the encounters | 6% at most | 5% at most | Not tested |
| Form of the overtaking probability | -6 to 31% | -3 to 16% | No form is better in both circuits, and those that move the share most are worse |
| Time lost by lapped cars | 11% | 8% | Yes, by 3.5 and 5.6 errors |
| The same, with noise shared with the car ahead | 27% | 21% | Both parts do |
| Errors of the pace, starting noise, stops of the test policy | 0% | 0% or worse | |

Pace differences between cars would matter a lot, but the data agree with the present ones: the slope of the real pace on the predicted one, in stints out of the fit, is 0.94 ± 0.07 and 0.92 ± 0.08.

**Decision after this study: the model does not change.** A change had to predict laps out of the fit better by more than the noise (2 errors), bring the share closer in both circuits, and keep the tests passing.

- **Drawn gap of a held car:** the largest effect, but its gain in Spielberg is within the noise. It is also the best of about 15 forms tried, and it breaks R7 as it is written, since cars could end closer than the separation. It had one more test, below.
- **Traffic by the gap at the end of the lap:** its gain in Spielberg disappears when leaving out cars.
- **Lapped cars:** the data support it, but lapped cars are out of the scope of `SPEC.md`, and it explains about a tenth. It was tried on the laps when the real cars were lapped, not in a free simulation.
- **Noise shared with the car ahead:** the data support it, but alone it takes the share further from reality in Spielberg. With the time lost by lapped cars it helps in both, but those are two changes.

No parameter was tuned to match the share. More than half of the difference has no cause that the data prove. With one race per circuit, more races are needed to tell these forms apart.

### Last test: a separation that depends on the starting gap

One form only, the simplest one of the study: the gap of a held car is drawn from a log-normal whose median grows with a power of the gap at the start of the lap. It had to meet three conditions, set before the test. **It meets two of them, so the separation stays fixed.**

**1. Does it predict better in other races? Yes.** The other eight stored races, on laps left out of the fit: ten blocks of laps per race, each race with its own values. Both models have the same noise (Student t), traffic, and form of overtaking. The score is the logarithm of the probability given to what happened: the car passes, ends within 1 s, or ends further back.

| Race | Pairs | Gain over the fixed separation |
|---|---|---|
| Baku | 529 | +20.4 ± 15.8 |
| Las Vegas | 364 | +11.4 ± 10.9 |
| Madring | 590 | +69.8 ± 43.1 |
| Miami | 500 | -0.3 ± 2.4 |
| Shanghai | 479 | +6.3 ± 4.6 |
| Silverstone | 503 | +5.5 ± 3.7 |
| Spa | 406 | +2.5 ± 3.5 |
| Suzuka | 699 | +20.0 ± 9.6 |
| **All together** | 4,070 | **+135.7 ± 50.2 (2.7 errors)** |

Half of the gain comes from Madring, whose pace is not well explained; without it, the gain is 65.8 ± 22.6 (2.9 errors). With the error taken from the differences between the eight races, it is 2.1 errors. Against the present model, with its normal noise, 3.3. The base pace was fitted with all the laps, also those left out, in both models.

**2. Does the share of gaps under 1 s get closer to reality? Yes, in both**, with the values fitted again, in 60 scenarios. It explains 26% of the difference in Hungary and 47% in Spielberg.

| | Hungary | Spielberg |
|---|---|---|
| Real | 16.6% | 14.5% |
| Fixed separation | 29.0% | 24.1% |
| By the starting gap | 25.8% | 19.6% |
| Gaps under 0.5 s, real and by the starting gap | 5.6%, 12.4% | 3.1%, 7.3% |

**3. Do all the tests still pass? No: 5 fail.** It was put in the core and in the calibration of a separate copy, with no margin changed.

- **Four, two per circuit, because the traffic loss comes out negative:** -0.04 ± 0.24 s in Hungary and -0.07 ± 0.17 s in Spielberg. The simulator does not allow a car to gain time behind another one and uses 0, so it no longer simulates what its file says (`test_every_field_of_the_core_is_its_entry_in_the_config` and `test_parameters_vary_with_the_errors_and_correlations_of_the_config`). The new gap takes over what the traffic explained: adopting it means changing the traffic model too.
- **One, because its data have a fixed separation** (`test_encounters_recover_known_values_within_their_error`). It would have to be written again for the new form, so this failure says nothing against it.

R1 to R7 and E1 to E4 passed in that copy; R1 to R5 and R7 use invented values with a fixed separation, so they do not test the new form. `tests/test_data.py` and `tests/test_environment.py` were not run there, because they do not use what changed. The scripts are in `results/bunching/scripts_D/` (local).

## Track status known before deciding (Block 15)

The status of a lap is drawn at the end of the previous one, so every policy knows it when it decides. Before, the cars reacted one lap late.

- **E6: passed in both cores.** The status that the policy sees on a lap sets its time and its pit loss. A car that stops as soon as it sees a neutralization pays the reduced loss on that same lap.
- **Nothing else changed**, checked once against the code of Block 8. With a policy that does not look at the status, the times, positions, and retirements are identical, number by number, and so is the status of every lap: 3,000 races per circuit in the compiled core and 25 in the reference. The new tables, the mean one and the 50 of the rivals in both circuits, have the same actions as those of P5 that knew both kinds: no difference in 141 million cells.

## Known limits

- **A car that has already passed the pit entry can still stop.** The status is the one at the line and every car can use it, so when a neutralization is announced some cars react slightly too well. How often it happens is not measured.
- **The table does not know that the gaps close behind a safety car**, so there it may stop one lap too late. It matters more now that it sees every safety car in time (P5).
- **Lapped cars are out of scope:** being lapped costs a car about 1.3 s each time, and the simulator does not include it, so the total time of those cars is too low.
- **Too many cars close together:** see above. The simulator gives too much weight to being stuck behind another car.
- The drawn parameters are kept within what is possible, which moves some means: the fraction of the gaps kept behind the safety car is 0.08 on average instead of 0.05, and the traffic loss is 0 in 5% (Hungary) and 9% (Spielberg) of the scenarios.
- A safety car slows the race from the next lap on, so about half a lap of it is not simulated. It affects all the cars alike.
- 6 of the 20 VSCs of 2026 do not cover the start of any lap and are not simulated.
- The probability of a retirement is the same on every lap. In the real races, 17 of 171 happened on the first one.
- A car that stops has no traffic on that lap. It meets the cars around it from the next one.

## Numbers chosen by hand

None was tuned to make a test pass.

| Number | Use | Reason |
|---|---|---|
| 3 stops | Minimum of each kind for a race to give a ratio of pit loss | With fewer, one odd stop decides the median |
| 8 s | Cars that a stop is compared with | The one already used for the VSC |
| 2.5 s | Reach of the traffic | The gap of a clean lap. The data do not tell it |
| Median | Separation, from the gaps of the held cars | A minimum would be set by the oddest lap |
| Green lap | Shortest lap behind the safety car | Assumption approved by the user. The real ones are hardly faster (0.996 times). Without it, laps could be negative |
| 1 s | Gap at the end of a lap to count as held up | With 0.7 or 1.4 s, the midpoint moves 0.11 s at most, well within its error |
| 8 s | Largest gap of the pairs in the fit | Beyond it there is no traffic with any of the reaches tried |
| 3 s | Laps further from the expected time are left out | They had some other problem |
| 4 laps | Age from which the probabilities do not change | There are few longer safety cars |
| 40 scenarios, 3 deviations | R6, races out of the fit | Eight comparisons; a deviation from 40 samples is known within 11% |
| 60 scenarios, 95% | R6, overtakes | Two comparisons |
| 50 tables | Policy of the rivals | From `specs/policies.md`: an assumption |
| 200 races, 2 errors | P4 | Set in `specs/policies.md` before seeing the result |
| 0.5 stops | R6, stops | With more, the usual number of stops would be another one |

## Austin and Catalunya

Calibrated on 2026-12-24; the pace and the pit loss are in `reports/car.md`. What a safety car does, and how often things happen, are the same as in the other circuits, from the same nine races and the same seasons. Austin and Catalunya are not added to those nine, so that the files of Hungary and Spielberg do not change.

| | Austin | Catalunya |
|---|---|---|
| Traffic, just behind (s per lap) | 0.40 ± 0.14 | **0.10 ± 0.20** |
| Margin with probability 1/2 of passing (s) | 0.71 ± 0.07 | 0.84 ± 0.08 |
| Spread of that margin (s) | 0.11 ± 0.04 | 0.13 ± 0.07 |
| Separation (s) | 0.51 | 0.77 |
| Passes, pairs | 30, 576 | 25, 538 |
| Overtakes, real | 38 | 36 |
| Overtakes, simulated (95% interval) | 37 (19 to 66) | 35 (13 to 63) |
| Stops per car, real | 1.45 | 2.18 |
| Stops per car, simulated | 1.16 | **2.69** |

- **No traffic loss is zero or negative.** That of Catalunya is only half an error above zero. When a circuit has it at zero or below, `calibrate`, `race`, `compare`, and `pitwall` say on screen that M2 will add little there.
- **R6 fails in Catalunya, by the stops:** 0.51 more per car than in the real race, with a margin of 0.5. The overtakes pass, and so does all of R6 in Austin. It is accepted as a known limit: the margin did not change, nothing was adjusted, and the test expects this failure. With the final positions that do not come true as often as the simulator says (`reports/pitwall.md`), it makes Catalunya less reliable, and the commands say so on screen. Leaving out the repair of car 23 did not change it. The cause was not studied.
- **First stops on the same lap (P4):** the real share is 2.0% in Austin and 12.1% in Catalunya, and the simulated one with 50 tables 22.9% and 28.9%, with both real ones inside the central 95%.

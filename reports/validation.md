# Validation with real races (M3)

**Result: the simulator does not beat either of the two references.** It is level with "everyone finishes where they started" and worse, by about one error, than the historical frequencies by place on the grid. As agreed, nothing was adjusted after seeing it. It was repeated after correcting the rate of retirements (below) in Block 8, with the policy of the rivals and the real starting tyres instead of the provisional strategy, and in Block 15, where the cars know the track status before deciding. The conclusion was the same every time. The figures here are those of Block 15, except in the study of the causes.

Two races say little: the errors are large, and this does not prove that the simulator is worse either.

Run on 2026-12-24 with `python main.py race --circuit <circuit> --validate`, 10,000 races, seed 0. With seed 1 the mean scores change by 0.007 at most.

## What comes from the race that is predicted

**The parameters of the circuit come from the same race that is predicted.** There is only one race per circuit in 2026, so there is no other way to know them. This is not a clean test: it favours the simulator.

| From the predicted race | From other races |
|---|---|
| Fuel, wear, and pace of each compound | **Pace of each car** |
| Pit loss, green and under a VSC, and delay of the stops | What the first lap does to the order and the gaps |
| Traffic, overtaking, and separation | Historical frequencies of the reference |
| Persistence of the noise, and one deviation common to all the cars | |
| Green lap, and pace of the fastest car, which is common to all | |
| Grid, starting tyres, cars, and number of laps, which are known before the start | |

The effect of a safety car, and how often there are neutralizations and retirements, come from many races, and the predicted one is among them.

**Pace of each car:** its difference in seconds per lap to the fastest car, in the other nine stored races of 2026, Madring included. In each race it comes from the usual fit on its clean laps, and it counts only with 10 or more, the minimum already used for the noise. The value is the mean of its races, 3 to 8 per car. Its error is that of predicting one more race, 0.55 to 0.66 s, with a spread between races common to all the cars: 0.52 s without Hungary and 0.59 s without Spielberg. The noise of each car in `configs/` comes from its own race, so it is not used either.

## Score

For each car, the ranked probability score: how far the predicted probabilities are from the real position, in positions. Lower is better. For a prediction without doubt, like the grid, it is the distance to the real position.

**Criterion, set before seeing the result:** a reference is beaten if the mean score of both races is lower by more than 2 errors of the difference. The cars of a race are not independent, so the error is the deviation of the difference when each simulated race is taken as the real one.

| Mean score | Simulator | Reference | Difference | Beaten |
|---|---|---|---|---|
| **Where they started** | | | | |
| Hungary | 2.28 | 2.45 | -0.17 ± 0.72 | |
| Spielberg | 1.84 | 1.82 | +0.03 ± 0.73 | |
| Both | 2.06 | 2.14 | **-0.07 ± 0.51** | **No** |
| **Historical frequencies** | | | | |
| Hungary | 2.28 | 2.02 | +0.27 ± 0.27 | |
| Spielberg | 1.84 | 1.73 | +0.12 ± 0.27 | |
| Both | 2.06 | 1.87 | **+0.19 ± 0.19** | **No** |

The differences of both races were -0.07 ± 0.51 and +0.20 ± 0.19 in Block 8, and -0.06 ± 0.51 and +0.21 ± 0.19 with the provisional strategy of Block 6.

The historical frequencies come from the other 92 races of 2023 to 2026, wet ones and later ones included. The seasons before 2026 had 20 cars, so places 21 and 22 have little history.

## Probability given to the real result

| Mean over the 44 cars | Simulator | Historical | Where they started |
|---|---|---|---|
| Mean probability of the real position | 8.5% | 11.4% | 15.9% (7 cars of 44) |
| Geometric mean | 7.3% | 7.2% | 0 |

So that no probability is 0, the simulator and the history count one more race shared out among all the positions.

**Intervals:** the real position is inside the simulated 90% interval in 42 of 44 cars (21 of 22 in each race). It says little, because the intervals are very wide: all of them reach position 21 or 22, since about one simulated car in five retires.

## What it suggests

- **The simulator is too sure of beating the references, not of each position.** If the races were like the simulated ones, it would beat the grid by 1.81 and the history by 0.29. The real differences are 3.4 and 2.6 errors from that. But its own score is not worse than it expects, and its intervals cover enough: see the study below. C2, where the 90% intervals cover about 80%, is about the total time of a stint and not about positions.
- **The winner:** the car on pole won both races. The simulator gave it 26% and 22%; the history, 59%.
- **The largest error in both methods** is the retirement of car 81 in Hungary, third on the grid: a score of 9.3 for the simulator and 11.2 for the history.

These are only observations, and none led to a change.

## Study of the causes

Done on 2026-12-24, before correcting the rate of retirements, except where it says otherwise. The full report is in `results/m3_study/REPORT.md` (local). Five more races of 2026 were calibrated in a scratch copy. Hungary, Spielberg, Miami, and Silverstone were studied. Suzuka, Spa, and Shanghai were kept closed for one final test.

**How sure it is.** On the four races, with the corrected rate:

- **Of each position, not too much.** Its score is 2.40 and it expected 2.60: 0.20 ± 0.26 better. Its 80% intervals hold 86% of the cars. Two errors cancel in that mean: too little confidence in the cars that finish, and too much in those that retire.
- **Of beating the references, too much.** It promises to beat the history by 0.37, and loses by 0.19.

**The comparison.** Both references use what the grid says about the pace of a car that weekend, and the simulator uses the grid only as a starting place. On the other hand, it knows the parameters of the circuit from the race itself. The grid is a weak reference: the history beats it by 1.05 ± 0.06 in the 70 races of 2023 to 2025. Seeing a real difference of 0.2 with the history needs 7 to 15 races.

**Causes, by how much they change the score** (positions, lower is better; the parts overlap):

| Cause | Change | Kind |
|---|---|---|
| Pace of the cars that weekend, if it were known | -0.35 ± 0.09 | Limit of the data |
| Chance of retiring by place on the grid, instead of the same for all | -0.13 ± 0.11 | Missing in the model |
| Real stops instead of the provisional strategy | -0.07 ± 0.05 | Missing until Block 8. No cost shown |
| Real first lap | -0.06 ± 0.02 | Limit of the data |
| No interaction between cars at all | +0.04 ± 0.01 | Cars get stuck too much, but it hardly matters here |

**Bug, corrected.** A car that stops in the last 10% of the race is classified with a number and did not count as retired. The rate goes from 0.0030 to 0.0034 per car and lap.

### Known limits that come from it

- **The pace of a car does not depend on its place on the grid.** In seven races, a car that starts one place behind what its pace suggests is 0.068 ± 0.018 s per lap slower. A correction with that slope was tested once on the closed races, with two conditions set before. **It was rejected**: it met the first one and not the second.

| Condition | Needed | Suzuka | Spa | Shanghai | All | Met |
|---|---|---|---|---|---|---|
| Change of the score | below 0 | -0.07 | +0.05 | -0.11 | -0.05 ± 0.06 | Yes |
| Slope in those races (s per place) | above 0.055 | 0.122 | 0.008 | 0.168 | 0.047 | No |

  With three races, the test would reject a right correction 4 times out of 10, so this does not prove that the grid says nothing. No other form was tried.
- **Every car has the same chance of retiring.** In 20 races of 2026, 9% of the cars that started in places 1 to 7 retired, 11% in 8 to 15, and 32% in 16 to 22. It seems to be the car more than its place: four cars have almost half of the retirements. The simulator gives the same to all, so it retires too many fast cars. A correction was measured on the four studied races only, and it was not tested on the closed ones, by decision of the user.

## Limits

- **Penalties** are not simulated. In the study, one car went from 9th to 15th because of one.
- **Strategy.** The cars start on their real tyres and follow the policy of the rivals, not their real strategies. That policy still makes too many cars stop on the same lap (P4 in `reports/race.md`). It does not run tyres older than any in the clean laps.
- **Difference in seconds.** A lap of Spa is much longer than one of Spielberg, so the same difference in seconds does not mean the same. It was not corrected.
- **These figures are of two races**, Hungary and Spielberg, the only ones calibrated then. With Austin and Catalunya, see the end.
- **The real position is the official one**, with the penalties, which the simulator does not have.
- **The share of cars too close together** (`reports/race.md`) was not studied again here.

## First lap

Each car gets its place on the grid plus a normal variation. The order of the result gives its position after the lap, and the position gives the gap. The deviation is the one that gives the real mean change of position; the gap of each position is the median of the races; and the time of the leader is a ratio to the green lap. Cars that retire on the lap are drawn with the usual probability.

| Races used | Deviation (places) | Leader over the green lap |
|---|---|---|
| All 10, for `race` | 2.82 ± 0.40 | 1.029 |
| Without Hungary | 2.90 ± 0.45 | 1.026 |
| Without Spielberg | 2.97 ± 0.42 | 1.026 |

These values are fitted when the command runs and are not in `configs/`. In Spa and Las Vegas there was a safety car on the first lap; they are included, and the median limits their effect on the gaps.

## Numbers chosen by hand

All are assumptions, set before seeing the result.

| Number | Use | Reason |
|---|---|---|
| 2 errors | To say that a reference is beaten | The margin used in the rest of the project |
| 10 clean laps | For a race to count for the pace of a car | The minimum already used for the noise |
| 1 race | Shared out among the positions | Avoids probabilities of 0 without moving the rest |

## With Austin and Catalunya

Run on 2026-12-24 with the same command, 10,000 races and seed 0, and Catalunya again on 2026-12-28, without the repair of car 23 in the delay. With two more stored races, the pace of the cars comes from eleven others, and the first lap from eleven too, so the figures of Hungary and Spielberg move a little. **The conclusion is the same: neither reference is beaten.**

| Simulator minus the reference | Where they started | Historical frequencies |
|---|---|---|
| Hungary | -0.20 ± 0.72 | +0.24 ± 0.27 |
| Spielberg | 0.00 ± 0.74 | +0.09 ± 0.26 |
| Austin | -0.44 ± 0.61 | -0.11 ± 0.30 |
| Catalunya | -0.70 ± 0.70 | +0.15 ± 0.26 |
| **All four** | **-0.33 ± 0.35** | **+0.09 ± 0.14** |

In Austin and Catalunya, the real position is inside the simulated 90% interval in 21 of 22 cars.

# Pitwall with a past race (Block 11)

**Result: the pitwall follows a past race and gives one recommendation per lap, without data from after the decision, in 1.6 s on average.** In 552 decisions with eight cars, the two models of traffic agree in 92%. The easy one never leaves the plan of the base policy, so every disagreement is a lap where the main recommendation leaves that plan because of the traffic model, the part that is known to exaggerate. This says nothing about whether the advice is better than what the teams did: that cannot be known from a past race.

Run on 2026-12-24 with `python main.py pitwall --race <race> --car <number>`, seed 0.

## What comes from the race that is followed

**The parameters of the circuit come from the same race that is followed**, because there is only one race per circuit. The command says it on screen every time. This is not a clean test.

| From the followed race | From earlier races | From whole seasons, later races included |
|---|---|---|
| Fuel, wear, and pace of each compound | **Pace of each car** before the start | How often there are neutralizations and retirements |
| Pit loss, and delay of the stops | | What a safety car does to the laps, the gaps, and the pit loss |
| Traffic, overtaking, and separation | | |
| Noise of the laps, common to all the cars | | |
| Green lap, and pace of the fastest car, common to all before the start | | |

**Pace before the start.** The method is that of M3, but only with the races run before the one that is followed: 6 for Hungary and 3 for Spielberg. M3 uses the other nine, and for Hungary three of them (Madring, Baku, and Las Vegas) were run later. All the cars have a pace in the earlier ones.

**Pace during the race.** It is corrected on each lap with the clean laps of all the cars seen until then. Both sources are weighed by their errors, so the laps count more as they accumulate. Fuel, compounds, and wear are not corrected: they already come from these laps, which would count twice.

| Error of the clean laps of the next five laps (s) | Q1 | Q2 | Q3 | Q4 |
|---|---|---|---|---|
| Hungary, pace of before the start | 0.93 | 0.83 | 0.82 | 1.15 |
| Hungary, corrected | 0.83 | 0.55 | 0.48 | 0.75 |
| Spielberg, pace of before the start | 0.52 | 0.78 | 0.64 | 0.64 |
| Spielberg, corrected | 0.48 | 0.65 | 0.45 | 0.34 |

Q1 to Q4 are the quarters of the race. In Hungary, the error of the pace of car 63 goes from 0.51 to 0.17 s.

## When the decision is taken

In the simulator, a stop on lap 20 means new tyres on lap 20. In the real race, that car enters the pits at the end of lap 19, before the line. So the decision is taken when the car ends the **second sector of the previous lap**, the last timing point before the pit entry, and the crossing of the line is estimated.

Deciding with the time at the line would have shown the engine the stop of its own team: the pit entry already costs 2.7 s before the line on average in Hungary, and 4.5 s in Spielberg.

At that moment, the known data are the laps, sectors, stops, tyres, and messages up to then. The cars behind have not ended the lap either, and the lapped ones may be a whole lap away, so their time is also an estimate.

- **Time at the line:** the last known point plus the usual sectors of the car (median of its last 3 normal laps). The sector where a car is cannot end before now.
- **Rival that has just stopped:** once it leaves the pits, it has its new tyres and the whole loss of the stop. While it is inside, its old tyres are kept.
- **Lapped rival in the pits before the line:** it already has the loss of its stop. This was corrected after the review and the eight races were followed again: it changes four states in Spielberg, and no recommendation.
- **Neutralization:** it ends with the "VSC ENDING" or "SAFETY CAR IN THIS LAP" message, as in the calibration.
- **Car out of the race:** the one without any timing point for 90 s.
- **Doubtful or missing data:** the row of the lap and the saved decision name those cars.

**Expected position after pitting.** Each row says in which position the car would come out if it stopped now, and which cars would be just ahead and just behind. It adds the mean pit loss with the current track status to the time of our car at the line. The other cars are taken as if they did not stop. It was not compared with what happened in the real stops.

## Tests

- **W1: passes.** In both races, for cars 1, 63, and 87, every seventh lap and around each of their stops: with the future deleted and a false final result, the state, the pace, and, on the lap of a stop, the recommendation are the same to the last digit. Another test checks that only earlier races give the pace. The clock of the source is up to 0.45 s off.
- **W2: passes at the line, almost always when deciding.** Once the cars have crossed the line, their order is the published one (every third lap, without the cars that stop there). When deciding, the last sector is still an estimate: the position of our car is the published one in 94% of 534 laps without a stop, one place off in 30 laps, and two in one (car 43 in Spielberg, lap 2).
- **W3: passes.** 1.55 s per lap on average and 1.90 s in the 95% quantile, and 1.24 and 1.58 s in a second run, which gave the same decisions. The limit is 5 s, and the machine, an i7-14700HX, was free. It includes reading the new data, the state, the pace, and both answers. With four runs at the same time, 4.9 s: there the limit may act, and then M2 uses fewer scenarios.
- **W4: passes.** A saved decision, read from its file, gives the same to the last digit. `--repeat <lap>` does it.

Sixteen deliberate errors, each in a scratch copy, make the tests fail. Three of them passed at first, and the tests were extended.

## Eight races

The cars that started in places 1, 6, 11, and 16. They were chosen by their place and not by their results, but three of them (cars 1 and 63 in Hungary, and 63 in Spielberg) had already been run to try the command.

| Race | Car | Laps | Agree | Disagree on stopping | Leaves the base plan | Laps with a recommended stop | Same, easy traffic | Real stops |
|---|---|---|---|---|---|---|---|---|
| Hungary | 1 | 69 | 66 | 3 | 3 | 17, 18, 49 | none | 18, 40, 57 |
| Hungary | 63 | 69 | 54 | 15 | 15 | 11, 13 to 21, 24 to 28, 39 to 43, 48 to 55 | 24 to 28, 48 to 55 | 28, 55 |
| Hungary | 30 | 68 | 64 | 4 | 4 | 22, 41 to 43 | none | 22, 43 |
| Hungary | 14 | 68 | 68 | 0 | 0 | 28 to 35, 53 to 56 | 28 to 35, 53 to 56 | 35, 56 |
| Spielberg | 63 | 70 | 69 | 1 | 1 | 20 | none | 20, 44 |
| Spielberg | 1 | 70 | 60 | 10 | 10 | 17 to 20, 36 to 41, 47, 48 | 47, 48 | 22, 48 |
| Spielberg | 10 | 69 | 68 | 1 | 1 | 25, 26, 36 | 25, 26 | 14, 39, 52 |
| Spielberg | 43 | 69 | 60 | 9 | 9 | 10 to 15, 17 to 19, 47 | 47 | 21, 47 |

Each row of a race starts from the real one, so a stop that the team does not make is recommended again on the next lap.

- **The two models of traffic:** they never disagree only on the tyre. With easy traffic, M2 did not leave the base plan in any of the 552 decisions; with the calibrated one, it did in 43 (8%), and those are the 43 disagreements. It fits Block 14, where the advantage disappears with easy traffic. **A lap that says `NO` should be read as: this stop is only worth it if the cars get stuck as much as the simulator believes.**
- **Stability:** of 63 recommended stops that the team did not make, 10 were taken back on the next lap. Many advantages are near the 0.1 points that M2 needs to leave the plan, so the recommendation may come and go.
- **Scenarios:** in 32% of the decisions, M2 asked for more than the 4,000 it may use, so there the guarantee of its selection does not hold.

### Against the teams, to look at by hand

Agreeing or not proves nothing. Of the 18 real stops, the main recommendation was also to stop on that lap in 10, and with the same tyre in 5.

- **Hungary, car 63:** M2 asks for the first stop from lap 11, to leave the traffic, and the team stops on lap 28. From lap 24 on, both models agree, but the gain is within the noise.
- **Tyre:** in Hungary, 38 of the 47 recommended stops are for softs, and the teams fitted hards in 5 of their 9. In Spielberg, 16 of 26 are for mediums, and the teams fitted hards in 6 of 9. The data cannot tell which compound is better (`reports/car.md`), so **the recommended tyre is much less reliable than the lap**.
- **Spielberg, car 63:** it does not ask for the second stop of lap 44 on any lap.

## Do the predicted positions come true?

On every second lap, the final position of all the cars still in the race, if they all follow the tables. "Said" is the probability that the simulator gives to its own 80% interval, which is higher because positions are whole numbers.

| Quarter | Hungary, inside | Said | Spielberg, inside | Said | Width (places) |
|---|---|---|---|---|---|
| 1 | 88% | 86% | 94% | 86% | 14 |
| 2 | 93% | 86% | 98% | 86% | 12 |
| 3 | 94% | 87% | 95% | 87% | 6 |
| 4 | 79% | 92% | 94% | 93% | 2 |
| All | 88% | 88% | 95% | 88% | 9 |

They come true at least as often as it says, except at the end in Hungary. The laps of a race are not independent, and there are two races, so this is a description and not a proof. In the first half, the intervals are so wide that they say little.

## Limits

- The circuit is known from the race itself, so the engine knows more than a real pitwall would.
- The error shown is only that of the simulation. It says nothing about the errors of the calibration or of the traffic model.
- When both options of a row leave the base plan, the error of their difference is an approximation.
- A status that changes after the second sector is not seen until the next lap. A VSC that starts and ends between two decisions is never seen: it happens to car 63 in Hungary, which had no pit entry during it.
- If a rival is in the pits at that moment, or stops later on a lap that it has not ended, the engine does not know. For lapped cars, that may be a whole lap.
- If the source loses the first sector of a rival, that rival may be placed up to one sector too far back on that lap. It happens on 5 laps in both races.
- On lap 2 the usual sectors are not known yet, so the gaps to the cars behind are poor.
- Penalties and lapped cars as traffic are not simulated.
- The comparison of engines of Block 14 was not repeated from real states.

## Numbers chosen by hand

| Number | Value | Reason |
|---|---|---|
| Silence before a car is out | 90 s | Longer than a slow sector behind a safety car with a stop. No car of both races is taken out while it runs |
| Normal laps for the usual sectors | 3 | Follows the wear and the fuel, and one odd lap does not matter |
| Scenarios to predict the positions | 2,000 | Error of about 1 point in each probability |
| Mark of a small advantage over the second option (`~`) | 0.1 points or 2 errors | The smallest advantage that M2 follows, and the usual two errors. M2 compares with the base plan instead, and asks for 2.29 errors |

## Austin and Catalunya

Followed on 2026-12-24 with the cars that started in places 1, 6, 11, and 16, as in the other circuits: 12, 63, 27, and 55 in Austin and 63, 6, 41, and 55 in Catalunya. The eight reach the last lap of their race. They ran at the same time, with a limit of 60 s per lap so that the clock did not act. Catalunya was followed again on 2026-12-28, without the repair of car 23 in the delay.

| | Austin | Catalunya |
|---|---|---|
| Decisions | 219 | 256 |
| Both models of traffic agree | 217 | 243 |
| M2 asked for more scenarios than it may use | 66 | 54 |
| Final positions inside their interval, and what the simulator said | 90 to 91%, 88% | **70 to 73%, 87 to 88%** |
| Earlier races for the pace of the cars | 10 | 3 |

- **Catalunya is less reliable: the simulator is too sure of the final positions**, and its cars stop too often (`reports/race.md`). `calibrate`, `race`, `compare`, and `pitwall` say so on screen. The four runs measure almost the same thing, because they predict the same race. The cause was not studied.
- **Austin: a rival in the pits may look up to 20 s ahead of where it will be.** Its pit lane is almost all after the line: a stop loses 0.7 s before it on average, against 2.7 s in Hungary, 4.5 s in Spielberg, and 3.6 s in Catalunya. So at the moment of the decision a rival is more often still inside, with its old tyres and without its loss, as `specs/pitwall.md` says.
- **Catalunya: car 23 counts as out for some laps.** It was 13 minutes in the garage, more than the 90 s of silence, and came back.
- **Lap 2 in Austin:** the position of car 41 is estimated 4 places back, with five cars within 2.3 s. The usual sectors are not known yet.
- **W1 passes in both.** The step of the test that deletes the later data now keeps the laps that were already over, also when the source lost two of their sectors.
- **The pit loss under a VSC comes from other races**, and for Catalunya all of them were run later. The command says it.
- **Hungary and Spielberg, followed again** with the two new races stored, because Catalunya was run before both and now counts for the pace of the cars: 3 of the 552 recommendations change, all in Spielberg (car 10 on lap 36, and car 43 on laps 11 and 12), from stopping to continuing. The figures above are those of before.

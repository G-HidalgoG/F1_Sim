# Data and calibration

## Sources

| Data | Source |
|---|---|
| Lap and sector times, compound, age, pit laps, time in the pit lane, gaps during the lap, overtakes, race control messages | OpenF1 |
| First lap time, missing lap times, position on each lap, official race time, grid and result of every race since 2023 | Jolpica |

Telemetry websites are not scraped unless a specific piece of data is missing from both sources. Before doing so, note which data it is, for which parameter, and whether the site's terms allow it.

Downloaded data is stored on disk. The rest of the code reads only the local copy.

## Lap table

One row per car and lap: race, car, lap, lap time and its source, accumulated time `H`, sector times, compound, age, gap to the car ahead, track status, whether it is a pit entry or pit exit lap, whether its tyres are doubtful (`tyre_doubtful`), whether it is valid for gaps, and whether it is clean.

`H` is the sum of lap times. It is never computed from `date_start`, which is off by up to 0.45 s. The gap is the difference in `H` between cars on the same lap.

The first lap comes from Jolpica: OpenF1's is 0.24 to 0.48 s too long, by a different amount per car. A time missing in OpenF1 is filled from Jolpica. Both are flagged. If neither has it, that lap and the car's later ones are marked as not valid for gaps.

Laps that belong to no stint (in Hungary 2026: car 77 lap 14, car 11 lap 49, car 81 lap 56) stay in the lap table with compound and age missing; joining laps and stints must not drop them.

**Doubtful tyres**: a stint that starts after lap 1 without a pit exit, or that has a pit exit after its first lap, disagrees with the pit stops. All its laps are marked `tyre_doubtful` and are not clean. Compound and age are kept as the source gives them. Laps without a stint are marked too. In Hungary 2026 this affects car 11, laps 2 to 46.

Track status comes from race control messages. `date_start` is used only to place each message within a lap. A neutralization lasts from its deployment to the track clear message. If in doubt, the lap is not clean.

**Clean lap**: green track for the whole lap, no pit stop, not the first lap, valid for gaps, without doubtful tyres, more than 2.5 s behind the car ahead at both the start and the end of the lap, not being lapped, and not just before a retirement. The gap at the start is the one at the end of the previous lap; the first car has no gap and meets the condition. In Hungary 2026, checking only the end gives 682 clean laps instead of 609, and the 73 extra ones are on average 0.69 s above the clean median of their car. If a car still running has no valid `H` at the start or the end of a lap, no car has a clean lap there, because the car ahead is not known. A yellow flag in any sector makes the lap not clean, even without a neutralization. The 2.5 is an assumption and is reviewed when fitting traffic.

- **Being lapped**: during the lap, some other car gains a full lap on this one. It is computed from `H`: at the end of each lap, count how many more laps each other car has completed. The gap to the car ahead does not show it, because it only compares cars on the same lap. A car that is already a lap down, but that nobody laps again on that lap, keeps it clean. If a missing `H` makes it impossible to know, the lap is not clean.
- **Just before a retirement**: the last 5 completed laps of a car that retires, and the lap in which it stops. The 5 is an assumption. The rule does not look at the lap time.

## What is calibrated

| Parameter | From which laps |
|---|---|
| Base pace of each car | Clean, from the race and not from qualifying |
| Fuel and track evolution | Clean, effect common to all cars |
| Degradation and advantage of each compound | Clean, together with the two above |
| Noise per lap | Residuals of the fit: a deviation per car, and the fraction that lasts to the next lap, per race. Cars with fewer than 10 clean laps take the deviation of all of them |
| Traffic | Laps with a small gap, compared with clean pace |
| Overtaking | Pairs of nearby cars, with gap and pace difference |
| Pit loss | Lap times of the pit laps minus their expected times, in stops without traffic. Under a VSC, against the cars within 8 s on track that did not stop; with fewer than 5 usable stops, from other races (below). The delay, from the time in the pit lane. Not the stationary time, which is often missing. Stops where a penalty is served are excluded, and so are repairs (below) |
| Neutralizations and retirements | 2023 to 2026, dry races without a red flag. How often a VSC starts and a car retires, only 2026. The circuits are compared with 2023 to 2026, also for the VSC |

The single-car fit has two steps, with all the cars together. The first gives compounds and wear, with one effect per lap common to all the cars. With those fixed, the second gives the base pace of each car and the straight fuel line. Fuel and degradation cannot be separated within a single stint, because both advance with the lap. They are separated by comparing cars with different tyre ages on the same lap. The errors are grouped by stint, because its laps are not independent. The exception is the cars with clean laps in a single stint: their residuals say nothing about the error of their base pace, so the part of their laps in the errors comes from the noise model, with the deviation of the car and the persistence of the race.

Negative slopes and other awkward results are not discarded. If they appear, investigate why.

Each parameter is stored with its value, its error, its number of data points, and its origin.

**Repairs.** A stop whose time in the pit lane is longer than a normal green lap of the circuit, the median of its clean laps, is a repair and not a pit stop. It is left out of the pit loss, also under a VSC or a safety car, and of the delay, in every circuit. In the stored races there is one: car 23 in Catalunya, 13 minutes.

**Pit loss under a VSC with few stops.** If the race of the circuit has fewer than 5 usable stops under a VSC, its loss is its green loss times a ratio, with the errors of both. The ratio is the mean over the dry 2026 races without a red flag that have usable stops, and its error comes from how much they differ. In each race it is the median loss under the VSC over that of the green stops, as for the safety car: a race needs 3 stops of each kind, and each one counts the same. The 5 is an assumption, and the file of the circuit says so, with its own number of stops and the races of the ratio. Hungary and Spielberg have 5 and keep their own values. Result (2026-12-24): 0.488 ± 0.051, from 26 stops in Hungary, Madring, Silverstone, Spa, and Spielberg. It is used in Austin (1 stop of its own) and Catalunya (2).

Madring 2026 is not calibrated: the pattern of its hard tyres is not explained.

## Caution with 2026

DRS no longer exists and there is Overtake Mode. Data from 2025 and earlier is not used for overtaking or traffic. It may be used for neutralizations and retirements, stating so.

## Tests

- **D1.** For cars with an official race time, the laps add up to it within 0.002 s. Penalties added after the race are subtracted first and listed. The other cars (lapped without a time, and retirements) are listed as not checked; D2 covers their order.
- **D2.** The order given by `H` matches Jolpica's positions on each lap. Differences are listed.
- **D3.** No lap with a neutralization, even a partial one, or with a yellow flag in any sector, is marked as clean.
- **D4.** If data is generated with known parameters, the fit recovers them within its error.

# Data and calibration

## Sources

| Data | Source |
|---|---|
| Lap and sector times, compound, age, pit laps, time in the pit lane, gaps during the lap, overtakes, race control messages | OpenF1 |
| First lap time, missing lap times, position on each lap, official race time | Jolpica |

Telemetry websites are not scraped unless a specific piece of data is missing from both sources. Before doing so, note which data it is, for which parameter, and whether the site's terms allow it.

Downloaded data is stored on disk. The rest of the code reads only the local copy.

## Lap table

One row per car and lap: race, car, lap, lap time and its source, accumulated time `H`, sector times, compound, age, gap to the car ahead, track status, whether it is a pit entry or pit exit lap, whether its tyres are doubtful (`tyre_doubtful`), whether it is valid for gaps, and whether it is clean.

`H` is the sum of lap times. It is never computed from `date_start`, which is off by up to 0.45 s. The gap is the difference in `H` between cars on the same lap.

The first lap comes from Jolpica: OpenF1's is 0.24 to 0.48 s too long, by a different amount per car. A time missing in OpenF1 is filled from Jolpica. Both are flagged. If neither has it, that lap and the car's later ones are marked as not valid for gaps.

Laps that belong to no stint (in Hungary 2026: car 77 lap 14, car 11 lap 49, car 81 lap 56) stay in the lap table with compound and age missing; joining laps and stints must not drop them.

**Doubtful tyres**: a stint that starts after lap 1 without a pit exit, or that has a pit exit after its first lap, disagrees with the pit stops. All its laps are marked `tyre_doubtful` and are not clean. Compound and age are kept as the source gives them. Laps without a stint are marked too. In Hungary 2026 this affects car 11, laps 2 to 46.

Track status comes from race control messages. `date_start` is used only to place each message within a lap. A neutralization lasts from its deployment to the track clear message. If in doubt, the lap is not clean.

**Clean lap**: green track for the whole lap, no pit stop, not the first lap, valid for gaps, without doubtful tyres, and more than 2.5 s behind the car ahead at both the start and the end of the lap. The gap at the start is the one at the end of the previous lap; the first car has no gap and meets the condition. In Hungary 2026, checking only the end gives 741 clean laps instead of 652, and the 89 extra ones are on average 0.74 s above the clean median of their car. If a car still running has no valid `H` at the start or the end of a lap, no car has a clean lap there, because the car ahead is not known. A yellow flag in any sector makes the lap not clean, even without a neutralization. The 2.5 is an assumption and is reviewed when fitting traffic.

## What is calibrated

| Parameter | From which laps |
|---|---|
| Base pace of each car | Clean, from the race and not from qualifying |
| Fuel and track evolution | Clean, effect common to all cars |
| Degradation and advantage of each compound | Clean, together with the two above |
| Noise per lap | Residuals of the fit |
| Traffic | Laps with a small gap, compared with clean pace |
| Overtaking | Pairs of nearby cars, with gap and pace difference |
| Pit loss | Lap times of the pit laps and time in the pit lane, separated by track status. Not the stationary time, which is often missing. Stops where a penalty is served are excluded |
| Neutralizations and retirements | Several seasons |

The single-car fit is a joint regression. Fuel and degradation cannot be separated within a single stint, because both advance with the lap. They are separated by comparing cars with different tyre ages on the same lap.

Negative slopes and other awkward results are not discarded. If they appear, investigate why.

Each parameter is stored with its value, its error, its number of data points, and its origin.

## Caution with 2026

DRS no longer exists and there is Overtake Mode. Data from 2025 and earlier is not used for overtaking or traffic. It may be used for neutralizations and retirements, stating so.

## Tests

- **D1.** For cars with an official race time, the laps add up to it within 0.002 s. Penalties added after the race are subtracted first and listed. The other cars (lapped without a time, and retirements) are listed as not checked; D2 covers their order.
- **D2.** The order given by `H` matches Jolpica's positions on each lap. Differences are listed.
- **D3.** No lap with a neutralization, even a partial one, or with a yellow flag in any sector, is marked as clean.
- **D4.** If data is generated with known parameters, the fit recovers them within its error.

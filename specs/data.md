# Data and calibration

## Sources

| Data | Source |
|---|---|
| Lap and sector times, compound, age, pit entry and exit, track status | FastF1 |
| Gaps between cars during the lap, pit stop time, overtakes | OpenF1 |

Telemetry websites are not scraped unless a specific piece of data is missing from both sources. Before doing so, note which data it is, for which parameter, and whether the site's terms allow it.

Downloaded data is stored on disk. The rest of the code reads only the local copy.

## Lap table

One row per car and lap: race, car, lap, line crossing time, sector times, compound, age, gap to the car ahead, track status, and whether it is a pit entry or pit exit lap.

The gap comes from subtracting line crossing times. It is not approximated with lap time differences.

**Clean lap**: green track for the whole lap, no pit stop, not the first lap, and more than 2.5 s behind the car ahead. The 2.5 is an assumption and is reviewed when fitting traffic.

## What is calibrated

| Parameter | From which laps |
|---|---|
| Base pace of each car | Clean, from the race and not from qualifying |
| Fuel and track evolution | Clean, effect common to all cars |
| Degradation and advantage of each compound | Clean, together with the two above |
| Noise per lap | Residuals of the fit |
| Traffic | Laps with a small gap, compared with clean pace |
| Overtaking | Pairs of nearby cars, with gap and pace difference |
| Pit loss | Pit stops, separated by track status |
| Neutralizations and retirements | Several seasons |

The single-car fit is a joint regression. Fuel and degradation cannot be separated within a single stint, because both advance with the lap. They are separated by comparing cars with different tyre ages on the same lap.

Negative slopes and other awkward results are not discarded. If they appear, investigate why.

Each parameter is stored with its value, its error, its number of data points, and its origin.

## Caution with 2026

DRS no longer exists and there is Overtake Mode. Data from 2025 and earlier is not used for overtaking or traffic. It may be used for neutralizations and retirements, stating so.

## Tests

- **D1.** Each car's laps add up to its race time.
- **D2.** The order given by the line crossing times matches the published positions on each lap. Differences are listed.
- **D3.** No lap with a neutralization, even a partial one, is marked as clean.
- **D4.** If data is generated with known parameters, the fit recovers them within its error.

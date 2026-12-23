# Full races

## What it does

Simulates $N$ races from the start, or from any state, and summarizes the results.

## Race start

Lap 1 is modelled separately: grid position plus a random variation per car, converted into the `H` values at the end of the first lap. It is calibrated with the real position changes on the first lap.

## Results

- Frequency of each position per car. Mean position, win, podium, and points come from it.
- Distribution of pit stop laps and number of stops.
- Error of each probability, with its interval.
- One specific race in full detail, chosen by seed and scenario, for inspection.

Not every race is stored. Only the counts are.

## Validation with real races

Each race not used in calibration is simulated, and we look at the probability the simulator gave to the real result. It is compared with two simple references: everyone finishes where they started, and historical frequencies by grid position. If it does not beat them, the simulator adds nothing yet.

## Tests

- **M1.** The frequencies of each car add up to $N$.
- **M2.** Multiplying $N$ by four divides the error of the means by roughly two.
- **M3.** Validation report with real races against the two references.

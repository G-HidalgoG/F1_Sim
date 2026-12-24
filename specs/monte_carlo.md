# Full races

## What it does

Simulates $N$ races from the start, or from any state, and summarizes the results.

## Race start

Lap 1 is modelled separately, and the core starts on lap 2. Each car gets its place on the grid plus a normal variation; the order of the result is its position after the lap, and each position has a gap to the leader. The deviation is the one that gives the real mean change of position on the first lap, the gaps are the median of the stored 2026 races, and the time of the leader is a ratio to the green lap. They are fitted when the command runs, not stored in `configs/`. A car can retire on lap 1 with the usual probability. Cars that start from the pit lane go last. Lap 1 is green, and the status of lap 2 is drawn with the usual probabilities.

Each car starts on the compound and tyre age it really had, which are known before the start, like the grid. From there, all follow the policy of the rivals (`specs/policies.md`).

## Results

- Frequency of each position per car. Mean position, win, podium, and points come from it.
- Distribution of pit stop laps and number of stops.
- Error of each probability, with its interval.
- One specific race in full detail, chosen by seed and scenario, for inspection.

Not every race is stored. Only the counts are.

## Validation with real races

Each calibrated race is simulated from its grid, and the prediction is compared with two simple references: everyone finishes where they started, and the historical frequencies by place on the grid, from all the other races since 2023. If it does not beat them, the simulator adds nothing yet.

The pace of each car never comes from the race that is predicted: it is its mean difference to the fastest car in the other stored 2026 races, with the error of predicting one more race, and the noise is common to all the cars. The parameters of the circuit do come from the race itself, because there is only one per circuit, and the report says so.

The score is the ranked probability score, in positions: lower is better, and for a prediction without doubt it is the distance to the real position. The error of the difference between two predictions is its deviation when each simulated race is taken as the real one, because the cars of a race are not independent. A reference is beaten if the mean score of all the races is lower by more than 2 errors.

**Result (2026-12-24):** with Hungary and Spielberg, and the policy of the rivals of Block 15, neither is beaten: -0.07 ± 0.51 against the grid and +0.19 ± 0.19 against the history. Nothing was adjusted.

## Tests

- **M1.** The frequencies of each car add up to $N$.
- **M2.** Multiplying $N$ by four divides the error of the means by roughly two.
- **M3.** Validation report with real races against the two references.

# Pitwall

## What it does

Follows a race, maintains the state, and shows a recommendation for the chosen car.

## Flow

1. New data arrives: line crossing, sector, gap, pit stop, or track change.
2. The state is updated.
3. The recommendation is recomputed at the start of each lap and as soon as the track status changes.
4. It is shown with its advantage and its error.

The data source is an interchangeable part: a file of a past race or a live connection. Nothing else changes.

## From data to state

- `H` is the sum of lap times, as in `specs/data.md`. Live, Jolpica's first lap is not available yet; its error is corrected with the gap data. Review before Block 11.
- Between two crossings, gaps are corrected with the latest sector or gap data.
- The decision is needed **before the pit entry**, not at the line. If it is made mid-lap, estimate how the line will be crossed and start from there.
- If data is missing for a car, its last estimate is kept and flagged.

## Parameters during the race

The pace and degradation calibrated before the race are corrected with the clean laps that arrive, giving more weight to new data as it accumulates. The remaining uncertainty is passed to the engine by varying the parameters between scenarios.

## What is shown

Recommended action, estimated advantage and interval, second option, expected position after pitting, and age of the latest data. If the advantage does not exceed the noise, it says so.

The pitwall recommends. It does not send orders to anyone.

Every decision is saved with the state, seed, and parameters, so that it can be repeated.

## How it is evaluated with a past race

We cannot know what would have happened with another decision, so agreeing or not with the real team proves nothing. What is measured:

- whether the positions predicted on each lap come true as often as the simulator said;
- whether the recommendation is stable between similar laps;
- the cases where it disagrees with the team, to review them by hand.

## Tests

- **W1.** On lap $t$, no data from after $t$ is used. This is checked by deleting the rest of the file.
- **W2.** The order in the state matches the published one on each lap.
- **W3.** The 95th percentile of the time per decision does not exceed the limit in `SPEC.md`.
- **W4.** Repeating a saved decision gives the same result.
- **W5.** Live, it withstands a full session, with connection drops, and shows the data delay.

## To be decided before Block 12

Live source. OpenF1 provides live data with a paid subscription. Before choosing, measure the delay and review the terms of use.

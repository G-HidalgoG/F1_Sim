# Pitwall

## What it does

Follows a race, maintains the state, and shows a recommendation for the chosen car.

## Flow

1. New data arrives: line crossing, sector, pit stop, or message of race control.
2. Once per lap, when our car ends the second sector, the state at the start of the next lap is estimated.
3. The pace of the cars is corrected, and M2 is asked twice.
4. The recommendation is shown with its advantage and its error, and saved.

The data source is an interchangeable part: the tables of a past race or a live connection. Nothing else changes.

## When the decision is taken

A stop on lap $t$ starts at the pit entry, before the line that ends lap $t-1$. The decision for lap $t$ is taken at the end of the second sector of lap $t-1$, the last timing point before the pit entry. Deciding with the time at the line would show the engine the stop of its own car, which has already lost 2.7 s there on average in Hungary and 4.5 s in Spielberg. A track status that changes later is not seen until the next lap. Live, Block 12 decides whether to ask again when it changes. In Austin the stop loses only 0.7 s before the line, so rivals are more often still inside the pits when deciding, and until they leave they are placed as if they had not stopped.

## From data to state

- Only what was known at that moment is used: the raw tables are cut there, and the lap table is built again from them. The final result is never used. The number of laps of the race and the cars that take part are known before the start.
- `H` is the sum of lap times, as in `specs/data.md`. For a car that has not crossed the line, it is its last known point plus its usual sectors: the median of its last 3 normal laps, slower under a neutralization. A car without normal laps yet takes the median sectors of all the cars on the last lap or the one before it or, without them, a third of the green lap. The sector where it is cannot end before now. The gaps that the source publishes are not used to correct the times. Live, the first lap of Jolpica is not available: review before Block 12.
- A car that entered the pits at the end of lap $t-1$ is placed as if it had not stopped. Once it leaves the pits, it gets its new tyres and the mean loss of a stop. Until then it keeps the old ones.
- A lapped car that stopped on an earlier lap has the part of the mean loss that its times do not show yet, also while it is in the pits and has not crossed the line.
- A neutralization ends with the message that says that it is ending ("VSC ENDING", "SAFETY CAR IN THIS LAP"), as in the calibration of the rates. The lap table, and so the clean laps, waits for the track clear message, as in `specs/data.md`: in Hungary and Spielberg it comes 11 to 13 s later.
- A car without any timing point for 90 s is out of the race: an assumption.
- If data is missing or doubtful for a car, its time is worked out again on each lap from the last point that is known. The row of the lap and the saved decision name these cars.

## Parameters during the race

- **Circuit:** from its file in `configs/`, which may come from the same race, because there is only one. The pace of the fastest car, to which the differences of the others are added, and the noise of the laps come from that race too. The rates of neutralizations and retirements come from whole seasons, with races run later. The screen and the report say so. In a circuit with few stops under a VSC, that loss comes from other races, some run later, and the screen says which.
- **Pace of each car before the start:** its mean difference to the fastest car in the stored races run before this one, with the error of predicting one more, as in M3 (`specs/monte_carlo.md`). M3 also uses the later ones; here they would be data from the future.
- **During the race:** the pace is corrected on each lap with the clean laps of all the cars seen until then, always starting from the pace before the start. Both are weighed by their errors, with the noise of the laps of a car fading as in the calibration. Fuel, compounds, and wear are not corrected, because they come from the same laps and would count them twice. Their errors do count, and stay tied to those of the pace.
- The remaining uncertainty is passed to the engine by varying the parameters between scenarios.

## Recommendation

On each lap M2 is asked twice from the same state and with the same random numbers: with the calibrated traffic and with the easy traffic of `specs/engines.md`. The main recommendation is that of the calibrated one. Both are shown, and whether they agree: `yes`, `NO` if only one of them stops, and `tyre` if both stop for different tyres. The seed of the engine is the same on every lap.

## What is shown

One row per lap in the terminal, without a graphical interface: position, gaps ahead and behind, tyre and age, track status, expected position after pitting, recommendation, advantage over the second option with its error, second option, the recommendation with easy traffic with its advantage, whether both agree, what the real team did, and the cars with doubtful data. An advantage that does not exceed 0.1 points or 2 errors is marked as too small to count. The mark does not say what M2 does with the plan of the base policy: M2 compares with that plan, not with the second option, and asks for more errors. At the end, it says on how many laps M2 asked for more scenarios than it could use, where its guarantee does not hold.

The expected position after pitting is the one in which the car would come out if it stopped now, with the cars just ahead and just behind. It adds the mean pit loss with the current track status to the time of our car at the line, and takes the other cars as if they did not stop.

The age of the latest data is shown in Block 12: with a past race, the data always reach the moment of the decision.

The pitwall recommends. It does not send orders to anyone. With a past race, each row starts from the real race, not from the advice of the previous one.

Every decision is saved with the state, seed, parameters, and expected position after pitting, so that it can be repeated.

## How it is evaluated with a past race

We cannot know what would have happened with another decision, so agreeing or not with the real team proves nothing. What is measured:

- whether the positions predicted on each lap come true as often as the simulator said;
- whether the recommendation is stable: how many recommended stops are taken back on the next lap;
- how often both models of traffic agree;
- the cases where it disagrees with the team, to review them by hand.

**Result of Block 11:** in 552 decisions with eight cars, both models of traffic agree in 92%. With easy traffic M2 never leaves the base plan, so a disagreement is a stop that is only worth it if the traffic model is right. The recommended tyre is less reliable than the lap, because the data cannot tell which compound is better. Details in `reports/pitwall.md`.

## Tests

- **W1.** On lap $t$, no data from after the decision is used. This is checked by deleting the rest of the file. A lap that was already over keeps all its data, also when the source lost some of its sectors.
- **W2.** The order in the state matches the published one on each lap once the cars have crossed the line. When deciding, it is an estimate, and how often the position of our car is right is reported.
- **W3.** The 95th percentile of the time per decision, with both questions, does not exceed the limit in `SPEC.md`.
- **W4.** Repeating a saved decision gives the same result.
- **W5.** Live, it withstands a full session, with connection drops, and shows the data delay: the age of the latest data.

## To be decided before Block 12

Live source. OpenF1 provides live data with a paid subscription. Before choosing, measure the delay and review the terms of use.

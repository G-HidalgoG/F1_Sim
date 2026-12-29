# Questions (Block 16)

**Result: `explain` says what goes together with a car reaching a target, and `story` tells one of those races, the same one that was counted.** It shows what goes together with the result, not what causes it, and only in the simulated races: the simulator does not beat the references of M3 ([validation](validation.md)).

Run on 2026-12-28 with `python main.py explain --circuit <circuit> --car 63 --target win`, 100,000 races, seed 0, and the pace of the race itself (`--pace race`), so these are hypothetical questions and not predictions.

## One example per circuit

| Circuit | Grid | Wins | 95% interval | Luck that differs most | Decision that differs most |
|---|---|---|---|---|---|
| Austin | 6th | 1.28% | 1.21 to 1.35% | the car in the fastest third of its pace: 94.7% against 33.2% | 1st stop on laps 20 to 24: 42.6% against 31.1% |
| Hungary | 6th | 2.68% | 2.58 to 2.78% | car 1 retires: 47.1% against 21.3% | 1st stop on laps 25 to 29: 19.2% against 35.8% |
| Spielberg | 1st | 35.62% | 35.33 to 35.92% | 1st after lap 1: 61.5% against 42.4% | 2 stops: 97.2% against 95.2% |
| Catalunya | 1st | 24.89% | 24.62 to 25.16% | 1st after lap 1: 58.6% against 42.3% | 3rd stop for softs: 48.5% against 57.1% |

The first rate is among the races it wins, and the second among all of them. The decisions are compared only among the races where the car finishes.

- **In Austin, a win of car 63 almost always goes with luck.** It is almost never won unless the pace drawn for the car is in its fastest third. With `--pace race`, that is how well the pace is known, not a good day.
- **In Hungary, it goes with others failing:** the retirement of car 1 is 2.21 times more frequent in its wins (2.13 to 2.30).
- **Few decisions weigh as much as the luck.** In Spielberg, none differs by more than 2 points: all the cars follow almost the same plan there.
- **Catalunya is less reliable**, and it stops too often in the simulator, so its stops say little.
- **An event can be clearly different and not matter.** With 100,000 races, a ratio of 1.02 is already told from chance. That is why the events go in order of the difference in points.

## One race told

`python main.py story --circuit austin --car 63 --scenario 38111`, the most typical win of car 63 in Austin:

> Starts 6th on medium tyres. Lap 1: gets ahead of car 3, car 6 and car 44. It is 3rd after lap 1.
> Lap 5: passes car 16. From 3rd to 2nd.
> Lap 17: gets ahead of car 12 (pit stop). From 2nd to 1st.
> Lap 23: stops for hard tyres; falls behind car 16, car 44, car 3, car 1, car 6 and car 12. From 1st to 7th.
> Lap 24: gets ahead of car 1 and car 6 (pit stop). From 7th to 5th.
> Lap 24: car 41 stops for hard tyres. From 9th to 14th.
> Lap 26: car 30 stops for hard tyres. From 7th to 9th.
> Lap 27: gets ahead of car 44 (pit stop); passes car 12. From 5th to 3rd.
> Lap 29: gets ahead of car 16 and car 3 (pit stop). From 3rd to 1st.
> Lap 38: car 12 stops for soft tyres. From 3rd to 7th.
> Finishes 1st after 56 laps, with 1 stop.

The 3 typical races look alike by design: they are the ones where the most common things happen. The 2 at random show what the rule hides.

## Times

100,000 races take 30 to 35 s, everything included, with four of them running at once on the machine of [timings](timings.md). A story takes 0.1 s, plus the loading.

## Known limits

- Only the order at the end of each lap is known. Two passes that cancel out within a lap are not told.
- A car whose rival has stopped, and is behind on the same lap, "gets ahead with the pit stop", even if it would have passed it anyway.
- The thirds of the pace are those of each car: "car 16 in its slowest third" does not say that it was slow.

# Do the practice sessions tell the pace and the noise before a race?

Study of the branch `practice`, with the tests fixed before any result (`specs/practice.md`). Nothing of the simulator changes. `python -m studies.practice_report` prints every number here (`--download` the first time).

## Answer

- **Does practice help? Not shown.** Alone, it is worse than the pace used now. Added to it, the error goes from 0.314 to 0.282 s per lap and is lower in 4 of 5 races, but the difference is 1.96 errors and the test asked for more than 2. With only five races, that is a hint, not a result.
- **Does the team matter? Not shown.** The shift of each team does not improve the prediction, and no team has a clear shift.
- **Does the noise of each driver matter? No, or too little to see.** It takes 0.004 off an error of 0.275 in the logarithm of the noise. Long runs add nothing.

By the rules set before, nothing is left in: the pace used now stays, with the same noise for all.

| Method | Error of the pace (s per lap) | Against the pace used now | Truth inside the 90% interval | Passes |
|---|---|---|---|---|
| a. Pace used now | 0.314 ± 0.026 | | 96 ± 2% | |
| b. Practice alone | 0.421 ± 0.033 | +0.107 ± 0.046 | 94 ± 3% | No, worse |
| b20. Practice alone, 20/60/20 | 0.415 ± 0.041 | +0.101 ± 0.054 | 93 ± 4% | No |
| c. Both together | 0.282 ± 0.010 | -0.032 ± 0.016 | 91 ± 3% | No, by little |
| d. Both, shift of each team | 0.294 ± 0.010 | -0.020 ± 0.032 | 90 ± 2% | No |
| e. a, with the noise of each driver | the same as a | noise: -0.004 ± 0.004 (logarithm) | laps: 86 ± 3%, as with the common noise | No |

± is one error, from the differences between races. d against c, the test of the team: +0.012 ± 0.018. b against b20, that of the weights: +0.007 ± 0.009.

![Error of each method against the pace used now](practice/error.png)

## The limit is the data

- **Races:** 16 dry ones. Melbourne has no usable race pace (doubtful tyres). In the other 15, 1,760 laps in 247 long runs. 135 of the 234 cars with a race pace have a long run that weekend.
- **Test races:** five (Spielberg, Hungary, Austin, Lusail, and Yas Marina; 12 to 18 cars each). The others after the first four have fewer than 8 cars that every method can predict. In Singapore and Baku the yellow flags cut nearly every run, and in Las Vegas two of the three practices were wet.
- **By session (laps):** FP2 894 in 9 weekends; FP1 645 in 13; FP3 221 in 7.
- **By team (laps):** Alpine 220, Red Bull 213, Haas 197, Racing Bulls 189, Mercedes 172, Williams 170, Cadillac 148, McLaren 145, Audi 127, Ferrari 109, Aston Martin 37.
- **By driver (laps):** VER 143, BEA 123, GAS 114, LAW 108, COL 106, RUS 102, SAI 94, LIN 87, PER 79, ALB 76, NOR 74, PIA 71, ANT 70, BOT 69, HUL 68, HAD 64, BOR 59, LEC 56, HAM 53, OCO 51, CAM 23, ALO 22, STR 15.
- **What could be seen:** a gain of 0.046 s per lap for c, 0.051 for the team on top of c, and 0.011 for the noise. The noise test uses 11 races, because it does not need practice. A smaller effect may exist.

## Other questions

- **Does practice vary more than the race? Not shown.** The error of the pace is larger from one session than from the pace used now (1.3 times in FP2, 1.8 in FP1, 2.7 in FP3), but never by more than 2 errors (1.7, 1.3, and 1.6), with 7, 4, and 2 races. From lap to lap it is not larger: 0.82 times that of the race, 1.4 errors below 1. The long-run rule drops the odd laps, which lowers it.
- **Weights.** The measured ones are 28/44/28 for FP1/FP2/FP3, flatter than 20/60/20, and predict no better. FP2 weighs most in both.
- **Intervals.** Those of the pace used now are too wide (96%, 3.5 errors above 90%): each gap is measured to the fastest car, whose own noise then counts in the error of all. Made-up data show the same. The others are within 2 errors of 90%. This is about the pace, not the final positions.
- **Same uncertainty twice.** The shift is measured as race minus practice, so it already holds fuel, traffic, tyres, and hidden pace. Nothing else is added. The part it shares with the error of the pace used now is measured and taken away. The noise of a lap is kept apart.

## Teams

No team has a clear shift, neither for hiding pace nor for the opposite. It would need 2.8 errors.

- **The largest:** Red Bull seems 0.28 ± 0.15 s per lap faster in the race than in practice, against the average team (1.9 errors), and Haas 0.20 ± 0.15 slower (1.3).
- **In between, within 1.3 errors of zero:** McLaren, Alpine, Cadillac, and Williams.
- **Nothing to see:** Mercedes, Racing Bulls, Ferrari, and Audi, within 0.04 s.
- **Cannot be said:** Aston Martin, with two races.

![Shift of each team](practice/teams.png)

## Limits

- Five test races make the 2-error rule generous: with so few, a true 5% test would ask for 2.8. c would be further from passing.
- OpenF1 gives no gaps in practice, so part of the traffic stays in the pace.
- The figures of the long-run rule and of the wear are assumptions, and no others were tried.
- Four changes were made after the first spec, before any result of the methods. Three are in the spec: Melbourne left out, times that disagree with their sectors, and sessions without a common car. The fourth is only code: a flag that is never cleared lasts until the end.
- The four extra races are only in `data/practice/`. With them, the pace used now comes from a few more races than in the simulator.

If this is looked at again, what is missing is races, not a different model: the same test, unchanged, with those of 2027.

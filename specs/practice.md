# Practice sessions: do they tell the pace and the noise of each driver before a race?

A study, on the branch `practice`. It does not change the simulator, `configs/`, or the interface. This file was written and committed before downloading any session of the study. The rules for long runs were tried only by counting laps, on two weekends that are not in it (Mexico City and Monza, whose races had a red flag).

## What is used now

`calibration.pace_in_races`: in each earlier stored race, the pace of a car is its base pace (`fit_pace`, at least 10 clean laps) minus that of the fastest car. The prediction is the mean over the earlier races, with an error common to all: the spread between races times $\sqrt{1+1/n}$. The noise of a lap is the same for all the cars (`with_other_pace`) and comes from the race itself.

## Data

- **Races:** the 16 of 2026 without rain or red flag. Twelve are stored. Melbourne, Singapore, Lusail, and Yas Marina are downloaded for the study only, to `data/practice/`, where the simulator does not see them. So "the pace used now" is the same function, with a few more races than in the simulator, and every method uses the same ones.
- **Note, added after downloading and before any result:** Melbourne has 21 clean laps and no car with 10, because its tyres are doubtful, so it has no true pace and is out. The study has 15 races, and "the 5th dry race" is the 5th of them, Spielberg.
- **Note, also before any result:** a lap time more than 0.5 s away from the sum of its sectors is an error of the source and counts as missing. In Miami one of 60 s hid the whole session.
- **Practice:** all the sessions called Practice of those weekends. Shanghai, Miami, Silverstone, and Singapore have a sprint, and only one practice. The sprint is not used.
- **Long run:** at least 5 consecutive clean laps between two visits to the pits. A clean lap: is not an out lap, nor the lap before one, nor the last of the car in the session; has a time; is on slicks of a known compound and age; has no flag, VSC, or safety car; takes between 1.01 and 1.12 times the best lap of the session; and is within 1.5% of the median of its run. Any other lap breaks the run. All these figures are assumptions. OpenF1 gives no gaps in practice, so traffic cannot be removed, only the laps it slows by more than 1.5%.
- **Truth:** the base pace of each car in the race, from `fit_pace`, with at least 10 clean laps. Its own error is part of every error below.

## Pace in practice

One fit per weekend, on its long runs: lap time = car in that session + compound + wear of the compound × age. The compound and the wear are common to the sessions of the weekend. As they are hard to tell apart with few runs, they start from normal distributions: 0 ± 0.5 s for each compound against the medium, and 0.05 ± 0.05 s per lap for the wear, against a lap noise of 0.4 s (assumptions). Wear is net of the fuel burnt in the run. The fuel at the start is unknown and stays in the error. Only differences between cars of the same session are used: every session has a free constant. If some sessions share no car, only the group with the most cars is used (added when it happened, before any result of the methods).

## From practice to race

For car $i$ of team $T$ in session $s$: race = practice + shift. All the variances are measured on earlier races only, as race minus practice, so they already hold fuel, traffic, tyres, hidden pace, and the error of both fits. Nothing else is added to them.

- **Common shift.** Variance of the shift in session $s$: $\tau^2+\sigma_s^2$. $\tau^2$ is what the sessions of a weekend share, measured by their products; $\sigma_s^2$ is of the session. With few data, the total of each session is pulled towards that of all, with the weight of 20 cars. $\sigma_s$ is never below 0.1 s.
- **Weights of the sessions:** those with the least variance (generalized least squares), so they go as $1/\sigma_s^2$. Compared with 20/60/20, shared among the sessions there are.
- **Both together.** The error of the pace used now, $V_A$, is the one it already gives. As both errors hold the surprise of the race itself, their covariance is also measured, between 0 and the smaller of $V_A$ and $\tau^2$, and the weights take it into account.
- **Shift of each team.** Its mean is the mean over earlier races of the error of practice alone, with one value per race and team, pulled towards 0 (that of all the teams) by random effects. Its variance multiplies the common one by $k_T$, pulled towards 1 with the weight of 10 cars.
- The shift is one number per car and simulated race. The noise of each lap is not part of it, and is studied apart.

## Noise of each driver

In each race, the logarithm of the deviation of a car (`fit_pace`, at least 10 clean laps) minus the mean of all. The prediction is the mean over earlier races, pulled towards 0 by random effects. A second version adds the long runs: one more value per weekend for a car with at least 10 laps in them. The level is the mean of the earlier races for all the methods. This changes neither the pace nor its interval, so (e) is judged on the noise and on single laps.

## Tests

Every test race uses only the races run before it, and its own practice. Test races: from the 5th dry race on, with at least 8 cars that every method can predict. All the methods are compared on the same cars. Paces are centred on them, because only the differences matter.

| Method | |
|---|---|
| a | the pace used now |
| b | practice alone, with the measured weights |
| b20 | practice alone, 20/60/20 |
| c | a and b together |
| d | c, with the shift of each team |
| e | the best of a to d, with the noise of each driver |

- **Error:** mean absolute error of the pace, in s per lap, one value per race. **Difference:** mean over races of the difference between two methods, with error = deviation over races / $\sqrt{n}$. **Interval:** share of the 90% intervals that hold the truth, with its error by race.
- **PR1. Practice helps** if c − a is below 0 by more than 2 errors.
- **PR2. The team matters** if d − c is below 0 by more than 2 errors.
- **PR3. The measured weights help** if b − b20 is below 0 by more than 2 errors.
- **PR4. The noise of each driver matters** if the mean absolute error of the logarithm of the noise falls, against the common one, by more than 2 errors. The version with long runs replaces the other only if it beats it by more than 2 errors. The share of clean race laps inside their 90% interval is reported.
- **PR5. Intervals are right** if their share is within 2 errors of 90%.
- **PR6. Practice varies more than the race:** (i) the deviation of the error of each session against that of the pace used now; (ii) the deviation of a lap in long runs against that in the race, same weekend. True if the mean logarithm of the ratio, by race, is above 0 by more than 2 errors.
- **PR7. A team has a clear shift** if, over all the races, its mean pulled towards 0 is more than 2.8 errors from 0 (5% for the 11 teams together). This is a description, not a prediction.

The best method, for (e), is the one with the least mean error among those that pass their test; a, if none does. Whatever fails its test is left out, and no other form is tried. The smallest difference that would have been seen (2.8 errors) is given, to tell "it does not help" from "it cannot be seen".

The code is checked with made-up data: the long-run rules on small cases; the fit, the variances, and the shifts recovered from known values; the shift of each team pulled towards 0 with few races; and no change in a prediction when later races change.

## Files

`studies/practice.py` (logic), `studies/practice_data.py` (download and local copy), `studies/practice_report.py` (entry point: `python -m studies.practice_report`), `tests/test_practice.py`, `reports/practice.md`, and its charts in `reports/practice/`.

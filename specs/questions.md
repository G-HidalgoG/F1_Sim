# Questions

Two ways of asking the simulator: what has to happen for a car to reach a target (`explain`, with `story` to look at one race), and what if it had followed another plan (`whatif`). They only use what the simulator already gives. The model, the cores, and `configs/` do not change.

The answers have the limits of the simulator, which does not beat the two references of M3 (`specs/monte_carlo.md`): they say what happens in the simulated races.

## Common to both
- **Pace, `--pace race` (default) or `--pace before`.** `race` takes `configs/` as it is: the pace the cars had in that race, for hypothetical questions. `before` takes the pace of the races run earlier, as the pitwall does, for predictions; from a lap of the race, it is also corrected with the clean laps already seen. With `race` there is no such correction, because it would count the same laps twice. The screen always says which one is used, and that with both of them the parameters of the circuit come from that same race.
- **Cars that take part.** With `race`, those without clean laps do not run (11 and 77 in Hungary and Spielberg, 87 in Austin, 18 in Catalunya). With `before`, all 22 do. So the same target is not exactly the same question in both, and the screen says how many cars run.
- **Target.** `win`, `podium` (3rd or better), `points` (10th or better), or a number: that position **or better**.
- **Results file.** JSON in `results/questions/` (not in git), with the question, the options, the seed, the pace used, the warnings, and every number shown, plus the detail that does not fit on screen. JSON is in the standard library and any interface can read it. The races themselves are not stored, only the number of each one that reaches the target and, lap by lap, those that are told.
- **Seed.** `--seed`, 0 by default. The same command gives the same numbers.

## What has to happen: `explain` (Block 16)
`python main.py explain --circuit <circuit> --car <car> --target <target> -N <races> [--pace race|before] [--seed <seed>]`. By default, 100,000 races from the real grid, where every car, ours included, follows the policy it has in `race`.

**Events counted**
| Group | Events |
| --- | --- |
| Luck: lap 1 | each position of the car after lap 1 |
| Luck: track | a safety car starts in the first, second, or last third of the race; the same for a VSC; none in the whole race |
| Luck: retirements | each of the 8 main rivals retires |
| Luck: pace | the car, and each of the 8 main rivals, in the fastest or the slowest third of what is drawn for it |
| Decisions | number of stops; lap of each stop, in groups of 5 laps; compound of each stop. The file has it lap by lap |

- **Main rivals:** the 8 that finish ahead of the car most often in all the simulated races, wherever they start. A race where the car retires counts like any other. They are chosen at the end, from the counts of all the rivals, without looking at the target. The file has the events of every rival.
- **Pace is measured against the mean of all the cars in the same race.** The drawn paces move together (correlation of 0.60 to 0.78 between cars), so "our car was fast" would mostly mean "everybody was fast". The limits of the thirds are set with the first batch.
- **What the drawn pace means** depends on the option. With `race`, it is only how well that pace is known (mean error of 0.29 to 0.31 s). With `before`, it also has how much it changes from one race to another (0.48 to 0.63 s), so there it will weigh more. The screen says it.
- **Decisions are only compared among races where the car finishes**, on both sides. About 17 to 21% of the cars retire, and a car that retires early makes fewer stops: in Hungary 14% of all the cars make none or one, but no car that finishes does. Without this, "few stops" would look bad only because the car had broken down. The screen says how often the car finishes, in all the races and when it reaches the target.

**For each event**
- How often it happens when the target is reached, how often in general, their ratio with its 95% interval, and how many races that reach the target have it.
- **Interval:** the races that reach the target are part of all the races, so both rates are not independent. The error is that of the logarithm of the ratio, from the four counts: with `p11` both, `pE` the event, `pT` the target, and `L = p11 / (pE pT)`, the variance is `(1/p11 - 1/pE - 1/pT + 2L - 1) / n`.
- **Importance:** the difference between both rates, in percentage points, without its sign. Ordering by the ratio would put very rare events first; ordering by how sure the difference is would depend on the number of races.
- **Not clearly different from chance:** marked with `~` if the ratio is compatible with 1 after correcting for the number of events looked at (Bonferroni, 5% in total). The events of all the rivals count, not only those shown, so that the mark is the same on screen and in the file. With about 100 events, some 5 would look special by chance. An event with fewer than 10 expected races is also marked, as "too few races". With millions of races even tiny effects are clear, so the importance must be read too.

**Combinations of two.** Between the events shown: those of the car, the track, and the main rivals. Only if at least 1,000 races reach the target, and only pairs seen in at least 100 of them. Both events must be clearly more frequent with the target, and come from different groups or different cars, because "first stop on laps 20 to 24" and "2 stops" would say almost the same. The 10 most common are shown, with the same columns.

**Too few races.** Below 1,000 races that reach the target there is a warning, with the number needed: 1,000 divided by the probability found, with the range that its interval gives. If none reaches it, only a minimum can be given, and it is said so.

**Memory and time.** Batches of 10,000, of which only the counts are kept: how often each event, and each pair, happens in all the races, in those that reach the target, and in both among those where the car finishes. Memory does not grow with `-N`. Measured on this laptop: drawing and simulating take 0.75 to 0.8 s per 10,000 races, so about 80 s per million, without the counting.

**Races to look at.** The file saves the number of every race that reaches the target, and 5 are shown, each with its reason and the command that tells it. With fewer than 5, all of them.
- **3 typical ones, by a fixed rule.** Among the first 10,000 that reach the target, each race gets a score. Every event answers a question with one answer per race: the position after lap 1; whether a safety car, or a VSC, starts in each third; whether each main rival retires; the third of the pace of the car and of each main rival; the number of stops, and the laps and the compound of each one. The score of an answer is how often those races give it. It is averaged over the questions of a group (lap 1, track, retirements, pace, decisions), and then over the groups. The 3 highest are taken; if level, the lowest number first.
- **2 at random,** drawn with the seed among all the others that reach the target.

**Said on screen, always:** "This shows what goes together with the result, not what causes it." With its main reason: the cars react to the safety cars, so a stop on a certain lap may only be the trace of a safety car.

### Tests
| Test | What it checks |
| --- | --- |
| Q1 | The counts are those of going through the races one by one, and do not depend on the size of the batch. The 8 main rivals are those of a direct count, also for a car that starts first |
| Q2 | The compiled track status is that of `monte_carlo.track_statuses`, lap by lap |
| Q3 | With invented events of known ratio, 1 and 2, the 95% interval holds the true one in 95% of 1,000 repetitions, ± 2.1 points (3 deviations of that proportion) |
| Q4 | With 100 invented events without any relation, at least one is left unmarked in 5% of the repetitions at most, plus 3 deviations. An event with a planted relation is found |
| Q5 | The warning and the number of races needed, also when no race reaches the target. The combinations do not appear when there are too few |
| Q6 | The memory at its peak is the same with 2 batches and with 6, apart from the numbers of the races that reach the target, 8 bytes each. The file is read back with the same numbers |
| Q15 | The race told is the one that `explain` counted: same positions, stops, retirements, and track status, with both paces |
| Q16 | The positions told are those of the race, lap by lap, with and without `--all` |
| Q17 | The 5 races follow the rule, worked out by hand in invented races, and do not depend on the size of the batch |

## One race: `story` (Block 16)
`python main.py story --circuit <circuit> --car <car> --scenario <number> [--all] [--pace race|before] [--seed <seed>]` tells one race in order. It replays it with `monte_carlo.one_race`, as `race --scenario` does: the random numbers depend only on the seed and the scenario, so it is the race that `explain` counted. The number of races and the target do not matter.

- **What it tells:** the start, from the grid to the end of lap 1; every position that the car gains or loses, and to whom; its stops, with the position before and after; the safety cars and VSCs; the stops and retirements of the rivals close to it; and the result.
- **Why a position changes:** on track, a stop of the car, a stop of the rival, or its retirement. The simulator only knows the order at the end of each lap, so it does not say where on the lap it happened, and two passes that cancel out are not seen.
- **Close to it:** within 2 positions before that lap, assumption.
- **`--all`:** also the stops, retirements, and passes on track of all the others.
- **On screen, always:** "This is a simulated race, not a real one."
- **Results file:** the moments, as data and as text, and the position, tyre, and stops of every car on each lap. The file of `explain` has the same for its 5 races.

## What if: `whatif` (Block 17)
`python main.py whatif --circuit <circuit> --car <car> --from-lap <lap> --plan "20:H,38:M" [--target <target>] [--rivals policy|real] [--track drawn|real] [-N <races>] [--pace race|before] [--seed <seed>]`. `--search` instead of `--plan` tries every plan, and then `--target` is needed. By default, 20,000 races.

**Start.** Without `--from-lap`, or with 1, from the grid, with lap 1 drawn. From lap 2 on, from the real state at the decision of that lap, as the pitwall estimates it: real gaps, tyres, track status, and cars still running, without anything from later.

**Plan of the car.** `20:H` is a stop whose first lap on hards is lap 20, as in the rest of the project. A plan is refused if a stop is before `--from-lap` or after the last lap, if the laps are not in order, or if the car would end without having used two compounds, counting those already used.

**Which question it is.** The pace chosen says it, and sets what the rivals and the track do unless `--rivals` or `--track` say otherwise. The screen always shows the three.
- `--pace race` (default): what would have happened in that race. By default, `--rivals real` and `--track real`, which go together: the real stops answered to the real neutralizations.
- `--pace before`: a prediction. By default, `--rivals policy` and `--track drawn`, which use nothing from later.

**Rivals.**
- `policy`: the tables they follow in `race`. They react to the neutralizations of each scenario.
- `real`: their stops of the real race, on the same laps and compounds.
  - With `--track drawn`, those stops answered to neutralizations that are not the simulated ones, and the screen warns of it. Between 1 and 7 real stops per race were not made on a green track. The screen says how many.
  - A rival that really retired has no stops after that. From its last real lap on, it follows the table with the mean parameters.
  - A stop at the start of `--from-lap` that the state already includes, because the car had left the pits, must not be made twice.

**Comparison with what the car really did.** Its real stops from that lap on, in the same scenarios and with the same random numbers. If it really retired, its table with the mean parameters goes on from there, and it is said. For both plans:
- the probability of each position, and of the target if there is one, with their intervals;
- the chance that the plan ends ahead of the real one, behind, and in the same position, race by race, and the mean difference in positions with its paired error;
- **the bad case:** the position that is only exceeded in 10% of the races where the car finishes, and, apart, the probability of retiring. Taken over all the races it would only say "it retires", because that happens in about 1 of 5. Both plans retire in the same races.

**Search, `--search`.** Every legal plan of one and two stops from that lap, ordered by the probability of the target, with its error.
1. Each plan runs the same 1,000 races, always with `--track drawn`, because repeating the real track takes several times longer. The rivals follow their policy, unless `--rivals real` is written. In Hungary from the grid there are 21,321 plans, of which 18,906 are legal for a car that starts on softs. Measured: 1,000 plans in 8.5 s, so about 3 minutes for all. They run in groups of 50, because each plan needs its own table and all of them together would take about 9 GB.
2. The best 20 run 20,000 races with scenarios not used before, with the same track and rivals as in step 1. The screen shows both results and how much is lost between them, which is only the luck of the search.
3. If the question has another track or other rivals, as it does by default, the best 20 run again with them, in the scenarios of step 2. This is the result of the question. It is not mixed with the loss of step 2, because there the conditions change too.
- **Order:** that of step 3 or, without it, of step 2, never that of step 1. Those that cannot be told from the best are marked, with the paired error.
- **Known limit, said on screen:** the 20 are chosen with drawn neutralizations, so a plan that is only good with the real ones may be left out. It can be asked by hand.
- **Said on screen:** "The best of many plans looks better than it is, because it is also the luckiest." In a trial with 1,000 random plans for car 44 in Hungary, the best one went from 47.6% to 46.4% of podiums with new random numbers. With all the plans it can be more.
- A plan that takes a tyre past the oldest one in the data is tried and marked: its wear is extrapolated.

**Easy traffic.** The 20 best plans, and also a plan given by hand, are repeated with the easy traffic of the engines (`compare.easy_traffic`, `specs/engines.md`), with the same scenarios, random numbers, track, and rivals as their final result. The real plan is repeated too, because the advantage is always measured against it.
- **Advantage:** the difference with the real plan in the probability of the target or, without a target, in the mean position, with its paired error. It is better or worse if it exceeds 2 errors, and otherwise not clear.
- **Mark:** a plan "depends on the traffic model" if that verdict is not the same with both traffics. Both advantages are always shown with their errors, because a plan close to the limit can change verdict by little.
- The order does not change: it is that of the calibrated traffic.
- A plan without the mark is not proven right: only this part of the model has been changed.

**Said on screen, always:**
- "Plans that depend on an undercut or on traffic are less reliable: the simulator exaggerates the cost of being stuck behind another car."
- A plan is fixed: it does not react to a safety car, as a real team would. The real plan is replayed in the same way, so the comparison between both is fair, but neither probability is that of a team that reacts.
- The track used. With `real`: "Each lap has one status for all the cars: the one that this car had when deciding." With `drawn`: the real safety cars and VSCs are not repeated, and each simulated race draws its own.
- In both cases the noise, the delays, the overtakes, and the retirements are drawn, so the real plan does not reproduce the real result.

### Tests
| Test | What it checks |
| --- | --- |
| Q7 | The car makes exactly the stops of its plan in every race, until it retires. Illegal plans are refused |
| Q8 | Asking for the real plan gives a difference of exactly 0 in every race, with both options of `--track` |
| Q9 | With `--rivals real`, each rival makes its real stops, and a stop already in the state is not repeated |
| Q10 | In a short race, the search finds the same plans as writing them all by hand, and each one gives the same in a group as alone |
| Q11 | The second pass uses none of the scenarios of the first. With invented plans that are all equal, the best of the first pass is above the true value, and the results of the second are not, within 3 errors |
| Q12 | With `--pace before`, deleting everything after the decision of `--from-lap` does not change the state, the pace, or the result of the plan. The real plan, and the real stops of the rivals, are from later by definition |
| Q13 | With easy traffic, the plan and the real plan live the same scenarios as with the calibrated one. With invented results, the mark appears when the verdict changes and only then |
| Q14 | With `--track real`, the races in stretches are those of the reference core with the status imposed, to the last digit, also with safety cars, and a race with a single status is that of a normal call. Each pace gives its default track and rivals, and the first step of the search never repeats the real track |

### Repeating the real safety cars and VSCs: `--track real` (approved on 2026-12-28)
It is part of Block 17 and does not change the cores.

- **What does not work:** writing the real sequence in `status_changes`. Its probabilities depend on the status and on the laps already spent in it, not on the lap of the race. In Catalunya there is one VSC of one lap and another of two, and no table gives both.
- **What works:** cutting the race into stretches with the same status. Each one is a normal call to `core_numba.simulate`, with `laps` as its last lap, the real status in the state, and `status_changes=None`, which keeps the status as it is. The next stretch starts from the end of the previous one.
- **What has to be added, in `whatif.py`:** the core returns the times and who is still running, but not the tyres or the noise. They are worked out again outside it. The tyres come from the action tables, which do not look at the times, and the noise from its own random numbers and `car.next_noise`.
- **Tried (2026-12-28)**, in a script outside the repository: 60 races of Catalunya from the grid, with the real sequence of car 44 and with an invented one with two safety cars and two VSCs. The times, the retirements, the positions, and the tyres and noise of the cars still running are identical, to the last digit, to those of `core.advance_lap` with the status imposed on each lap.
- **Cost:** 10,000 races in 9 stretches take 0.66 s, against 0.08 s for a whole race. The real races have 3 to 5 stretches at most, so a full search would take several times longer. That is why it is only used for the 20 best plans, for a plan given by hand, and for the real plan they are compared with.

**How it would work**
- With `real`, every scenario has the same status on each lap, from `--from-lap` on. The plan and the real plan are compared race by race. The rest of the randomness does not change, nor do the tables of the rivals, which do not know what is coming.
- **One status per lap for all the cars,** as always in the simulator, and said on screen: the one at the decision of our car on that lap, as in the pitwall. In the real race, cars on the same lap saw different things: in Hungary the winner had no VSC at any decision, and other cars had one on lap 55, 56, or 57. A neutralization that falls between two decisions of our car is lost.
- After the last decision of our car, the status is that of the decisions of the winner, but never one from before that last decision, so that a lapped car does not live the same VSC twice.
- **Known limit:** none of the four calibrated races had a safety car at any decision, only VSCs, so today the option would only repeat VSCs.
- **On screen:** the status is known afterwards, so the answer is about that race and not a prediction. If it is asked with `--pace before`, there is an extra warning.

## Known limits
- With `--pace race` the simulator knows things nobody knew before the start: it must not be read as a prediction.
- A rare target takes many races. For half of the cars the podium is at 0.1% or less, so 1,000 races that reach it need a million or more.

## What is reused
| Need | Already there |
| --- | --- |
| Races from the grid, in batches of 10,000 | `monte_carlo.set_up`, `BATCH`, and `core_numba.simulate` with `stops`, which marks the lap of each stop |
| Position after lap 1 | the state that `monte_carlo.first_lap` returns, with `state.positions` |
| Retirements | `Result.finished` |
| Pace drawn in each race | `Parameters.base`, (N, C) |
| Safety cars and VSCs per lap | `monte_carlo.track_statuses`. It is plain Python: 0.4 to 1.6 s per 10,000 races, more than all the rest in some runs. The new module has the same loop compiled, checked against it |
| Interval of a probability | `monte_carlo.proportion_interval` |
| Real state at a lap | `tracking.decision_moments`, `known_at`, and `track` |
| What a car really did | `tracking.real_action` and `monte_carlo.real_stops`. They agree for every car of the four circuits, and no tyre is unknown |
| Following a fixed plan | an `ActionTable` with one more table, whose action depends only on the lap. The core does not change |
| Policy of the rivals | `policies.rival_tables` and `monte_carlo.follow` |
| Same random numbers for two plans | the keys of `rng.py`: same seed and scenario, same race except for what the plan changes |
| Pace known before the race | `load_before_race` in `main.py` and `tracking.correct_pace` |
| Easy traffic | `compare.easy_traffic` |
| Warnings per circuit | `warn_easy_traffic` and `warn_known_limits` |

**New:** the counting of events and their ratios, the comparison and the search of plans, the replay of the real stops, and a results file for the visual interface.

# F1 race simulator and pitwall

**When should a car pit?** This project simulates Formula 1 races lap by lap, with parameters fitted on real races of 2026 and their errors, and recommends on each lap whether to continue or to stop.

![The pitwall following Russell in Austin 2026](reports/pitwall_screen.png)

Live demo: https://g-hidalgog.github.io/F1_Sim/

## In short

**The problem.** A sequential decision under uncertainty: on each lap, continue or pit for soft, medium, or hard tyres. Overtakes, pit stop times, safety cars, retirements, and the noise of each lap are random, and the parameters are only known with an error. Dynamic programming gives the best plan for a car alone. Then a Monte Carlo rollout simulates each action up to 4,000 times against the rivals, with common random numbers, and leaves that plan only if the gain is larger than the noise of the simulation.

**The validation.**

- **No look-ahead in the decisions:** deleting everything after the decision does not change the recommendation, in the four circuits. The parameters of each circuit do come from the race that is followed, so it is not a clean backtest yet: see [To improve](#to-improve).
- **Out of sample:** knowing the tyre wear lowers the error in stints left out of the fit from 0.753 to 0.437 s (Hungary). Safety cars and retirements happen as often as in races left out.
- **Conditions set before seeing the result:** two ideas that looked good did not meet theirs and were left out, a [correction with the grid](reports/validation.md) and the [practice sessions](reports/practice.md), where each race was predicted only with earlier ones.

**The speed.** 10,000 full races of 22 cars and 70 laps in 0.25 s, with Numba on a laptop (i7-14700HX, 28 threads). With one thread, 223 µs per race, 120 times less than the NumPy version. This leaves out compiling and drawing the parameters ([times](reports/timings.md)).

**The limitations.**

- It does not predict the result better than saying that everyone finishes where they started.
- The advantage of the engine, 0.65 points per race, disappears if overtaking is easier than the model says, and the model does keep the cars too close together. Its replacement is the next step: see [To improve](#to-improve).
- The 90% intervals of the time of a stint hold about 80% of the real ones.
- There is only one race per circuit, and rain and red flags are not simulated.

The figures and their errors are in [What is reliable and what is not](#what-is-reliable-and-what-is-not).

### To improve

Work in progress, in this order:

1. **The traffic model.** Replace it with one that keeps the real gaps between cars. Then, measure again what the engine gains.
2. **More circuits.** Seven more were tried and did not pass the checks. They will be tried again with the new traffic.
3. **A clean backtest.** Fit each circuit on one season and follow its race of the next one. The pace of each car already comes from other races, but the tyre wear, the fuel, the time lost in the pits, and the traffic of a circuit come from the race that is followed. It needs the races of 2027.
4. **The practice sessions.** The same [study](reports/practice.md), unchanged, with more races.

## What it does

- **Full races:** thousands of simulated races from the real grid, with the probability of each final position.
- **Questions:** what has to happen for a car to win, or to reach another target, and the story of one of those simulated races.
- **Pitwall:** it follows a past race of 2026 with one car and, on each lap, recommends to continue or to pit for soft, medium, or hard tyres. Of that race, it only sees what has happened up to that moment.

> This is an unofficial project. It is not related to Formula 1 companies, the FIA, or any team. F1, FORMULA 1, and related marks are trade marks of Formula One Licensing B.V.

## Example

Hungary 2026 with car 1, a few laps and columns of what `python main.py pitwall --race hungaroring --car 1` prints:

```text
lap  pos  tyre       if it pits   RECOMMENDED  advantage        easy traffic  agree  team did
15   2    medium 14  7 (30, 44)   continue     +0.20 ± 0.07     continue      yes    continue
16   2    medium 15  5 (6, 30)    continue     -0.14 ± 0.07 ~   continue      yes    continue
17   2    medium 16  5 (6, 3)     pit soft     +0.36 ± 0.08     continue      NO     continue
18   1    medium 17  4 (81, 3)    pit soft     +0.15 ± 0.06     continue      NO     pit hard
19   5    hard 1     11 (27, 5)   continue     +2.65 ± 0.07     continue      yes    continue
...
48   1    hard 8     6 (16, 63)   continue     +1.25 ± 0.07     continue      yes    continue
49   1    hard 9     5 (16, 3)    pit soft     +0.05 ± 0.08 ~   continue      NO     continue
50   1    hard 10    6 (16, 63)   continue     +1.41 ± 0.08     continue      yes    continue
...
Laps with a recommended stop: 17 to 18 (pit soft), 49 (pit soft)
Laps with a stop with easy traffic: none
Real stops of the team: 18 (pit hard), 40 (pit hard), 57 (pit soft)
Both models of traffic agree on 66 of 69 laps; they disagree on stopping on 3, and only on the tyre on 0
```

On lap 18, it recommends to pit for softs, and the team pitted for hards. `advantage` is in points, over the second option, with the error of the simulation. `NO` marks the laps where the recommendation changes if following and overtaking are easier: that stop is only worth it if cars get stuck as much as the simulator believes. `~` marks an advantage too small to count.

## Install and run

It needs Python 3.12 or later and an internet connection for the data, but no GPU. It was only tested with Python 3.12 on Linux.

```bash
git clone https://github.com/G-HidalgoG/F1_Sim
cd F1_Sim
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

**1. Data.** The races are not in the repository. Download the twelve that it uses and the results of the seasons since 2023, one after another, because both sources limit the requests. It takes about 10 minutes, only once:

```bash
for circuit in austin baku catalunya hungaroring las_vegas madring miami shanghai silverstone spa spielberg suzuka; do
  python main.py data --circuit $circuit
done
python main.py data --seasons
```

**2. The rest.** The parameters are already in `configs/`, so `calibrate` is only needed to fit them again.

```bash
python main.py calibrate --circuit hungaroring         # fits the circuit and writes its file in configs/
python main.py race --circuit hungaroring              # 10,000 full races from the real grid
python main.py compare --circuit hungaroring --races 8 # decision engines against the base policy
python main.py pitwall --race hungaroring --car 1      # follows the real race with car 1
python main.py explain --circuit austin --car 63 --target win       # what goes together with a win of car 63
python main.py story --circuit austin --car 63 --scenario 38111     # tells one of those simulated races
python main.py ui                                      # all of it in the browser
```

Eight races take about 3 minutes and are only a trial: they are too few to compare engines. Without `--races`, `compare` plays 160 and takes about an hour. `python main.py <command> --help` shows the other options, and `./check.sh` runs the tests; those that need the data are skipped without it.

## Visual interface

`python main.py ui` starts a server on your own computer, only for it, and opens the browser. With `--phone`, it also accepts the Tailscale Serve name of this computer (still listening only on 127.0.0.1) so it can be opened from a phone. It has three tabs: what has to happen for a driver to reach a target, with five of those races told lap by lap; full races, with the probability of each position; and the pitwall of a real race, a board of panels with the standings, the advice, the lap chart, the tyres, a map, the options, an analysis lap by lap, and who he would meet if he stopped now. "Size", at the top, makes everything smaller or larger. The lap chart has the laps across and the positions down.

- **The race view** has the standings on each lap next to the chart. Choosing a driver, there or on its line, shows its stops and lights up its line.
- **Keys:** space plays and pauses, the arrows change lap, and Esc leaves the clean view, which hides the menus to record the screen.
- **Results** are stored in `results/ui/` and open again at once. If the calibration or the code changes, they are marked as out of date.
- **The map** needs the positions of the cars from OpenF1. The page downloads them when asked, once per race, in about 2 minutes.
- **The pitwall hides what comes later** in the race, unless a switch says otherwise.
- **Static demo:** `python main.py ui --export <folder>` writes a self-contained static copy (HTML, CSS, JS, fonts with licenses, and JSON files for the stored results) that runs without a server, e.g. on GitHub Pages. Optional flags `--calibration`, `--pace`, `--races`, `--seed`, and `--targets` restrict what is exported; for example: `python main.py ui --export demo --calibration 2026_austin --pace race --races 100000 --seed 0 --targets win podium points`.

It needs no more libraries, and loads nothing from the internet except that download: its two fonts, Anybody and Martian Mono, are in `ui/fonts/` with their open license. The design is in [`specs/ui.md`](specs/ui.md).

## Circuits

Hungary (`hungaroring`), Spielberg (`spielberg`), Austin (`austin`), and Catalunya (`catalunya`), all with their race of 2026. The other eight races are only used to measure what the calibrated ones cannot tell, such as the effect of a safety car.

## How it works

The time of each lap is a sum: pace of the car, fuel, tyre, traffic, and noise. Overtakes, pit stops, safety cars, and retirements are drawn at random, with parameters fitted on real races, and each one is stored with its error. The base policy (M0) is the best plan for a car alone on the track. On each lap, the main engine (M2) simulates every possible action up to 4,000 times against the rivals, with the same random numbers for all of them, and only leaves the base plan if the gain is larger than the noise. The details are in [`SPEC.md`](SPEC.md) and [`specs/`](specs).

## What is reliable and what is not

**Reliable, within what was tested:**

- **It does not look ahead.** Deleting everything after the decision does not change the recommendation, in the four circuits ([pitwall](reports/pitwall.md)).
- **Tyre wear helps to predict** the lap times of stints left out of the fit. In Hungary, the mean error falls from 0.753 to 0.437 s ([car](reports/car.md)).
- **Safety cars and retirements happen as often as in reality**, also in races left out of the fit ([race](reports/race.md)).

**Not reliable:**

- **The advantage of M2 depends on the traffic model.** In simulated races of Hungary and Spielberg it gains 0.65 points per race over the base policy (95% interval: 0.34 to 0.95). If following and overtaking are easier than the model says, it gains nothing: -0.01 (-0.20 to 0.19). And the model exaggerates: in Hungary, 29.0% of the simulated gaps are under 1 s, against 16.6% of the real ones. In Austin, M2 is not shown to gain. In Catalunya it gains 0.48 points (0.15 to 0.81), but that was not tested with easier traffic ([engines](reports/engines.md)).
- **It does not predict the result better than simple references (test M3).** In four races, its error is 0.33 ± 0.35 places lower than saying that everyone finishes where they started, and 0.09 ± 0.14 higher than the historical frequencies. Neither difference is larger than the noise ([validation](reports/validation.md)).
- **It is too sure of the total time of a stint (test C2).** The 90% intervals hold 79% of the real stints in Hungary, 80% in Spielberg, and 79% in Austin. Only Catalunya passes ([car](reports/car.md)).
- **It does not know which compound is better.** In Hungary and Spielberg, no difference between compounds is larger than 1.6 errors, so trust the lap of a recommended stop more than its tyre ([car](reports/car.md)).
- **Catalunya is the least reliable circuit.** The final positions are inside their interval 70 to 73% of the times, when the simulator says 87 to 88% ([pitwall](reports/pitwall.md)).
- **It is not a clean test.** The parameters of each circuit come from the same race that is followed, because there is only one per circuit. See [To improve](#to-improve).

Rain, red flags, sprints, penalties, and lapped cars as traffic are not simulated.

## How it was built

With coding agents, following [Agent Workflow Template](https://github.com/G-HidalgoG/Agent-Workflow-Template): a written spec, one block at a time, tests with their margins, a review of most blocks in a separate session, and a person who approves each one. The decisions and what each block assumed are in [`RUNLOG.md`](RUNLOG.md). Three cases where the process caught something:

- **The review found two errors in the race core that the tests had missed.** For example, a car far behind a safety car could have a negative lap time. Both were corrected, with new tests ([race](reports/race.md), and the log of Block 5 in [`RUNLOG.md`](RUNLOG.md)).
- **A test failed because of a repair.** Car 23 spent 13 minutes in the pits in Catalunya, and it counted as a slow pit stop. The test of the pit stop times (C4) failed. Stops longer than a normal lap are now left out, a rule approved after seeing the failure, and it passes ([car](reports/car.md)).
- **A good idea was rejected.** Correcting the pace of the cars with their place on the grid looked right in the races studied. It was tested once on three races kept apart, with two conditions set before. It met only one, so it was not adopted ([validation](reports/validation.md)).

## Related work

The closest work is that of Alexander Heilmeier and co-authors: [race-simulation](https://github.com/TUMFTM/race-simulation), in Python, and [time-discrete-race-simulator](https://github.com/heilmeiera/time-discrete-race-simulator), a proof of concept in Rust that advances in time steps. The first one also simulates many races lap by lap, and it is the one compared here. The base is similar; the way to decide when to stop is not.

**What is different here:**

- **The decision.** Each action is simulated from the current state of the race and compared with the same random numbers. There, the decisions come from trained neural networks.
- **The doubt about the parameters.** They are fitted on races of 2026, instead of 2014 to 2019, and their errors enter the simulations.
- **The events.** Passing is drawn with a probability, instead of decided by a time threshold, and safety cars are drawn lap by lap, instead of before the race.

**What comes from their paper:** the lap time as a sum of effects, the order computed from the accumulated time, the log-logistic distribution for the pit stops, and the use of many simulated races. No code or parameters are copied. Their lap times under a VSC and a safety car, 1.4 and 1.6 times a normal lap, are only a comparison: here they are measured, 1.35 and 1.47 ([race](reports/race.md)). The paper is A. Heilmeier, M. Graf, J. Betz, and M. Lienkamp, [*Application of Monte Carlo Methods to Consider Probabilistic Effects in a Race Simulation for Circuit Motorsport*](https://doi.org/10.3390/app10124229), Applied Sciences 10(12), 4229, 2020.

The visual interface was inspired by [f1-race-replay](https://github.com/IAmTomShaw/f1-race-replay), by Tom Shaw, which replays real races on a map. No code is copied.

## Data and licenses

- **Code and its documentation:** [MIT](LICENSE).
- **`configs/` and `reports/`:** [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/), with its text in each folder. They are computed from the data below.
- **Data:** [OpenF1](https://openf1.org) and [Jolpica F1](https://github.com/jolpica/jolpica-f1), both under CC BY-NC-SA 4.0. They are not in the repository. **Using the data for commercial purposes needs permission from its sources**, also when it is done with the code of this project.
- **Skill** in `.claude/skills/optimize-for-gpu/`: by K-Dense, adapted, under its own [MIT license](.claude/skills/optimize-for-gpu/LICENSE.md).

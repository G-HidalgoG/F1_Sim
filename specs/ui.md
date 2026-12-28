# Visual interface

`python main.py ui` starts a local server and opens the browser. It adds no models: it shows what the commands already calculate.

## What someone on a pit wall needs, in order
1. **Where is my car, and is it going up or down?** Its position lap by lap, against the others.
2. **What happened, or is about to?** Stops, safety cars, retirements, and passes, on the lap where they happened.
3. **What do I do now, and how sure is it?** Stop or continue, by how much, and whether it still holds if the traffic model is wrong.
4. **What does it cost?** Where the car would come out.
5. **Can I believe it?** Real or simulated, and what is known to fail in this circuit.

## Three layouts
| | Idea | For | Against |
|---|---|---|---|
| A. Lap chart | One chart as wide as the page: laps across, positions down. The names at its right edge are the order of the race. Everything else hangs from the same lap axis | Answers 1 and 2 at a glance; the same for a real and a simulated race | The gaps in seconds are not in the chart |
| B. Map first | The circuit in the middle, with the cars moving, and panels around it | Looks best on video | Says where the cars are, not why; a simulated race has no map |
| C. Timing table | The table of a pit wall, with small charts in its cells | Dense and precise | Only the present lap: the story is lost, and it is hard for a newcomer |

**Chosen: A.** The lap chart is how this sport has always drawn a race, and the only one of the three that works for a story, a simulated race, and a real one. B stays as a panel of the pitwall, and C as the names at the edge, in order. The gaps are given for the chosen driver.

```text
 bar      circuit | driver | calibration                    what has to happen / simulate / pitwall
 notice   SIMULATED or REAL RACE, and the known limits of the circuit
 answer   one or two plain sentences
 chart    1 ───────╮   ╭──────────●  Leclerc        laps across, positions down
          2 ──╮ ╭──┼───╯             Russell        band: safety car. dot: tyres fitted. x: out
          3   ╰─╯  ╰──────────────   Norris
 strip    ▬▬▬▬▬▬▬▬●▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬   tyres and advice of the driver, on the same laps
 detail   text of the story, or decision and map
```

## Look
- Dark asphalt grey (`#1c2126`), not black. The other cars are grey lines. **Colour only with a meaning:** soft red, medium yellow, hard white; orange for the track status (full for a safety car, striped for a VSC); blue for the chosen driver.
- One family of letters from those of the system, with figures of equal width. Nothing is loaded from the internet. No logos or official fonts.
- What is not clearly different from chance is greyed out. The heat map uses only light and dark, and blue for the driver.

## Tabs
Each one starts with a line that says what it answers.
- **What has to happen.** Circuit, driver, target, and number of races. The answer in one or two sentences made from the numbers; the events by importance, luck and decisions apart, each with how often it happens with the target and in general; and the 5 stories. A story opens in the race view, with its text.
- **Simulate.** Races and seed. The probability of each position for each driver as a heat map, with wins, podiums, points, and stops.
- **Pitwall.** A real race in the race view and on a map, with play, speed, and a slider. The decision of the driver: what M2 recommends, its advantage, whether it holds with easy traffic, where it would come out, the chance of a target with each action, and what the team did.
  - **Nothing after the current moment is shown** unless a switch, off by default, says so. The lines stop at the last line each car had crossed, the decision is the last one taken, and what the team did appears once that lap starts.
  - The recommendations come from the same function as in the terminal, `tracking.follow`, with the same seed. The terminal gives M2 5 s per lap; here it has 60, so a busy computer does not cut it. With the computer free, both are the same.
  - The chance of a target is that of the final positions after each action, in the same scenarios that the engine drew. It does not change what it recommends.
  - The map uses the positions of the cars published by OpenF1, downloaded once per race, one car every 3 seconds.

## Structure
- `ui/` may import from `pitwall/`, never the other way round. `server.py` answers on 127.0.0.1 with the standard library, `catalog.py` says what there is, `jobs.py` runs one calculation at a time, with its progress, and `store.py` keeps the results. `answers.py` has one function per calculation, `run(options, progress)`, which returns plain values, and `tabs.py` the list of tabs. The page is plain HTML, CSS, and JavaScript in `ui/static/`, with one file per tab in `ui/static/tabs/`.
- **A new tab** is a file in `ui/static/tabs/` and a line in `ui/tabs.py`, which names it and the function that calculates it.
- **What is read, not written in the page:** the calibrations are the files in `configs/`, each one with the race it comes from; the drivers and laps come from the stored race; the limits, from `configs/known_limits.yaml`.
- **Results** are stored in `results/ui/` with a fingerprint of the config and another of the code of `pitwall/` and `ui/answers.py`. If either changes, the result is still shown, marked as out of date, with a button to calculate it again.
- **Every value received is checked** against its list or range. Only requests from the page itself are accepted.
- **Address:** `#/<tab>?<options>`, with all that is needed to open the same view.

## Tests
| Test | What it checks |
| --- | --- |
| U1 | A copy of a config under another name appears by itself and can be used |
| U2 | The recommendations are those of `main.py pitwall`, number by number |
| U3 | The answers are those of `explain`, `story`, and `race`, and the stories are the same races |
| U4 | Wrong values, unknown paths, and requests from another site are refused |
| U5 | Only one calculation runs at a time. Its progress goes up, and cancelling it saves nothing |
| U6 | A result is out of date when its config or the code changes, and only then |
| U7 | A new tab needs only a file and a line |
| U8 | `pitwall/` never imports from `ui/`, and the page loads nothing from the internet and names no circuit or driver |
| U9 | At any moment of a real race, what the page draws has nothing from later |

U9 is checked in the functions of the page, run with Node if it is installed. The look is checked by opening each tab in a browser, with screenshots in `results/ui/`.

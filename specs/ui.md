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
 header   PITWALL  (o) simulated                            what has to happen / simulate / pitwall
 options  circuit, driver, calibration | the question | the simulation                [ calculate ]
          known limits of the circuit
 answer   one or two plain sentences
 chart    1 ───────╮   ╭──────────●  Leclerc        laps across, positions down
          2 ──╮ ╭──┼───╯             Russell        band: safety car. dot: tyres fitted. x: out
          3   ╰─╯  ╰──────────────   Norris
 strip    ▬▬▬▬▬▬▬▬●▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬   tyres and advice of the driver, on the same laps
 detail   text of the story, or decision and map
```

## What was wrong with the first version
Seen in screenshots of each tab at 1366x768 and 1920x1080 (2026-12-29).

- **In all of them.** The page has no title: it starts with a row of selectors, and the tabs are plain words at the end of that same row, next to a button. Options that change the question and options that change the race are in two separate rows. The font is that of the system. Everything is on one flat grey, without panels, so nothing says what belongs together. The buttons are all alike, and the main one is white, the colour of the hard tyre. The warning about the circuit takes two full lines on every screen.
- **What has to happen.** The answer, the probability above all, is a paragraph of the same weight as the rest. The text stops at two thirds of the page and leaves the right side empty, while the charts use the full width. "Save image" is next to each title and competes with it. The two colours are explained in a sentence far from the charts. The five races are five lines of prose that repeat the same words. The race is the best part, and it is two screens down.
- **Its race view.** The names are written twice, on both sides of 21 lines of the same grey, and the standings are only the names on the right: no gap and no tyre. The stops of the others are dots of 3 pixels. A legend of six symbols is needed. Nothing answers to the mouse except the slow tooltip of the browser. The text of the race is a long column that goes past the chart.
- **Simulate.** The table of probabilities is good, but it is cut at the bottom on a laptop, and its light cells are the white of the hard tyre. The three options and the button are loose under the header.
- **Pitwall.** The densest one: sentence, player, chart, map, table, note, and facts, all with the same weight and no panels. On a laptop the note and what the team did are below the screen. The label of a stop is written over the name of a driver, and the switch "Show what comes later" looks like part of the player.

## Look
A pit wall at night: a dark ground with depth, thin lines, and one light, that of the chosen driver. The whole system is in `ui/static/style.css`: the charts read their colours and fonts from it, so changing it changes everything. `ui/static/page.css` only places the pieces on the page.

- **Letters.** Two families under the SIL Open Font License, kept in `ui/fonts/` with their licenses; nothing is loaded from the internet. **Anybody**, at its widest, for the titles and the big numbers, and at its normal width for sentences. **Martian Mono**, narrow, for data, labels, and buttons.
- **Colour only with a meaning.**
  | Colour | Only for |
  | --- | --- |
  | Gradient from green to cyan | the title, the main button, the active tab, and the chosen driver with their numbers |
  | Red, yellow, white | soft, medium, and hard tyres, always with their letter where it fits |
  | Green, pink | a place gained, up arrow; a place lost, down arrow |
  | Light blue, more or less faint | the cells of a heat map, all on one scale |
  | Violet, full; indigo, striped | safety car; VSC |
  | Blue greys | everything else, also the text, which is never pure white |
  A mistake or a result out of date has a sign and a border, not a colour of its own.
- **One scale.** Every size is in `rem`, in steps set by the tokens of `style.css`, and the charts are drawn in the same unit, so the text is always drawn at its real size and stays sharp. Borders are of 1 pixel.
- **Size,** in the header of the three tabs: Compact (0.66), Normal (0.82), and Large (1). It is remembered. The first time, it is the largest one that shows the pitwall whole; Compact is only chosen by itself on a screen with 1.5 or more points per pixel. It does not change with the window after that, so the zoom of the browser still works. What fits is decided with the window divided by the scale (`data-room`), not with media queries.
- **Phone.** On a narrow screen (~390x844), the panels stack one under another (in the pitwall: advice, If he stops now, standings, analysis, options, lap chart, map, tyres), the play controls and lap stay in sight at the top, wide tables scroll inside their panel so the page never scrolls sideways, and tooltips work with touch. Nothing changes on a computer.
- **Pieces.** Main and secondary button, icon button, tab, switch between two panels, selector, field, panel, tag, tyre, big number with its label, table row, tooltip, slider, progress, and empty state. Each one has its hover, focus, and disabled look.
- **Movement.** A soft glow on what is chosen, short transitions, numbers that count up once, rows that slide when the order changes, and a status light. None if the system asks for reduced motion.
- **Header.** The name of the project, a light that says "Simulated" or "Real race", and the tabs. The options are in one panel under it, in groups, with the only main button of the page, and the known limits of the circuit in one line that opens.
- **Charts.** Faint grid, titled axes, rounded lines. The chosen driver is brighter, thicker, and glows; the others are dimmed, and one of them lights up under the mouse or when chosen in the standings. The names are tags at the end of the lines. Tyres and track status are drawn on the laps of the chart. The curve between two laps is only drawing: the position on each lap is exact.
- **Standings step by step.** Position, driver, gap, and tyre. The head of the column changes between "Gap", to the leader, and "Interval", to the car ahead, and is remembered in both tabs. A car that the leader has lapped says "+1 lap", counted when it crosses the line; a retired one, "Out" with its last lap, dimmed and without a place; and a gap that is not known, a dash. The tooltip of the chart has both. Choosing a row shows the rest: place on the grid, places won or lost, stops, and laps on its tyres.
- What is not clearly different from chance is greyed out.

- **Words.** What a fan understands: no names of engines, "the advice" and "the simple plan" instead. The page says "his pace" of a driver.

## The panels of the pitwall
```text
 top bar   circuit, driver, calibration | play, lap | track status | [known limits]
 left              centre                                     right
 +-----------+     +-------------------------------+      +--------------+
 | Standings |     | Advice: what, by how much,    |      | Map          |
 | 15 rows   |     | and what the team did         |      +--------------+
 | in sight  |     +-------------------------------+      +--------------+
 |           |     | Lap chart                     |      | Options      |
 |           |     |                               |      +--------------+
 +-----------+     +-------------------------------+      +--------------+
 | Tyres and |     | Analysis: battle, advice,     |      | If he stops  |
 | stints    |     | or story, on the same laps    |      | now          |
 +-----------+     +-------------------------------+      +--------------+
```
- **It fills the window.** From 56 rem of height, the page does not scroll: the standings show 15 rows, whatever the height, and scroll inside their panel. The row of the chosen driver sticks to the edge, so it is always in sight. When the rows of the chart are too low for the names, only those of the chosen drivers are written.
- **Each panel is one file** in `ui/static/panels/`, which knows nothing of the others: a name, a title, an element, and a function that draws a moment. `tabs/pitwall.js` has the list of columns, and changing it adds, removes, or moves a panel. `board.js` puts the frames and the button that enlarges one, which stays in the address. `moment.js` says what is known at a moment, and the panels draw only that.
- **Advice.** The points it gains over the next option, with the error of the simulation. "Too close to choose" is the `~` of the terminal: a gain below 0.1 points or below twice its error. In Options, every other option is compared with the advice by the same rule.
- **Options.** The first target is the place where the driver started, or better. The points are those of the engine: the championship ones and 0.1 for each place. The bar is the chance, from 0 to 100%, and a race where the driver retires counts for none. "Best" is only written on the advised option.
- **If he stops now** has the two cars ahead of him and the two behind when he comes out: place, gap, last lap, recent pace, and tyre with its age. One sentence says it for the nearest car ahead, or the one behind if he comes out first.
  - The places are those of `tracking.after_pitting`, and the gaps come from the same state, in `ui/analysis.py`: the usual time lost with the track status of that moment, and nobody else stops. They are calculated once per driver, in about 15 seconds, and stored.
  - A clean lap is under green, without a stop at its start or its end, and not the first one, which starts from the grid. The recent pace is the mean of the last three **on the tyres that the car has now**: a mean across a stop would mix two sets. With fewer, it has a `*`. The last lap is dimmed if it was not clean.
  - His pace is on his present tyres, not on new ones, and the panel says so. A difference under 0.05 s is "same".
  - When the driver has just stopped, there is no answer until the next advice.
- **Analysis,** on the laps of the lap chart, with the tab remembered.
  - Battle: a five-row table of the two cars ahead, him, and the two behind on track now (place, driver, gap to him, last lap, recent pace, pace difference, and tyre with age), using the same rules as "If he stops now", leaving out retired cars and marking lapped ones, with one sentence at the top. Enlarged, it adds a chart of the clean lap times of the five cars over the last 15 laps (with gaps on non-clean laps) and the lap-by-lap gaps chart (square root scale, capped at 20 s, new rivals marked with a circle).
  - Advice: the points that each option loses to the best one on each lap. A band with `≈` marks the laps too close to choose.
  - Story: the text of the race, the last lap first.
- **Enlarged, a panel shows more:** last lap, pace, stops, and grid place of every car; the time of every lap of each set; all the past advice; the chance of a win, a podium, and points with each option; all running cars in "If he stops now" with the clean laps of each pace; the 15-lap lap times chart, gaps chart, and lap-by-lap gaps in Battle; and the names on the map.
- **Tyres.** A stop is seen when its lap starts, and not when it ends. The standings do the same with the chosen driver; the others are as they crossed their last line.
- **At the end,** the place is the official one, with that on the road if it is another.
- **Passes.** The arrows of the chart are for places changed on track. In a real race, a car that enters the pits already loses time before the line, one lap before its stop is marked, so that lap also counts as a stop.
- **Track status** is that of the messages of race control at that second. In the chart it goes by laps.

## Tabs
Each one starts with a line that says what it answers.
- **What has to happen.** Circuit, driver, target, and number of races. The probability as a big number, and what stands out; the events by importance, luck and decisions apart, each with how often it happens with the target and in general; and the 5 stories. If races where the driver retires reach the target, which happens with the last positions, it says how many. A story opens in the race view, with the standings on each lap and its text.
- **Simulate.** Races and seed. For the chosen driver, the chance of winning, the most likely finish, and the chance of points. The probability of each position for each driver as a heat map, with wins, podiums, points, finishes, and stops. Choosing a row changes the driver. A switch orders the rows by expected finish or by the starting grid, and is remembered. The real grid place is next to each name.
  - **The retirements are apart, in "Out".** The simulator puts them in the last positions, and so does the table of the terminal. Here the positions only count the races where the car finishes, in the same races with the same seed, so each row adds up to 100% with "Out". "Points" is also counted without them.
- **Pitwall.** A real race in the race view and on a map, with play, speed, and a slider, in the panels described above. It has no line that says what it answers, for lack of room.
  - **Nothing after the current moment is shown** unless a switch, off by default, says so. The lines stop at the last line each car had crossed, the decision is the last one taken, and what the team did appears once that lap starts. The switch only adds the rest of the chart and what the team did.
  - The recommendations come from the same function as in the terminal, `tracking.follow`, with the same seed. The terminal gives M2 5 s per lap; here it has 60, so a busy computer does not cut it. With the computer free, both are the same.
  - The chance of a target is that of the final positions after each action, in the same scenarios that the engine drew, only where the driver finishes. It does not change what it recommends.
  - The map uses the positions of the cars published by OpenF1, downloaded once per race, one car every 3 seconds.

## Structure
- `ui/` may import from `pitwall/`, never the other way round. `server.py` answers on 127.0.0.1 with the standard library, `catalog.py` says what there is, `jobs.py` runs one calculation at a time, with its progress, and `store.py` keeps the results. `answers.py` has one function per calculation, `run(options, progress)`, which returns plain values, and `tabs.py` the list of tabs. `gaps.py` reads the gaps of a simulated race from the simulator, because the stored results do not hold them; `analysis.py` has the clean laps and the exits of a real race; the page only shows them if the positions are those of the race on screen. The page is plain HTML, CSS, and JavaScript in `ui/static/`, with one file per tab in `ui/static/tabs/`.
- **A new tab** is a file in `ui/static/tabs/` and a line in `ui/tabs.py`, which names it and the function that calculates it.
- **What is read, not written in the page:** the calibrations are the files in `configs/`, each one with the race it comes from; the drivers and laps come from the stored race; the limits, from `configs/known_limits.yaml`.
- **Results** are stored in `results/ui/` with a fingerprint of the config and another of the code of `pitwall/` and `ui/answers.py`. If either changes, the result is still shown, marked as out of date, with a button to calculate it again.
- **Every value received is checked** against its list or range. Only requests from the page itself are accepted. With `python main.py ui --phone`, the server still listens only on 127.0.0.1 and also accepts the exact Tailscale DNS name from `tailscale status --json` (`Self.DNSName`, without the trailing dot) as `Host` and `https://<name>` as `Origin`. If Tailscale is not installed or not connected, it says so in one line and opens locally as always.
- **Static export (demo mode).** `python main.py ui --export <folder>` (`ui/export.py`) writes a static copy of the interface — `ui/static/` with `data-demo="1"` on `<html>`, `ui/fonts/` with their licenses, and one JSON file under `data/` per server answer — using the same functions as the server. It never writes outside `<folder>` and refuses a non-empty folder unless it is an earlier export. All asset paths are relative so it works under a subpath such as `/F1_Sim/`. One function (`ask` in `ui/static/lib.js`) decides whether to ask the server or read `data/*.json`. In demo mode, the page offers only options that have an exported result, hides calculate/download buttons, shows a "Demo: results already calculated" label with a link to the repository, and shows an attribution footer (OpenF1, Jolpica F1, CC BY-NC-SA 4.0, unofficial project).
- **An old server.** The page is read from disk each time, but the code only when the server starts. If any `.py` file of `pitwall/` or `ui/` has changed since then, the page only says how to restart it, and no calculation starts: its result would be stored as one of the new code.
- **Address:** `#/<tab>?<options>`, with all that is needed to open the same view.

## Tests
| Test | What it checks |
| --- | --- |
| U1 | A copy of a config under another name appears by itself and can be used |
| U2 | The recommendations are those of `main.py pitwall`, number by number |
| U3 | The answers are those of `explain`, `story`, and `race`, and the stories are the same races. The positions of Simulate are those of a count race by race, without the retirements |
| U4 | Wrong values, unknown paths, and requests from another site are refused |
| U5 | Only one calculation runs at a time. Its progress goes up, and cancelling it saves nothing |
| U6 | A result is out of date when its config or the code changes, and only then |
| U7 | A new tab needs only a file and a line |
| U8 | `pitwall/` never imports from `ui/`, and the page loads nothing from the internet and names no circuit or driver |
| U9 | At any moment of a real race, what the page draws has nothing from later, in the chart and in the panels |
| U10 | The gaps are those of `main.py race --scenario`, in the race that the story tells |
| U11 | The fonts are served with their license next to them, and every colour of the page is in `style.css` |
| U12 | A server older than its page says that it must be restarted, and calculates nothing. The standings never show "false" or "undefined", and have a dash if there are no gaps |
| U13 | The order of the grid in Simulate uses the real grid, without changing the numbers |
| U14 | Gap and interval with the leader, a lapped car, and a retired one, without looking at anything later |
| U15 | The exits are those of `after_pitting`, also under a VSC. The pace, the last lap, and the battle are those of the stored race, with a stop, a VSC, a lapped car, and a retired one, and use nothing later |
| U16 | The static export has every file the page asks for, refuses a non-empty non-export folder, and matches the program's numbers for Russell |

U9 is checked in the functions of the page, run with Node if it is installed. The look is checked by opening each tab in a browser, with screenshots in `results/ui/`.

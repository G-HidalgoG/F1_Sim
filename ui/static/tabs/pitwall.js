// A real race as a control panel. Nothing from after the moment that is shown, unless the switch says so.
// To add, remove, or move a panel, change COLUMNS: each one is a file in ../panels/ (see ../board.js).
import { TARGETS, ask, el, positionOf } from "../lib.js";
import { board } from "../board.js";
import { momentAt, lapAt, startsOf } from "../moment.js";
import { player } from "../race_view.js";
import standings from "../panels/standings.js";
import advice from "../panels/advice.js";
import laps from "../panels/laps.js";
import tyres from "../panels/tyres.js";
import stopNow from "../panels/stop_now.js";
import map from "../panels/map.js";
import options from "../panels/options.js";
import analysis from "../panels/analysis.js";

const COLUMNS = [
  [standings, tyres],
  [advice, laps, analysis],
  [map, options, stopNow],
];
const TRACKS = ["Green", "VSC", "Safety car"];
const SPEEDS = [[1, "Real speed"], [10, "10× speed"], [30, "30× speed"], [60, "60× speed"], [200, "200× speed"]];

// At first, the chance asked is that of finishing where he started, or better.
const gridTarget = (place) => (TARGETS.find(([target]) => positionOf(target) === place) || TARGETS[2])[0];

export default async function open(context) {
  const { view, stored, circuit, car, notice, extra, note, bar } = context, { calibration } = context.options;
  notice(true);
  const [{ race, moments }, places, lapTimes] = await Promise.all([ask("race", { calibration, car }), ask("map", { calibration }), ask("laps", { calibration })]);
  // A result from before the options that are too close were stored cannot be shown.
  const decisions = (stored?.answer?.decisions || []).filter((one) => one.advice.close);
  const starts = startsOf(race, car), last = Math.max(...Object.values(race.crossed).map((seconds) => seconds.at(-1)));
  let target = extra.target || gridTarget(race.grid[car]), exits = null, later = false, marked = null, written = null, noted = null;

  const about = { ...context, race, moments, map: places, laps: lapTimes, exits: () => exits, decisions, target: () => target,
    setTarget: (value) => { target = value; note({ target }); again(); },
    pick: (one) => { marked = one === marked ? null : one; again(); },
    toggleLater: (on) => { later = on; again(); } };
  const build = (item) => (Array.isArray(item) ? item.map(build) : item(about));
  const wall = board(build(COLUMNS), { grown: extra.panel, ongrow: (panel) => { if (panel !== (extra.panel ?? null)) note({ panel }); } });
  const moving = wall.panels.filter((panel) => panel.moves), track = el("span", { class: "tag track" });

  function show(now) {
    moving.forEach((panel) => panel.show({ now, marked }));
    const moment = { ...momentAt({ race, decisions, car, starts }, now, later), marked, later };
    // The rest only changes when a car crosses the line, with an advice, or with the track.
    const state = JSON.stringify([moment.shown.done, moment.shown.out, moment.one?.lap, moment.known, moment.track, moment.lap]);
    if (state === written) return;
    written = state;
    track.className = `tag track t${moment.track}`;
    track.replaceChildren(el("i"), TRACKS[moment.track]);
    wall.show(moment);
    if (noted !== null && moment.lap !== noted) note({ lap: moment.lap });
    noted = moment.lap;
  }
  const again = () => { written = null; show(play.now()); };
  const first = Number(extra.lap) || Math.round(circuit.laps / 3);
  const play = player({ steps: starts, last, value: starts[Math.max(1, Math.min(first, starts.length)) - 1], onmove: show, speed: 60, speeds: SPEEDS,
    label: (now) => `Lap ${lapAt(starts, now)} of ${circuit.laps}` });
  bar(play.host, track);
  if (stored?.error) view.append(el("p", { class: "wrong" }, stored.error));
  view.append(wall.host);
  show(play.now());
  // They can take some seconds the first time: the rest does not wait for them.
  if (decisions.length) ask("exits", { calibration, car }).then((found) => { exits = found || {}; }).catch(() => { exits = {}; }).finally(() => { if (view.isConnected) again(); });
}

// The race: laps across, positions down, the chosen driver highlighted, and what decided it marked on
// it. A simulated race and a real one arrive in the same form. In a real one, `crossed` says in which
// second each car ended each lap, and the moment to show is a second; in a simulated one, it is a lap.
import { COLORS, draw, el, nameOf, ordinal, saveButton, text } from "./lib.js";

const TRACK = { 1: "VSC", 2: "Safety car" };

// Laps that a car has ended at a moment. Without a moment, all of them.
export function lapsDone(race, car, now) {
  const laps = race.position[car].length;
  if (now === null) return laps;
  if (!race.crossed) return Math.min(laps, Math.max(0, Math.floor(now)));
  const next = race.crossed[car].findIndex((second) => second > now);
  return next < 0 ? laps : next;
}

// The race as it was known at a moment: nothing from later is in what it returns.
export function visible(race, now) {
  const cars = Object.keys(race.position).map(Number);
  const done = Object.fromEntries(cars.map((car) => [car, lapsDone(race, car, now)]));
  const leader = Math.max(0, ...Object.values(done));
  const isOut = (car) => car in race.retired && done[car] >= race.position[car].length
    && (now === null || !race.out_at || race.out_at[car] <= now);
  const at = (car) => (race.crossed ? race.crossed[car][done[car] - 1] ?? 0 : race.position[car][done[car] - 1] ?? 0);
  const rank = (a, b) => isOut(a) - isOut(b) || done[b] - done[a]
    || (done[a] ? at(a) - at(b) : race.grid[a] - race.grid[b]);
  return {
    leader, done,
    order: [...cars].sort(rank),
    out: cars.filter(isOut),
    position: Object.fromEntries(cars.map((car) => [car, race.position[car].slice(0, done[car])])),
    compound: Object.fromEntries(cars.map((car) => [car, race.compound[car].slice(0, done[car])])),
    stops: Object.fromEntries(cars.map((car) => [car, race.stops[car].filter((lap) => lap <= done[car])])),
    track: race.track.slice(0, leader),
  };
}

// The moments already known, and without the end of a neutralization that is still on.
export function toldUntil(race, moments, car, now) {
  const { leader, done } = visible(race, now);
  return moments.filter((moment) => moment.lap <= (moment.kind === "track" ? leader : done[moment.car ?? car] ?? 0)
    && (moment.kind !== "retirement" && moment.kind !== "rival retirement" || visible(race, now).out.includes(moment.car)))
    .map((moment) => (moment.kind === "track" && moment.until > leader
      ? { ...moment, text: `From lap ${moment.lap}: ${TRACK[moment.status]}.` } : moment));
}

const runs = (values) => {
  const found = [];
  values.forEach((value, i) => {
    if (i && value === values[i - 1]) found.at(-1).last = i + 1;
    else found.push({ value, first: i + 1, last: i + 1 });
  });
  return found;
};

function layout(race, width, height) {
  const cars = Object.keys(race.position).length;
  const left = 122, right = 122, top = 40, row = Math.max(17, Math.min(32, (height - top - 8) / cars));
  const x = (lap) => left + (lap / race.laps) * (width - left - right);
  return { cars, left, right, top, row, x, y: (place) => top + (place - 0.5) * row, end: top + cars * row };
}

function drawTrack(shown, at) {
  return runs(shown.track).filter((run) => run.value).map(({ value, first, last }) => {
    const x = at.x(first - 1), wide = at.x(last) - x;
    return draw("g", {},
      draw("rect", { x, y: at.top, width: wide, height: at.end - at.top,
        fill: value === 2 ? COLORS.flag : "url(#stripes)", opacity: value === 2 ? 0.34 : 0.75 }),
      text(x + wide / 2, at.top - 6, TRACK[value], { fill: COLORS.flag, "text-anchor": "middle", "font-size": 12, "font-weight": 700 }));
  });
}

function drawCar(race, shown, at, car, chosen, name) {
  const places = [race.grid[car], ...shown.position[car]];
  const points = places.map((place, lap) => `${at.x(lap).toFixed(1)},${at.y(place).toFixed(1)}`).join(" ");
  const ends = shown.out.includes(car);
  const [x, y] = [at.x(places.length - 1), at.y(places.at(-1))];
  return draw("g", { class: chosen ? "chosen" : "car", "data-car": car },
    draw("polyline", { points, fill: "none", stroke: COLORS.ground, "stroke-width": chosen ? 9 : 0 }),
    draw("polyline", { points, fill: "none", stroke: chosen ? COLORS.driver : COLORS.line,
      "stroke-width": chosen ? 4 : 1.6, "stroke-linejoin": "round" }),
    draw("polyline", { points, fill: "none", stroke: "transparent", "stroke-width": 11 }, draw("title", {}, name)),
    shown.stops[car].map((lap) => draw("circle", { cx: at.x(lap), cy: at.y(places[lap]), r: chosen ? 7 : 3,
      fill: COLORS[shown.compound[car][lap - 1]], stroke: COLORS.ground, "stroke-width": chosen ? 3 : 1 },
    draw("title", {}, `${name}, lap ${lap}: ${shown.compound[car][lap - 1].toLowerCase()} tyres`))),
    chosen && shown.stops[car].map((lap) => text(at.x(lap), at.y(places[lap]) + 22, `Lap ${lap}`, {
      "text-anchor": "middle", "font-weight": 700, "font-size": 12, stroke: COLORS.ground, "stroke-width": 4, "paint-order": "stroke" })),
    ends && draw("path", { d: `M${x - 5},${y - 5}l10,10m0,-10l-10,10`, stroke: chosen ? COLORS.driver : COLORS.quiet, "stroke-width": 2.5 }));
}

// Passes on track of the chosen driver: up if it gains a place, down if it loses one.
function drawPasses(moments, at) {
  return moments.filter((moment) => ["place", "stop"].includes(moment.kind)).flatMap((moment) => {
    const passes = moment.changes.filter((change) => change.why === "track");
    if (!passes.length || moment.kind === "stop") return [];
    const up = passes.filter((change) => change.gained).length * 2 >= passes.length;
    const [x, y] = [at.x(moment.lap), at.y(moment.position) + (up ? -13 : 13)];
    return draw("path", { d: up ? `M${x - 5},${y + 4}h10l-5,-9z` : `M${x - 5},${y - 4}h10l-5,9z`, fill: COLORS.driver,
      stroke: COLORS.ground, "stroke-width": 1.5 }, draw("title", {}, moment.text));
  });
}

function drawEdges(race, shown, at, car, circuit, width) {
  const label = (place, one, x, anchor, isOut) => text(x, at.y(place) + 4.5, nameOf(one, circuit), {
    "text-anchor": anchor, fill: one === car ? COLORS.driver : isOut ? COLORS.line : COLORS.ink,
    "font-weight": one === car ? 800 : 400, "data-car": one, stroke: COLORS.ground, "stroke-width": 5, "paint-order": "stroke" });
  const last = at.x(shown.leader) + 14;
  return [
    Object.entries(race.grid).map(([one, place]) => label(place, Number(one), at.left - 34, "end")),
    Array.from({ length: at.cars }, (_, i) => text(at.left - 12, at.y(i + 1) + 4.5, i + 1, {
      fill: COLORS.quiet, "text-anchor": "end", "font-size": 12 })),
    shown.leader > 0 && shown.order.map((one, i) => label(i + 1, one, last, "start", shown.out.includes(one))),
    Array.from({ length: Math.floor(race.laps / 10) + 1 }, (_, i) => i * 10).map((lap) => draw("g", {},
      draw("line", { x1: at.x(lap), x2: at.x(lap), y1: at.top, y2: at.end, stroke: COLORS.rule }),
      text(at.x(lap), 14, lap ? lap : "Grid", { fill: COLORS.quiet, "text-anchor": "middle", "font-size": 12 }))),
    text(width - 4, 14, `${race.laps} laps`, { fill: COLORS.quiet, "text-anchor": "end", "font-size": 12 }),
  ];
}

// Rows under the chart, on the same laps: the tyres of the driver and whatever a tab adds.
function drawStrips(shown, at, car, rows) {
  const y = at.end + 24;
  const tyres = runs(shown.stops[car].length || shown.compound[car].length
    ? shown.compound[car].map((name, i) => `${name}:${shown.stops[car].filter((lap) => lap <= i + 1).length}`) : []);
  return [
    text(at.left - 12, y + 4, "Tyres", { fill: COLORS.quiet, "text-anchor": "end" }),
    tyres.map(({ value, first, last }) => draw("rect", { x: at.x(first - 1) + 1, y: y - 5, height: 9, rx: 2,
      width: Math.max(1, at.x(last) - at.x(first - 1) - 2), fill: COLORS[value.split(":")[0]] },
    draw("title", {}, `${value.split(":")[0].toLowerCase()} tyres, laps ${first} to ${last}`))),
    rows.map(({ label, items }, i) => draw("g", {},
      text(at.left - 12, y + 28 + i * 24, label, { fill: COLORS.quiet, "text-anchor": "end" }),
      items.map((item) => draw("circle", { cx: at.x(item.lap), cy: y + 24 + i * 24, r: 5,
        fill: item.hollow ? "none" : COLORS[item.compound], stroke: COLORS[item.compound], "stroke-width": 2 },
      draw("title", {}, item.title))))),
  ];
}

export function raceView({ race, moments, car, circuit, real, title, file }) {
  const host = el("div", { class: "race" });
  const chart = draw("svg", { role: "img" });
  let now = null, rows = [], drawn = null;
  const save = saveButton(() => chart, () => ({ title: title(), real, name: file }));
  const legend = el("p", { class: "legend" }, el("span", { class: "key up" }), "gains a place on track ",
    el("span", { class: "key down" }), "loses one ", ...["SOFT", "MEDIUM", "HARD"].flatMap((name) =>
      [el("span", { class: "dot", style: `background:${COLORS[name]}` }), `${name.toLowerCase()} `]),
    el("span", { class: "cross" }, "×"), " out of the race", save);

  function redraw() {
    const width = Math.max(640, host.clientWidth), strip = 40 + rows.length * 24;
    const height = window.innerHeight - strip - (document.body.classList.contains("clean") ? 210 : 300);
    const at = layout(race, width, height), shown = visible(race, now);
    const others = shown.order.filter((one) => one !== car).reverse();
    chart.setAttribute("viewBox", `0 0 ${width} ${Math.ceil(at.end + strip)}`);
    chart.setAttribute("aria-label", title());
    chart.replaceChildren(
      draw("defs", {}, draw("pattern", { id: "stripes", width: 7, height: 7, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" },
        draw("rect", { width: 2.5, height: 7, fill: COLORS.flag }))),
      ...drawTrack(shown, at), ...drawEdges(race, shown, at, car, circuit, width).flat(Infinity).filter(Boolean),
      ...others.map((one) => drawCar(race, shown, at, one, false, nameOf(one, circuit))),
      drawCar(race, shown, at, car, true, nameOf(car, circuit)),
      ...drawPasses(toldUntil(race, moments, car, now), at), ...drawStrips(shown, at, car, rows).flat(Infinity));
  }
  const watch = new ResizeObserver(redraw);
  host.append(chart, legend);
  watch.observe(host);
  return {
    host,
    // Between two lines crossed nothing changes, so nothing is drawn again.
    show(moment, more = []) {
      const shown = visible(race, moment), key = JSON.stringify([shown.done, shown.out, more]);
      now = moment;
      rows = more;
      if (host.isConnected && key !== drawn) { drawn = key; redraw(); }
    },
    close: () => watch.disconnect(),
  };
}

// Play, speed, and a slider. `steps` are the moments where the arrows stop: one per lap.
export function player({ steps, last, value, speeds, speed, label, onmove }) {
  let now = value, before = null, playing = false;
  const slider = el("input", { type: "range", min: steps[0], max: last, step: "any", value, "aria-label": "Moment of the race",
    oninput: () => move(Number(slider.value)) });
  const button = el("button", { class: "play", onclick: () => toggle() }, "Play");
  const said = el("output", {}, label(now));
  function move(next) {
    now = Math.max(steps[0], Math.min(last, next));
    slider.value = now;
    said.textContent = label(now);
    onmove(now);
  }
  function frame(time) {
    if (!playing || !host.isConnected) return;
    if (before !== null) move(now + ((time - before) / 1000) * speed);
    before = time;
    if (now >= last) toggle(false);
    else requestAnimationFrame(frame);
  }
  function toggle(on = !playing) {
    playing = on;
    before = null;
    button.textContent = on ? "Pause" : "Play";
    if (on && now >= last) move(steps[0]);
    if (on) requestAnimationFrame(frame);
  }
  function lap(way) {
    const close = 1e-6;
    move(way > 0 ? steps.find((step) => step > now + close) ?? last : steps.findLast((step) => step < now - close) ?? steps[0]);
  }
  function key(event) {
    if (!host.isConnected) return document.removeEventListener("keydown", key);
    if (event.target.matches("select, input:not([type=range]), textarea") || event.ctrlKey || event.metaKey || event.altKey) return;
    const act = { " ": () => toggle(), ArrowRight: () => lap(1), ArrowLeft: () => lap(-1) }[event.key];
    if (act && !(event.key === " " && event.target.matches("button"))) { event.preventDefault(); act(); }
  }
  document.addEventListener("keydown", key);
  const host = el("div", { class: "player" }, button,
    el("button", { title: "Previous lap (left arrow)", "aria-label": "Previous lap", onclick: () => lap(-1) }, "‹"),
    el("button", { title: "Next lap (right arrow)", "aria-label": "Next lap", onclick: () => lap(1) }, "›"),
    el("select", { "aria-label": "Speed", onchange: (event) => { speed = Number(event.target.value); } },
      speeds.map(([each, name]) => el("option", { value: each, selected: each === speed }, name))),
    slider, said);
  return { host, move, now: () => now };
}

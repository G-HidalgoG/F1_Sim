// The race: laps across, positions down, the chosen driver highlighted, and what decided it marked on
// it. A simulated race and a real one arrive in the same form. In a real one, `crossed` says in which
// second each car ended each lap, and the moment to show is a second; in a simulated one, it is a lap.
import { COLORS, draw, el, hideTip, icon, nameOf, onResize, ordinal, saveButton, showTip, text, units } from "./lib.js";
import { gapWords } from "./moment.js";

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
    age: Object.fromEntries(cars.map((car) => [car, race.age?.[car].slice(0, done[car]) || []])),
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

// With `fit`, all of it has to fit in that height, so its rows can be too low for the names of all the cars.
function layout(race, width, height, rows, fit) {
  const cars = Object.keys(race.position).length;
  const left = rows ? 104 : 60, right = 112, top = 42, row = Math.max(fit ? 6 : 17, Math.min(34, (height - top - 8) / cars)), low = row < 11.5;
  const x = (lap) => left + (lap / race.laps) * (width - left - right);
  return { cars, left, right, top, row, low, strip: low || fit ? 15 : 22, next: low || fit ? 20 : 24, x, y: (place) => top + (place - 0.5) * row, end: top + cars * row };
}

// Rounded between laps, exact on each lap.
function curve(points) {
  return points.map(([x, y], i) => {
    if (!i) return `M${x.toFixed(1)},${y.toFixed(1)}`;
    const [before, high] = points[i - 1], half = ((before + x) / 2).toFixed(1);
    return high === y ? `H${x.toFixed(1)}` : `C${half},${high.toFixed(1)} ${half},${y.toFixed(1)} ${x.toFixed(1)},${y.toFixed(1)}`;
  }).join("");
}

function drawFrame(race, at, width) {
  const small = { fill: COLORS.quiet, "font-size": 11, "font-weight": 500, "letter-spacing": "0.08em" };
  const laps = Array.from({ length: Math.floor(race.laps / 10) + 1 }, (_, i) => i * 10).filter((lap) => race.laps - lap > 3).concat(race.laps);
  return [
    text(at.left - 14, at.top - 10, "POS", { ...small, "text-anchor": "end" }),
    text(at.left - 24, 13, "LAP", { ...small, "text-anchor": "end" }),
    Array.from({ length: at.cars }, (_, i) => draw("g", {},
      draw("line", { x1: at.left, x2: width - at.right, y1: at.y(i + 1), y2: at.y(i + 1), stroke: COLORS.rule, "stroke-width": 1, opacity: 0.45 }),
      (!at.low || !i || (i + 1) % 5 === 0) && text(at.left - 14, at.y(i + 1) + 4, i + 1, { fill: COLORS.quiet, "text-anchor": "end", "font-size": 12 }))),
    laps.map((lap) => draw("g", {},
      draw("line", { x1: at.x(lap), x2: at.x(lap), y1: at.top - 4, y2: at.end, stroke: COLORS.rule, "stroke-dasharray": "2 5" }),
      text(at.x(lap), 13, lap || "Grid", { fill: COLORS.quiet, "text-anchor": "middle", "font-size": 12 }))),
  ];
}

function drawTrack(shown, at, id) {
  return runs(shown.track).filter((run) => run.value).map(({ value, first, last }) => {
    const x = at.x(first - 1), wide = at.x(last) - x, colour = value === 2 ? COLORS["safety-car"] : COLORS.vsc;
    return draw("g", {},
      draw("rect", { x, y: at.top - 4, width: wide, height: at.end - at.top + 4, fill: value === 2 ? colour : `url(#${id}-stripes)`, opacity: value === 2 ? 0.2 : 0.42 }),
      draw("rect", { x, y: at.top - 6, width: wide, height: 3, rx: 1.5, fill: colour }),
      text(x + wide / 2, at.top - 13, value === 2 ? (wide < 78 ? "SC" : "SAFETY CAR") : "VSC", { fill: colour, "text-anchor": "middle", "font-size": 11, "font-weight": 700, "letter-spacing": "0.06em" }));
  });
}

// `look` is "mine" for the chosen driver, "marked" for another one that is chosen,
// "near" for the one under the mouse, and "rest".
function drawCar(race, shown, at, car, look, id) {
  const places = [race.grid[car], ...shown.position[car]], mine = look === "mine", rest = look === "rest";
  const d = curve(places.map((place, lap) => [at.x(lap), at.y(place)]));
  const [x, y] = [at.x(places.length - 1), at.y(places.at(-1))];
  const line = { d, fill: "none", "stroke-linecap": "round", "stroke-linejoin": "round" };
  const colour = mine ? `url(#${id}-accent)` : rest ? COLORS.line : look === "near" ? COLORS.quiet : COLORS.ink;
  return draw("g", { class: mine ? "chosen" : "car", "data-car": car },
    mine && draw("path", { ...line, stroke: colour, "stroke-width": 9, opacity: 0.5, filter: `url(#${id}-glow)` }),
    !rest && draw("path", { ...line, stroke: COLORS.surface, "stroke-width": mine ? 8 : 5 }),
    draw("path", { ...line, class: "path", stroke: colour, "stroke-width": mine ? 4 : rest ? 1.6 : 2.5, opacity: rest ? 0.9 : 1 }),
    shown.stops[car].map((lap) => drawStop(at.x(lap), at.y(places[lap]), shown.compound[car][lap - 1], mine, rest)),
    shown.out.includes(car) && draw("path", { d: `M${x - 4},${y - 4}l8,8m0,-8l-8,8`, stroke: mine ? COLORS.driver : COLORS.quiet, "stroke-width": 2, "stroke-linecap": "round" }));
}

// A stop is the tyre that was fitted: with its letter for the chosen driver, small for the others.
function drawStop(x, y, compound, mine, rest) {
  if (!mine) return draw("circle", { cx: x, cy: y, r: rest ? 2.8 : 4.5, fill: COLORS.surface, stroke: COLORS[compound], "stroke-width": rest ? 1.5 : 2, "stroke-opacity": rest ? 0.75 : 1 });
  return draw("g", {}, draw("circle", { cx: x, cy: y, r: 13, fill: COLORS.surface }),
    draw("circle", { cx: x, cy: y, r: 9, fill: COLORS.ground, stroke: COLORS[compound], "stroke-width": 3 }),
    text(x, y + 3.6, compound[0], { fill: COLORS[compound], "text-anchor": "middle", "font-size": 11, "font-weight": 800 }));
}

// Passes on track of the chosen driver: up if it gains places, down if it loses them.
function drawPasses(moments, at) {
  return moments.filter((moment) => ["place", "stop"].includes(moment.kind)).flatMap((moment) => {
    const passes = moment.changes.filter((change) => change.why === "track");
    const won = passes.reduce((sum, change) => sum + (change.gained ? 1 : -1), 0), up = won > 0;
    if (!won || moment.kind === "stop") return [];
    const [x, y] = [at.x(moment.lap), at.y(moment.position) + (up ? -13 : 13)];
    return draw("path", { d: up ? `M${x - 4.5},${y + 4}h9l-4.5,-8z` : `M${x - 4.5},${y - 4}h9l-4.5,8z`, fill: up ? COLORS.gain : COLORS.loss,
      stroke: COLORS.surface, "stroke-width": 3, "paint-order": "stroke", "stroke-linejoin": "round" });
  });
}

// The names, as tags at the end of the lines, in the order of the race.
function drawTags(shown, at, look, circuit, id) {
  if (!shown.leader) return [];
  const last = at.x(shown.leader) + 14, high = at.low ? 18 : Math.max(13, Math.min(22, at.row - 1)), size = Math.min(12, at.row - 1.5);
  return shown.order.map((one, i) => {
    if (at.low && look(one) === "rest") return null;
    const how = look(one), y = at.y(i + 1), name = nameOf(one, circuit), isOut = shown.out.includes(one);
    return draw("g", {},
      how !== "rest" && draw("rect", { x: last, y: y - high / 2, width: name.length * size * 0.61 + 16, height: high, rx: high / 2,
        fill: how === "mine" ? `url(#${id}-accent-tag)` : COLORS.raised, stroke: how === "mine" ? "none" : how === "marked" ? COLORS.ink : COLORS.line }),
      text(last + 8, y + size / 3, name, { "font-size": size, "font-weight": how === "mine" ? 750 : 450, "data-car": one, opacity: isOut && how === "rest" ? 0.5 : 1,
        fill: how === "mine" ? COLORS["on-accent"] : how === "rest" ? COLORS.quiet : COLORS.ink,
        ...(how === "rest" && { stroke: COLORS.surface, "stroke-width": 4, "paint-order": "stroke" }) }));
  }).filter(Boolean);
}

// Rows under the chart, on the same laps: the tyres of the driver and whatever a tab adds.
function drawStrips(shown, at, car, rows) {
  const y = at.end + at.strip, name = { fill: COLORS.quiet, "text-anchor": "end", "font-size": 11 };
  const tyres = runs(shown.compound[car].map((compound, i) => `${compound}:${shown.stops[car].filter((lap) => lap <= i + 1).length}`));
  return [
    text(at.left - 14, y + 4, "Tyres", name),
    tyres.map(({ value, first, last }) => {
      const compound = value.split(":")[0], x = at.x(first - 1) + 1.5, wide = Math.max(1, at.x(last) - at.x(first - 1) - 3);
      return draw("g", {}, draw("rect", { x, y: y - 8, height: 16, width: wide, rx: Math.min(8, wide / 2), fill: COLORS[compound], "fill-opacity": 0.16, stroke: COLORS[compound], "stroke-opacity": 0.75 }),
        wide > 26 && text(x + 12, y + 3.6, compound[0], { fill: COLORS[compound], "text-anchor": "middle", "font-size": 11, "font-weight": 800 }),
        wide > 110 && text(x + 24, y + 3.8, `laps ${first} to ${last}`, { fill: COLORS.quiet, "font-size": 11 }));
    }),
    rows.map(({ label, items, none }, i) => draw("g", {},
      text(at.left - 14, y + 4 + (i + 1) * at.next, label, name),
      !items.length && none && text(at.x(0) + 2, y + 4 + (i + 1) * at.next, none, { fill: COLORS.quiet, "font-size": 11 }),
      items.map((item) => draw("circle", { cx: at.x(item.lap), cy: y + (i + 1) * at.next, r: 5,
        fill: item.hollow ? "none" : COLORS[item.compound], stroke: COLORS[item.compound], "stroke-width": 2 },
      draw("title", {}, item.title))))),
  ];
}

function definitions(id, at, width) {
  const stops = () => [["0", COLORS.green], ["0.45", COLORS.driver], ["1", COLORS.cyan]].map(([offset, colour]) => draw("stop", { offset, "stop-color": colour }));
  return draw("defs", {},
    draw("linearGradient", { id: `${id}-accent`, gradientUnits: "userSpaceOnUse", x1: at.left, x2: width - at.right, y1: 0, y2: 0 }, stops()),
    draw("linearGradient", { id: `${id}-accent-tag` }, stops()),
    draw("filter", { id: `${id}-glow`, filterUnits: "userSpaceOnUse", x: 0, y: 0, width, height: at.end + 20 }, draw("feGaussianBlur", { stdDeviation: 6 })),
    draw("pattern", { id: `${id}-stripes`, width: 7, height: 7, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" }, draw("rect", { width: 2.5, height: 7, fill: COLORS.vsc })));
}

let charts = 0;

// `room` is what the page needs of the height of the window for everything else. `gaps(car, lap)` gives the
// gaps from `gapsAt`, if they are known. With `fit`, the chart fills its host instead. `onpick` is called with the car of the line or the name that is clicked.
export function raceView({ race, moments, car, circuit, real, title, file, room = 330, fit = false, gaps = () => null, onpick = null }) {
  const host = el("div", { class: fit ? "race fit" : "race" }), id = `race${++charts}`;
  const chart = draw("svg", { role: "img" }), over = draw("g", { "pointer-events": "none" });
  let now = null, rows = [], drawn = null, marked = null, near = null, at = null, shown = null;
  const save = saveButton(() => chart, () => ({ title: title(), real, name: file }));
  const key = el("p", { class: "key" }, el("span", {}, el("i", { class: "gain" }, "▲"), "gains a place on track"), el("span", {}, el("i", { class: "loss" }, "▼"), "loses one"),
    el("span", {}, el("i", { class: "out" }, "×"), "out of the race"), save);
  const look = (one) => (one === car ? "mine" : one === marked ? "marked" : one === near ? "near" : "rest");

  function redraw() {
    const width = Math.max(560, units(host.clientWidth));
    let strip = fit ? 26 + rows.length * 20 : 44 + rows.length * 24;
    const height = fit ? units(host.clientHeight) - strip : units(window.innerHeight) - strip - (document.body.classList.contains("clean") ? Math.min(room, 210) : room);
    if (fit && !host.clientHeight) return;
    at = layout(race, width, height, rows.length, fit);
    if (at.low) {
      strip = 26 + rows.length * 20;
      at = layout(race, width, units(host.clientHeight) - strip, rows.length, fit);
    }
    shown = visible(race, now);
    const rank = { rest: 0, marked: 1, near: 2, mine: 3 };
    const cars = [...shown.order].reverse().sort((a, b) => rank[look(a)] - rank[look(b)]);
    chart.setAttribute("viewBox", `0 0 ${width} ${Math.ceil(at.end + strip)}`);
    chart.setAttribute("aria-label", title());
    chart.replaceChildren(definitions(id, at, width), ...drawTrack(shown, at, id), ...drawFrame(race, at, width).flat(Infinity),
      ...cars.map((one) => drawCar(race, shown, at, one, look(one), id)),
      ...drawPasses(toldUntil(race, moments, car, now), at), ...drawTags(shown, at, look, circuit, id),
      ...drawStrips(shown, at, car, rows).flat(Infinity), over);
  }

  // The line under the mouse: the closest one on the closest lap.
  function find(event) {
    const box = chart.getBoundingClientRect(), scale = chart.viewBox.baseVal.width / box.width;
    const [x, y] = [(event.clientX - box.left) * scale, (event.clientY - box.top) * scale];
    if (y < at.top || y > at.end || x < at.left - 8 || !shown.leader) return null;
    const lap = Math.max(0, Math.min(shown.leader, Math.round(((x - at.left) / (at.x(race.laps) - at.left)) * race.laps)));
    if (x > at.x(shown.leader) + 10) return x > at.x(shown.leader) + at.right ? null : { car: shown.order[Math.floor((y - at.top) / at.row)], lap: null };
    const placed = Object.keys(shown.position).map(Number).filter((one) => shown.position[one].length >= lap)
      .map((one) => ({ car: one, lap, place: lap ? shown.position[one][lap - 1] : race.grid[one] }));
    return placed.reduce((best, one) => (!best || Math.abs(at.y(one.place) - y) < Math.abs(at.y(best.place) - y) ? one : best), null);
  }
  function move(event) {
    const found = find(event);
    if ((found?.car ?? null) !== near) { near = found?.car ?? null; redraw(); }
    chart.style.cursor = found && onpick ? "pointer" : "";
    if (!found) { over.replaceChildren(); return hideTip(); }
    const lap = Math.min(found.lap ?? shown.leader, shown.position[found.car].length);
    const place = lap ? shown.position[found.car][lap - 1] : race.grid[found.car], x = at.x(lap);
    over.replaceChildren(draw("line", { x1: x, x2: x, y1: at.top - 4, y2: at.end, stroke: COLORS.quiet, opacity: 0.6 }),
      draw("circle", { cx: x, cy: at.y(place), r: 5, fill: COLORS.ground, stroke: found.car === car ? COLORS.driver : COLORS.ink, "stroke-width": 2 }));
    const fitted = shown.stops[found.car].findLast((one) => one <= lap), compound = shown.compound[found.car][Math.max(0, lap - 1)];
    const tipGap = (timing, by) => {
      const words = gapWords(timing, by);
      const [value, laps] = by === "interval" ? [timing?.interval, timing?.lapsBehind] : [timing?.gap, timing?.lapsDown];
      return laps > 0 && value != null ? `${words} (${value.toFixed(1)} s)` : words;
    };
    const timing = lap ? gaps(found.car, lap) : null, out = shown.out.includes(found.car) && lap === shown.position[found.car].length;
    showTip(event, nameOf(found.car, circuit), [["Lap", lap || "Grid"], ["Position", ordinal(place)],
      lap && ["Gap", tipGap(timing, "gap")], lap && ["Interval", tipGap(timing, "interval")],
      compound && ["Tyres", compound.toLowerCase()], lap && fitted ? ["Fitted", `lap ${fitted}`] : null, lap && race.track[lap - 1] ? ["Track", TRACK[race.track[lap - 1]]] : null, out && ["", "Out of the race"]]);
  }
  function leave() {
    hideTip();
    over.replaceChildren();
    if (near !== null) { near = null; redraw(); }
  }
  chart.addEventListener("pointermove", move);
  chart.addEventListener("pointerdown", (event) => { if (event.pointerType !== "mouse") move(event); });
  chart.addEventListener("pointerleave", (event) => { if (event.pointerType === "mouse") leave(); });
  if (onpick) chart.addEventListener("click", (event) => { const found = find(event); if (found) onpick(found.car); });

  if (fit) host.append(chart);
  else host.append(chart, key);
  const watch = onResize(host, redraw);
  return {
    host, key,
    // Between two lines crossed nothing changes, so nothing is drawn again.
    show(moment, more = []) {
      const known = visible(race, moment), state = JSON.stringify([known.done, known.out, more]);
      now = moment;
      rows = more;
      if (host.isConnected && state !== drawn) { drawn = state; redraw(); }
    },
    mark(one) { marked = one; if (host.isConnected) redraw(); },
    close: () => { watch.disconnect(); hideTip(); },
  };
}

// Play, speed, and a slider. `steps` are the moments where the arrows stop: one per lap.
export function player({ steps, last, value, speeds, speed, label, onmove }) {
  let now = value, before = null, playing = false;
  const slider = el("input", { type: "range", min: steps[0], max: last, step: "any", value, "aria-label": "Moment of the race",
    oninput: () => move(Number(slider.value)) });
  const button = el("button", { type: "button", class: "play", onclick: () => toggle() }, icon("play"), "Play");
  const said = el("output", {}, label(now));
  const fill = () => slider.style.setProperty("--done", `${(100 * (now - steps[0])) / (last - steps[0])}%`);
  function move(next) {
    now = Math.max(steps[0], Math.min(last, next));
    slider.value = now;
    fill();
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
    button.replaceChildren(icon(on ? "pause" : "play"), on ? "Pause" : "Play");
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
    if (act && !(event.key === " " && event.target.matches("button, summary, a, input[type=checkbox]"))) { event.preventDefault(); act(); }
  }
  document.addEventListener("keydown", key);
  const host = el("div", { class: "player", role: "group", "aria-label": "Player" }, button,
    el("button", { type: "button", class: "icon", title: "Previous lap (left arrow)", "aria-label": "Previous lap", onclick: () => lap(-1) }, icon("before")),
    el("button", { type: "button", class: "icon", title: "Next lap (right arrow)", "aria-label": "Next lap", onclick: () => lap(1) }, icon("after")),
    slider, said,
    el("select", { "aria-label": "Speed", onchange: (event) => { speed = Number(event.target.value); } },
      speeds.map(([each, name]) => el("option", { value: each, selected: each === speed }, name))));
  fill();
  return { host, move, now: () => now };
}

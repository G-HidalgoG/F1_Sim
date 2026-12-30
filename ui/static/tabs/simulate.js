// Full races from the grid: how likely each position is for every driver.
import { COLORS, DEMO, choice, countUp, draw, el, field, hideTip, keep, nameOf, onResize, ordinal, percent, recall, saveButton, showTip, text, units } from "../lib.js";

const ORDERS = [["finish", "Expected finish"], ["grid", "Starting grid"]];
const gridOf = (car, circuit) => circuit.drivers.find((one) => one.car === car)?.grid ?? null;

export function ordered(cars, circuit, by) {
  if (by !== "grid") return [...cars];
  const place = (one) => gridOf(one.car, circuit) ?? Infinity;
  return [...cars].sort((a, b) => (place(a) === place(b) ? 0 : place(a) - place(b)));
}

export default async function open(context) {
  const { view, stored, options, circuit, driver, notice, car, tab } = context;
  notice(false);
  controls(context);
  const top = el("section", { class: "question" }, el("div", {}, el("h1", {}, `How ${driver} could finish in ${circuit.circuit}`), el("p", { class: "says" }, tab.says)));
  view.append(top);
  if (stored?.error) return top.append(el("p", { class: "wrong" }, stored.error));
  // A result from before the retirements were counted apart cannot be shown.
  if (!stored || stored.answer.cars[0].out === undefined) {
    return top.append(el("div", { class: "panel empty" }, el("h2", {}, stored ? "Out of date" : "Not simulated yet"),
      el("p", {}, `Press ${stored ? "Simulate again" : "Simulate"} to run ${Number(options.races).toLocaleString("en")} races in ${circuit.circuit}. It takes about ${Math.max(5, Math.round(options.races / 4000))} seconds.`)));
  }
  const { n, cars, left_out: leftOut } = stored.answer, mine = cars.find((one) => one.car === car);
  top.append(mine ? cards(mine, n) : el("div", { class: "panel empty" }, el("h2", {}, `${driver} does not take part`),
    el("p", {}, "The pace of this race is not known for this driver. Choose the pace known before it.")));
  let by = recall("simulate-order", ORDERS.map(([key]) => key));
  const { host: chart, redraw } = heatMap(cars, n, context, () => by);
  const picker = el("div", { class: "switch", role: "group", "aria-label": "Order of the table" },
    ORDERS.map(([key, label]) => el("button", { type: "button", "aria-pressed": String(key === by), onclick: () => {
      if (by === key) return;
      by = key;
      keep("simulate-order", key);
      picker.querySelectorAll("button").forEach((button, i) => button.setAttribute("aria-pressed", String(ORDERS[i][0] === key)));
      redraw();
    } }, label)));
  view.append(el("section", { class: "panel heat" },
    el("header", {}, el("div", {}, el("h2", {}, "Every driver, every position"), el("p", {}, "How often each one finishes there, in %. Choose a row to change the driver.")),
      el("div", { class: "tools" }, picker, scale(cars), saveButton(() => chart.firstElementChild, () => ({ title: `Final positions in ${circuit.circuit}, ${n.toLocaleString("en")} races`, real: false, name: `positions_${options.calibration}` })))),
    chart, el("p", { class: "note" }, "Out: the races where the car retires. Each row adds up to 100% with it, except for rounding. An empty cell is under 0.5%.",
      leftOut.length ? ` Not in these races, because their pace is not known: ${leftOut.map((one) => nameOf(one, circuit)).join(", ")}. The cars behind them on the grid start one place higher.` : "")), context.asOf());
}

function controls({ options, change, run, stored, choices, catalog }) {
  const given = { ...options };
  if (DEMO) {
    const avail = (catalog.available?.simulate || []).filter((one) => one.calibration === options.calibration);
    const unique = (key) => [...new Set(avail.map((one) => one[key]))];
    const paces = [["race", "Of this race"], ["before", "Known before it"]].filter(([key]) => unique("pace").includes(key));
    choices([["Simulation",
      field("Races", choice(unique("races").map((n) => [n, Number(n).toLocaleString("en")]), options.races, (races) => change({ races }))),
      field("Pace", choice(paces, options.pace, (pace) => change({ pace }))),
      field("Seed", choice(unique("seed").map((s) => [s, String(s)]), options.seed, (seed) => change({ seed })))]], "", () => {});
    return;
  }
  const number = (name, attributes) => el("input", { type: "number", value: options[name], oninput: (event) => { given[name] = event.target.value; }, ...attributes });
  choices([["Simulation", field("Races", number("races", { min: 100, max: 1000000, step: 100 })),
    field("Pace", choice([["race", "Of this race"], ["before", "Known before it"]], options.pace, (pace) => change({ pace }))),
    field("Seed", number("seed", { min: 0 }))]], stored?.answer ? "Simulate again" : "Simulate", () => { change(given); run(given); });
}

function cards(mine, n) {
  const share = Math.max(...mine.positions), place = mine.positions.indexOf(share) + 1;
  const card = (label, big, ...facts) => el("div", { class: "panel chance result" }, el("p", { class: "label" }, label), countUp(el("p", { class: "big" }), big), el("p", { class: "facts" }, facts));
  return el("div", { class: "answer-row" },
    card("Chance of winning", percent(mine.win), "95% interval ", el("b", {}, `${percent(mine.win_low)} to ${percent(mine.win_high)}`), el("br"), `in ${n.toLocaleString("en")} simulated races`),
    card("Most likely finish", ordinal(place), el("b", {}, percent(share)), " of the races", el("br"), mine.out > share ? "He is out more often: " : "He is out in ", el("b", {}, percent(mine.out))),
    card("Chance of points", percent(mine.in_points), "10th or better", el("br"), "He starts ", el("b", {}, ordinal(mine.grid)), " on the grid"));
}

// One scale for every cell. Its square root, so that the small ones can be told apart.
const most = (cars) => Math.max(...cars.flatMap((one) => [...one.positions, one.out]));
const strength = (share, top) => 0.06 + 0.94 * Math.sqrt(share / top);

function scale(cars) {
  const top = most(cars), steps = [0.01, 0.05, 0.1, 0.2, 0.4, 0.8].filter((share) => share < top);
  return el("div", { class: "scale", "aria-hidden": "true" }, steps.map((share) => el("span", {}, el("i", { style: `opacity:${strength(share, top).toFixed(3)}` }), percent(share).replace(".0", ""))));
}

const SUMS = [["Win", "win"], ["Podium", "podium"], ["Points", "in_points"], ["Finish", "finish"], ["Stops", "stops"]];

function heatMap(cars, n, { circuit, car, change }, order) {
  const host = el("div", { class: "chart" }), chart = draw("svg", { role: "group", "aria-label": "Chance of each final position, in %" });
  const size = cars[0].positions.length, gridX = 142, left = 168, top = 30, best = most(cars);
  const small = { fill: COLORS.quiet, "text-anchor": "middle", "font-size": 12 };
  host.append(chart);

  function redraw() {
    const width = Math.max(980, units(host.clientWidth)), sum = Math.min(72, width * 0.046), out = 52, end = width - 8 - SUMS.length * sum - 20;
    const row = units(innerHeight) < 900 ? 25 : 28;
    const cell = (end - out - 14 - left) / size, places = left + size * cell, high = top + cars.length * row;
    const cellAt = (one, share, x, wide, y, rows) => draw("g", {
      onpointermove: (event) => showTip(event, nameOf(one.car, circuit), rows),
      onpointerdown: (event) => { if (event.pointerType !== "mouse") showTip(event, nameOf(one.car, circuit), rows); },
      onpointerleave: (event) => { if (event.pointerType === "mouse") hideTip(); },
    },
      // The same ground under all of them, so that the scale is the same in the chosen row.
      [[COLORS.ground, share >= 0.005 ? 1 : 0.35], [COLORS.heat, share >= 0.005 ? strength(share, best).toFixed(3) : 0]].map(([fill, opacity]) =>
        draw("rect", { x: x + 1, y: y + 1, width: wide - 2, height: row - 2, rx: 4, fill, "fill-opacity": opacity })),
      share >= 0.005 && text(x + wide / 2, y + row / 2 + 4, (100 * share).toFixed(0), { "text-anchor": "middle", fill: strength(share, best) > 0.6 ? COLORS.ground : COLORS.ink, "font-weight": 550 }));
    const rows = ordered(cars, circuit, order()).map((one, r) => {
      const y = top + r * row, mine = one.car === car, name = nameOf(one.car, circuit), grid = gridOf(one.car, circuit), start = grid === null ? "–" : `P${grid}`, choose = () => { if (mine) return; hideTip(); change({ car: one.car }); };
      return draw("g", { class: mine ? "row mine" : "row", role: "button", tabindex: 0, "aria-pressed": String(mine),
        "aria-label": `${name}, grid ${start}: win ${percent(one.win)}, points ${percent(one.in_points)}, out ${percent(one.out)}`, onclick: choose,
        onkeydown: (event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); choose(); } } },
      draw("rect", { class: "back", x: 0, y, width, height: row, rx: 6, fill: mine ? COLORS.driver : COLORS.quiet, "fill-opacity": mine ? 0.14 : 0 }),
      mine && draw("rect", { x: 0, y: y + 4, width: 3, height: row - 8, rx: 1.5, fill: COLORS.driver }),
      text(14, y + row / 2 + 4, name, { fill: mine ? COLORS.driver : COLORS.ink, "font-weight": mine ? 750 : 450 }),
      text(gridX, y + row / 2 + 4, start, small),
      one.positions.map((share, i) => cellAt(one, share, left + i * cell, cell, y, [["Finishes", ordinal(i + 1)], ["Chance", percent(share)],
        ["Or better", percent(one.positions.slice(0, i + 1).reduce((a, b) => a + b, 0))], ["Races", Math.round(share * n).toLocaleString("en")]])),
      cellAt(one, one.out, places + 14, out, y, [["Out", percent(one.out)], ["Races", Math.round(one.out * n).toLocaleString("en")]]),
      SUMS.map(([, key], i) => text(end + 20 + (i + 0.5) * sum, y + row / 2 + 4, key === "stops" ? one.stops.toFixed(1) : percent(one[key]), { "text-anchor": "middle", fill: mine ? COLORS.driver : COLORS.ink, "font-weight": mine ? 700 : 450 })));
    });
    chart.setAttribute("viewBox", `0 0 ${width} ${high + 2}`);
    chart.replaceChildren(text(gridX, 17, "Grid", small), ...cars[0].positions.map((_, i) => text(left + (i + 0.5) * cell, 17, i + 1, small)), text(places + 14 + out / 2, 17, "Out", { ...small, fill: COLORS.ink, "font-weight": 700 }),
      ...SUMS.map(([title], i) => text(end + 20 + (i + 0.5) * sum, 17, title, small)), ...rows);
  }
  onResize(host, redraw);
  return { host, redraw };
}

// Three ways of looking at the race of the driver, on the same laps as the lap chart: the cars around him, what each
// option costs, and the text.
import { ACTIONS, COLORS, FITS, draw, el, hideTip, keep, nameOf, onResize, recall, showTip, text, units } from "../lib.js";
import { battle, lostByLap } from "../analysis.js";
import { toldUntil } from "../race_view.js";

const TABS = [["battle", "Battle"], ["advice", "Advice"], ["story", "Story"]];
const LEFT = 104, RIGHT = 112, TOP = 16, BOTTOM = 22; // the first two, as in the lap chart
const MOST_S = 20, MOST_POINTS = 2; // what is over them is drawn at the edge
const TRACKS = [null, "VSC", "Safety car"];

export default function (context) {
  const { race, moments, car, circuit, decisions, says } = context;
  const chart = draw("svg", { role: "img" }), over = draw("g", { "pointer-events": "none" });
  const plot = el("div", { class: "plot" }, chart), about = el("p", { class: "facts" }), numbers = el("div", { class: "numbers more" });
  const told = el("ol", { class: "told" }), body = el("div", { class: "analysis" }, about, plot, numbers, told);
  let tab = recall("analysis-tab", TABS.map(([name]) => name)), moment = null, points = [], at = null;
  const buttons = TABS.map(([name, title]) => el("button", { type: "button", onclick: () => { keep("analysis-tab", tab = name); redraw(); } }, title));
  const name = (one) => nameOf(one, circuit);

  function redraw() {
    if (!moment) return;
    buttons.forEach((button, i) => button.setAttribute("aria-pressed", String(TABS[i][0] === tab)));
    body.dataset.tab = tab;
    hideTip();
    over.replaceChildren();
    if (tab === "story") return story();
    const width = Math.max(480, units(plot.clientWidth)), height = Math.max(90, units(plot.clientHeight));
    at = { width, height, end: height - BOTTOM, x: (lap) => LEFT + (lap / race.laps) * (width - LEFT - RIGHT) };
    chart.setAttribute("viewBox", `0 0 ${width} ${height}`);
    chart.replaceChildren(...(tab === "battle" ? theBattle() : theAdvice()).flat(Infinity).filter(Boolean), over);
  }

  function frame(marks) {
    const quiet = { fill: COLORS.quiet, "font-size": 11 };
    const laps = Array.from({ length: Math.floor(race.laps / 10) + 1 }, (_, i) => i * 10).filter((lap) => race.laps - lap > 3).concat(race.laps);
    return [moment.shown.track.map((status, i) => status > 0 && draw("rect", { x: at.x(i), y: TOP, width: at.x(1) - at.x(0) + 0.5, height: at.end - TOP, fill: status === 2 ? COLORS["safety-car"] : COLORS.vsc, opacity: 0.2 })),
      laps.map((lap) => [draw("line", { x1: at.x(lap), x2: at.x(lap), y1: TOP, y2: at.end, stroke: COLORS.rule, "stroke-dasharray": "2 5" }), text(at.x(lap), at.height - 5, lap || "Grid", { ...quiet, "text-anchor": "middle" })]),
      marks.map(([y, words, strong]) => [draw("line", { x1: LEFT, x2: at.width - RIGHT, y1: y, y2: y, stroke: strong ? COLORS.line : COLORS.rule }), text(LEFT - 14, y + 4, words, { ...quiet, "text-anchor": "end" })])];
  }
  const stopsAt = (y) => moment.stops.map((lap) => { const compound = race.compound[car][lap - 1]; return draw("g", {},
    draw("line", { x1: at.x(lap), x2: at.x(lap), y1: TOP, y2: at.end, stroke: COLORS[compound], "stroke-dasharray": "3 3", opacity: 0.6 }),
    draw("circle", { cx: at.x(lap), cy: y, r: 8, fill: COLORS.ground, stroke: COLORS[compound], "stroke-width": 2.5 }),
    text(at.x(lap), y + 3.6, compound[0], { fill: COLORS[compound], "text-anchor": "middle", "font-size": 10, "font-weight": 800 })); });
  // A line for each run of laps with a value.
  const line = (values, y, look) => draw("path", { fill: "none", "stroke-linejoin": "round", "stroke-linecap": "round", ...look,
    d: values.map((value, i) => (value === null ? "" : `${i && values[i - 1] !== null ? "L" : "M"}${at.x(points[i].lap).toFixed(1)},${y(value).toFixed(1)}`)).join("") });

  // The driver is the line in the middle. The car ahead goes over it and the one behind under it, in seconds.
  function theBattle() {
    points = battle({ race, car, now: moment.later ? Infinity : moment.now });
    const middle = (TOP + at.end) / 2, most = Math.min(MOST_S, Math.max(5, ...points.flatMap(({ ahead, behind }) => [ahead?.gap ?? 0, behind?.gap ?? 0])));
    // By its square root, so that a car far away does not flatten a close fight.
    const y = (gap) => middle - Math.sign(gap) * Math.sqrt(Math.min(1, Math.abs(gap) / most)) * (middle - TOP - 6);
    // The car behind has not crossed the line yet when his lap ends: until then, the gap is that of the lap before.
    const last = points.at(-1), chaser = [last, points.at(-2)].find((one) => one?.behind), half = [];
    const ticks = [1, 5, 20].filter((gap) => gap <= most);
    ticks.forEach((gap, i) => half.push([y(gap), `${gap} s${i === ticks.length - 1 ? " ahead" : ""}`], [y(-gap), `${gap} s${i === ticks.length - 1 ? " behind" : ""}`]));
    about.replaceChildren(...(last ? [`Lap ${last.lap}: `, last.ahead ? [el("b", {}, `${last.ahead.gap.toFixed(1)} s`), ` behind ${name(last.ahead.car)}`] : "nobody ahead", ", ",
      chaser ? [chaser === last ? "" : `on lap ${chaser.lap} `, el("b", {}, `${chaser.behind.gap.toFixed(1)} s`), ` ahead of ${name(chaser.behind.car)}`] : "nobody behind", "."].flat() : ["Known when he ends the first lap."]));
    // A new rival is a dot: the gap from there on is with another car.
    const rivals = (side, sign) => points.map((one, i) => one[side] && one[side].car !== points[i - 1]?.[side]?.car && draw("circle", { cx: at.x(one.lap), cy: y(sign * one[side].gap), r: 3, fill: COLORS.surface, stroke: COLORS.quiet, "stroke-width": 1.5 }));
    const label = (one, side, sign) => one?.[side] && text(at.x(last.lap) + 10, sign > 0 ? Math.min(middle - 6, y(one[side].gap) + 4) : Math.max(middle + 14, y(-one[side].gap) + 4), name(one[side].car), { fill: sign > 0 ? COLORS.ink : COLORS.quiet });
    table(["Lap", "Ahead", "Gap", "Behind", "Gap"], points.map(({ lap, ahead, behind, stop }) => [`${lap}${stop ? " stop" : ""}`, ahead ? name(ahead.car) : "–", ahead ? ahead.gap.toFixed(1) : "–", behind ? name(behind.car) : "–", behind ? behind.gap.toFixed(1) : "–"]));
    return [frame([[middle, "Him", true], ...half]),
      draw("line", { x1: at.x(0), x2: at.x(last?.lap ?? 0), y1: middle, y2: middle, stroke: COLORS.driver, "stroke-width": 3 }),
      line(points.map((one) => one.ahead?.gap ?? null), (gap) => y(gap), { stroke: COLORS.ink, "stroke-width": 2 }), line(points.map((one) => one.behind?.gap ?? null), (gap) => y(-gap), { stroke: COLORS.quiet, "stroke-width": 2 }),
      rivals("ahead", 1), rivals("behind", -1), stopsAt(middle), label(last, "ahead", 1), label(chaser, "behind", -1)];
  }

  // The best option is the line at the top: the lower one goes, the more points it loses.
  function theAdvice() {
    points = lostByLap(decisions, moment.later ? Infinity : moment.now);
    const high = TOP + 18, y = (lost) => high + (Math.min(MOST_POINTS, lost) / MOST_POINTS) * (at.end - high - 8), last = points.at(-1);
    const names = (actions) => actions.map((action) => ACTIONS[action].toLowerCase()).join(" or ");
    about.replaceChildren(...(last ? [`For lap ${last.lap}: `, el("b", {}, names([last.action, ...last.close])), last.close.length ? ", too close to choose." : ". No other option is close."] : [decisions.length ? "Known with the first advice." : "It comes with the advice."]));
    const colour = (action) => (action ? COLORS[FITS[action]] : COLORS.driver), wide = at.x(1) - at.x(0);
    let low = -Infinity;
    const labels = last ? ACTIONS.map((_, action) => action).filter((action) => last.lost[action] !== null).sort((a, b) => last.lost[a] - last.lost[b])
      .map((action) => { low = Math.max(y(last.lost[action]) + 4, low + 13); return text(at.x(last.lap) + 10, low, ["Continue", "Softs", "Mediums", "Hards"][action], { fill: colour(action) }); }) : [];
    table(["Lap", "Advice", "Continue", "Softs", "Mediums", "Hards"], points.map(({ lap, action, close, lost }) => [lap, `${ACTIONS[action]}${close.length ? " ≈" : ""}`, ...lost.map((value) => (value === null ? "–" : value.toFixed(2)))]));
    return [frame([[y(0), "best", true], [y(1), "1 point"], [y(MOST_POINTS), `${MOST_POINTS} or more`]]),
      points.filter((one) => one.close.length).map((one) => [draw("rect", { x: at.x(one.lap) - wide / 2, y: TOP, width: wide, height: at.end - TOP, fill: COLORS.quiet, opacity: 0.13 }),
        text(at.x(one.lap), TOP + 11, "≈", { fill: COLORS.ink, "text-anchor": "middle", "font-size": 11 })]),
      [3, 2, 1, 0].map((action) => line(points.map((one) => one.lost[action]), y, { stroke: colour(action), "stroke-width": action ? 1.75 : 2.5 })), stopsAt(at.end - 9), labels];
  }

  function table(heads, rows) {
    numbers.replaceChildren(el("table", {}, el("thead", {}, el("tr", {}, heads.map((head) => el("th", {}, head)))), el("tbody", {}, rows.reverse().map((row) => el("tr", {}, row.map((cell) => el("td", {}, cell)))))));
  }

  function story() {
    const now = moment.later ? null : moment.now, lines = toldUntil(race, moments, car, now), kept = told.children.length;
    if (kept !== lines.length || told.dataset.now !== String(now === null)) {
      told.replaceChildren(...lines.map((each) => el("li", { class: each.kind.replace(" ", "-") }, says(each.text))).reverse());
      told.dataset.now = String(now === null);
    }
    if (!lines.length) told.replaceChildren(el("li", {}, "It starts when he ends the first lap."));
  }

  function inspect(event) {
    if (!at) return;
    const box = chart.getBoundingClientRect(), x = ((event.clientX - box.left) / box.width) * at.width;
    const lap = Math.round(((x - LEFT) / (at.width - LEFT - RIGHT)) * race.laps), one = points.find((each) => each.lap === lap);
    if (!one) { over.replaceChildren(); return hideTip(); }
    over.replaceChildren(draw("line", { x1: at.x(lap), x2: at.x(lap), y1: TOP, y2: at.end, stroke: COLORS.quiet, opacity: 0.7 }));
    const status = TRACKS[moment.shown.track[lap - 1]];
    const rows = tab === "battle" ? [["Ahead", one.ahead ? `${name(one.ahead.car)}, ${one.ahead.gap.toFixed(1)} s` : "–"], ["Behind", one.behind ? `${name(one.behind.car)}, ${one.behind.gap.toFixed(1)} s` : "–"], one.stop && ["", "Stopped"]]
      : one.lost.map((lost, action) => lost !== null && [ACTIONS[action], action === one.action ? `${lost.toFixed(2)}, advised` : `${lost.toFixed(2)}${one.close.includes(action) ? ", too close" : ""}`]);
    showTip(event, `Lap ${lap}`, [...rows, status && ["Track", status]]);
  }
  chart.addEventListener("pointermove", inspect);
  chart.addEventListener("pointerdown", (event) => { if (event.pointerType !== "mouse") inspect(event); });
  chart.addEventListener("pointerleave", (event) => { if (event.pointerType === "mouse") { over.replaceChildren(); hideTip(); } });
  const watch = onResize(plot, redraw);
  return { name: "analysis", title: "Analysis", tall: true, body, tools: el("div", { class: "switch", role: "group", "aria-label": "Analysis" }, buttons), close: () => watch.disconnect(),
    show(next) { moment = next; redraw(); } };
}

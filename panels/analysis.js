// Three ways of looking at the race of the driver, on the same laps as the lap chart: the cars around him, what each
// option costs, and the text.
import { ACTIONS, COLORS, FITS, clock, draw, el, hideTip, icon, keep, nameOf, onResize, recall, showTip, text, tyre, units } from "../lib.js";
import { RECENT, SAME, WINDOW, battle, battleAround, battleWords, lostByLap, recentLaps } from "../analysis.js";
import { toldUntil, visible } from "../race_view.js";

const TABS = [["battle", "Battle"], ["advice", "Advice"], ["story", "Story"]];
const LEFT = 104, RIGHT = 112, TOP = 16, BOTTOM = 22; // the first two, as in the lap chart
const MOST_S = 20, MOST_POINTS = 2; // what is over them is drawn at the edge
const TRACKS = [null, "VSC", "Safety car"];
const even = (slower) => Math.abs(slower) < SAME;
const word = (slower) => (even(slower) ? "same" : `${Math.abs(slower).toFixed(1)} ${slower > 0 ? "slower" : "faster"}`);

export default function (context) {
  const { race, moments, car, circuit, decisions, laps, says } = context;
  const chart = draw("svg", { role: "img" }), over = draw("g", { "pointer-events": "none" });
  const paceChart = draw("svg", { role: "img" }), paceOver = draw("g", { "pointer-events": "none" });
  const plot = el("div", { class: "plot" }, chart), pacePlot = el("div", { class: "pace-plot more" }, paceChart);
  const aroundBox = el("div", { class: "around" }), about = el("p", { class: "facts" }), numbers = el("div", { class: "numbers more" });
  const told = el("ol", { class: "told" }), body = el("div", { class: "analysis" }, about, aroundBox, pacePlot, plot, numbers, told);
  let tab = recall("analysis-tab", TABS.map(([name]) => name)), moment = null, points = [], at = null, paceData = null, paceAt = null;
  const buttons = TABS.map(([name, title]) => el("button", { type: "button", onclick: () => { keep("analysis-tab", tab = name); redraw(); } }, title));
  const name = (one) => nameOf(one, circuit);

  function redraw() {
    if (!moment) return;
    buttons.forEach((button, i) => button.setAttribute("aria-pressed", String(TABS[i][0] === tab)));
    body.dataset.tab = tab;
    hideTip();
    over.replaceChildren();
    paceOver.replaceChildren();
    if (tab === "story") return story();
    const shown = moment.later ? visible(race, null) : moment.shown;
    if (tab === "battle") drawAround(shown);
    const width = Math.max(480, units(plot.clientWidth)), height = Math.max(90, units(plot.clientHeight));
    at = { width, height, end: height - BOTTOM, x: (lap) => LEFT + (lap / race.laps) * (width - LEFT - RIGHT) };
    chart.setAttribute("viewBox", `0 0 ${width} ${height}`);
    chart.replaceChildren(...(tab === "battle" ? theBattle(shown) : theAdvice()).flat(Infinity).filter(Boolean), over);
  }

  function gapCell(one) {
    if (one.mine) return "";
    if (one.lapsDiff) return `${one.lapsDiff < 0 ? "−" : "+"}${Math.abs(one.lapsDiff)} ${Math.abs(one.lapsDiff) === 1 ? "lap" : "laps"}`;
    return one.gap === null ? "–" : `${one.gap < 0 ? "−" : "+"}${Math.abs(one.gap).toFixed(1)}`;
  }

  function paceCell(one) {
    if (!one.pace) return el("span", { class: "pace", title: "No clean lap on these tyres yet" }, "–");
    const { seconds, few, times } = one.pace;
    return el("span", { class: few ? "pace few" : "pace", title: few ? `Only ${times.length} clean ${times.length === 1 ? "lap" : "laps"} on these tyres` : `Mean of ${times.map((time) => clock(time)).join(", ")}` }, clock(seconds, 1), few && "*");
  }

  function drawAround(shown) {
    const rows = battleAround({ race, laps, shown, car });
    if (!rows.length) {
      about.textContent = shown.out.includes(car) ? "He is out of the race." : "Known when he ends the first lap.";
      aroundBox.replaceChildren();
      paceData = null;
      paceChart.replaceChildren();
      return;
    }
    about.textContent = battleWords(rows, circuit);
    const item = (one) => {
      const { place, last, slower, mine, compound, age, lapped } = one, isNear = slower !== null && !even(slower);
      return el("li", { class: mine ? "mine" : null }, el("span", {}, place),
        el("span", { class: "name" }, name(one.car), lapped > 0 && el("span", { class: "lapped", title: `${lapped} ${lapped === 1 ? "lap" : "laps"} down` }, `+${lapped}L`)),
        el("span", { class: "gap" }, gapCell(one)),
        el("span", { class: last?.clean ? "last" : "last dim", title: last && !last.clean ? "Not a clean lap: a stop, an out lap, or not under green" : null }, last ? clock(last.seconds, 1) : "–"),
        paceCell(one),
        el("span", { class: isNear ? (slower > 0 ? "speed slower" : "speed faster") : "speed" }, mine ? "" : slower === null ? "–" : [isNear && icon(slower > 0 ? "slower" : "faster"), word(slower)]),
        tyre(compound), el("span", { class: "age" }, age ?? ""));
    };
    const few = rows.some((one) => one.pace?.few);
    aroundBox.replaceChildren(
      el("ol", { class: "battle-list" }, el("li", { class: "heads" }, ["", "", "Gap", "Last", "Pace", "To him", "Tyre", "Age"].map((head) => el("span", {}, head))), rows.map(item)),
      few && el("p", { class: "facts note-few" }, `* Fewer than ${RECENT} clean laps on these tyres.`));
    drawPaceChart(rows, shown);
  }

  // Enlarged Battle: clean lap times of the five cars over the last 15 laps, with gaps where a lap is not clean.
  function drawPaceChart(rows, shown) {
    paceData = recentLaps({ laps, shown, cars: rows.map((one) => one.car), count: WINDOW });
    const width = Math.max(480, units(pacePlot.clientWidth)), height = Math.max(150, units(pacePlot.clientHeight));
    const left = 64, right = 112, top = 24, bottom = 22, end = height - bottom;
    const all = paceData.series.flatMap((one) => one.values).filter((value) => value !== null);
    paceChart.setAttribute("viewBox", `0 0 ${width} ${height}`);
    if (!all.length || !paceData.laps.length) {
      paceAt = null;
      paceChart.replaceChildren(text(width / 2, height / 2, `No clean laps in the last ${WINDOW} laps.`, { fill: COLORS.quiet, "text-anchor": "middle" }));
      return;
    }
    const low = Math.min(...all), high = Math.max(...all), pad = Math.max(0.4, (high - low) * 0.12);
    const min = low - pad, max = high + pad, count = paceData.laps.length;
    const x = (i) => left + (count > 1 ? (i / (count - 1)) * (width - left - right) : (width - left - right) / 2);
    const y = (seconds) => end - ((seconds - min) / (max - min)) * (end - top);
    paceAt = { width, height, left, right, top, end, x, y };
    const quiet = { fill: COLORS.quiet, "font-size": 11 };
    const ticks = [min + (max - min) * 0.15, (min + max) / 2, max - (max - min) * 0.15];
    const grid = [
      text(left, 13, `Clean lap times, last ${WINDOW} laps`, { fill: COLORS.quiet, "font-size": 11, "font-weight": 600 }),
      ticks.map((value) => [draw("line", { x1: left, x2: width - right, y1: y(value), y2: y(value), stroke: COLORS.rule }),
        text(left - 8, y(value) + 4, clock(value, 1), { ...quiet, "text-anchor": "end" })]),
      paceData.laps.map((lap, i) => (count <= 8 || i === 0 || i === count - 1 || lap % 2 === 0) && [
        draw("line", { x1: x(i), x2: x(i), y1: top, y2: end, stroke: COLORS.rule, "stroke-dasharray": "2 5" }),
        text(x(i), height - 5, lap, { ...quiet, "text-anchor": "middle" })]),
    ];
    const own = rows.findIndex((one) => one.mine);
    const styleOf = (i) => {
      if (i === own) return { stroke: COLORS.driver, "stroke-width": 3 };
      const ahead = i < own, far = Math.abs(i - own) > 1;
      return { stroke: ahead ? COLORS.ink : COLORS.quiet, "stroke-width": far ? 1.5 : 2, ...(far && { "stroke-dasharray": "5 3", opacity: 0.75 }) };
    };
    const order = rows.map((_, i) => i).sort((a, b) => (a === own) - (b === own));
    const lines = order.map((idx) => {
      const { values } = paceData.series[idx], look = styleOf(idx);
      const d = values.map((value, i) => (value === null ? "" : `${i && values[i - 1] !== null ? "L" : "M"}${x(i).toFixed(1)},${y(value).toFixed(1)}`)).join("");
      return draw("g", {}, d && draw("path", { d, fill: "none", "stroke-linejoin": "round", "stroke-linecap": "round", ...look }),
        values.map((value, i) => value !== null && draw("circle", { cx: x(i), cy: y(value), r: idx === own ? 3 : 2.2, fill: look.stroke, opacity: look.opacity ?? 1 })));
    });
    let lastY = -Infinity;
    const labels = paceData.series.map(({ car: one, values }, idx) => {
      const last = values.findLast((value) => value !== null);
      return last === undefined ? null : { car: one, idx, y: y(last), colour: styleOf(idx).stroke };
    }).filter(Boolean).sort((a, b) => a.y - b.y).map((item) => {
      lastY = Math.max(item.y + 4, lastY + 13);
      return text(width - right + 10, lastY, name(item.car), { fill: item.colour, "font-weight": item.idx === own ? 750 : 450 });
    });
    paceChart.replaceChildren(...grid.flat(Infinity).filter(Boolean), ...lines, ...labels, paceOver);
  }

  function frame(marks, shown) {
    const quiet = { fill: COLORS.quiet, "font-size": 11 };
    const lapsList = Array.from({ length: Math.floor(race.laps / 10) + 1 }, (_, i) => i * 10).filter((lap) => race.laps - lap > 3).concat(race.laps);
    return [shown.track.map((status, i) => status > 0 && draw("rect", { x: at.x(i), y: TOP, width: at.x(1) - at.x(0) + 0.5, height: at.end - TOP, fill: status === 2 ? COLORS["safety-car"] : COLORS.vsc, opacity: 0.2 })),
      lapsList.map((lap) => [draw("line", { x1: at.x(lap), x2: at.x(lap), y1: TOP, y2: at.end, stroke: COLORS.rule, "stroke-dasharray": "2 5" }), text(at.x(lap), at.height - 5, lap || "Grid", { ...quiet, "text-anchor": "middle" })]),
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
  function theBattle(shown) {
    points = battle({ race, car, now: moment.later ? Infinity : moment.now });
    const middle = (TOP + at.end) / 2, most = Math.min(MOST_S, Math.max(5, ...points.flatMap(({ ahead, behind }) => [ahead?.gap ?? 0, behind?.gap ?? 0])));
    // By its square root, so that a car far away does not flatten a close fight.
    const y = (gap) => middle - Math.sign(gap) * Math.sqrt(Math.min(1, Math.abs(gap) / most)) * (middle - TOP - 6);
    const last = points.at(-1), chaser = [last, points.at(-2)].find((one) => one?.behind), half = [];
    const ticks = [1, 5, 20].filter((gap) => gap <= most);
    ticks.forEach((gap, i) => half.push([y(gap), `${gap} s${i === ticks.length - 1 ? " ahead" : ""}`], [y(-gap), `${gap} s${i === ticks.length - 1 ? " behind" : ""}`]));
    // A new rival is a dot: the gap from there on is with another car.
    const rivals = (side, sign) => points.map((one, i) => one[side] && one[side].car !== points[i - 1]?.[side]?.car && draw("circle", { cx: at.x(one.lap), cy: y(sign * one[side].gap), r: 3, fill: COLORS.surface, stroke: COLORS.quiet, "stroke-width": 1.5 }));
    const label = (one, side, sign) => one?.[side] && text(at.x(last.lap) + 10, sign > 0 ? Math.min(middle - 6, y(one[side].gap) + 4) : Math.max(middle + 14, y(-one[side].gap) + 4), name(one[side].car), { fill: sign > 0 ? COLORS.ink : COLORS.quiet });
    table(["Lap", "Ahead", "Gap", "Behind", "Gap"], points.map(({ lap, ahead, behind, stop }) => [`${lap}${stop ? " stop" : ""}`, ahead ? name(ahead.car) : "–", ahead ? ahead.gap.toFixed(1) : "–", behind ? name(behind.car) : "–", behind ? behind.gap.toFixed(1) : "–"]));
    return [frame([[middle, "Him", true], ...half], shown),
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
    return [frame([[y(0), "best", true], [y(1), "1 point"], [y(MOST_POINTS), `${MOST_POINTS} or more`]], moment.shown),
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
  function inspectPace(event) {
    if (!paceAt || !paceData?.laps.length) return;
    const box = paceChart.getBoundingClientRect(), x = ((event.clientX - box.left) / box.width) * paceAt.width;
    const span = paceAt.width - paceAt.left - paceAt.right, count = paceData.laps.length;
    const idx = count > 1 ? Math.round(((x - paceAt.left) / span) * (count - 1)) : 0;
    if (idx < 0 || idx >= count) { paceOver.replaceChildren(); return hideTip(); }
    const lap = paceData.laps[idx];
    paceOver.replaceChildren(draw("line", { x1: paceAt.x(idx), x2: paceAt.x(idx), y1: paceAt.top, y2: paceAt.end, stroke: COLORS.quiet, opacity: 0.7 }));
    showTip(event, `Lap ${lap}`, paceData.series.map(({ car: one, values }) => [name(one), values[idx] === null ? "–" : clock(values[idx])]));
  }
  chart.addEventListener("pointermove", inspect);
  chart.addEventListener("pointerdown", (event) => { if (event.pointerType !== "mouse") inspect(event); });
  chart.addEventListener("pointerleave", (event) => { if (event.pointerType === "mouse") { over.replaceChildren(); hideTip(); } });
  paceChart.addEventListener("pointermove", inspectPace);
  paceChart.addEventListener("pointerdown", (event) => { if (event.pointerType !== "mouse") inspectPace(event); });
  paceChart.addEventListener("pointerleave", (event) => { if (event.pointerType === "mouse") { paceOver.replaceChildren(); hideTip(); } });
  const watch = onResize(body, redraw);
  return { name: "analysis", title: "Analysis", tall: true, body, tools: el("div", { class: "switch", role: "group", "aria-label": "Analysis" }, buttons), close: () => watch.disconnect(),
    show(next) { moment = next; redraw(); } };
}

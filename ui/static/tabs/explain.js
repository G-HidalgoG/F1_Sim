// What has to happen for a driver to reach a target: the answer, the events, and five races to look at.
import { COLORS, DEMO, TARGETS, ask, choice, countUp, draw, el, field, hideTip, onResize, ordinal, percent, saveButton, showTip, still, text, units } from "../lib.js";
import { gapsAt } from "../moment.js";
import { player, raceView, toldUntil, visible } from "../race_view.js";
import { standings } from "../standings.js";

const FEW = 8;
const REACH = { win: "win", podium: "finish on the podium", points: "finish in the points" };
const GOAL = { win: "winning", podium: "a podium", points: "scoring points" };

export default async function open(context) {
  const { view, stored, options, driver, circuit, notice, tab } = context;
  notice(false);
  controls(context);
  const reach = REACH[options.target] || `finish ${ordinal(Number(options.target))} or better`;
  const question = el("section", { class: "question" },
    el("div", {}, el("h1", {}, `What has to happen for ${driver} to ${reach} in ${circuit.circuit}`), el("p", { class: "says" }, tab.says)));
  view.append(question);
  if (stored?.error) return question.append(el("p", { class: "wrong" }, stored.error));
  if (!stored) {
    const wait = Math.max(5, Math.round(options.races / 4000));
    return question.append(el("div", { class: "panel empty" }, el("h2", {}, "Not calculated yet"),
      el("p", {}, `Press Calculate to simulate ${Number(options.races).toLocaleString("en")} races of ${driver} in ${circuit.circuit}. It takes about ${wait} seconds.`)));
  }
  const { answer } = stored, judged = answer.events.some((event) => event.enough);
  question.append(theAnswer(answer, context), warnings(answer, context));
  if (answer.reached) {
    view.append(judged ? events(answer, context) : el("p", { class: "note" }, "Too few races reach the target to compare any event."), stories(answer, context));
  }
  view.append(context.asOf());
}

function controls({ options, change, run, stored, choices, catalog }) {
  const given = { ...options };
  if (DEMO) {
    const avail = (catalog.available?.explain || []).filter((one) => one.calibration === options.calibration && Number(one.car) === Number(options.car));
    const unique = (key) => [...new Set(avail.map((one) => one[key]))];
    const targetKeys = new Set(unique("target").map(String));
    const targets = TARGETS.filter(([key]) => targetKeys.has(String(key)));
    const paces = [["race", "Of this race"], ["before", "Known before it"]].filter(([key]) => unique("pace").includes(key));
    choices([
      ["Question", field("Target", choice(targets, options.target, (target) => change({ target, story: null })))],
      ["Simulation", field("Races", choice(unique("races").map((n) => [n, Number(n).toLocaleString("en")]), options.races, (races) => change({ races, story: null }))),
        field("Pace", choice(paces, options.pace, (pace) => change({ pace, story: null }))),
        field("Seed", choice(unique("seed").map((s) => [s, String(s)]), options.seed, (seed) => change({ seed, story: null })))],
    ], "", () => {});
    return;
  }
  const number = (name, attributes) => el("input", { type: "number", value: options[name], oninput: (event) => { given[name] = event.target.value; }, ...attributes });
  choices([
    ["Question", field("Target", choice(TARGETS, options.target, (target) => change({ target, story: null })))],
    ["Simulation", field("Races", number("races", { min: 100, max: 1000000, step: 100 })),
      field("Pace", choice([["race", "Of this race"], ["before", "Known before it"]], options.pace, (pace) => change({ pace, story: null }))),
      field("Seed", number("seed", { min: 0 }))],
  ], stored?.answer ? "Calculate again" : "Calculate", () => { change({ ...given, story: null }); run(given); });
}

// The numbers are those of the sentences of the answer. If a sentence has another form, it is shown whole.
function theAnswer({ sentences, reached, n }, { says, driver, options }) {
  const [first, second = ""] = sentences;
  const found = first.match(/ in (\S+%) of the simulated races \((\S+%) to (\S+%)\), from (\S+) on the grid/);
  const stands = [...second.matchAll(/in (luck|decisions), (.+?) \((\S+%) of those races, against (\S+%) of all\)/g)];
  const chance = found && el("div", { class: "panel chance" },
    el("p", { class: "label" }, `${driver}, ${TARGETS.find(([key]) => String(key) === String(options.target))[1]}`),
    countUp(el("p", { class: "big" }), found[1]),
    el("p", { class: "facts" }, "95% interval ", el("b", {}, `${found[2]} to ${found[3]}`), el("br"),
      el("b", {}, reached.toLocaleString("en")), ` of ${n.toLocaleString("en")} races, from `, el("b", {}, found[4]), " on the grid"));
  const cards = stands.map(([, kind, event, share, all]) => el("div", { class: "panel stands" },
    el("p", { class: "label" }, `${kind === "luck" ? "Luck" : "Decision"} that goes with ${GOAL[options.target] || `finishing ${ordinal(Number(options.target))} or better`}`), el("h3", {}, says(event)),
    el("div", {}, el("p", { class: "number" }, share), el("p", { class: "against" }, "of the races that reach it, against ", el("b", {}, all), " of all"))));
  return el("div", { class: "answer-row" }, chance, cards.length ? cards
    : el("div", { class: "panel words" }, (found ? [second] : sentences).map((words) => el("p", {}, says(words)))));
}

function warnings({ races_needed: needed, reached, finished_reached: ran, left_out: leftOut }, { says }) {
  const told = [];
  if (needed && !reached) told.push(`At least ${needed.least.toLocaleString("en")} races are needed for 1,000 of them to reach the target, and maybe many more.`);
  else if (needed) told.push(`Only ${reached.toLocaleString("en")} races reach the target, so small differences are not seen. At least 1,000 need about ${needed.value.toLocaleString("en")} races.`);
  // The simulator puts the cars that retire in the last positions, and the target counts them.
  if (ran < reached) told.push(`In ${(reached - ran).toLocaleString("en")} of the ${reached.toLocaleString("en")} races that reach the target he retires: the simulator puts the cars that are out in the last positions.`);
  if (leftOut.length) told.push(`Not in these races, because their pace is not known: ${leftOut.map((car) => says(`car ${car}`)).join(", ")}. The cars behind them on the grid start one place higher.`);
  return told.length ? el("p", { class: "note" }, told.join(" ")) : null;
}

function events({ events: all }, { says, driver, circuit, options }) {
  const host = el("section", { class: "events" }), pair = el("div", { class: "pair" });
  let whole = false;
  const kinds = [["Luck", false, "What the team does not control"], ["Decisions", true, "What the team chooses"]].map(([title, decision, about]) => [title, about,
    all.filter((event) => event.decision === decision && event.enough).sort((a, b) => b.importance - a.importance)]);
  const more = el("button", { type: "button", onclick: () => { whole = !whole; show(); } });
  function show() {
    more.textContent = whole ? "Show only the largest" : "Show every event";
    pair.replaceChildren(...kinds.map(([title, about, some]) => {
      const chart = eventChart(whole ? some : some.slice(0, FEW), says, title);
      const saved = () => ({ title: `${title}: ${driver}, ${circuit.circuit}, target ${options.target}`, real: false, name: `${title.toLowerCase()}_${options.calibration}_${options.car}` });
      return el("div", { class: "panel" }, el("header", {}, el("div", {}, el("h3", {}, title), el("p", {}, about)), saveButton(() => chart.firstElementChild, saved)), chart);
    }));
  }
  show();
  host.append(el("div", { class: "section-title" }, el("h2", {}, "What changes in those races"),
    el("p", {}, "How often each event happens when the target is reached, against in general. The largest differences go first.")), pair,
  el("footer", {}, el("details", {}, el("summary", {}, "This shows what goes together with the result, not what causes it.", el("u", {}, "How to read it")),
    el("p", {}, "The pace of each car is not known exactly, so every race draws it: the fastest third are the races where a car was drawn faster than usual. The cars react to the safety cars, so a stop on a certain lap may only be the trace of one. Decisions are compared among the races where the car finishes. Greyed out: not clearly different from chance.")), more));
  return host;
}

// One row per event: from how often it happens in general to how often with the target.
function eventChart(some, says, title) {
  const host = el("div", { class: "chart" }), chart = draw("svg", { role: "img", "aria-label": `${title}: events by importance` });
  host.append(chart);
  function redraw() {
    const width = Math.max(420, units(host.clientWidth)), left = 284, right = 136, row = 34, top = 38, x = (share) => left + share * (width - left - right);
    const end = top + some.length * row, small = { fill: COLORS.quiet, "font-size": 11 };
    const rows = some.map((event, i) => {
      const y = top + (i + 0.5) * row, name = says(event.event).replace(" in the ", ", ");
      const ink = event.clear ? COLORS.ink : COLORS.line, quiet = event.clear ? COLORS.quiet : COLORS.line, colour = event.clear ? COLORS.driver : COLORS.line;
      const tip = (moved) => showTip(moved, name, [["Target reached", percent(event.with_target)], ["In general", percent(event.in_general)], ["Ratio", event.ratio.toFixed(2)],
        ["95% interval", `${event.low.toFixed(2)} to ${event.high.toFixed(2)}`], ["Races with both", event.races.toLocaleString("en")], event.clear ? null : ["", "Not clearly different"]]);
      return draw("g", { class: "event", onpointermove: tip, onpointerdown: (event) => { if (event.pointerType !== "mouse") tip(event); },
        onpointerleave: (event) => { if (event.pointerType === "mouse") hideTip(); } },
        draw("rect", { x: 0, y: y - row / 2, width, height: row, rx: 6, fill: "transparent" }),
        text(8, y + 4, name, { fill: ink }),
        draw("line", { x1: x(event.in_general), x2: x(event.with_target), y1: y, y2: y, stroke: colour, "stroke-width": 4, "stroke-linecap": "round", opacity: 0.45 }),
        draw("circle", { cx: x(event.in_general), cy: y, r: 4, fill: COLORS.surface, stroke: quiet, "stroke-width": 2 }),
        event.clear && draw("circle", { cx: x(event.with_target), cy: y, r: 11, fill: colour, opacity: 0.18 }),
        draw("circle", { cx: x(event.with_target), cy: y, r: 6, fill: colour }),
        text(width - 58, y + 4, percent(event.with_target), { "text-anchor": "end", fill: ink, "font-weight": 700 }),
        text(width - 8, y + 4, percent(event.in_general), { "text-anchor": "end", fill: quiet }));
    });
    const axis = [0, 0.25, 0.5, 0.75, 1].map((share) => draw("g", {},
      draw("line", { x1: x(share), x2: x(share), y1: top - 6, y2: end, stroke: COLORS.rule, "stroke-dasharray": "2 5" }),
      share % 0.5 === 0 && text(x(share), top - 14, percent(share), { ...small, "text-anchor": "middle" })));
    const heads = [draw("circle", { cx: width - 104, cy: top - 17.5, r: 4, fill: COLORS.driver }), text(width - 58, top - 14, "target", { ...small, "text-anchor": "end" }),
      text(width - 8, top - 14, "general", { ...small, "text-anchor": "end" })];
    chart.setAttribute("viewBox", `0 0 ${width} ${end}`);
    chart.replaceChildren(...axis, ...heads, ...rows);
  }
  onResize(host, redraw);
  return host;
}

// "typical, number 1: 3rd after lap 1, as in 16%; ..." is a tag and one line for each reason.
function reason(why, says) {
  const [, kind, rest] = why.match(/^(typical, number \d+): (.*)$/) || [];
  if (!kind) return [el("span", { class: "tag" }, why.startsWith("at random") ? "At random" : "Race"), el("span", { class: "why" }, says(why.replace(/^at random, /, "")))];
  const lines = rest.replace(/ of the races that reach the target$/, "").split("; ").map((part) => part.match(/^(.*), as in (\S+%)$/) || [null, part, ""]);
  return [el("span", { class: "tag" }, kind.replace(", number", "")), el("span", { class: "why" }, lines.map(([, event, share]) => el("span", {}, says(event), el("b", {}, share))))];
}

function stories({ races }, context) {
  const host = el("section", { class: "stories" }), place = el("div", { class: "panel story" });
  const buttons = races.map((one) => {
    const [tag, why] = reason(one.why, context.says);
    return el("button", { type: "button", onclick: () => { context.note({ story: one.scenario }); show(one, true); } },
      el("span", { class: "top-line" }, el("strong", {}, one.scenario.toLocaleString("en")), tag), why);
  });
  let current = null;
  function show(one, move) {
    current?.close();
    buttons.forEach((button, i) => button.setAttribute("aria-pressed", races[i] === one));
    current = story(one, context, place);
    context.view.classList.toggle("has-story", "story" in context.extra);
    // The charts take their size first; then the race is brought into view.
    if (move) requestAnimationFrame(() => requestAnimationFrame(() => place.scrollIntoView({ behavior: still() ? "auto" : "smooth" })));
  }
  host.append(el("div", { class: "section-title" }, el("h2", {}, `${races.length === 1 ? "One" : races.length} of those races, lap by lap`),
    el("p", {}, "Three typical ones, chosen by a fixed rule, and two at random. The percentages say in how many of the races that reach the target the same happens.")),
  el("div", { class: "cards" }, buttons), place);
  // The first one is open from the start; one asked for in the address is also brought into view.
  const asked = races.find((one) => String(one.scenario) === context.extra.story);
  requestAnimationFrame(() => show(asked || races[0], Boolean(asked)));
  return host;
}

function story(one, { car, circuit, driver, says, options }, place) {
  const { race, moments } = one, told = el("ol", { class: "told" });
  let crossed = null, marked = null, now = race.laps, closed = false;
  const gaps = (other, lap, out) => gapsAt(crossed, other, lap, out);
  const pick = (other) => { marked = other === marked ? null : other; view.mark(marked); order(); };
  const view = raceView({ race, moments, car, circuit, real: false, file: `story_${one.scenario}`, room: 196, gaps, onpick: pick,
    title: () => `${driver}, simulated race ${one.scenario} in ${circuit.circuit}` });
  const table = standings({ race, car, circuit, gaps, onpick: pick });
  const all = () => (now >= race.laps ? null : now);
  const order = () => table.show(visible(race, all()), marked);
  let lap = null;
  const move = (moment) => {
    now = moment;
    if (Math.floor(now) === lap) return;
    lap = Math.floor(now);
    view.show(all());
    order();
    told.replaceChildren(...toldUntil(race, moments, car, all()).map((each) => el("li", { class: each.kind.replace(" ", "-") }, says(each.text))));
    if (all()) told.scrollTop = told.scrollHeight;
  };
  const play = player({ steps: Array.from({ length: race.laps }, (_, i) => i + 1), last: race.laps, value: race.laps, onmove: move,
    speed: 2, speeds: [[1, "1 lap per second"], [2, "2 laps per second"], [6, "6 laps per second"]], label: (moment) => `Lap ${Math.floor(moment)} of ${race.laps}` });
  const aside = el("div", { class: "aside" });
  const turn = (telling) => { aside.classList.toggle("telling", telling); parts.forEach((button, i) => button.setAttribute("aria-pressed", Boolean(i) === telling)); };
  const parts = [["Standings", false], ["Story", true]].map(([name, telling]) => el("button", { type: "button", onclick: () => turn(telling) }, name));
  aside.append(el("div", { class: "switch" }, parts), el("div", { class: "fill" }, table.host, told));
  turn(false);
  place.replaceChildren(el("div", { class: "story-bar" }, el("h2", {}, `Race ${one.scenario.toLocaleString("en")}`), play.host), el("div", { class: "beside" }, aside, view.host));
  move(race.laps);
  table.host.classList.add("waiting");
  // The gaps come apart, because the stored result does not hold them. Another race than this one is not used.
  ask("gaps", { calibration: options.calibration, pace: options.pace, seed: options.seed, scenario: one.scenario }).then((found) => {
    if (closed || !found || JSON.stringify(found.position) !== JSON.stringify(race.position)) return;
    crossed = found.crossed;
    order();
  }).catch(() => {}).finally(() => table.host.classList.remove("waiting")); // without them, the standings have no gap
  return { close: () => { closed = true; view.close(); } };
}

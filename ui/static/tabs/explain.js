// What has to happen for a driver to reach a target: the answer, the events, and five races to look at.
import { COLORS, TARGETS, choice, draw, el, percent, saveButton, text } from "../lib.js";
import { player, raceView, toldUntil } from "../race_view.js";

const FEW = 8;

export default async function open(context) {
  const { view, stored, options, driver, circuit, notice } = context;
  notice(false);
  view.append(controls(context));
  if (stored?.error) return view.append(el("p", { class: "wrong" }, stored.error));
  if (!stored) {
    const wait = Math.max(5, Math.round(options.races / 4000));
    return view.append(el("p", { class: "answer" }, `This question has not been calculated for ${driver} in ${circuit.circuit}. It takes about ${wait} seconds.`));
  }
  const { answer } = stored, judged = answer.events.some((event) => event.enough);
  view.append(el("section", { class: "answer" }, answer.sentences.map((words) => el("p", {}, context.says(words)))), warnings(answer, context));
  if (answer.reached) {
    view.append(judged ? events(answer, context) : el("p", { class: "quiet" }, "Too few races reach the target to compare any event."), stories(answer, context));
  }
  view.append(context.asOf());
}

function controls({ options, change, run, stored }) {
  const given = { ...options };
  const set = (name) => (value) => { given[name] = value; };
  const number = (name, attributes) => el("input", { type: "number", value: options[name], oninput: (event) => set(name)(event.target.value), ...attributes });
  return el("form", { class: "controls", onsubmit: (event) => { event.preventDefault(); change({ ...given, story: null }); run(given); } },
    el("label", {}, "Target ", choice(TARGETS, options.target, (target) => change({ target, story: null }))),
    el("label", {}, "Races ", number("races", { min: 100, max: 1000000, step: 100 })),
    el("label", {}, "Pace ", choice([["race", "of this race"], ["before", "known before it"]], options.pace, (pace) => change({ pace, story: null }))),
    el("label", {}, "Seed ", number("seed", { min: 0 })),
    el("button", { class: "main" }, stored?.answer ? "Calculate again" : "Calculate"));
}

function warnings({ races_needed: needed, reached, left_out: leftOut }, { says }) {
  const told = [];
  if (needed) told.push(`Only ${reached.toLocaleString("en")} races reach the target, so small differences are not seen. At least 1,000 need about ${(needed.value || needed.least).toLocaleString("en")} races.`);
  if (leftOut.length) told.push(`Not in these races, because their pace is not known: ${leftOut.map((car) => says(`car ${car}`)).join(", ")}.`);
  return el("p", { class: "warning" }, told.join(" "));
}

function events({ events: all }, { says, driver, circuit, options }) {
  const host = el("section", { class: "events" });
  let whole = false;
  const kinds = [["Luck", false], ["Decisions", true]].map(([title, decision]) => [title,
    all.filter((event) => event.decision === decision && event.enough).sort((a, b) => b.importance - a.importance)]);
  function show() {
    const charts = kinds.map(([title, some]) => {
      const chart = eventChart(whole ? some : some.slice(0, FEW), says);
      const about = () => ({ title: `${title}: ${driver}, ${circuit.circuit}, target ${options.target}`, real: false, name: `${title.toLowerCase()}_${options.calibration}_${options.car}` });
      return el("div", {}, el("h2", {}, title, saveButton(() => chart, about)), chart);
    });
    host.replaceChildren(
      el("p", { class: "legend" }, el("span", { class: "dot", style: `background:${COLORS.driver}` }), "how often it happens when the target is reached ",
        el("span", { class: "dot", style: `background:${COLORS.quiet}` }), "in general. Greyed out: not clearly different from chance. The largest differences go first."),
      el("div", { class: "pair" }, charts),
      el("button", { onclick: () => { whole = !whole; show(); } }, whole ? "Show only the largest" : "Show every event"),
      el("p", { class: "quiet" }, "The pace of each car is not known exactly, so every race draws it: the fastest third are the races where a car was drawn faster than usual. This shows what goes together with the result, not what causes it. The cars react to the safety cars, so a stop on a certain lap may only be the trace of one. Decisions are compared among the races where the car finishes."));
  }
  show();
  return host;
}

// One row per event: from how often it happens in general to how often with the target.
function eventChart(some, says) {
  const width = 640, left = 292, right = 118, row = 27, x = (share) => left + share * (width - left - right);
  const rows = some.map((event, i) => {
    const y = 34 + i * row, colour = event.clear ? COLORS.driver : COLORS.line, quiet = event.clear ? COLORS.quiet : COLORS.line;
    return draw("g", {}, draw("title", {}, `Ratio ${event.ratio.toFixed(2)}, 95% interval from ${event.low.toFixed(2)} to ${event.high.toFixed(2)}. ${event.races} races with both.`),
      draw("rect", { x: 0, y: y - row / 2, width, height: row, fill: "transparent" }),
      text(left - 14, y + 4.5, says(event.event).replace(" in the ", ", ").replace(" third of its pace", " third of pace"), { "text-anchor": "end", fill: event.clear ? COLORS.ink : COLORS.line }),
      draw("line", { x1: x(event.in_general), x2: x(event.with_target), y1: y, y2: y, stroke: colour, "stroke-width": 3 }),
      draw("circle", { cx: x(event.in_general), cy: y, r: 4.5, fill: quiet }),
      draw("circle", { cx: x(event.with_target), cy: y, r: 6, fill: colour }),
      text(width, y + 4.5, `${percent(event.with_target)} against ${percent(event.in_general)}`, { "text-anchor": "end", "font-size": 12, fill: event.clear ? COLORS.ink : COLORS.line }));
  });
  const axis = [0, 0.5, 1].map((share) => draw("g", {}, draw("line", { x1: x(share), x2: x(share), y1: 18, y2: 24 + some.length * row, stroke: COLORS.rule }),
    text(x(share), 11, percent(share), { "text-anchor": "middle", fill: COLORS.quiet, "font-size": 11 })));
  return draw("svg", { viewBox: `0 0 ${width} ${28 + some.length * row}`, role: "img", "aria-label": "Events by importance" }, axis, rows);
}

function stories({ races }, context) {
  const host = el("section", { class: "stories" }), place = el("div", { class: "story" });
  const buttons = races.map((one) => el("button", { onclick: () => { context.note({ story: one.scenario }); show(one, true); } },
    el("strong", {}, `Race ${one.scenario.toLocaleString("en")}`), ` ${context.says(one.why)}`));
  let current = null;
  function show(one, move) {
    current?.close();
    buttons.forEach((button, i) => button.setAttribute("aria-pressed", races[i] === one));
    current = story(one, context, place);
    context.view.classList.toggle("has-story", "story" in context.extra);
    if (move) place.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }
  host.append(el("h2", {}, `${races.length === 1 ? "One" : races.length} of those races`), el("p", { class: "quiet" }, "Three typical ones, chosen by a fixed rule, and two at random. Choose one to see it lap by lap."), el("div", { class: "list" }, buttons), place);
  // The first one is open from the start; one asked for in the address is also brought into view.
  const asked = races.find((one) => String(one.scenario) === context.extra.story);
  requestAnimationFrame(() => show(asked || races[0], Boolean(asked)));
  return host;
}

function story(one, { car, circuit, driver, says }, place) {
  const { race, moments } = one, told = el("ol", { class: "told" });
  const view = raceView({ race, moments, car, circuit, real: false, file: `story_${one.scenario}`,
    title: () => `${driver}, simulated race ${one.scenario} in ${circuit.circuit}` });
  const move = (now) => {
    const all = now >= race.laps ? null : now;
    view.show(all);
    told.replaceChildren(...toldUntil(race, moments, car, all).map((moment) => el("li", { class: moment.kind.replace(" ", "-") }, says(moment.text))));
    if (all) told.lastElementChild?.scrollIntoView({ block: "nearest" });
  };
  const play = player({ steps: Array.from({ length: race.laps }, (_, i) => i + 1), last: race.laps, value: race.laps, onmove: move,
    speed: 2, speeds: [[1, "1 lap per second"], [2, "2 laps per second"], [6, "6 laps per second"]], label: (now) => `Lap ${Math.floor(now)} of ${race.laps}` });
  place.replaceChildren(el("h2", {}, `Simulated race ${one.scenario.toLocaleString("en")}: ${driver} in ${circuit.circuit}`), play.host, el("div", { class: "beside" }, view.host, told));
  move(race.laps);
  return view;
}

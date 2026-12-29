// A real race, lap by lap: the race view, the map, and what the engine advised the driver. Nothing from
// after the moment that is shown, unless the switch says so.
import { ACTIONS, COLORS, FITS, TARGETS, ask, choice, draw, el, nameOf, ordinal, percent, positionOf, signed } from "../lib.js";
import { lapsDone, player, raceView, toldUntil, visible } from "../race_view.js";
import { trackMap } from "../track_map.js";

const TRACKS = ["", "under a VSC", "behind a safety car"];

export default async function open(context) {
  const { view, stored, options, circuit, car, driver, notice, says, extra, note, run, tab } = context;
  notice(true);
  view.append(el("p", { class: "says" }, tab.says));
  const { race, moments } = await ask("race", { calibration: options.calibration, car });
  const map = await ask("map", { calibration: options.calibration });
  const decisions = stored?.answer?.decisions || [];
  const starts = [0, ...race.crossed[car].slice(0, -1)];
  const last = Math.max(...Object.values(race.crossed).map((seconds) => seconds.at(-1)));
  let target = extra.target || "podium", all = false;

  const said = el("section", { class: "answer", "aria-live": "off" }), decision = el("section", { class: "decision" });
  const told = el("ol", { class: "told short" });
  const chart = raceView({ race, moments, car, circuit, real: true, title: () => `${driver}, race of ${circuit.circuit}`, file: `race_${options.calibration}_${car}` });
  const plan = map && trackMap(map, car, circuit);
  const lapOf = (now) => Math.max(1, starts.findLastIndex((second) => second <= now + 1e-6) + 1);

  let written = null;
  function show(now) {
    plan?.show(now);
    const moment = all ? null : now;
    // The decision for a lap is taken before it starts. What the team did is known when it starts.
    const one = decisions.findLast((each) => each.at <= now + 1e-6);
    const past = decisions.filter((each) => all || each.at <= now + 1e-6);
    chart.show(moment, decisions.length ? [{ label: "Advised stop", items: past.filter((each) => each.advice.action).map((each) => ({
      lap: each.lap, compound: FITS[each.advice.action], hollow: each.agree === "NO",
      title: `Lap ${each.lap}: ${ACTIONS[each.advice.action].toLowerCase()}${each.agree === "NO" ? ", but not with easy traffic" : ""}` })) }] : []);
    const out = visible(race, now).out.includes(car);
    const known = one && (all || starts[one.lap - 1] <= now + 1e-6);
    const key = JSON.stringify([visible(race, moment).done, visible(race, moment).out, out, one?.lap, known, target]);
    if (key === written) return;
    written = key;
    said.replaceChildren(...sentence(one, out, now, race, known, context));
    decision.replaceChildren(...(one && !out ? details(one, known, target, context) : []));
    told.replaceChildren(...toldUntil(race, moments, car, moment).slice(-60).reverse().map((each) => el("li", { class: each.kind.replace(" ", "-") }, says(each.text))));
  }
  const first = Number(extra.lap) || Math.round(circuit.laps / 3);
  const play = player({ steps: starts, last, value: starts[Math.min(first, starts.length) - 1], onmove: (now) => { show(now); remember(lapOf(now)); },
    speed: 60, speeds: [[1, "Real speed"], [10, "10 times faster"], [30, "30 times faster"], [60, "60 times faster"], [200, "200 times faster"]],
    label: (now) => `Lap ${Math.min(lapOf(now), circuit.laps)} of ${circuit.laps}` });
  let noted = first;
  const remember = (lap) => { if (lap !== noted) { noted = lap; note({ lap }); } };
  const spoil = el("label", { class: "spoil" }, el("input", { type: "checkbox", onchange: (event) => { all = event.target.checked; view.classList.toggle("spoiled", all); show(play.now()); } }), " Show what comes later");
  const goal = el("label", { class: "goal" }, "Chance of ", choice(TARGETS, target, (value) => { target = value; note({ target }); show(play.now()); }));

  if (stored?.error) view.append(el("p", { class: "wrong" }, stored.error));
  play.host.append(spoil);
  view.append(said, play.host, el("div", { class: "beside pit" }, chart.host,
    el("div", { class: "side" }, plan ? plan.host : el("p", { class: "quiet" }, "The map needs the positions of the cars from OpenF1, about 2 minutes only once per race. ",
      el("button", { onclick: () => run({ calibration: options.calibration }, "map") }, "Download them")),
    decisions.length ? el("div", {}, goal, decision) : el("p", {}, el("button", { class: "main", onclick: () => run() }, `Calculate the advice for ${driver}`), " It takes about a second per lap."),
    told)), decisions.length ? context.asOf() : "");
  show(play.now());
}

function sentence(one, out, now, race, known, { car, driver, says }) {
  if (out) return [el("p", {}, `${driver} is out of the race.`)];
  const lap = lapsDone(race, car, now) + 1;
  if (!one) return [el("p", {}, `Lap ${Math.min(lap, race.laps)}. ${driver} started ${ordinal(race.grid[car])}.`)];
  const { advice, easy, agree } = one, gain = `${signed(advice.gain)} ± ${advice.error.toFixed(2)} points over “${ACTIONS[advice.second]?.toLowerCase()}”`;
  const holds = { yes: "It is the same with easy traffic.", tyre: `With easy traffic it also stops, but it would ${ACTIONS[easy.action].toLowerCase()}.`,
    NO: `It does not hold with easy traffic: then, ${ACTIONS[easy.action].toLowerCase()}.` }[agree];
  const small = advice.small ? " Too small to count." : "";
  return [el("p", {}, `Decision for lap ${one.lap}, ${driver} ${ordinal(one.position)}: `, el("strong", {}, ACTIONS[advice.action].toLowerCase()), advice.second === null ? "." : `, ${gain}.`, small, " ", holds),
    el("p", { class: "then" }, `If it stopped, it would come out ${ordinal(one.out.position)}. `, known ? `The team ${teamDid(one)}.` : "What the team did is not known yet.")];
}

const teamDid = (one) => (one.team ? ACTIONS[one.team].toLowerCase().replace("pit", "pitted") : "continued");

function details(one, known, target, { circuit, driver }) {
  const best = one.advice.action, place = Math.min(positionOf(target), circuit.drivers.length);
  const near = (other) => (other === null ? null : nameOf(other, circuit));
  const { ahead, behind } = one.out;
  const between = [ahead && `behind ${near(ahead)}`, behind && `ahead of ${near(behind)}`].filter(Boolean).join(" and ");
  const top = Math.max(...one.advice.values.filter((value) => value !== null));
  const gap = (seconds, words) => (seconds === null ? null : `${seconds.toFixed(1)} s ${words}`);
  const facts = [
    ["Now", [`${one.compound.toLowerCase()} tyres, ${one.age} laps old`, TRACKS[one.track], gap(one.ahead_s, "to the car ahead"), gap(one.behind_s, "to the one behind")].filter(Boolean).join(", ")],
    ["If it stopped now", `${ordinal(one.out.position)}${between ? `, ${between}` : ""}`],
    ["The team", known ? el("strong", {}, teamDid(one)) : "not known yet"],
    one.doubtful.length ? ["Doubtful data", one.doubtful.map(near).join(", ")] : null,
    one.advice.enough ? null : ["Note", "M2 asked for more races than it may use, so its guarantee does not hold here."],
  ].filter(Boolean);
  return [
    el("table", {}, el("tr", {}, el("th", {}, "Action"), el("th", {}, TARGETS.find(([key]) => String(key) === String(target))[1]), el("th", {}, "Points lost")),
      Object.entries(one.chances).map(([action, shares]) => el("tr", { class: Number(action) === best ? "best" : null },
        el("td", {}, FITS[action] ? el("span", { class: "dot", style: `background:${COLORS[FITS[action]]}` }) : el("span", { class: "dot none" }), ` ${ACTIONS[action]}`),
        el("td", {}, `${(100 * shares[place - 1]).toFixed(1)}%`),
        el("td", {}, one.advice.values[action] === top ? "best" : (top - one.advice.values[action]).toFixed(2))))),
    el("p", { class: "quiet" }, "On average, in up to 4,000 simulated ends of the race after each action. Easy traffic is the same with cars that follow and overtake more easily: the simulator is known to exaggerate how much a car gets stuck. Under the chart, a hollow dot is an advised stop that does not hold with it."),
    el("dl", {}, facts.map(([name, value]) => [el("dt", {}, name), el("dd", {}, value)])),
  ];
}

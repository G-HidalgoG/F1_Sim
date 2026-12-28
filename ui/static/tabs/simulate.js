// Full races from the grid: how likely each position is for every driver.
import { COLORS, choice, draw, el, nameOf, ordinal, percent, saveButton, text } from "../lib.js";

export default async function open(context) {
  const { view, stored, options, circuit, driver, notice, car } = context;
  notice(false);
  view.append(controls(context));
  if (stored?.error) return view.append(el("p", { class: "wrong" }, stored.error));
  if (!stored) {
    return view.append(el("p", { class: "answer" }, `These races have not been simulated for ${circuit.circuit}. It takes about ${Math.max(5, Math.round(options.races / 5000))} seconds.`));
  }
  const { n, cars, left_out: leftOut } = stored.answer;
  const mine = cars.find((one) => one.car === car);
  view.append(el("section", { class: "answer" }, answer(mine, cars, n, context)));
  if (leftOut.length) view.append(el("p", { class: "warning" }, `Not in these races, because their pace is not known: ${leftOut.map((one) => nameOf(one, circuit)).join(", ")}.`));
  const map = heatMap(cars, context);
  view.append(el("div", { class: "heat" }, map), el("p", { class: "legend" }, "Each row adds up to 100%. The lighter, the more likely; an empty cell is under 0.5%. The last places are mostly the cars that retire. Click a driver to choose it.",
    saveButton(() => map, () => ({ title: `Final positions in ${circuit.circuit}, ${n.toLocaleString("en")} races`, real: false, name: `positions_${options.calibration}` }))), context.asOf());
}

function controls({ options, change, run, stored }) {
  const given = { ...options };
  const number = (name, attributes) => el("input", { type: "number", value: options[name], oninput: (event) => { given[name] = event.target.value; }, ...attributes });
  return el("form", { class: "controls", onsubmit: (event) => { event.preventDefault(); change(given); run(given); } },
    el("label", {}, "Races ", number("races", { min: 100, max: 1000000, step: 100 })),
    el("label", {}, "Pace ", choice([["race", "of this race"], ["before", "known before it"]], options.pace, (pace) => change({ pace }))),
    el("label", {}, "Seed ", number("seed", { min: 0 })),
    el("button", { class: "main" }, stored?.answer ? "Simulate again" : "Simulate"));
}

function answer(mine, cars, n, { driver, circuit }) {
  const best = cars.reduce((one, other) => (other.win > one.win ? other : one));
  const first = `In ${n.toLocaleString("en")} simulated races, ${nameOf(best.car, circuit)} wins most often (${percent(best.win)}).`;
  if (!mine) return [el("p", {}, first), el("p", {}, `${driver} does not take part: the pace of this race is not known. Choose the pace known before it.`)];
  const place = mine.positions.indexOf(Math.max(...mine.positions)) + 1;
  return [el("p", {}, first), el("p", {}, `${driver} starts ${ordinal(mine.grid)} and finishes ${mine.position.toFixed(1)} on average, most often ${ordinal(place)} (${percent(mine.positions[place - 1])}): a win in ${percent(mine.win)}, the podium in ${percent(mine.podium)}, and points in ${percent(mine.in_points)} of them.`)];
}

function heatMap(cars, { circuit, car, change }) {
  const size = cars.length, left = 118, cell = 42, row = 25, top = 28, extra = [["Win", "win"], ["Podium", "podium"], ["Points", "in_points"], ["Finish", "finish"]];
  const right = left + size * cell + 18, width = right + extra.length * 62 + 62;
  const most = Math.max(...cars.flatMap((one) => one.positions));
  const strength = (share) => Math.sqrt(share / most); // so that small ones can be seen
  const head = { fill: COLORS.quiet, "text-anchor": "middle", "font-size": 12 };
  const heads = [cars.map((_, i) => text(left + (i + 0.5) * cell, 16, i + 1, head)),
    extra.map(([title], i) => text(right + (i + 0.5) * 62, 16, title, head)), text(right + 4.5 * 62, 16, "Stops", head)];
  const rows = cars.map((one, r) => {
    const y = top + r * row, chosen = one.car === car, colour = chosen ? COLORS.driver : COLORS.HARD;
    return draw("g", { class: "row", onclick: () => change({ car: one.car }) }, draw("rect", { x: 0, y, width, height: row, fill: "transparent" }),
      text(left - 12, y + 17, nameOf(one.car, circuit), { "text-anchor": "end", fill: chosen ? COLORS.driver : COLORS.ink, "font-weight": chosen ? 800 : 400 }),
      one.positions.map((share, i) => share >= 0.005 && draw("g", {}, draw("title", {}, `${nameOf(one.car, circuit)}, ${ordinal(i + 1)}: ${percent(share)}`),
        draw("rect", { x: left + i * cell + 1, y: y + 1, width: cell - 2, height: row - 2, fill: colour, "fill-opacity": (0.05 + 0.85 * strength(share)).toFixed(3) }),
        text(left + (i + 0.5) * cell, y + 17, (100 * share).toFixed(0), { "text-anchor": "middle", "font-size": 12, fill: strength(share) > 0.55 ? COLORS.ground : COLORS.ink }))),
      extra.map(([, name], i) => text(right + (i + 0.5) * 62, y + 17, percent(one[name]), { "text-anchor": "middle", fill: chosen ? COLORS.driver : COLORS.ink })),
      text(right + 4.5 * 62, y + 17, one.stops.toFixed(1), { "text-anchor": "middle", fill: chosen ? COLORS.driver : COLORS.ink }));
  });
  return draw("svg", { viewBox: `0 0 ${width} ${top + size * row + 4}`, role: "img", "aria-label": "Probability of each final position, in %" }, heads, rows);
}

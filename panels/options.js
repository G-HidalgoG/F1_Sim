// What can be done on the next lap: the chance of a target with each action, and the points lost.
import { ACTIONS, FITS, TARGETS, choice, el, icon, positionOf, tyre } from "../lib.js";

export default function ({ circuit, target, setTarget, decisions }) {
  const body = el("div", { class: "choices" });
  const goal = el("label", { class: "goal" }, "Chance of", choice(TARGETS, target(), setTarget));
  return { name: "options", title: "Options", body,
    show({ one, finished }) {
      if (!one || finished) return body.replaceChildren(el("p", { class: "facts" }, decisions.length ? "There is nothing to decide now." : "They come with the advice."));
      body.replaceChildren(el("div", { class: "heads" }, goal, el("span", {}, "Points lost")),
        el("ol", {}, rows(one, Math.min(positionOf(target()), circuit.drivers.length))), el("p", { class: "close" }, closest(one)),
        el("table", { class: "more numbers" }, el("thead", {}, el("tr", {}, ["Chance of", "Win", "Podium", "Points", "Finishing"].map((head) => el("th", {}, head)))),
          el("tbody", {}, Object.entries(one.chances).map(([action, shares]) => el("tr", {}, el("td", {}, ACTIONS[action]), [1, 3, 10, shares.length].map((place) => el("td", {}, `${(100 * shares[Math.min(place, shares.length) - 1]).toFixed(1)}%`)))))),
        el("p", { class: "facts about more" }, "Averages of the simulated ends of the race after each action, up to 4,000. The points are those of the championship, plus 0.1 for each place."));
    } };
}

function rows({ advice, chances }, place) {
  const top = Math.max(...advice.values.filter((value) => value !== null));
  return Object.entries(chances).map(([key, shares]) => {
    const action = Number(key), share = shares[Math.min(place, shares.length) - 1], lost = top - advice.values[action];
    return el("li", { class: [action === advice.action && "best", advice.close.includes(action) && "near"].filter(Boolean).join(" ") || null },
      action ? tyre(FITS[action]) : el("span", { class: "stay" }, icon("after")), el("span", { class: "name" }, ACTIONS[action]),
      el("span", { class: "share" }, `${(100 * share).toFixed(1)}%`), el("span", { class: "lost" }, action === advice.action && !lost ? "best" : lost.toFixed(2)),
      el("span", { class: "bar" }, el("i", { style: `width:${(100 * share).toFixed(1)}%` })));
  });
}

function closest({ advice }) {
  const names = [advice.action, ...advice.close].map((action) => ACTIONS[action].toLowerCase());
  if (names.length === 1) return "No other option is close.";
  return [el("b", {}, "Too close to choose: "), `${names.slice(0, -1).join(", ")} or ${names.at(-1)}.`,
    advice.gain < 0 ? " The advice only leaves its first plan for a clear gain." : null];
}

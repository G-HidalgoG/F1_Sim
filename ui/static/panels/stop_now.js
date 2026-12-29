// Where the driver would come out, and between which cars.
import { el, nameOf } from "../lib.js";

export default function ({ car, circuit, driver, decisions }) {
  const body = el("div", { class: "comes-out" });
  const lap = el("span", { class: "facts" });
  const row = (place, name, mine) => el("li", { class: mine ? "mine" : null }, el("span", {}, place), el("span", { class: "name" }, name));
  return { name: "stop_now", title: "If it stops now", body, tools: lap,
    show({ one, finished, stopped, out: gone }) {
      lap.textContent = one && !finished && !stopped ? `at the start of lap ${one.lap}` : "";
      if (!one || finished) return body.replaceChildren(el("p", { class: "facts" }, gone || finished ? "The race is over for him." : decisions.length ? "Known with the first advice." : "It comes with the advice."));
      if (stopped) return body.replaceChildren(el("p", { class: "facts" }, "He has just stopped. The next answer comes during this lap."));
      const { position, ahead, behind } = one.out;
      body.replaceChildren(el("ol", {}, ahead ? row(position - 1, nameOf(ahead, circuit)) : null, row(position, driver, true), behind ? row(position + 1, nameOf(behind, circuit)) : null),
        el("p", { class: "facts more" }, `With the usual time lost in the pits and if nobody else stops.`));
    } };
}

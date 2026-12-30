// The tyres that the driver is on, and the ones he has used.
import { clock, el, tyre } from "../lib.js";
import { stints } from "../analysis.js";

export default function ({ laps, car }) {
  const body = el("div", { class: "fitted" });
  return { name: "tyres", title: "Tyres", body,
    show({ tyre: now, stops, shown }) {
      const { compound, age } = now, known = compound !== "UNKNOWN";
      const used = stints({ laps, shown, car, stops, tyre: now });
      body.replaceChildren(el("div", { class: "present" }, tyre(compound), el("div", {}, el("p", { class: "verdict" }, known ? compound[0] + compound.slice(1).toLowerCase() : "Not known"),
        el("p", { class: "facts" }, age === null ? "Age not known" : age === 0 ? "New" : `${age} ${age === 1 ? "lap" : "laps"} old`)),
      el("p", { class: "facts count" }, el("b", {}, stops.length), stops.length === 1 ? " stop" : " stops")),
      el("ol", { class: "stints" }, used.map((one) => el("li", {}, tyre(one.compound), el("span", {}, one.to >= one.from ? `Laps ${one.from} to ${one.to}` : `From lap ${one.from}`),
        el("span", { class: "mean", title: `Mean of ${one.clean} clean laps` }, one.mean ? clock(one.mean, 1) : "–"), el("span", { class: "more facts" }, `mean of ${one.clean} clean laps`),
          el("span", { class: "more every" }, one.all.map(({ lap, seconds, clean }) => el("span", { class: clean ? null : "dim", title: clean ? null : "Not a clean lap" }, el("i", {}, lap), seconds === null ? "–" : clock(seconds))))))));
    } };
}

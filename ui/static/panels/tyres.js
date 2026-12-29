// The tyres that the driver is on.
import { el, tyre } from "../lib.js";

export default function () {
  const body = el("div", { class: "fitted" });
  return { name: "tyres", title: "Tyres", body,
    show({ tyre: { compound, age }, stops }) {
      const known = compound !== "UNKNOWN";
      body.replaceChildren(tyre(compound), el("div", {}, el("p", { class: "verdict" }, known ? compound[0] + compound.slice(1).toLowerCase() : "Not known"),
        el("p", { class: "facts" }, age === null ? "Age not known" : age === 0 ? "New" : `${age} ${age === 1 ? "lap" : "laps"} old`)),
      el("div", {}, el("p", { class: "number" }, stops.length), el("p", { class: "facts" }, stops.length === 1 ? "stop" : "stops", stops.length ? `, on ${stops.length === 1 ? "lap" : "laps"} ${stops.join(", ")}` : "")));
    } };
}

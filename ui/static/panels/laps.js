// The lap chart, with the stops that were advised.
import { ACTIONS, FITS, el } from "../lib.js";
import { gapAt } from "../moment.js";
import { raceView } from "../race_view.js";

export default function ({ race, moments, car, circuit, driver, options, decisions, pick, toggleLater }) {
  const gapOf = (one, lap) => { const gap = gapAt(race, one, lap); return gap ? `+${gap.toFixed(1)}` : "Leader"; };
  const view = raceView({ race, moments, car, circuit, real: true, fit: true, gapOf, onpick: pick,
    title: () => `${driver}, race of ${circuit.circuit}`, file: `race_${options.calibration}_${car}` });
  const later = el("label", { class: "spoil", title: "The whole chart, and what the team did" },
    el("input", { type: "checkbox", onchange: (event) => { view.host.classList.toggle("spoiled", event.target.checked); toggleLater(event.target.checked); } }), "Show what comes later");
  const advised = (one) => ({ lap: one.lap, compound: FITS[one.advice.action], hollow: one.agree === "NO",
    title: `Lap ${one.lap}: ${ACTIONS[one.advice.action].toLowerCase()}${one.agree === "NO" ? ", but not if passing is easier" : ""}` });
  let marked = null;
  return { name: "laps", title: "Lap chart", tall: true, body: view.host, tools: [view.key, later], close: view.close,
    show(moment) {
      const past = decisions.filter((one) => moment.later || one.at <= moment.now + 1e-6);
      view.show(moment.later ? null : moment.now, decisions.length ? [{ label: "Advised", items: past.filter((one) => one.advice.action).map(advised), none: "no stop so far" }] : []);
      if (moment.marked !== marked) view.mark(marked = moment.marked);
    } };
}

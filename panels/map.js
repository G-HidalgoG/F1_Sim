// The cars on the circuit.
import { DEMO, el } from "../lib.js";
import { trackMap } from "../track_map.js";

export default function ({ map, car, circuit, options, run }) {
  const plan = map && trackMap(map, car, circuit);
  const body = plan ? plan.host : el("div", { class: "map none" }, el("p", {}, "The positions of the cars are not stored for this race. They come from OpenF1, once, in about 2 minutes."),
    DEMO ? null : el("button", { type: "button", onclick: () => run({ calibration: options.calibration }, "map") }, "Download them"));
  return { name: "map", title: "Map", tall: true, moves: Boolean(plan), body, show: ({ now, marked }) => plan?.show(now, marked) };
}

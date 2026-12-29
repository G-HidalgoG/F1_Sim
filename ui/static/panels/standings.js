// The order of the race, at the last line that each car crossed.
import { gapAt } from "../moment.js";
import { standings } from "../standings.js";

export default function ({ race, car, circuit, pick }) {
  const gapOf = (one, lap) => { const gap = lap ? gapAt(race, one, lap) : 0; return gap ? `+${gap.toFixed(1)}` : null; };
  const table = standings({ race, car, circuit, gapOf, onpick: pick, ages: true, follow: true });
  return { name: "standings", title: "Standings", tall: true, body: table.host,
    show: ({ shown, marked, tyre }) => table.show(shown, marked, { [car]: tyre }) };
}

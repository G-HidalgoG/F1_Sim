// The order of the race, at the last line that each car crossed.
import { gapsAt } from "../moment.js";
import { standings } from "../standings.js";

export default function ({ race, car, circuit, pick }) {
  const gaps = (one, lap, out) => gapsAt(race.crossed, one, lap, out);
  const table = standings({ race, car, circuit, gaps, onpick: pick, ages: true, follow: true });
  return { name: "standings", title: "Standings", tall: true, body: table.host,
    show: ({ shown, marked, tyre }) => table.show(shown, marked, { [car]: tyre }) };
}

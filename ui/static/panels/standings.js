// The order of the race, at the last line that each car crossed. Enlarged, also how fast each car is going.
import { clock, ordinal } from "../lib.js";
import { gapsAt } from "../moment.js";
import { lastLap, paceOf } from "../analysis.js";
import { standings } from "../standings.js";

export default function ({ race, car, circuit, pick, laps }) {
  const gaps = (one, lap, out) => gapsAt(race.crossed, one, lap, out);
  const time = (found) => (found ? clock(found.seconds) : "–");
  const more = [["Last lap", (one, shown) => time(lastLap({ laps, shown, car: one }))], ["Recent pace", (one, shown) => { const pace = paceOf({ laps, shown, car: one }); return `${time(pace)}${pace?.few ? "*" : ""}`; }],
    ["Stops", (one, shown) => shown.stops[one].length], ["Started", (one) => (race.grid[one] ? ordinal(race.grid[one]) : "–")]];
  const table = standings({ race, car, circuit, gaps, onpick: pick, ages: true, follow: true, more });
  return { name: "standings", title: "Standings", tall: true, body: table.host,
    show: ({ shown, marked, tyre }) => table.show(shown, marked, { [car]: tyre }) };
}

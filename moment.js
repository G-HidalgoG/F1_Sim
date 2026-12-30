// What a pit wall knows at a moment of a real race, as plain values: the panels only draw what is here.
import { visible } from "./race_view.js";

// In which second each lap of a car starts. The race starts at 0.
export const startsOf = (race, car) => [0, ...race.crossed[car].slice(0, -1)];
export const lapAt = (starts, now) => Math.max(1, starts.findLastIndex((second) => second <= now + 1e-6) + 1);

// The safety car or VSC that is out, or 0.
export const trackAt = (race, now) =>
  race.neutral.findLast((one) => one.from <= now && (one.to === null || now < one.to))?.status ?? 0;

// Seconds behind the first car that ended that lap, which did it before.
export function gapAt(race, car, lap) {
  const first = Math.min(...Object.values(race.crossed).map((seconds) => seconds[lap - 1] ?? Infinity));
  return race.crossed[car][lap - 1] - first;
}

// Gap to the first car and interval to the car ahead (excluding `out`) at the end of `lap`,
// without reading any time later than this car's crossing.
export function gapsAt(crossed, car, lap, out = []) {
  const mine = crossed?.[car]?.[lap - 1];
  if (!lap || mine == null) return null;
  const gone = new Set(out.map(Number)), self = Number(car);
  let first = null, firstAt = Infinity, ahead = null, aheadAt = -Infinity;
  for (const [other, times] of Object.entries(crossed)) {
    const at = times?.[lap - 1];
    if (at == null || at > mine) continue;
    if (at < firstAt) { firstAt = at; first = other; }
    const id = Number(other);
    if (id !== self && !gone.has(id) && at < mine && at > aheadAt) { aheadAt = at; ahead = id; }
  }
  const more = (times) => Math.max(0, times.filter((second) => second != null && second <= mine).length - lap);
  return {
    gap: mine - firstAt,
    interval: ahead === null ? null : mine - aheadAt,
    lapsDown: more(crossed[first]),
    lapsBehind: ahead === null ? null : more(crossed[ahead]),
    ahead,
  };
}

export function gapWords(found, by) {
  if (!found) return "–";
  const value = by === "interval" ? found.interval : found.gap;
  const laps = by === "interval" ? found.lapsBehind : found.lapsDown;
  if (value == null) return "–";
  if (value === 0) return by === "interval" ? "–" : "Leader";
  if (laps > 0) return `+${laps} ${laps === 1 ? "lap" : "laps"}`;
  return `+${value.toFixed(1)}`;
}

// The laps that a set had before a lap, from those at its end. It can be a used one.
const laps = (after) => (after === null ? null : after - 1);

// `later` is the switch that shows what comes later: it only adds what the team did.
export function momentAt({ race, decisions, car, starts }, now, later = false) {
  const shown = visible(race, now), done = shown.done[car], out = shown.out.includes(car);
  // The advice for a lap is taken before it starts. What the team did is known when it starts.
  const one = decisions.findLast((each) => each.at <= now + 1e-6) || null;
  const started = Boolean(one) && starts[one.lap - 1] <= now + 1e-6;
  const fitted = !out && race.stops[car].includes(done + 1) && starts[done] <= now + 1e-6;
  return {
    now, shown, out,
    lap: lapAt(starts, now),
    finished: !(car in race.retired) && done === race.position[car].length,
    place: done ? shown.position[car][done - 1] : race.grid[car],
    track: trackAt(race, now),
    one: out ? null : one,
    stopped: fitted && one?.lap === done + 1, // and the next advice has not come
    known: started || (Boolean(one) && later),
    // A stop is seen when the lap starts, before that lap ends. On the grid, the tyres can be seen.
    tyre: fitted ? { compound: race.compound[car][done], age: laps(race.age[car][done]) } : done
      ? { compound: shown.compound[car][done - 1], age: shown.age[car][done - 1] } : { compound: race.compound[car][0], age: laps(race.age[car][0]) },
    stops: shown.stops[car].concat(fitted ? [done + 1] : []),
  };
}

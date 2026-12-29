// What is worked out from the stored laps to compare the cars, as plain values. `laps` has the time of each lap and whether
// it was a clean one: under green, without a stop at its start or its end. Nothing from after the moment asked is used.
import { nameOf, ordinal } from "./lib.js";
import { gapsAt } from "./moment.js";

export const RECENT = 3;
export const SAME = 0.05; // seconds per lap that are shown as 0.0
export const WINDOW = 15; // recent laps in the enlarged battle chart

// The mean of the last clean laps on the tyres that the car has now. With fewer than RECENT, `few` is true.
export function paceOf({ laps, shown, car }) {
  const done = shown.done[car], from = shown.stops[car].at(-1) || 1, times = [];
  for (let lap = done; lap >= from && times.length < RECENT; lap--) if (laps[car]?.clean[lap - 1]) times.unshift(laps[car].time[lap - 1]);
  return times.length ? { seconds: times.reduce((sum, time) => sum + time, 0) / times.length, times, few: times.length < RECENT } : null;
}
export function lastLap({ laps, shown, car }) {
  const done = shown.done[car], seconds = laps[car]?.time[done - 1] ?? null;
  return seconds === null ? null : { seconds, clean: laps[car].clean[done - 1] };
}

// The cars that the driver would meet, from the exit worked out by the server, with how fast each one is going.
// `slower` are the seconds per lap that it loses to the driver, negative if it is faster.
export function meeting({ exit, laps, shown, car }) {
  const mine = paceOf({ laps, shown, car });
  return exit.map((one) => {
    const pace = paceOf({ laps, shown, car: one.car }), lap = shown.done[one.car];
    return { ...one, mine: one.car === car, last: lastLap({ laps, shown, car: one.car }), pace,
      slower: one.car === car || !pace || !mine ? null : pace.seconds - mine.seconds,
      compound: shown.compound[one.car][lap - 1] || "UNKNOWN", age: shown.age[one.car][lap - 1] ?? null };
  });
}

// The two cars ahead, him, and the two behind on track now, excluding retired cars, using `meeting` for pace and last lap.
export function battleAround({ race, laps, shown, car }) {
  if (shown.out.includes(car) || !shown.done[car]) return [];
  const running = shown.order.filter((one) => !shown.out.includes(one)), mine = running.indexOf(car);
  if (mine < 0) return [];
  const near = running.slice(Math.max(0, mine - 2), Math.min(running.length, mine + 3));
  const crossedBy = (one, at) => race.crossed[one].filter((second) => second != null && second <= at).length;
  const rows = near.map((other) => {
    const place = running.indexOf(other) + 1, done = shown.done[other];
    const lapped = done ? (gapsAt(race.crossed, other, done, shown.out)?.lapsDown ?? 0) : 0;
    if (other === car) return { car: other, place, gap: 0, lapsDiff: 0, lapped };
    const common = Math.min(shown.done[car], done);
    if (common < 1) return { car: other, place, gap: null, lapsDiff: 0, lapped };
    const myAt = race.crossed[car][common - 1], otherAt = race.crossed[other][common - 1];
    const ahead = place < mine + 1;
    const lapsDiff = ahead ? -Math.max(0, crossedBy(other, myAt) - common) : Math.max(0, crossedBy(car, otherAt) - common);
    const diff = otherAt - myAt, swapped = (ahead && diff > 0) || (!ahead && diff < 0);
    return { car: other, place, gap: swapped ? null : diff, lapsDiff, lapped };
  });
  return meeting({ exit: rows, laps, shown, car });
}

// One sentence for the battle table, comparing with the nearest car ahead (or behind if 1st).
export function battleWords(rows, circuit) {
  const own = rows.findIndex((one) => one.mine);
  if (own < 0) return "";
  const place = ordinal(rows[own].place), other = rows[own - 1] || rows[own + 1];
  if (!other) return `${place}, alone.`;
  const ahead = own > 0 && other === rows[own - 1];
  const dist = other.lapsDiff ? `${Math.abs(other.lapsDiff)} ${Math.abs(other.lapsDiff) === 1 ? "lap" : "laps"}`
    : other.gap !== null ? `${Math.abs(other.gap).toFixed(1)} s` : null;
  if (!dist) return `${place}.`;
  const where = `${place}, ${dist} ${ahead ? "behind" : "ahead of"} ${nameOf(other.car, circuit)}`;
  if (other.slower === null) return `${where}.`;
  if (Math.abs(other.slower) < SAME) return `${where}, same pace.`;
  return `${where} and ${Math.abs(other.slower).toFixed(1)} s per lap ${other.slower > 0 ? "faster" : "slower"}.`;
}

// Clean lap times of `cars` in the last `count` completed laps; non-clean or not yet completed laps are null.
export function recentLaps({ laps, shown, cars, count = WINDOW }) {
  const to = shown.leader;
  if (!to || !cars.length) return { from: 1, to: 0, laps: [], series: [] };
  const from = Math.max(1, to - count + 1);
  const list = Array.from({ length: to - from + 1 }, (_, i) => from + i);
  const series = cars.map((car) => ({
    car,
    values: list.map((lap) => (lap <= (shown.done[car] || 0) && laps[car]?.clean[lap - 1] ? laps[car].time[lap - 1] : null)),
  }));
  return { from, to, laps: list, series };
}

// For each lap that the driver has ended, the cars just ahead and just behind on that line. The one behind crosses it later,
// so it is only known once it has.
export function battle({ race, car, now }) {
  const own = race.crossed[car].filter((second) => second <= now);
  return own.map((mine, i) => {
    const front = gapsAt(race.crossed, car, i + 1);
    let behind = null;
    for (const [other, seconds] of Object.entries(race.crossed)) {
      const gap = seconds[i] - mine;
      if (gap > 0 && seconds[i] <= now && (!behind || gap < behind.gap)) behind = { car: Number(other), gap };
    }
    return { lap: i + 1, ahead: front.ahead === null ? null : { car: front.ahead, gap: front.interval }, behind, stop: race.stops[car].includes(i + 1) };
  });
}

// The points that each action loses to the best one, on each lap with an advice already taken.
export function lostByLap(decisions, now) {
  return decisions.filter((one) => one.at <= now + 1e-6).map(({ lap, advice }) => {
    const top = Math.max(...advice.values.filter((value) => value !== null));
    return { lap, action: advice.action, close: advice.close, lost: advice.values.map((value) => (value === null ? null : top - value)) };
  });
}

// The sets of tyres that the driver has used, with the mean of the clean laps on each one.
export function stints({ laps, shown, car, stops, tyre }) {
  const starts = [1, ...stops], done = shown.done[car];
  return starts.map((from, i) => {
    const to = i + 1 < starts.length ? starts[i + 1] - 1 : done, times = [];
    for (let lap = from; lap <= to; lap++) if (laps[car]?.clean[lap - 1]) times.push(laps[car].time[lap - 1]);
    const all = Array.from({ length: Math.max(0, to - from + 1) }, (_, k) => ({ lap: from + k, seconds: laps[car]?.time[from + k - 1] ?? null, clean: laps[car]?.clean[from + k - 1] ?? false }));
    return { from, to, all, compound: i + 1 < starts.length ? shown.compound[car][from - 1] : tyre.compound, clean: times.length,
      mean: times.length ? times.reduce((sum, time) => sum + time, 0) / times.length : null };
  });
}

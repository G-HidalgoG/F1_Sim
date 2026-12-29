// What is worked out from the stored laps to compare the cars, as plain values. `laps` has the time of each lap and whether
// it was a clean one: under green, without a stop at its start or its end. Nothing from after the moment asked is used.
import { gapsAt } from "./moment.js";

export const RECENT = 3;
export const SAME = 0.05; // seconds per lap that are shown as 0.0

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

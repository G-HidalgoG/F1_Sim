// Where the driver would come out if he stopped now, between which cars, and how fast each of them is going.
import { clock, el, icon, nameOf, ordinal, tyre } from "../lib.js";
import { RECENT, SAME, meeting } from "../analysis.js";

const even = (slower) => Math.abs(slower) < SAME;
const word = (slower) => (even(slower) ? "same" : `${Math.abs(slower).toFixed(1)} ${slower > 0 ? "slower" : "faster"}`);

// The nearest car ahead, or the one behind if there is nobody ahead.
export function inWords(rows, circuit) {
  const own = rows.findIndex((one) => one.mine), place = `Comes out ${ordinal(rows[own].place)}`, other = rows[own - 1] || rows[own + 1];
  if (!other) return `${place}, alone.`;
  const speed = other.slower === null ? "whose pace cannot be compared yet" : even(other.slower) ? "who goes at the same pace"
    : `who is ${Math.abs(other.slower).toFixed(1)} s per lap ${other.slower > 0 ? "slower" : "faster"}`;
  return `${place}, ${Math.abs(other.gap).toFixed(1)} s ${other.gap < 0 ? "behind" : "ahead of"} ${nameOf(other.car, circuit)}, ${speed}.`;
}

export default function ({ car, circuit, decisions, laps, exits }) {
  const body = el("div", { class: "comes-out" }), lap = el("span", { class: "facts" });
  const say = (words) => body.replaceChildren(el("p", { class: "facts" }, words));

  function pace(one) {
    if (!one.pace) return el("span", { class: "pace", title: "No clean lap on these tyres yet" }, "–");
    const { seconds, few, times } = one.pace;
    return el("span", { class: few ? "pace few" : "pace", title: few ? `Only ${times.length} clean ${times.length === 1 ? "lap" : "laps"} on these tyres` : `Mean of ${times.map((time) => clock(time)).join(", ")}` }, clock(seconds, 1), few && "*");
  }
  function row(one, far) {
    const { place, gap, last, slower, mine, compound, age } = one, isNear = slower !== null && !even(slower);
    const kind = [mine && "mine", far && "more"].filter(Boolean).join(" ") || null;
    return el("li", { class: kind }, el("span", {}, place), el("span", { class: "name" }, nameOf(one.car, circuit)),
      el("span", { class: "gap" }, mine ? "" : `${gap < 0 ? "−" : "+"}${Math.abs(gap).toFixed(1)}`),
      el("span", { class: last?.clean ? "last" : "last dim", title: last && !last.clean ? "Not a clean lap: a stop, an out lap, or not under green" : null }, last ? clock(last.seconds, 1) : "–"),
      pace(one), el("span", { class: isNear ? (slower > 0 ? "speed slower" : "speed faster") : "speed" }, mine ? "" : slower === null ? "–" : [isNear && icon(slower > 0 ? "slower" : "faster"), word(slower)]),
      tyre(compound), el("span", { class: "age" }, age ?? ""),
      one.pace && el("span", { class: "more facts laps" }, `Clean laps: ${one.pace.times.map((time) => clock(time)).join(", ")}`));
  }

  return { name: "stop_now", title: "If he stops now", body, tools: lap,
    show({ one, finished, stopped, out, shown }) {
      lap.textContent = one && !finished && !stopped ? `on lap ${one.lap}` : "";
      if (out || finished) return say("The race is over for him.");
      if (stopped) return say("He has just stopped. The next answer comes during this lap.");
      const exit = one && exits()?.[one.lap];
      if (!one) return say(decisions.length ? "Known with the first advice." : "It comes with the advice.");
      if (!exit) return say(exits() ? "Not known on this lap." : "Working out the gaps. The first time for a driver takes about 15 seconds.");
      const rows = meeting({ exit, laps, shown, car }), own = rows.findIndex((each) => each.mine);
      body.replaceChildren(el("p", { class: "sentence" }, inWords(rows, circuit)),
        el("ol", {}, el("li", { class: "heads" }, ["", "", "Gap", "Last", "Pace", "To him", "Tyre", "Age"].map((head) => el("span", {}, head))), rows.map((each, i) => row(each, Math.abs(i - own) > 2))),
        el("p", { class: "facts" }, `His pace is on the tyres he has now, not on new ones.${rows.some((each) => each.pace?.few) ? ` * Fewer than ${RECENT} clean laps.` : ""}`),
        el("p", { class: "facts more" }, `Pace: the mean of the last ${RECENT} clean laps on the tyres that each car has, without stops, out laps, or laps that are not under green. The gaps are those of the engine, with the usual time lost in the pits, if the others do not stop.`));
    } };
}

// What to do on the next lap, by how much, and what the team did.
import { ACTIONS, DEMO, FITS, el, nameOf, ordinal, signed, tyre } from "../lib.js";

const lower = (action) => ACTIONS[action].toLowerCase();
export const teamDid = (one) => (one.team ? ACTIONS[one.team].replace("Stop", "Stopped") : "Continued");

export default function (context) {
  const { car, driver, circuit, race, decisions, run, asOf } = context;
  const body = el("div", { class: "advice", "aria-live": "off" });
  const panel = { name: "advice", title: "Advice", body, show };
  const words = (big, small) => el("div", { class: "call" }, el("p", { class: "verdict" }, big), small && el("p", { class: "facts" }, small));

  function show({ one, out, finished, lap, known, place, later }) {
    panel.rename(one && !finished && !out ? `Advice for lap ${one.lap}` : "Advice");
    if (out) return body.replaceChildren(words("Out of the race", `${driver} is out after ${race.position[car].length} laps.`));
    if (finished) return body.replaceChildren(words(`Finished ${ordinal(race.result[car] ?? place)}`,
      `${race.result[car] !== place ? `He crossed the line ${ordinal(place)}: this is the official result. ` : ""}${driver} started ${ordinal(race.grid[car])}.`));
    if (!decisions.length) {
      const parts = [words("Not calculated yet", DEMO ? "Not included in this demo." : "It takes about a second per lap.")];
      if (!DEMO) parts.push(el("button", { type: "button", class: "main", onclick: () => run() }, `Calculate the advice for ${driver}`));
      return body.replaceChildren(...parts);
    }
    if (!one) return body.replaceChildren(words(`Starts ${ordinal(race.grid[car])}`, `The first advice comes during lap ${lap}, for the next one.`));
    body.replaceChildren(...advised(one, known, later), asOf() || "");
  }

  function advised(one, known) {
    const { action, second, gain, error, small, enough } = one.advice;
    const doubtful = one.doubtful.map((other) => nameOf(other, circuit));
    return [
      el("div", { class: "call" }, action ? tyre(FITS[action]) : null, el("p", { class: "verdict" }, ACTIONS[action])),
      second === null ? el("div", { class: "worth" }, el("p", { class: "facts" }, "There is no other option"))
        : el("div", { class: "worth" }, el("p", { class: "number" }, signed(gain)),
          el("p", { class: "facts" }, `± ${error.toFixed(2)} points over`, el("br"), el("b", {}, lower(second)), small ? [el("br"), el("b", { class: "sign" }, "Too close to choose")] : null)),
      el("div", { class: "team" }, el("p", { class: "facts" }, "The team"), el("p", { class: "did" }, known ? teamDid(one) : "Not known yet")),
      el("p", { class: "holds" }, holds(one), doubtful.length ? ` Estimated places: ${doubtful.join(", ")}.` : null,
        enough ? null : [el("b", { title: "It needed more simulated races than it may use" }, " Less sure than usual."), el("span", { class: "more" }, " It needed more simulated races than it may use.")]),
      el("p", { class: "more facts state" }, `Decided when he was ${ordinal(one.position)}, on ${one.compound.toLowerCase()} tyres of ${one.age} laps`,
        one.ahead_s === null ? ", with nobody ahead" : `, ${one.ahead_s.toFixed(1)} s behind the car ahead`, one.behind_s === null ? ", and nobody behind." : `, and ${one.behind_s.toFixed(1)} s ahead of the one behind.`),
      el("div", { class: "more numbers past" }, el("table", {}, el("thead", {}, el("tr", {}, ["Lap", "Advice", "Points over", "The second option", "If passing were easier", "The team"].map((head) => el("th", {}, head)))),
        el("tbody", {}, decisions.filter((each) => each.lap <= one.lap).reverse().map((each) => el("tr", {}, [each.lap, ACTIONS[each.advice.action],
          each.advice.second === null ? "–" : `${signed(each.advice.gain)}${each.advice.small ? " ≈" : ""}`, each.advice.second === null ? "–" : ACTIONS[each.advice.second], ACTIONS[each.easy.action],
          each === one && !known ? "–" : teamDid(each)].map((cell) => el("td", {}, cell))))))),
    ];
  }
  return panel;
}

// The simulator is known to exaggerate how much a car gets stuck, so the advice is also asked without that.
function holds({ easy, agree }) {
  if (agree === "yes") return "The same advice if following and passing were easier than simulated.";
  return `If following and passing were easier than simulated, it would be: ${lower(easy.action)}.`;
}

// The order of the race on a lap: position, driver, gap or interval, and tyre. The rest of a driver appears
// when its row is chosen. Everything comes from the race, with the names of `visible`.
import { draw, el, keep, nameOf, ordinal, recall, still, tyre } from "./lib.js";
import { gapWords } from "./moment.js";

const MODES = ["gap", "interval"];
const swapIcon = () => draw("svg", { class: "swap", viewBox: "0 0 12 12", "aria-hidden": "true" },
  draw("path", { d: "M3 4.5L6 1.5l3 3M3 7.5L6 10.5l3-3" }));

// With `ages`, the laps of the tyres are in the row. With `follow`, the list moves to the chosen driver, who never leaves it.
// `more` are columns that are only seen when the panel is enlarged: a list of a head and a function of the car and `shown`.
export function standings({ race, car, circuit, gaps, onpick, ages = false, follow = false, more = [] }) {
  let by = recall("gap-column", MODES), last = null;
  const toggle = el("button", { type: "button", class: "gap-toggle", onclick: flip });
  const head = el("div", { class: "timing-head" }, el("span", {}, "Pos"), el("span", {}, "Driver"), toggle,
    el("span", { class: "tyre-head" }, "Tyre"), ages && el("span", { class: "age-head" }, "Age"), more.map(([title]) => el("span", { class: "more" }, title)));
  const list = el("ol", { class: ages ? "standings ages" : "standings", "aria-label": "Standings" });
  const host = el("div", { class: ages ? "timing ages" : "timing" }, head, list);
  let left = 0; // when the user last moved the list
  for (const name of ["wheel", "touchmove", "pointerdown"]) list.addEventListener(name, () => { left = Date.now(); }, { passive: true });
  function keepRow(row) {
    if (Date.now() - left < 6000) return;
    // Its own row sticks to the edge, so its place is that of the end of the one before.
    const above = row.previousElementSibling, top = above ? above.offsetTop + above.offsetHeight - (above.offsetParent === list ? 0 : list.offsetTop) : 0;
    if (top < list.scrollTop || top + row.offsetHeight > list.scrollTop + list.clientHeight) list.scrollTop = top - list.clientHeight / 2;
  }
  const rows = new Map(Object.keys(race.position).map(Number).map((one) => {
    const button = el("button", { type: "button", class: "row-button", "aria-expanded": "false", onclick: () => onpick(one) });
    return [one, el("li", { class: one === car ? "mine" : null }, button)];
  }));

  function paintHead() {
    const label = by === "interval" ? "Interval" : "Gap";
    toggle.title = by === "interval" ? "Show gap to the leader" : "Show interval to the car ahead";
    toggle.setAttribute("aria-label", `${label}. ${toggle.title}`);
    toggle.replaceChildren(label, swapIcon());
  }
  function flip() {
    by = by === "gap" ? "interval" : "gap";
    keep("gap-column", by);
    paintHead();
    if (last) show(...last);
  }
  function gapText(one, lap, isOut, out) {
    if (isOut) return `Out, lap ${lap}`;
    return lap ? gapWords(gaps(one, lap, out), by) : "–";
  }

  // What appears when the row is chosen.
  function details(one, shown, age) {
    const lap = shown.done[one], stops = shown.stops[one], place = shown.position[one][lap - 1], won = race.grid[one] - place;
    return el("dl", {},
      el("dt", {}, "Started"), el("dd", {}, ordinal(race.grid[one])),
      el("dt", {}, "Places"), el("dd", { class: won > 0 ? "gain" : won < 0 ? "loss" : null }, won > 0 ? `▲ ${won}` : won < 0 ? `▼ ${-won}` : "0"),
      el("dt", {}, "Stops"), el("dd", {}, stops.length ? stops.map((stop) => el("span", { class: "stop" }, `lap ${stop}`, tyre(shown.compound[one][stop - 1]))) : "none"),
      el("dt", {}, "Laps on these tyres"), el("dd", {}, age ?? (stops.length ? lap - stops.at(-1) + 1 : lap)));
  }

  // `tyres` are those of a car whose stop is already known before it ends the lap.
  function show(shown, marked, tyres = {}) {
    last = [shown, marked, tyres];
    const saved = recall("gap-column", MODES);
    if (saved !== by) { by = saved; paintHead(); }
    const before = new Map([...rows].map(([one, row]) => [one, row.offsetTop]));
    shown.order.forEach((one, i) => {
      const row = rows.get(one), button = row.firstElementChild, lap = shown.done[one], isOut = shown.out.includes(one);
      const fitted = tyres[one] || { compound: shown.compound[one][lap - 1] || (lap ? "UNKNOWN" : race.compound[one][0]), age: shown.age[one][lap - 1] ?? null };
      button.replaceChildren(el("span", {}, isOut ? "–" : i + 1), el("span", { class: "name" }, nameOf(one, circuit)),
        el("span", { class: "gap" }, gapText(one, lap, isOut, shown.out)), tyre(fitted.compound), ...(ages ? [el("span", { class: "age", title: "Laps on these tyres" }, fitted.age ?? "")] : []), ...more.map(([, value]) => el("span", { class: "more" }, value(one, shown))));
      button.setAttribute("aria-expanded", one === marked);
      row.classList.toggle("gone", isOut);
      row.querySelector("dl")?.remove();
      if (one === marked && lap) row.append(details(one, shown, ages ? fitted.age : null));
      if (list.children[i] !== row) list.insertBefore(row, list.children[i] || null);
    });
    if (follow) keepRow(rows.get(car));
    if (still() || !list.offsetParent) return;
    for (const [one, row] of rows) {
      const moved = before.get(one) - row.offsetTop;
      if (moved) row.animate([{ transform: `translateY(${moved}px)` }, { transform: "none" }], { duration: 220, easing: "ease-out" });
    }
  }

  paintHead();
  return { host, show };
}

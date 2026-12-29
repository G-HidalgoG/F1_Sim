// The order of the race on a lap: position, driver, gap, and tyre. The rest of a driver appears when its
// row is chosen. Everything comes from the race, with the names of `visible`.
import { el, nameOf, ordinal, still, tyre } from "./lib.js";

// With `ages`, the laps of the tyres are in the row. With `follow`, the chosen driver is kept in sight.
export function standings({ race, car, circuit, gapOf, onpick, ages = false, follow = false }) {
  const host = el("ol", { class: ages ? "standings ages" : "standings", "aria-label": "Standings" });
  let left = 0; // when the user last moved the list
  for (const name of ["wheel", "touchmove", "pointerdown"]) host.addEventListener(name, () => { left = Date.now(); }, { passive: true });
  function keep(row) {
    if (Date.now() - left < 6000) return;
    const top = row.offsetTop - host.offsetTop;
    if (top < host.scrollTop || top + row.offsetHeight > host.scrollTop + host.clientHeight) host.scrollTop = top - host.clientHeight / 2;
  }
  const rows = new Map(Object.keys(race.position).map(Number).map((one) => {
    const button = el("button", { type: "button", class: "row-button", "aria-expanded": "false", onclick: () => onpick(one) });
    return [one, el("li", { class: one === car ? "mine" : null }, button)];
  }));

  function gapText(one, i, lap, isOut) {
    if (isOut) return `Out, lap ${lap}`;
    return i === 0 ? "Leader" : gapOf(one, lap) || "";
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

  return {
    host,
    // `tyres` are those of a car whose stop is already known before it ends the lap.
    show(shown, marked, tyres = {}) {
      const before = new Map([...rows].map(([one, row]) => [one, row.offsetTop]));
      shown.order.forEach((one, i) => {
        const row = rows.get(one), button = row.firstElementChild, lap = shown.done[one], isOut = shown.out.includes(one);
        const fitted = tyres[one] || { compound: shown.compound[one][lap - 1] || (lap ? "UNKNOWN" : race.compound[one][0]), age: shown.age[one][lap - 1] ?? null };
        button.replaceChildren(el("span", {}, i + 1), el("span", { class: "name" }, nameOf(one, circuit)),
          el("span", { class: "gap" }, gapText(one, i, lap, isOut)), tyre(fitted.compound), ages && el("span", { class: "age", title: "Laps on these tyres" }, fitted.age ?? ""));
        button.setAttribute("aria-expanded", one === marked);
        row.classList.toggle("gone", isOut);
        row.querySelector("dl")?.remove();
        if (one === marked && lap) row.append(details(one, shown, ages ? fitted.age : null));
        if (host.children[i] !== row) host.insertBefore(row, host.children[i] || null);
      });
      if (follow) keep(rows.get(car));
      if (still() || !host.offsetParent) return;
      for (const [one, row] of rows) {
        const moved = before.get(one) - row.offsetTop;
        if (moved) row.animate([{ transform: `translateY(${moved}px)` }, { transform: "none" }], { duration: 220, easing: "ease-out" });
      }
    },
  };
}

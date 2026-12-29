// The order of the race on a lap: position, driver, gap, and tyre. The rest of a driver appears when its
// row is chosen. Everything comes from the race, with the names of `visible`.
import { el, nameOf, ordinal, still, tyre } from "./lib.js";

export function standings({ race, car, circuit, gapOf, onpick }) {
  const host = el("ol", { class: "standings", "aria-label": "Standings" });
  const rows = new Map(Object.keys(race.position).map(Number).map((one) => {
    const button = el("button", { type: "button", class: "row-button", "aria-expanded": "false", onclick: () => onpick(one) });
    return [one, el("li", { class: one === car ? "mine" : null }, button)];
  }));

  function gapText(one, i, lap, isOut) {
    if (isOut) return `Out, lap ${lap}`;
    return i === 0 ? "Leader" : gapOf(one, lap) || "";
  }

  // What appears when the row is chosen.
  function details(one, shown) {
    const lap = shown.done[one], stops = shown.stops[one], place = shown.position[one][lap - 1], won = race.grid[one] - place;
    return el("dl", {},
      el("dt", {}, "Started"), el("dd", {}, ordinal(race.grid[one])),
      el("dt", {}, "Places"), el("dd", {}, won > 0 ? `+${won}` : won < 0 ? `−${-won}` : "0"),
      el("dt", {}, "Stops"), el("dd", {}, stops.length ? stops.map((stop) => el("span", { class: "stop" }, `lap ${stop}`, tyre(shown.compound[one][stop - 1]))) : "none"),
      el("dt", {}, "Laps on these tyres"), el("dd", {}, lap - (stops.at(-1) || 0)));
  }

  return {
    host,
    show(shown, marked) {
      const before = new Map([...rows].map(([one, row]) => [one, row.offsetTop]));
      shown.order.forEach((one, i) => {
        const row = rows.get(one), button = row.firstElementChild, lap = shown.done[one], isOut = shown.out.includes(one);
        button.replaceChildren(el("span", {}, i + 1), el("span", { class: "name" }, nameOf(one, circuit)),
          el("span", { class: "gap" }, gapText(one, i, lap, isOut)), tyre(shown.compound[one][lap - 1] || "UNKNOWN"));
        button.setAttribute("aria-expanded", one === marked);
        row.classList.toggle("gone", isOut);
        row.querySelector("dl")?.remove();
        if (one === marked && lap) row.append(details(one, shown));
        if (host.children[i] !== row) host.insertBefore(row, host.children[i] || null);
      });
      if (still() || !host.offsetParent) return;
      for (const [one, row] of rows) {
        const moved = before.get(one) - row.offsetTop;
        if (moved) row.animate([{ transform: `translateY(${moved}px)` }, { transform: "none" }], { duration: 220, easing: "ease-out" });
      }
    },
  };
}

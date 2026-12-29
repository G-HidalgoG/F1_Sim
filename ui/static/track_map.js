// The circuit and the cars on it, from their positions every `step` seconds.
import { COLORS, draw, el, nameOf, text } from "./lib.js";

const SIZE = 400, MARGIN = 26;

export function trackMap(map, car, circuit) {
  const bytes = Uint8Array.from(atob(map.positions), (letter) => letter.charCodeAt(0));
  const places = new Int16Array(bytes.buffer);
  const xs = map.outline.map(([x]) => x), ys = map.outline.map(([, y]) => y);
  const [left, bottom] = [Math.min(...xs), Math.min(...ys)];
  const [wide, high] = [Math.max(...xs) - left, Math.max(...ys) - bottom], scale = (SIZE - 2 * MARGIN) / Math.max(wide, high);
  const at = (x, y) => [MARGIN + (x - left) * scale, MARGIN + (bottom + high - y) * scale];
  const line = `M${map.outline.map(([x, y]) => at(x, y).map((v) => v.toFixed(1)).join(",")).join("L")}Z`;
  const cars = map.cars.map((one) => {
    const mine = one === car, name = nameOf(one, circuit);
    return draw("g", { class: mine ? "mine" : "" }, draw("title", {}, name), draw("circle", { r: mine ? 8 : 4.5, fill: mine ? COLORS.driver : COLORS.quiet, stroke: COLORS.ground, "stroke-width": 1.5 }),
      text(12, 5, name, { fill: mine ? COLORS.driver : COLORS.ink, "font-weight": 800, stroke: COLORS.ground, "stroke-width": 4, "paint-order": "stroke" }));
  });
  const order = map.cars.map((_, i) => i).sort((a, b) => (map.cars[a] === car) - (map.cars[b] === car));
  const chart = draw("svg", { viewBox: `0 0 ${Math.ceil(wide * scale + 2 * MARGIN)} ${Math.ceil(high * scale + 2 * MARGIN)}`, role: "img", "aria-label": "Where the cars are on the circuit" },
    draw("path", { d: line, fill: "none", stroke: COLORS.rule, "stroke-width": 11, "stroke-linejoin": "round" }), order.map((i) => cars[i]));
  // `marked` is another car to name.
  function show(now, marked = null) {
    const frame = Math.min(map.frames - 1, now / map.step), before = Math.floor(frame), after = Math.min(before + 1, map.frames - 1);
    cars.forEach((mark, i) => {
      const [a, b] = [2 * (i * map.frames + before), 2 * (i * map.frames + after)], part = frame - before;
      mark.classList.toggle("marked", map.cars[i] === marked);
      const gone = places[a] === map.nowhere || places[b] === map.nowhere;
      mark.setAttribute("display", gone ? "none" : "inline");
      if (!gone) mark.setAttribute("transform", `translate(${at(places[a] + part * (places[b] - places[a]), places[a + 1] + part * (places[b + 1] - places[a + 1])).map((v) => v.toFixed(1)).join(",")})`);
    });
  }
  return { host: el("div", { class: "map" }, chart), show };
}

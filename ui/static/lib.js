// Common pieces: elements, numbers, names, requests, and saving a chart as an image.

// Each colour has one meaning. The style sheet takes them from here, and so do the saved images.
export const COLORS = {
  ground: "#1c2126", raised: "#262d34", rule: "#38424b", line: "#66727d", quiet: "#a3aeb7", ink: "#eceff1",
  driver: "#4bb8f7", flag: "#ea8a35", SOFT: "#e8474c", MEDIUM: "#f3c42f", HARD: "#f7f7f5", UNKNOWN: "#66727d",
};
export const FONT = "Lato, 'Avenir Next', 'Segoe UI', 'Noto Sans', sans-serif";
export const ACTIONS = ["Continue", "Pit for softs", "Pit for mediums", "Pit for hards"];
export const FITS = [null, "SOFT", "MEDIUM", "HARD"];
export const SOURCES = "Data: OpenF1 and Jolpica F1 (CC BY-NC-SA 4.0). Unofficial project.";
const SVG = "http://www.w3.org/2000/svg";

function make(node, attributes, children) {
  for (const [name, value] of Object.entries(attributes || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else node.setAttribute(name, value === true ? "" : value);
  }
  node.append(...children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}
export const el = (tag, attributes, ...children) => make(document.createElement(tag), attributes, children);
export const draw = (tag, attributes, ...children) => make(document.createElementNS(SVG, tag), attributes, children);
export const text = (x, y, words, attributes) =>
  draw("text", { x, y, fill: COLORS.ink, "font-size": 13, "font-family": FONT, ...attributes }, words);

export function percent(share) {
  const value = 100 * share;
  if (value === 0) return "0%";
  return value >= 10 ? `${value.toFixed(0)}%` : value >= 0.1 ? `${value.toFixed(1)}%` : "<0.1%";
}
export function ordinal(n) {
  const ending = [11, 12, 13].includes(n % 100) ? "th" : { 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th";
  return `${n}${ending}`;
}
export const signed = (value) => (value === null ? "" : `${value.toFixed(2).startsWith("-") && Number(value.toFixed(2)) ? "−" : "+"}${Math.abs(value).toFixed(2)}`);

// "car 63" becomes the name of the driver. The server only knows numbers.
export function named(words, circuit) {
  const names = new Map(circuit.drivers.map((driver) => [driver.car, driver.name]));
  const told = words.replace(/\bcar (\d+)\b/gi, (found, car) => names.get(Number(car)) || found);
  return told.charAt(0).toUpperCase() + told.slice(1);
}
export const nameOf = (car, circuit) => circuit.drivers.find((driver) => driver.car === car)?.name || `Car ${car}`;

export async function ask(path, given) {
  const response = await fetch(`/api/${path}${given ? `?${new URLSearchParams(given)}` : ""}`);
  const found = await response.json();
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(found.error);
  return found;
}
export async function send(path, body) {
  const response = await fetch(`/api/${path}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}),
  });
  const found = await response.json();
  if (!response.ok) throw new Error(found.error);
  return found;
}

export function choice(options, value, onchange, attributes) {
  const list = options.map(([key, label]) => el("option", { value: key, selected: String(key) === String(value) }, label));
  return el("select", { onchange: (event) => onchange(event.target.value), ...attributes }, list);
}

// Targets are the same everywhere: a name or a position.
export const TARGETS = [["win", "Win"], ["podium", "Podium"], ["points", "Points"],
  ...Array.from({ length: 20 }, (_, i) => [i + 2, `${ordinal(i + 2)} or better`])];
export const positionOf = (target) => ({ win: 1, podium: 3, points: 10 })[target] || Number(target);

// The chart as a PNG at twice its size, with what it is and where its data come from.
export async function saveImage(chart, { title, real, name }) {
  const { width, height } = chart.viewBox.baseVal;
  const top = 58, bottom = 40, margin = 20;
  const image = draw("svg", { xmlns: SVG, width: 2 * (width + 2 * margin), height: 2 * (height + top + bottom),
    viewBox: `0 0 ${width + 2 * margin} ${height + top + bottom}` },
  draw("rect", { width: "100%", height: "100%", fill: COLORS.ground }),
  text(margin, 34, title, { "font-size": 20, "font-weight": 700 }));
  const inside = chart.cloneNode(true);
  for (const [key, value] of Object.entries({ x: margin, y: top, width, height })) inside.setAttribute(key, value);
  image.append(inside, text(margin, height + top + 26, real ? "Real race" : "Simulated", { "font-weight": 700 }),
    text(width + margin, height + top + 26, SOURCES, { fill: COLORS.quiet, "text-anchor": "end", "font-size": 12 }));
  const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(image)], { type: "image/svg+xml" }));
  const picture = new Image();
  picture.src = url;
  await picture.decode();
  const canvas = el("canvas", { width: picture.width, height: picture.height });
  canvas.getContext("2d").drawImage(picture, 0, 0);
  URL.revokeObjectURL(url);
  const blob = await new Promise((done) => canvas.toBlob(done, "image/png"));
  const link = el("a", { href: URL.createObjectURL(blob), download: `${name}.png` });
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
export const saveButton = (find, about) =>
  el("button", { class: "save", onclick: () => saveImage(find(), about()) }, "Save image");

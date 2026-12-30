// Common pieces: elements, numbers, names, requests, and saving a chart as an image.

// The colours and the fonts are those of style.css. The charts need their values, also for the saved images.
const styles = typeof document === "undefined" ? null : getComputedStyle(document.documentElement);
const token = (name) => styles?.getPropertyValue(`--${name}`).trim();
export const COLORS = Object.fromEntries(["ground", "surface", "raised", "rule", "edge", "line", "quiet", "ink", "green", "driver", "cyan",
  "on-accent", "safety-car", "vsc", "gain", "loss", "heat"].map((name) => [name, token(name)]).concat(["SOFT", "MEDIUM", "HARD", "UNKNOWN"].map((name) => [name, token(name.toLowerCase())])));
export const FONT = token("mono"), TITLES = token("wide");
export const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
export const ACTIONS = ["Continue", "Stop for softs", "Stop for mediums", "Stop for hards"];
export const FITS = [null, "SOFT", "MEDIUM", "HARD"];
export const SOURCES = "Data: OpenF1 and Jolpica F1 (CC BY-NC-SA 4.0). Unofficial project.";
// Pixels of the window, in the units of the charts: those of the page at its full size.
export const units = (pixels) => (pixels * 16) / parseFloat(getComputedStyle(document.documentElement).fontSize);
// Draws again when the chart changes its size, or the page does: the header is always there and grows with it.
export function onResize(host, redraw) {
  let seen = false;
  const watch = new ResizeObserver(() => {
    if (host.isConnected) { seen = true; redraw(); }
    else if (seen) watch.disconnect();
  });
  for (const node of [host, document.querySelector(".top")]) watch.observe(node);
  return watch;
}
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
  draw("text", { x, y, fill: COLORS.ink, "font-size": 12, "font-family": FONT, "font-stretch": "75%", ...attributes }, words);

export function percent(share) {
  const value = 100 * share;
  if (value === 0) return "0%";
  return value >= 10 ? `${value.toFixed(0)}%` : value >= 0.1 ? `${value.toFixed(1)}%` : "<0.1%";
}
export function ordinal(n) {
  const ending = [11, 12, 13].includes(n % 100) ? "th" : { 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th";
  return `${n}${ending}`;
}
// Seconds of a lap, as 1:40.207, or as 1:40.2 with one digit.
export function clock(seconds, digits = 3) {
  const rounded = Number(seconds.toFixed(digits)), minutes = Math.floor(rounded / 60);
  return `${minutes}:${(rounded - 60 * minutes).toFixed(digits).padStart(3 + digits, "0")}`;
}
export const signed = (value) => (value === null ? "" : `${value.toFixed(2).startsWith("-") && Number(value.toFixed(2)) ? "−" : "+"}${Math.abs(value).toFixed(2)}`);

// "car 63" becomes the name of the driver. The server only knows numbers.
export function named(words, circuit) {
  const names = new Map(circuit.drivers.map((driver) => [driver.car, driver.name]));
  const told = words.replace(/\bcar (\d+)\b/gi, (found, car) => names.get(Number(car)) || found)
    .replace(/\bits\b/g, "his").replace(/\b(It|it) (is|was)(?= (?:still )?\d)/g, (_, it, verb) => `${it === "It" ? "He" : "he"} ${verb}`);
  return told.charAt(0).toUpperCase() + told.slice(1);
}
export const nameOf = (car, circuit) => circuit.drivers.find((driver) => driver.car === car)?.name || `Car ${car}`;

// What the user chose, remembered between visits. Without storage, it lasts as long as the page.
const chosen = new Map();
export function recall(name, allowed) {
  let value = chosen.get(name);
  try { value ??= localStorage.getItem(`pitwall-${name}`); } catch { /* the browser does not allow it */ }
  return allowed.includes(value) ? value : allowed[0];
}
export function keep(name, value) {
  chosen.set(name, value);
  try { localStorage.setItem(`pitwall-${name}`, value); } catch { /* the browser does not allow it */ }
}

export const DEMO = typeof document !== "undefined" && document.documentElement.hasAttribute("data-demo");

export function staticPath(path, given) {
  const parts = Object.entries(given || {})
    .filter(([, value]) => value !== null && value !== undefined)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([key, value]) => `${key}=${value}`);
  return `data/${[path, ...parts].join("~")}.json`;
}

// One place decides whether to ask the server or read the exported files.
export async function ask(path, given) {
  if (DEMO) {
    if (path === "fresh") return true;
    if (path === "job") return { state: "idle" };
  }
  const url = DEMO ? staticPath(path, given) : `/api/${path}${given ? `?${new URLSearchParams(given)}` : ""}`;
  const response = await fetch(url);
  if (response.status === 404) return null;
  const found = await response.json();
  if (!response.ok) throw new Error(found.error || response.statusText);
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

// A selector or a field with its label over it.
export const field = (label, control) => el("label", { class: "field" }, el("span", { class: "label" }, label), control);

const ICONS = {
  play: "M5 3l8 5-8 5z", pause: "M5 3v10M11 3v10", before: "M10 3L5 8l5 5", after: "M6 3l5 5-5 5",
  grow: "M9.5 2.5h4v4M13 3L9.5 6.5M6.5 13.5h-4v-4M3 13l3.5-3.5", shrink: "M13 6.5H9.5V3M9.5 6.5l4-4M3 9.5h3.5V13M6.5 9.5l-4 4",
  slower: "M4 6l4 4 4-4", faster: "M4 10l4-4 4 4",
  save: "M8 2v8M4.5 7L8 10.5 11.5 7M3 13.5h10",
};
export const icon = (name) => draw("svg", { viewBox: "0 0 16 16", "aria-hidden": "true" }, draw("path", { d: ICONS[name] }));

export const tyre = (compound) => el("span", { class: `tyre ${compound}`, "aria-label": `${compound.toLowerCase()} tyres` }, compound[0]);

// One tooltip for the whole page. `rows` are pairs of a label and its value.
let box = null;
export function showTip(event, title, rows) {
  if (!box) document.body.append(box = el("div", { class: "tip", role: "status" }));
  box.replaceChildren(el("strong", {}, title), el("dl", {}, rows.filter(Boolean).map(([name, value]) => [el("dt", {}, name), el("dd", {}, value)])));
  box.classList.add("on");
  const { width, height } = box.getBoundingClientRect(), gap = 16, touch = event.pointerType && event.pointerType !== "mouse";
  let x = touch ? event.clientX - width / 2 : event.clientX + gap + width > innerWidth ? event.clientX - gap - width : event.clientX + gap;
  let y = touch ? event.clientY - height - 24 : event.clientY + 22 + height > innerHeight ? event.clientY - 18 - height : event.clientY + 22;
  if (touch && y < 8) y = event.clientY + 24;
  x = Math.max(8, Math.min(innerWidth - width - 8, x));
  y = Math.max(8, Math.min(innerHeight - height - 8, y));
  box.style.transform = `translate(${x}px, ${y}px)`;
}
export const hideTip = () => box?.classList.remove("on");
if (typeof document !== "undefined") {
  document.addEventListener("pointerdown", (event) => { if (event.pointerType !== "mouse") hideTip(); }, { capture: true });
  window.addEventListener("scroll", hideTip, { passive: true, capture: true });
}

// The number in the text counts up once. It always ends in exactly the text given.
export function countUp(node, words) {
  node.textContent = words;
  const [found] = words.match(/\d+(\.\d+)?/) || [];
  if (!found || still() || document.hidden) return node;
  const digits = (found.split(".")[1] || "").length, start = performance.now(), wait = 700;
  const step = (now) => {
    const part = Math.min(1, (now - start) / wait);
    node.textContent = part < 1 ? words.replace(found, (Number(found) * (1 - (1 - part) ** 3)).toFixed(digits)) : words;
    if (part < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
  return node;
}

// Targets are the same everywhere: a name or a position.
export const TARGETS = [["win", "Win"], ["podium", "Podium"], ["points", "Points"],
  ...Array.from({ length: 21 }, (_, i) => [i + 2, `${ordinal(i + 2)} or better`])];
export const positionOf = (target) => ({ win: 1, podium: 3, points: 10 })[target] || Number(target);

// A saved image cannot use the fonts of the page: it takes them inside.
let letters = null;
function ownFonts() {
  const one = async (name, file, axes) => {
    const bytes = await (await fetch(`fonts/${file}`)).blob();
    const url = await new Promise((done) => { const reader = new FileReader(); reader.onload = () => done(reader.result); reader.readAsDataURL(bytes); });
    return `@font-face{font-family:"${name}";src:url("${url}");${axes}}`;
  };
  letters ||= Promise.all([one("Anybody", "Anybody.ttf", "font-weight:100 900;font-stretch:50% 150%;unicode-range:U+0-2A,U+2C-B0,U+B2-2211,U+2213-FFFF"),
    one("Martian Mono", "MartianMono.ttf", "font-weight:100 800;font-stretch:75% 112.5%")]).then((all) => all.join(""));
  return letters;
}

// The chart as a PNG at twice its size, with what it is and where its data come from.
export async function saveImage(chart, { title, real, name }) {
  const { width, height } = chart.viewBox.baseVal;
  const top = 58, bottom = 40, margin = 20;
  const image = draw("svg", { xmlns: SVG, width: 2 * (width + 2 * margin), height: 2 * (height + top + bottom),
    viewBox: `0 0 ${width + 2 * margin} ${height + top + bottom}` },
  draw("style", {}, await ownFonts()),
  draw("rect", { width: "100%", height: "100%", fill: COLORS.surface }),
  text(margin, 34, title, { "font-size": 20, "font-weight": 750, "font-family": TITLES, "font-stretch": "130%" }));
  const inside = chart.cloneNode(true);
  for (const [key, value] of Object.entries({ x: margin, y: top, width, height })) inside.setAttribute(key, value);
  image.append(inside, text(margin, height + top + 26, real ? "Real race" : "Simulated", { "font-weight": 700 }),
    text(width + margin, height + top + 26, SOURCES, { fill: COLORS.quiet, "text-anchor": "end", "font-size": 11 }));
  const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(image)], { type: "image/svg+xml" }));
  const picture = new Image();
  picture.src = url;
  await picture.decode();
  // The fonts inside an image are read after it: without this wait, it is drawn with others.
  await new Promise((done) => setTimeout(done, 250));
  const canvas = el("canvas", { width: picture.width, height: picture.height });
  canvas.getContext("2d").drawImage(picture, 0, 0);
  URL.revokeObjectURL(url);
  const blob = await new Promise((done) => canvas.toBlob(done, "image/png"));
  const link = el("a", { href: URL.createObjectURL(blob), download: `${name}.png` });
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
export const saveButton = (find, about) =>
  el("button", { type: "button", class: "ghost icon save", title: "Save image", "aria-label": "Save image", onclick: () => saveImage(find(), about()) }, icon("save"));

// The size of everything on the page: one number, `--scale`, that says how much a rem is. The charts divide by it (`units`
// in lib.js). `data-room` says how much fits in the window at that size, and page.css places the pieces with it.
import { el, keep, recall } from "./lib.js";

const SIZES = [["compact", "Compact", 0.66], ["normal", "Normal", 0.82], ["large", "Large", 1]];
const ROOMS = [["wide", (width) => width >= 1700], ["roomy", (width, height) => width >= 1700 && height >= 860],
  ["tight", (width) => width < 1640], ["narrow", (width) => width <= 1240], ["small", (width) => width <= 1000], ["low", (_, height) => height <= 740],
  ["phone", () => innerWidth <= 640]];

// The first time, the largest one that shows the pitwall whole. The smallest one needs a screen with many points per pixel
// to be sharp. It is kept from then on, so that the zoom of the browser still makes everything larger.
function first() {
  if (innerWidth <= 640) return "large";
  const fits = SIZES.filter(([name, , scale]) => (name !== "compact" || devicePixelRatio >= 1.5) && innerWidth / scale >= 1640 && innerHeight / scale >= 880);
  return (fits.at(-1) || SIZES[devicePixelRatio >= 1.5 ? 0 : 1])[0];
}
const names = SIZES.map(([name]) => name);
let size = recall("size", [null, ...names]) || first();

function apply() {
  const scale = SIZES.find(([name]) => name === size)[2], root = document.documentElement;
  root.style.setProperty("--scale", scale);
  root.dataset.room = ROOMS.filter(([, fits]) => fits(innerWidth / scale, innerHeight / scale)).map(([name]) => name).join(" ");
}
keep("size", size);
apply();
window.addEventListener("resize", apply);

export function sizeControl() {
  const buttons = SIZES.map(([name, title]) => el("button", { type: "button", "aria-pressed": String(name === size), onclick: () => {
    keep("size", size = name);
    buttons.forEach((button, i) => button.setAttribute("aria-pressed", String(names[i] === size)));
    apply();
  } }, title));
  return el("div", { class: "size", role: "group", "aria-label": "Size" }, el("span", { class: "label" }, "Size"), el("div", { class: "switch" }, buttons));
}

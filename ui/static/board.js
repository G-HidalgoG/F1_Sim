// Panels in columns that fill the window. A panel is an object that knows nothing of the others:
//   name    its name in the address and in the styles
//   title   what its frame says; it can be changed with `rename`
//   body    its element
//   tools   optional, what goes in its frame next to the title
//   tall    whether it takes the height that is left in its column
//   show    called with each new moment
//   moves   optional: `show` is also called on every frame, with `now` and `marked`
//   close   optional, called when the page is left
// `columns` is a list of columns, from left to right. Each one is a list of panels, from top to bottom, and a list
// inside it is a row of panels side by side.
import { el, icon } from "./lib.js";

export function board(columns, { grown, ongrow }) {
  const panels = columns.flat(Infinity), tiles = new Map(panels.map((panel) => [panel, tile(panel)]));
  const place = (item) => (Array.isArray(item) ? el("div", { class: "tile-row" }, item.map((panel) => tiles.get(panel).host)) : tiles.get(item).host);
  const host = el("div", { class: "board" }, columns.map((column) => el("div", { class: "board-column" }, column.map(place))));

  function tile(panel) {
    const title = el("h2", {}, panel.title);
    const button = el("button", { type: "button", class: "ghost icon grow", onclick: () => grow(panel.name === grown ? null : panel.name) });
    panel.rename = (words) => { if (title.textContent !== words) title.textContent = words; };
    return { button, host: el("section", { class: `panel tile${panel.tall ? " tall" : ""}`, "data-panel": panel.name, "aria-label": panel.title },
      el("header", {}, title, el("div", { class: "tools" }, panel.tools, button)), panel.body) };
  }
  function grow(name) {
    grown = panels.some((panel) => panel.name === name) ? name : null;
    host.classList.toggle("has-grown", grown !== null);
    for (const [panel, { host: node, button }] of tiles) {
      const on = panel.name === grown, says = on ? "Back to all the panels (Esc)" : `Enlarge: ${panel.title}`;
      node.classList.toggle("grown", on);
      button.replaceChildren(icon(on ? "shrink" : "grow"));
      button.title = says;
      button.setAttribute("aria-label", says);
    }
    ongrow(grown);
  }
  function key(event) {
    if (!host.isConnected) return document.removeEventListener("keydown", key);
    if (event.key === "Escape" && grown) grow(null);
  }
  document.addEventListener("keydown", key);
  grow(grown);
  return { host, panels, show: (moment) => panels.forEach((panel) => panel.show(moment)), close: () => panels.forEach((panel) => panel.close?.()) };
}

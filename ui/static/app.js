// The header, the options, the address, the calculation that is running, and which tab is open. Each tab is a file in
// tabs/ with an `open(context)` function, which draws into `context.view`.
import { sizeControl } from "./size.js";
import { DEMO, ask, choice, el, field, hideTip, named, nameOf, send } from "./lib.js";

const $ = (id) => document.getElementById(id);
const DEFAULTS = { target: "win", races: 100000, pace: "race", seed: 0 };
const remembered = {}; // last options of each tab
let catalog, tab, options, asked, extra, opened = 0, watching = false;

const circuitOf = (calibration) => catalog.circuits.find((one) => one.calibration === calibration);

// Address: #/tab?options. What the calculation of the tab does not need, such as the open story, is extra.
function read() {
  const [path, query] = location.hash.replace(/^#\/?/, "").split("?");
  return [path, Object.fromEntries(new URLSearchParams(query || ""))];
}
function write(values, replace = false) {
  const kept = Object.fromEntries(Object.entries(values).filter(([, value]) => value !== null && value !== undefined));
  const hash = `#/${tab.name}?${new URLSearchParams(kept)}`;
  if (replace) history.replaceState(null, "", hash);
  else location.hash = hash;
}

// A server that was started before the last change of the code reads this page from disk, but answers with the old one.
// The oldest ones do not know the question.
async function isOld() {
  if (await ask("fresh")) return false;
  document.body.dataset.tab = "old";
  $("options").closest(".options").hidden = true;
  hideTip();
  $("view").replaceChildren(el("p", { class: "wrong" }, "Restart the server: ", el("code", {}, "python main.py ui")));
  return true;
}

async function route() {
  const turn = ++opened, [path, given] = read();
  if (await isOld() || turn !== opened) return;
  tab = catalog.tabs.find((one) => one.name === path) || catalog.tabs[0];
  const circuit = circuitOf(given.calibration) || circuitOf(options?.calibration) || await lastCircuit();
  const car = [given.car, options?.car].map(Number).find((one) => circuit.drivers.some((d) => d.car === one));
  const latest = await lastOptions(circuit, car, given);
  if (turn !== opened) return;
  const all = { ...DEFAULTS, ...latest, ...remembered[tab.name], ...given, calibration: circuit.calibration };
  all.car = Number(car || latest?.car || circuit.drivers[0].car);
  if (DEMO) {
    Object.assign(all, pickAvailable(tab.name, all));
    if (tab.name === "simulate" && all.pace === "race") {
      const ok = circuit.drivers.find((d) => d.car === Number(all.car) && d.simulated);
      if (!ok) all.car = (circuit.drivers.find((d) => d.simulated) || circuit.drivers[0]).car;
    }
    all.car = Number(all.car);
  }
  options = { calibration: all.calibration, car: all.car };
  const needed = Object.fromEntries(tab.options.map((name) => [name, all[name]]));
  asked = needed;
  extra = Object.fromEntries(Object.entries(given).filter(([name]) => !tab.options.includes(name) && name !== "car"));
  remembered[tab.name] = Object.fromEntries(tab.options.filter((name) => name in DEFAULTS).map((name) => [name, all[name]]));
  write({ ...needed, car: all.car, ...extra }, true);
  document.body.classList.toggle("clean", "clean" in extra);
  bar(circuit);
  await open(turn, circuit, needed);
}

function pickAvailable(tabName, desired) {
  const avail = catalog.available?.[tabName] || [];
  if (!avail.length) return {};
  const keys = ["calibration", "car", "target", "pace", "races", "seed"].filter((k) => k in avail[0]);
  let best = avail[0], bestScore = -1;
  for (const one of avail) {
    let score = 0;
    for (const k of keys) {
      if (desired[k] !== undefined && String(one[k]) === String(desired[k])) score += (k === "car" ? 4 : k === "target" ? 2 : 1);
    }
    if (score > bestScore) { bestScore = score; best = one; }
  }
  return best;
}

// The last results open at once: without options in the address, those of the last one stored.
async function lastCircuit() {
  const last = (await ask("latest", { tab: tab.name }))[0];
  return circuitOf(last?.calibration) || catalog.circuits[0];
}
async function lastOptions(circuit, car, given) {
  if (remembered[tab.name] || tab.options.some((name) => name in DEFAULTS && name in given)) return null;
  const stored = (await ask("latest", { tab: tab.name })).filter((one) => one.calibration === circuit.calibration);
  return stored.find((one) => !car || !one.car || Number(one.car) === car) || null;
}

async function open(turn, circuit, needed) {
  const view = el("div", { class: `view ${tab.name}` });
  hideTip();
  const chosen = circuit.drivers.find((driver) => driver.car === options.car);
  try {
    const [page, stored] = await Promise.all([
      import(`./tabs/${tab.name}.js`), ask("answer", { tab: tab.name, ...needed }).catch((error) => ({ error: error.message }))]);
    if (turn !== opened) return;
    const old = $("view").firstElementChild;
    if (old?.className.split(" ")[1] !== tab.name) scrollTo(0, 0);
    $("view").replaceChildren(view);
    await page.default({
      view, circuit, catalog, stored, car: options.car, driver: chosen.name, options: needed, extra, tab,
      says: (words) => named(words, circuit),
      change: (values) => write({ ...needed, car: options.car, ...extra, ...values }),
      note: (values) => { Object.assign(extra, values); write({ ...needed, car: options.car, ...extra }, true); },
      run: (given = needed, which = tab.name) => run(which, given),
      notice: (real) => notice(circuit, real),
      choices: (groups, words, submit) => choices(groups, words, submit),
      bar: (...parts) => $("options").append(...parts),
      asOf: () => asOf(stored, needed),
    });
  } catch (error) {
    if (turn === opened) $("view").replaceChildren(el("p", { class: "wrong" }, `This view could not be opened: ${error.message}`));
    throw error;
  }
}

// What a result was made with, and whether that has changed since then.
function asOf(stored, needed) {
  if (!stored?.answer) return null;
  const made = `Calculated on ${stored.made.replace("T", " at ")}.`;
  const title = `Calibration ${stored.options.calibration} (${stored.fingerprint.config}), code ${stored.fingerprint.code}`;
  if (!stored.changed.length || DEMO) return el("p", { class: "made", title }, made);
  const what = stored.changed.map((part) => ({ config: "the calibration", code: "the code" })[part]).join(" and ");
  return el("p", { class: "made old", title }, `Out of date: ${what} changed after this. `,
    el("button", { onclick: () => run(tab.name, needed) }, "Calculate again"), ` ${made}`);
}

function bar(circuit) {
  const same = (one) => one.race === circuit.race;
  const races = catalog.circuits.filter((one, i, all) => all.findIndex((other) => other.race === one.race) === i);
  const go = (values) => { const { car } = options; tabChange(tab.name, { calibration: circuit.calibration, car, ...values }); };
  let drivers = circuit.drivers;
  if (DEMO) {
    const avail = (catalog.available?.[tab.name] || []).filter((one) => one.calibration === circuit.calibration);
    if (avail.length && "car" in avail[0]) {
      const cars = new Set(avail.map((one) => Number(one.car)));
      drivers = drivers.filter((d) => cars.has(d.car));
    } else if (tab.name === "simulate" && asked.pace === "race") {
      drivers = drivers.filter((d) => d.simulated);
    }
  }
  $("options").replaceChildren(group("Race",
    field("Circuit", choice(races.map((one) => [one.calibration, one.circuit]), races.find(same).calibration, (calibration) => go({ calibration }))),
    field("Driver", choice(drivers.map((d) => [d.car, `${d.name} ${d.car}`]), options.car, (car) => go({ car }))),
    field("Calibration", choice(catalog.circuits.filter(same).map((one) => [one.calibration, one.calibration]),
      circuit.calibration, (calibration) => go({ calibration })))));
  $("options").onsubmit = (event) => event.preventDefault();
  $("tabs").replaceChildren(...catalog.tabs.map((one) => el("a", { href: `#/${one.name}?${new URLSearchParams(options)}`,
    "aria-current": one === tab ? "page" : null }, one.title)));
  document.title = `${tab.title}: ${nameOf(options.car, circuit)}, ${circuit.circuit}`;
}
const group = (title, ...fields) => el("fieldset", { class: { Question: "question-group", Simulation: "simulation" }[title] }, el("legend", { class: "label" }, title), fields);

// What a tab adds to the panel of the options: its groups, and the only main button of the page.
function choices(groups, words, submit) {
  $("options").append(...groups.map(([title, ...fields]) => group(title, ...fields)));
  if (!DEMO) $("options").append(el("button", { class: "main" }, words));
  $("options").onsubmit = (event) => { event.preventDefault(); if (!DEMO) submit(); };
}
// Another circuit or driver keeps the tab and its options, but not what was open inside.
function tabChange(name, values) {
  location.hash = `#/${name}?${new URLSearchParams({ ...remembered[name], ...values })}`;
}

function notice(circuit, real) {
  document.body.dataset.tab = tab.name;
  $("status").replaceChildren(el("span", { class: real ? "light real" : "light" }), real ? "Real race" : "Simulated");
  const engine = circuit.limits.some((limit) => limit.includes("the simple plan")) ? " The simple plan is the best one for a car alone on track." : "";
  const words = circuit.limits.join(" ") + engine;
  $("limits").hidden = !words;
  $("limits").replaceChildren(el("summary", {}, el("span", { class: "tag" }, "Known limits"), el("span", { class: "words" }, words)));
}

// One calculation at a time.
async function run(which, given) {
  try {
    await send("jobs", { tab: which, options: given });
    watch();
  } catch (error) {
    showJob(el("span", { class: "wrong" }, error.message), el("button", { onclick: () => { $("job").hidden = true; } }, "Close"));
  }
}
const showJob = (...parts) => { $("job").replaceChildren(...parts); $("job").hidden = false; };

async function watch() {
  if (watching) return;
  watching = true;
  let job = await ask("job");
  while (job.state === "running") {
    const share = job.total ? job.done / job.total : 0;
    const title = catalog.tabs.find((one) => one.name === job.tab)?.title || "Downloading the positions of the cars";
    const left = share > 0.02 ? `, about ${wait((job.seconds * (1 - share)) / share)} left` : "";
    const about = [circuitOf(job.options.calibration)?.circuit, job.options.car && nameOf(job.options.car, circuitOf(job.options.calibration))];
    showJob(el("strong", {}, `${title}: ${about.filter(Boolean).join(", ")}`), el("progress", { value: share, max: 1 }),
      el("span", { class: "count" }, job.done
        ? `${job.done.toLocaleString("en")} of ${job.total.toLocaleString("en")}${left}` : `Starting, ${Math.round(job.seconds)} s. The first one takes 10 s more`),
      el("button", { onclick: () => send("cancel") }, "Cancel"));
    await new Promise((done) => setTimeout(done, 400));
    job = await ask("job");
  }
  watching = false;
  $("job").hidden = job.state !== "failed";
  if (job.state === "failed") showJob(el("span", { class: "wrong" }, `It failed. ${job.error}`), el("button", { onclick: () => { $("job").hidden = true; } }, "Close"));
  // Only what is being looked at is opened again: any other result is there when its tab is opened.
  const mine = job.tab === tab.name || (job.tab === "map" && tab.name === "pitwall");
  if (job.state === "done" && mine && Object.entries(job.options).every(([name, value]) => String(asked[name]) === String(value))) route();
}
const wait = (seconds) => (seconds < 90 ? `${Math.ceil(seconds)} s` : `${Math.round(seconds / 60)} min`);

function clean(on) {
  if (on) extra.clean = 1;
  else delete extra.clean;
  const [, given] = read();
  delete given.clean;
  write({ ...given, ...extra }, true);
  document.body.classList.toggle("clean", on);
  window.dispatchEvent(new Event("resize"));
  requestAnimationFrame(() => document.querySelector(".has-story .story")?.scrollIntoView());
}

$("clean").before(sizeControl());
$("clean").addEventListener("click", () => clean(true));
document.addEventListener("keydown", (event) => { if (event.key === "Escape") { clean(false); $("limits").open = false; } });
window.addEventListener("hashchange", route);

if (DEMO) {
  $("status").after(el("span", { class: "tag demo" }, "Demo: results already calculated · ",
    el("a", { href: "https://github.com/G-HidalgoG/F1_Sim", target: "_blank", rel: "noopener" }, "Repository")));
  document.body.append(el("footer", { class: "demo-footer" },
    "Data from ", el("a", { href: "https://openf1.org", target: "_blank", rel: "noopener" }, "OpenF1"),
    " and ", el("a", { href: "https://github.com/jolpica/jolpica-f1", target: "_blank", rel: "noopener" }, "Jolpica F1"),
    ". Results under ", el("a", { href: "https://creativecommons.org/licenses/by-nc-sa/4.0/", target: "_blank", rel: "noopener" }, "CC BY-NC-SA 4.0"),
    ". Unofficial project, not related to Formula 1."));
}

catalog = await ask("catalog");
if (catalog.circuits.length) {
  await route();
  if (!DEMO && document.body.dataset.tab !== "old") watch();
} else {
  $("view").replaceChildren(el("p", { class: "wrong" }, "No calibrated circuit has its race stored. Download one with: python main.py data --circuit <circuit>"));
}

// The bar, the address, the calculation that is running, and which tab is open. Each tab is a file in
// tabs/ with an `open(context)` function, which draws into `context.view`.
import { COLORS, FONT, ask, choice, el, named, nameOf, send } from "./lib.js";

const $ = (id) => document.getElementById(id);
const DEFAULTS = { target: "win", races: 100000, pace: "race", seed: 0 };
const remembered = {}; // last options of each tab
let catalog, tab, options, extra, opened = 0, watching = false;

for (const [name, value] of Object.entries(COLORS)) document.documentElement.style.setProperty(`--${name}`, value);
document.documentElement.style.setProperty("--font", FONT);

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

async function route() {
  const turn = ++opened, [path, given] = read();
  tab = catalog.tabs.find((one) => one.name === path) || catalog.tabs[0];
  const circuit = circuitOf(given.calibration) || circuitOf(options?.calibration) || await lastCircuit();
  const car = [given.car, options?.car].map(Number).find((one) => circuit.drivers.some((d) => d.car === one));
  const latest = await lastOptions(circuit, car, given);
  if (turn !== opened) return;
  const all = { ...DEFAULTS, ...latest, ...remembered[tab.name], ...given, calibration: circuit.calibration };
  all.car = Number(car || latest?.car || circuit.drivers[0].car);
  options = { calibration: all.calibration, car: all.car };
  const needed = Object.fromEntries(tab.options.map((name) => [name, all[name]]));
  extra = Object.fromEntries(Object.entries(given).filter(([name]) => !tab.options.includes(name) && name !== "car"));
  remembered[tab.name] = Object.fromEntries(tab.options.filter((name) => name in DEFAULTS).map((name) => [name, all[name]]));
  write({ ...needed, car: all.car, ...extra }, true);
  document.body.classList.toggle("clean", "clean" in extra);
  bar(circuit);
  await open(turn, circuit, needed);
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
  const view = el("div", { class: `view ${tab.name}` }, el("p", { class: "says" }, tab.says));
  const chosen = circuit.drivers.find((driver) => driver.car === options.car);
  try {
    const [page, stored] = await Promise.all([
      import(`./tabs/${tab.name}.js`), ask("answer", { tab: tab.name, ...needed }).catch((error) => ({ error: error.message }))]);
    if (turn !== opened) return;
    $("view").replaceChildren(view);
    await page.default({
      view, circuit, catalog, stored, car: options.car, driver: chosen.name, options: needed, extra,
      says: (words) => named(words, circuit),
      change: (values) => write({ ...needed, car: options.car, ...extra, ...values }),
      note: (values) => { Object.assign(extra, values); write({ ...needed, car: options.car, ...extra }, true); },
      run: (given = needed, which = tab.name) => run(which, given),
      notice: (real) => notice(circuit, real),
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
  const made = `Calculated ${stored.made.replace("T", " at ")} with ${stored.options.calibration}.yaml (${stored.fingerprint.config}) and code ${stored.fingerprint.code}.`;
  if (!stored.changed.length) return el("p", { class: "made" }, made);
  const what = stored.changed.map((part) => ({ config: "the calibration", code: "the code" })[part]).join(" and ");
  return el("p", { class: "made old" }, `Out of date: ${what} changed after this. `,
    el("button", { onclick: () => run(tab.name, needed) }, "Calculate again"), ` ${made}`);
}

function bar(circuit) {
  const same = (one) => one.race === circuit.race;
  const races = catalog.circuits.filter((one, i, all) => all.findIndex((other) => other.race === one.race) === i);
  const go = (values) => { const { car } = options; tabChange(tab.name, { calibration: circuit.calibration, car, ...values }); };
  $("circuit").replaceWith(choice(races.map((one) => [one.calibration, one.circuit]), races.find(same).calibration,
    (calibration) => go({ calibration }), { id: "circuit" }));
  $("driver").replaceWith(choice(circuit.drivers.map((d) => [d.car, `${d.name} ${d.car}`]), options.car, (car) => go({ car }), { id: "driver" }));
  $("calibration").replaceWith(choice(catalog.circuits.filter(same).map((one) => [one.calibration, `${one.calibration}.yaml`]),
    circuit.calibration, (calibration) => go({ calibration }), { id: "calibration" }));
  $("tabs").replaceChildren(...catalog.tabs.map((one) => el("a", { href: `#/${one.name}?${new URLSearchParams(options)}`,
    "aria-current": one === tab ? "page" : null }, one.title)));
  document.title = `${tab.title}: ${nameOf(options.car, circuit)}, ${circuit.circuit}`;
}
// Another circuit or driver keeps the tab and its options, but not what was open inside.
function tabChange(name, values) {
  location.hash = `#/${name}?${new URLSearchParams({ ...remembered[name], ...values })}`;
}

function notice(circuit, real) {
  $("notice").replaceChildren(el("strong", {}, real ? "Real race" : "Simulated"), " ", circuit.limits.join(" "),
    circuit.limits.some((limit) => limit.includes("M2")) ? " M2 is the engine that gives the advice, and the base policy is the best plan for a car alone on track." : "");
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
    showJob(el("span", {}, `${title}: ${about.filter(Boolean).join(", ")}`), el("progress", { value: share, max: 1 }),
      el("span", { class: "count" }, job.done
        ? `${job.done.toLocaleString("en")} of ${job.total.toLocaleString("en")}${left}` : `Starting, ${Math.round(job.seconds)} s. The first one takes 10 s more`),
      el("button", { onclick: () => send("cancel") }, "Cancel"));
    await new Promise((done) => setTimeout(done, 400));
    job = await ask("job");
  }
  watching = false;
  $("job").hidden = job.state !== "failed";
  if (job.state === "failed") showJob(el("span", { class: "wrong" }, `It failed. ${job.error}`), el("button", { onclick: () => { $("job").hidden = true; } }, "Close"));
  if (job.state === "done") route();
}
const wait = (seconds) => (seconds < 90 ? `${Math.ceil(seconds)} s` : `${Math.round(seconds / 60)} min`);

function clean(on) {
  extra = { ...extra };
  if (on) extra.clean = 1;
  else delete extra.clean;
  const [, given] = read();
  delete given.clean;
  write({ ...given, ...extra }, true);
  document.body.classList.toggle("clean", on);
  window.dispatchEvent(new Event("resize"));
}

$("clean").addEventListener("click", () => clean(true));
document.addEventListener("keydown", (event) => { if (event.key === "Escape") clean(false); });
window.addEventListener("hashchange", route);

catalog = await ask("catalog");
if (catalog.circuits.length) {
  await route();
  watch();
} else {
  $("view").replaceChildren(el("p", { class: "wrong" }, "No calibrated circuit has its race stored. Download one with: python main.py data --circuit <circuit>"));
}

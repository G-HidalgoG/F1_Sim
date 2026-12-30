"""The visual interface: U1 to U15 (specs/ui.md)."""

import http.client
import json
import re
import shutil
import subprocess
import threading
import time

import numpy as np
import pandas as pd
import pytest
from test_monte_carlo import load_main

from pitwall import calibration, explain, monte_carlo, policies, story, tracking
from pitwall.core_numba import simulate
from pitwall.engines import rollout
from pitwall.io import files, races
from ui import analysis, answers, catalog, export, options, server, store, tabs
from ui.jobs import Busy, Jobs

AUSTIN = "2026_austin"
CAR = 63
EXPLAIN = {
    "calibration": AUSTIN,
    "pace": "race",
    "car": CAR,
    "target": "podium",
    "races": 300,
    "seed": 4,
}


def nothing(*_):
    """Progress that nobody looks at."""


@pytest.fixture(scope="module", autouse=True)
def stored_race():
    if AUSTIN not in files.stored_races() or not files.has_history():
        pytest.skip("no stored data: run `python main.py data`")


@pytest.fixture
def results(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "RESULTS_DIR", tmp_path / "results")
    return tmp_path / "results"


@pytest.fixture
def ask(results):
    """A server on a free port, and a function to ask it."""
    running = server.create(0)
    threading.Thread(target=running.serve_forever, daemon=True).start()
    port = running.server_address[1]

    def request(path, body=None, raw=False, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
        if body is not None:
            headers = {"Content-Type": "application/json"} | headers
            body = body if isinstance(body, str) else json.dumps(body)
        connection.request("GET" if body is None else "POST", path, body, headers)
        response = connection.getresponse()
        content = response.read()
        connection.close()
        return response.status, content.decode() if raw else json.loads(content)

    yield request
    running.shutdown()
    running.server_close()


def finished(ask):
    for _ in range(600):
        job = ask("/api/job")[1]
        if job["state"] != "running":
            return job
        time.sleep(0.05)
    raise TimeoutError


# U1


def test_u1_a_copy_of_a_config_under_another_name_appears_by_itself(tmp_path, monkeypatch, ask):
    folder = tmp_path / "configs"
    shutil.copytree(files.CONFIG_DIR, folder)
    shutil.copy(folder / f"{AUSTIN}.yaml", folder / "2026_austin_second.yaml")
    monkeypatch.setattr(files, "CONFIG_DIR", folder)
    circuits = {one["calibration"]: one for one in ask("/api/catalog")[1]["circuits"]}
    assert set(circuits) == {*(p.stem for p in folder.glob("2026_*.yaml"))}
    one, other = circuits[AUSTIN], circuits["2026_austin_second"]
    assert (
        other | {"calibration": AUSTIN} == one and one["laps"] == 56 and len(one["drivers"]) == 22
    )
    assert "not shown to beat" in other["limits"][0]
    given = {"calibration": "2026_austin_second", "pace": "race", "car": "1", "target": "podium"}
    given |= {"races": "100", "seed": "1"}
    assert ask("/api/jobs", {"tab": "explain", "options": given})[0] == 200
    assert finished(ask)["state"] == "done"
    address = "&".join(f"{k}={v}" for k, v in given.items())
    assert ask(f"/api/answer?tab=explain&{address}")[0] == 200
    assert ask(f"/api/answer?tab=explain&{address.replace('_second', '')}")[0] == 404


def test_the_catalog_only_has_circuits_with_their_race_stored(monkeypatch):
    monkeypatch.setattr(files, "stored_races", lambda: [AUSTIN])
    assert [one["calibration"] for one in catalog.everything()] == [AUSTIN]


def test_the_drivers_have_a_name_and_their_place_on_the_grid():
    drivers = {one["car"]: one for one in catalog.describe(AUSTIN)["drivers"]}
    assert drivers[CAR] == {"car": CAR, "name": "Russell", "grid": 6, "simulated": True}
    assert drivers[3]["name"] == "Verstappen" and not drivers[87]["simulated"]


# U2


def test_u2_the_recommendations_are_those_of_the_terminal(tmp_path, monkeypatch, capsys):
    """Four laps with the real engine, one of them with its real stop, number by number."""
    moments = tracking.decision_moments
    some = [2, 17, 23, 40]
    monkeypatch.setattr(
        tracking, "decision_moments", lambda raw, car: Laps(moments(raw, car), some)
    )
    monkeypatch.setattr(files, "DECISIONS_DIR", tmp_path / "results" / "pitwall")
    command = ["main.py", "pitwall", "--race", "austin", "--car", str(CAR), "--time", "60"]
    monkeypatch.setattr("sys.argv", command)
    load_main().main()
    assert "RECOMMENDED" in capsys.readouterr().out
    saved = files.load_decisions(f"{AUSTIN}_car{CAR}_seed0")["decisions"]
    seen = []
    given = {"calibration": AUSTIN, "car": CAR, "seed": 0}
    found = answers.pitwall(given, lambda done, total: seen.append(done))["decisions"]
    assert [one["lap"] for one in found] == some and seen == [0, 1, 2, 3, 4]
    for mine, terminal in zip(found, saved):
        for name, its in (("advice", "calibrated"), ("easy", "easy")):
            assert mine[name]["action"] == terminal[its]["action"]
            np.testing.assert_array_equal(mine[name]["values"], terminal[its]["values"])
            assert mine[name]["enough"] == terminal[its]["enough"]
        # Too close to choose, by the rule that marks the second option in the terminal.
        told = terminal["calibrated"]
        for action, value in enumerate(told["values"]):
            error = np.hypot(told["errors"][told["action"]], told["errors"][action])
            near = told["values"][told["action"]] - value <= max(rollout.SMALLEST, 2 * error)
            assert (action in mine["advice"]["close"]) == (near and action != told["action"])
        assert mine["advice"]["small"] == (mine["advice"]["second"] in mine["advice"]["close"])
        assert mine["out"] == terminal["after_pitting"] and mine["doubtful"] == terminal["doubtful"]
        for share in mine["chances"].values():
            assert (np.diff(share) >= 0).all() and share[-1] <= 1
        # The objective of the engine, worked out from the shown chances: points, and 0.1 per place.
        size = len(mine["chances"][0])
        value = np.append(monte_carlo.POINTS, np.zeros(size))[:size] + 0.1 * (
            size - 1 - np.arange(size)
        )
        for action, share in mine["chances"].items():
            if terminal["calibrated"]["blocks"] == rollout.MOST:  # the same races
                expected = mine["advice"]["values"][action]
                # The races where it retires are not in the chances, and are worth the last places.
                low = np.diff(share, prepend=0) @ value
                assert low - 0.01 <= expected <= low + 0.1 * (size - 1) * (1 - share[-1]) + 0.01
        assert 0.5 < mine["chances"][0][-1] < 1  # no car is sure to finish
    assert any(terminal["calibrated"]["blocks"] == rollout.MOST for terminal in saved)
    assert found[2]["team"] == 3 and found[1]["team"] == 0


class Laps:
    """Decision moments of a few laps, in the way that `tracking.follow` and `answers` read them."""

    def __init__(self, moments, some):
        self.moments, self.index = moments, some
        self.loc = self

    def __getitem__(self, key):
        return self if isinstance(key, slice) else self.moments[key]

    def __len__(self):
        return len(self.index)


# U3


def test_u3_what_has_to_happen_is_the_answer_of_explain():
    seen = []
    found = answers.what_has_to_happen(EXPLAIN, lambda done, total: seen.append((done, total)))
    race, left_out = races.load_question(AUSTIN, files.load_config(AUSTIN), "race")
    direct = explain.explain(race, CAR, "podium", 300, 4)
    events = direct["events"]
    expected = events[events["shown"]].drop(columns="shown")
    assert files.json_ready(found["events"]) == files.json_ready(expected)
    assert found["probability"] == direct["probability"] and found["left_out"] == left_out == [87]
    assert [one["scenario"] for one in found["races"]] == [
        one["scenario"] for one in direct["races"]
    ]
    for one in found["races"]:
        picture = story.picture(monte_carlo.one_race(race, 4, one["scenario"]), race.places)
        assert one["race"] == picture and one["moments"] == story.tell(picture, CAR)
        assert picture["position"][CAR][-1] <= 3
    assert seen[0] == (0, 300) and seen[-1] == (300, 300)
    share = direct["probability"]["value"]
    assert f"finishes on the podium in {answers.percent(share)}" in found["sentences"][0]
    assert "from 6th on the grid" in found["sentences"][0]


def test_the_sentences_when_nothing_stands_out_or_nothing_is_reached():
    found = {"probability": {"value": 0.0, "low": 0.0, "high": 0.004}, "reached": 0}
    assert "nothing to compare" in answers.sentences(found, EXPLAIN | {"target": "4"}, 6)[1]
    assert "finishes 4th or better" in answers.sentences(found, EXPLAIN | {"target": "4"}, 6)[0]
    assert [answers.percent(x) for x in (0.123, 0.0128, 0.00042)] == ["12%", "1.3%", "0.042%"]


def test_what_hardly_changes_does_not_stand_out():
    row = {"shown": True, "clear": True, "ratio": 1.01, "decision": True, "event": "1 stop"}
    row |= {"with_target": 0.634, "in_general": 0.628, "importance": 0.6}
    found = {"probability": {"value": 0.8, "low": 0.79, "high": 0.81}, "reached": 4000}
    told = answers.sentences(found | {"events": pd.DataFrame([row])}, EXPLAIN, 6)
    assert "Nothing stands out" in told[1]
    row |= {"with_target": 0.75, "importance": 12.2}
    told = answers.sentences(found | {"events": pd.DataFrame([row])}, EXPLAIN, 6)
    assert "in decisions, 1 stop (75% of those races, against 63% of all)" in told[1]


def test_u3_simulate_is_the_answer_of_race():
    given = {"calibration": AUSTIN, "pace": "race", "races": 300, "seed": 4}
    found = answers.simulate(given, nothing)["cars"].set_index("car")
    race, _ = races.load_race(AUSTIN, files.load_config(AUSTIN))
    counts = monte_carlo.count_races(race, 4, 300)
    direct = monte_carlo.summary(counts, list(race.places.index))
    for name in ("position", "win", "podium", "stops", "finish"):
        np.testing.assert_array_equal(found[name], direct[name].loc[found.index])
    # The retirements are apart, and the rest is counted race by race.
    shares, size = np.array(found["positions"].tolist()), len(found)
    np.testing.assert_allclose(shares.sum(axis=1) + found["out"], 1)
    np.testing.assert_allclose(found["out"], 1 - found["finish"])
    played = simulate(*monte_carlo.set_up(race, 4, np.arange(300)), 4, np.arange(300))
    for i, car in enumerate(race.config["lap_time"]["base"]["cars"]):
        ran = played.position[played.finished[:, i], i]
        mine = np.array(found.loc[car, "positions"])
        np.testing.assert_allclose(mine, [(ran == place).mean() * len(ran) / 300 for place in range(1, size + 1)])
    whole = pd.DataFrame(counts.position / 300, race.places.index).loc[found.index].to_numpy()
    assert (shares <= whole + 1e-12).all() and shares[0, -1] < whole[0, -1]
    np.testing.assert_allclose(shares[:, :10].sum(axis=1), found["in_points"])
    assert found["position"].is_monotonic_increasing


# U4


@pytest.mark.parametrize(
    "change",
    [
        {"calibration": "../configs/2026_austin"},
        {"calibration": "2026_nowhere"},
        {"calibration": "known_limits"},
        {"car": "999"},
        {"car": "63; drop"},
        {"car": "87"},  # without a pace in its own race
        {"target": "23"},
        {"target": "../x"},
        {"races": "0"},
        {"races": "100000000"},
        {"races": "1e5"},
        {"seed": "-1"},
        {"seed": "4294967295"},
        {"pace": "fast"},
        {"other": "1"},
    ],
)
def test_u4_wrong_values_are_refused(change, ask, results):
    status, found = ask("/api/jobs", {"tab": "explain", "options": EXPLAIN | change})
    assert status == 400 and found["error"]
    address = "&".join(f"{k}={v}" for k, v in (EXPLAIN | change).items()).replace(" ", "%20")
    assert ask(f"/api/answer?tab=explain&{address}")[0] == 400
    assert ask("/api/job")[1]["state"] == "idle" and not results.exists()


def test_u4_a_missing_option_and_what_is_not_json_are_refused(ask):
    assert ask("/api/jobs", {"tab": "explain", "options": {"calibration": AUSTIN}})[0] == 400
    assert ask("/api/jobs", {"tab": "explain", "options": [1]})[0] == 400
    assert ask("/api/jobs", {"tab": "nothing", "options": {}})[0] == 404
    assert ask("/api/jobs", "{not json")[0] == 400
    assert ask("/api/jobs", "[1]")[0] == 400
    assert ask("/api/jobs", {"options": "x" * 20_000})[0] == 400
    assert ask("/api/jobs", {}, **{"Content-Type": "text/plain"})[0] == 400


@pytest.mark.parametrize(
    "path", ["/../server.py", "/%2e%2e/server.py", "/tabs", "/server.py", "/api/nothing", "/style"]
)
def test_u4_only_the_files_of_the_page_are_served(path, ask):
    assert ask(path)[0] == 404


def test_u4_only_its_own_page_can_ask(ask):
    assert ask("/", raw=True)[0] == 200
    assert ask("/api/catalog", Host="evil.example")[0] == 403
    assert ask("/api/jobs", {"tab": "map", "options": {}}, Origin="http://evil.example")[0] == 403
    assert server.HOST == "127.0.0.1"


def test_u4_phone_accepts_only_its_tailscale_name(ask, results):
    mine = "laptop.tailnet.ts.net"
    # Without --phone, even the exact Tailscale name is refused.
    assert ask("/api/catalog", Host=mine)[0] == 403
    assert ask("/api/catalog", Host=mine, Origin=f"https://{mine}")[0] == 403

    running = server.create(0, phone_host=f"{mine}.")
    assert running.server_address[0] == "127.0.0.1"
    threading.Thread(target=running.serve_forever, daemon=True).start()
    port = running.server_address[1]

    def send(path, body=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        if body is not None:
            headers = {"Content-Type": "application/json"} | headers
            body = json.dumps(body)
        connection.request("GET" if body is None else "POST", path, body, headers)
        response = connection.getresponse()
        response.read()
        connection.close()
        return response.status

    try:
        # The right name passes, with no Origin or with https://<name>.
        assert send("/api/catalog", Host=mine) == 200
        assert send("/api/catalog", Host=mine, Origin=f"https://{mine}") == 200
        assert send("/api/cancel", {}, Host=mine, Origin=f"https://{mine}") == 200
        # Localhost still works.
        assert send("/api/catalog", Host=f"127.0.0.1:{port}", Origin=f"http://127.0.0.1:{port}") == 200
        # Another .ts.net name is refused.
        assert send("/api/catalog", Host="other.tailnet.ts.net") == 403
        assert send("/api/catalog", Host="other.tailnet.ts.net", Origin="https://other.tailnet.ts.net") == 403
        # A wrong Origin is refused (including http:// instead of https:// or mismatched host).
        assert send("/api/catalog", Host=mine, Origin=f"http://{mine}") == 403
        assert send("/api/catalog", Host=mine, Origin="https://other.tailnet.ts.net") == 403
        assert send("/api/catalog", Host=mine, Origin="https://evil.example") == 403
        assert send("/api/catalog", Host=f"127.0.0.1:{port}", Origin=f"https://{mine}") == 403
    finally:
        running.shutdown()
        running.server_close()

    # Wildcards and empty names are never accepted.
    for bad in ("", ".", "*.ts.net", "a b.ts.net", "laptop.ts.net:443"):
        srv = server.create(0, phone_host=bad)
        try:
            assert srv.RequestHandlerClass.phone_host is None
        finally:
            srv.server_close()


def test_u4_tailscale_host_reads_dns_name_and_handles_missing_or_disconnected(monkeypatch):
    class Done:
        def __init__(self, returncode, stdout):
            self.returncode, self.stdout = returncode, stdout

    calls = []

    def fake_run(cmd, **_):
        calls.append(cmd)
        return Done(0, json.dumps({"BackendState": "Running", "Self": {"DNSName": "my-mac.tail.ts.net."}}))

    monkeypatch.setattr(server.subprocess, "run", fake_run)
    assert server.tailscale_host() == ("my-mac.tail.ts.net", None)
    assert calls == [["tailscale", "status", "--json"]]

    monkeypatch.setattr(server.subprocess, "run", lambda *_, **__: Done(0, json.dumps({"BackendState": "Stopped", "Self": {"DNSName": "my-mac.tail.ts.net."}})))
    host, reason = server.tailscale_host()
    assert host is None and "not connected" in reason

    monkeypatch.setattr(server.subprocess, "run", lambda *_, **__: Done(1, ""))
    host, reason = server.tailscale_host()
    assert host is None and "not connected" in reason

    def missing(*_, **__):
        raise FileNotFoundError

    monkeypatch.setattr(server.subprocess, "run", missing)
    host, reason = server.tailscale_host()
    assert host is None and "not installed" in reason


# U5


def test_u5_one_calculation_at_a_time_that_can_be_cancelled(ask, results, monkeypatch):
    steps, told = threading.Semaphore(0), []

    def slow(_, progress):
        for done in range(100):
            progress(done, 100)
            told.append(done)
            steps.acquire(timeout=10)
        return {"value": 1}

    tab = tabs.Tab("slow", "Slow", "", {"calibration": options.calibration}, slow)
    monkeypatch.setattr(server, "TABS", (tab,))
    order = {"tab": "slow", "options": {"calibration": AUSTIN}}
    assert ask("/api/jobs", order)[1]["state"] == "running"
    status, found = ask("/api/jobs", order)
    assert status == 409 and "another calculation" in found["error"]
    seen = []
    for _ in range(3):
        steps.release()
        time.sleep(0.05)
        seen.append(ask("/api/job")[1]["done"])
    assert seen == sorted(seen) and seen[-1] > seen[0] - 1 and seen[-1] == 3
    ask("/api/cancel", {})
    steps.release()
    assert finished(ask)["state"] == "cancelled"
    assert not results.exists() and ask(f"/api/answer?tab=slow&calibration={AUSTIN}")[0] == 404
    steps.release(200)
    assert ask("/api/jobs", order)[0] == 200  # and another one can start
    assert finished(ask)["state"] == "done"
    assert ask(f"/api/answer?tab=slow&calibration={AUSTIN}")[1]["answer"] == {"value": 1}
    assert ask("/api/latest?tab=slow")[1] == [{"calibration": AUSTIN}]


def test_u5_a_calculation_that_fails_says_why(capsys):
    jobs = Jobs()
    jobs.start({}, lambda progress: 1 / 0)
    for _ in range(100):
        if jobs.now()["state"] != "running":
            break
        time.sleep(0.02)
    assert jobs.now()["state"] == "failed" and "ZeroDivisionError" in jobs.now()["error"]
    held = threading.Event()
    jobs.start({}, lambda progress: held.wait(10))
    with pytest.raises(Busy):
        jobs.start({}, nothing)
    held.set()


# U6


def test_u6_a_result_is_out_of_date_when_the_config_or_the_code_changes(
    results, tmp_path, monkeypatch
):
    root = tmp_path / "project"
    for folder in ("pitwall", "ui", "configs"):
        ignored = shutil.ignore_patterns("__pycache__")
        shutil.copytree(store.ROOT / folder, root / folder, ignore=ignored)
    monkeypatch.setattr(store, "ROOT", root)
    monkeypatch.setattr(files, "CONFIG_DIR", root / "configs")
    given = {"calibration": AUSTIN}
    store.save("one", given, store.fingerprint(AUSTIN), {"value": np.float64(1.5)})
    assert store.load("one", given)["changed"] == []
    (root / "ui" / "static" / "style.css").write_text("")  # it calculates nothing
    (root / "configs" / "2026_catalunya.yaml").write_text("other: 1")
    assert store.load("one", given)["changed"] == []
    for path, part in (
        (root / "configs" / f"{AUSTIN}.yaml", "config"),
        (root / "pitwall" / "car.py", "code"),
    ):
        before = path.read_text()
        path.write_text(before + "\n# changed\n")
        found = store.load("one", given)
        assert found["changed"] == [part] and found["answer"] == {"value": 1.5}
        path.write_text(before)
    assert store.load("one", given)["changed"] == []


# U12


def test_u12_a_server_older_than_its_page_says_that_it_must_be_restarted(ask, results, tmp_path, monkeypatch):
    assert ask("/api/fresh")[1] is True
    root = tmp_path / "project"
    for folder in ("pitwall", "ui"):
        shutil.copytree(store.ROOT / folder, root / folder, ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setattr(store, "ROOT", root)
    assert ask("/api/fresh")[1] is True
    (root / "ui" / "static" / "app.js").write_text("")  # the page is read from disk each time
    assert ask("/api/fresh")[1] is True
    (root / "ui" / "gaps.py").write_text("")
    assert ask("/api/fresh")[1] is False
    order = {"tab": "simulate", "options": {"calibration": AUSTIN, "pace": "race", "races": 100, "seed": 1}}
    status, found = ask("/api/jobs", order)
    assert status == 400 and found["error"] == server.RESTART and not results.exists()
    # A server from before this question answers 404, which the page reads as the same.
    page = (server.STATIC / "app.js").read_text()
    assert 'await ask("fresh")' in page and server.RESTART.split(": ")[1] in page


# U7


def test_u7_a_new_tab_is_a_file_and_a_line(ask, tmp_path, monkeypatch):
    page = tmp_path / "static"
    shutil.copytree(server.STATIC, page)
    (page / "tabs" / "whatif.js").write_text("export default function open() {}")
    line = tabs.Tab(
        "whatif", "What if", "Says.", {"calibration": options.calibration}, lambda *_: {"x": 1}
    )
    monkeypatch.setattr(server, "STATIC", page)
    monkeypatch.setattr(server, "TABS", (*tabs.TABS, line))
    assert ask("/api/catalog")[1]["tabs"][-1]["title"] == "What if"
    assert ask("/tabs/whatif.js", raw=True)[0] == 200
    assert ask("/api/jobs", {"tab": "whatif", "options": {"calibration": AUSTIN}})[0] == 200
    assert finished(ask)["state"] == "done"
    assert ask(f"/api/answer?tab=whatif&calibration={AUSTIN}")[1]["answer"] == {"x": 1}


def test_u7_every_tab_has_its_file():
    assert {p.stem for p in (server.STATIC / "tabs").glob("*.js")} == {
        tab.name for tab in tabs.TABS
    }


# U8


def test_u8_pitwall_never_imports_from_ui():
    for path in (store.ROOT / "pitwall").rglob("*.py"):
        assert not re.search(r"^\s*(from|import) ui\b", path.read_text(), re.MULTILINE), path


ALLOWED_EXTERNAL_LINKS = {
    "http://www.w3.org/2000/svg",
    "https://github.com/G-HidalgoG/F1_Sim",
    "https://openf1.org",
    "https://github.com/jolpica/jolpica-f1",
    "https://creativecommons.org/licenses/by-nc-sa/4.0/",
}


def test_u8_the_page_loads_nothing_from_outside_and_names_no_circuit_or_driver():
    circuits = catalog.everything()
    names = {driver["name"] for one in circuits for driver in one["drivers"]}
    names |= {one["race"].split("_", 1)[1] for one in circuits}
    for path in server.STATIC.rglob("*"):
        if path.is_file():
            content = path.read_text()
            links = set(re.findall(r"https?://[^\"'\s)]+", content))
            assert links <= ALLOWED_EXTERNAL_LINKS, path
            assert not re.search(r"(?:src=|url\(|fetch\(|<link[^>]+href=)[\"']?https?://", content), path
            assert not [
                name for name in names if re.search(rf"\b{name}\b", content, re.IGNORECASE)
            ], path


# U10


def test_u10_the_gaps_are_those_of_the_simulated_race(ask):
    given = {"calibration": AUSTIN, "pace": "race", "seed": 4, "scenario": 7}
    status, found = ask("/api/gaps?" + "&".join(f"{k}={v}" for k, v in given.items()))
    race, _ = races.load_question(AUSTIN, files.load_config(AUSTIN), "race")
    table = monte_carlo.one_race(race, 4, 7)
    picture = files.json_ready(story.picture(table, race.places))
    assert status == 200 and found["position"] == json.loads(json.dumps(picture["position"]))
    times = table.pivot(index="lap", columns="car", values="H")
    for car, gaps in found["gap"].items():
        mine = times[int(car)].dropna()
        ahead = times.min(axis=1).loc[mine.index]
        np.testing.assert_allclose(gaps, mine - ahead, atol=1e-9)
        assert all((gap == 0) == (place == 1) for gap, place in zip(gaps, found["position"][car]))
    for change in ({"scenario": -1}, {"scenario": "x"}, {"pace": "fast"}, {"other": 1}):
        address = "&".join(f"{k}={v}" for k, v in (given | change).items())
        assert ask(f"/api/gaps?{address}")[0] == 400


# U11


def test_u11_the_fonts_are_served_and_have_their_license(ask):
    fonts = sorted(server.FONTS.glob("*.ttf"))
    asked = re.findall(r'url\("fonts/([^"]+)"\)', (server.STATIC / "style.css").read_text())
    assert sorted(asked) == [font.name for font in fonts] and len(fonts) == 2
    for font in fonts:
        license_of = font.with_name(f"{font.stem}-OFL.txt")
        assert "SIL OPEN FONT LICENSE" in license_of.read_text().upper()
    assert ask("/fonts/Anybody-OFL.txt")[0] == ask("/fonts/../server.py")[0] == 404


def test_u11_every_colour_is_in_the_style_sheet():
    for path in server.STATIC.rglob("*"):
        if path.is_file() and path.name != "style.css":
            assert not re.findall(r"#[0-9a-fA-F]{3,8}\b|\brgba?\(", path.read_text()), path


def test_the_page_names_no_engine():
    for one in catalog.everything():
        assert not re.search(r"\bM[0-5]\b|base policy", " ".join(one["limits"]))
    for path in server.STATIC.rglob("*.js"):
        assert not re.search(r"\bM[0-5]\b(?! \d)|base policy|its pace", path.read_text()), path


# U9


def test_a_car_that_passes_and_retires_on_the_same_lap_can_be_told():
    """It happens in real races, where a retired car keeps its place on its last lap."""
    race = {
        "laps": 3,
        "grid": {1: 1, 2: 2},
        "position": {1: [1, 2, 1], 2: [2, 1]},
        "compound": {1: ["HARD"] * 3, 2: ["HARD"] * 2},
        "stops": {1: [], 2: []},
        "retired": {2: 2},
        "track": [0, 0, 0],
    }
    assert "is passed by car 2" in " ".join(moment["text"] for moment in story.tell(race, 1))


@pytest.mark.parametrize("name", catalog.calibrations())
def test_the_race_of_every_circuit_can_be_opened(name):
    if catalog.describe(name) is None:
        pytest.skip("its race is not stored")
    for driver in catalog.describe(name)["drivers"][:6]:
        race = answers.real_race(name, driver["car"])["race"]
        assert all(len(race["age"][car]) == len(laps) for car, laps in race["position"].items())


def test_a_place_changed_by_entering_the_pits_is_not_a_pass_on_track():
    """A real car loses time before the line on the lap that ends in the pits, one before its stop."""
    race = {
        "laps": 3,
        "grid": {1: 2, 2: 1},
        "position": {1: [2, 1, 1], 2: [1, 2, 2]},
        "compound": {1: ["HARD"] * 3, 2: ["HARD"] * 3},
        "stops": {1: [], 2: [3]},
        "retired": {},
        "track": [0, 0, 0],
    }
    assert story.changes(race, 1, 2)[0]["why"] == "track"
    assert story.changes(race | {"enters": {2: [2]}}, 1, 2)[0]["why"] == "rival stop"
    for name in catalog.calibrations():
        if catalog.describe(name) is None:
            continue
        table = files.load_lap_table(catalog.race_of(name))
        entering = set(table.loc[table["pit_entry"] | table["pit_exit"], ["car", "lap"]].itertuples(index=False, name=None))
        car = catalog.describe(name)["drivers"][5]["car"]
        for moment in answers.real_race(name, car)["moments"]:
            for change in moment.get("changes", []):
                pits = {(change["car"], moment["lap"]), (moment["car"], moment["lap"])} & entering
                assert change["why"] != "track" or not pits


def test_the_real_race_is_the_one_stored():
    found = answers.real_race(AUSTIN, CAR)
    race, table = found["race"], files.load_lap_table(AUSTIN)
    official = files.load_raw(AUSTIN)["jolpica_laps"].merge(
        files.load_raw(AUSTIN)["results"][["driver_id", "driver_number"]]
    )
    for car, rows in official.groupby("driver_number"):
        rows = rows.sort_values("lap_number")
        mine = race["position"][car]
        assert len(mine) == len(rows)
        assert np.mean(np.array(mine) == rows["position"].to_numpy()) > 0.95, car
    assert set(race["retired"]) == {43, 77, 87} and race["grid"][CAR] == 6
    assert race["stops"][CAR] == table.query("car == @CAR and pit_exit")["lap"].tolist() == [23]
    assert found["moments"][-1]["text"].startswith("Finishes 8th after 56 laps")
    assert race["track"][50:53] == [1, 1, 1]
    assert race["age"][CAR][20:24] == [21, 22, 1, 2]  # laps done at the end of laps 21 to 24
    assert [one["status"] for one in race["neutral"]] == [1, 1]


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_u9_nothing_from_later_is_drawn(tmp_path):
    """The functions of the page give the same with the whole race and with one cut at that moment, where
    everything from later is replaced."""
    for name in ("race_view.js", "lib.js", "moment.js"):
        shutil.copy(server.STATIC / name, tmp_path / name)
    (tmp_path / "package.json").write_text('{"type": "module"}')
    found = files.json_ready(answers.real_race(AUSTIN, CAR))
    (tmp_path / "race.json").write_text(json.dumps(found))
    (tmp_path / "try.js").write_text(TRY)
    ran = subprocess.run(
        ["node", "try.js"], check=False, cwd=tmp_path, capture_output=True, text=True, timeout=60
    )
    assert ran.returncode == 0, ran.stderr
    assert json.loads(ran.stdout) == {"moments": 60, "whole": True}


TRY = """
import { readFileSync } from "fs";
import assert from "assert";
import { visible, toldUntil } from "./race_view.js";
import { gapAt, momentAt, startsOf } from "./moment.js";
const { race, moments } = JSON.parse(readFileSync("race.json"));
const end = Math.max(...Object.values(race.crossed).flat());
let tried = 0;
for (let i = 0; i < 60; i++) {
  const now = (end * i) / 59 - (i === 59 ? 1 : 0);
  const cut = structuredClone(race);
  const done = {};
  for (const car of Object.keys(race.position)) {
    done[car] = race.crossed[car].filter((second) => second <= now).length;
    for (let lap = done[car]; lap < race.position[car].length; lap++) {
      cut.position[car][lap] = 99;
      cut.compound[car][lap] = "LATER";
      cut.crossed[car][lap] = 1e9 + lap;
    }
    cut.age[car] = race.age[car].map((age, lap) => (lap < done[car] ? age : 99));
    cut.stops[car] = race.stops[car].filter((lap) => lap <= done[car]).concat(1000);
    if (race.out_at[car] > now) cut.out_at[car] = 1e9;
  }
  const leader = Math.max(...Object.values(done));
  cut.track = race.track.map((status, lap) => (lap < leader ? status : 2));
  assert.deepStrictEqual(visible(cut, now), visible(race, now));
  cut.neutral = race.neutral.filter((one) => one.from <= now).map((one) => (one.to > now ? { ...one, to: null } : one));
  // The panels: an advice every 90 s, and the team stops for hards on the laps when it really did.
  const starts = startsOf(race, 63), decisions = starts.slice(1).map((second, i) => ({ lap: i + 2, at: second - 30, team: race.stops[63].includes(i + 2) ? 3 : 0 }));
  const known = decisions.filter((one) => one.at <= now).map((one) => (starts[one.lap - 1] <= now ? one : { ...one, team: 2 }));
  const whole = momentAt({ race, decisions, car: 63, starts }, now), running = starts.findLastIndex((second) => second <= now);
  cut.compound[63][running] = race.compound[63][running]; // the tyres are seen when the lap starts
  cut.age[63][running] = race.age[63][running]; // and with them, the laps they had
  if (race.stops[63].includes(running + 1)) cut.stops[63].push(running + 1);
  const less = momentAt({ race: cut, decisions: known, car: 63, starts: starts.map((second) => (second <= now ? second : 1e9)) }, now);
  if (whole.one && !whole.known) whole.one = less.one = null; // what the team did is in it, but `known` hides it
  assert.deepStrictEqual(less, whole);
  for (const car of Object.keys(done)) if (done[car]) assert.strictEqual(gapAt(cut, car, done[car]), gapAt(race, car, done[car]));
  const lap = starts.findLastIndex((second) => second <= now) + 1;
  assert.strictEqual(whole.stops.length, race.stops[63].filter((one) => one <= lap).length);
  assert.strictEqual(whole.tyre.compound, race.compound[63][lap - 1]);
  if (!whole.finished) assert.strictEqual(whole.tyre.age, race.age[63][lap - 1] - 1);
  for (const moment of toldUntil(race, moments, 63, now)) {
    assert(moment.lap <= leader);
    const last = [...moment.text.matchAll(/[Ll]aps? (\\d+)(?: to (\\d+))?/g)].map((m) => Number(m[2] || m[1]));
    assert(Math.max(0, ...last) <= leader, moment.text);
    if (moment.kind !== "track") assert(race.crossed[moment.car][moment.lap - 1] <= now);
  }
  tried += 1;
}
// A car that will not come back is not out until it has been silent for long enough.
for (const car of Object.keys(race.retired)) {
  const heard = race.crossed[car].at(-1), out = (now) => visible(race, now).out.includes(Number(car));
  assert(heard + 60 < race.out_at[car] && !out(heard + 1) && !out(race.out_at[car] - 1) && out(race.out_at[car]));
}
const all = visible(race, null);
console.log(JSON.stringify({ moments: tried, whole: all.position[63].length === race.position[63].length && all.out.length === 3 }));
"""


# U13, U14: functions of the page, run with Node


def run_in_page(tmp_path, script, **given):
    """Run a script next to a copy of the page, with the values given as JSON files, and read what it prints."""
    page = tmp_path / "page"
    shutil.copytree(server.STATIC, page, dirs_exist_ok=True)
    (page / "package.json").write_text('{"type": "module"}')
    (page / "try.js").write_text(script)
    for name, value in given.items():
        (page / f"{name}.json").write_text(json.dumps(files.json_ready(value)))
    ran = subprocess.run(["node", "try.js"], check=False, cwd=page, capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    return ran.stdout


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


@needs_node
def test_u13_the_table_of_simulate_in_the_order_of_the_grid(tmp_path):
    run_in_page(tmp_path, ORDER)


@needs_node
def test_u14_gap_and_interval_with_lapped_and_retired_cars(tmp_path):
    run_in_page(tmp_path, GAPS)


@needs_node
def test_u12_no_false_or_undefined_in_the_standings_and_a_dash_without_gaps(tmp_path):
    """With a page of a few lines, that joins what is written in it as a browser does."""
    race = answers.real_race(AUSTIN, CAR)["race"]
    run_in_page(tmp_path, STANDINGS, race=race)


STANDINGS = """
import { readFileSync } from "fs";
import assert from "assert";
import { standings } from "./standings.js";
import { visible } from "./race_view.js";
import { gapsAt } from "./moment.js";
class Piece {
  children = []; attributes = {}; classList = { toggle() {} };
  append(...some) { this.children.push(...some.map((one) => (one instanceof Piece ? one : String(one)))); }
  replaceChildren(...some) { this.children = []; this.append(...some); }
  insertBefore(one) { this.children = this.children.filter((other) => other !== one).concat(one); }
  setAttribute(name, value) { this.attributes[name] = value; }
  addEventListener(name, act) { this[name] = act; }
  querySelector() { return null; }
  get firstElementChild() { return this.children.find((one) => one instanceof Piece); }
  get words() { return this.children.map((one) => (one instanceof Piece ? one.words : one)).join(" "); }
}
globalThis.document = { createElement: () => new Piece(), createElementNS: () => new Piece() };
globalThis.matchMedia = () => ({ matches: true });
const race = JSON.parse(readFileSync("race.json")), circuit = { drivers: [] };
const now = race.crossed[63][39], lapped = [], show = (options) => {
  const table = standings({ race, car: 63, circuit, onpick() {}, ...options });
  table.show(visible(race, now), 63);
  assert(!/false|undefined|null|NaN|object/.test(table.host.words), table.host.words);
  return table;
};
for (const ages of [false, true]) {
  const known = show({ ages, gaps: (car, lap, out) => gapsAt(race.crossed, car, lap, out) });
  assert.match(known.host.words, /Leader.*\\+1 lap.*Out, lap 35.*Out, lap 24/);
  known.host.children[0].children.find((one) => one.click).click(); // the header of the gap
  assert.match(known.host.words, /Interval/);
  assert(!known.host.words.includes("Leader"));
  known.host.children[0].children.find((one) => one.click).click();
  const rows = show({ ages, gaps: () => null }).host.children[1].children;
  assert.strictEqual(rows.filter((row) => row.children[0].children[2].words === "–").length, 20); // and two are out
}
"""

# U15


def test_u15_the_exit_is_the_one_of_the_engine(results, monkeypatch):
    """Same place and same neighbours as the stored decisions take from `after_pitting`, and gaps from the same state.
    Lap 23 is under green and lap 52 under a VSC, when a stop costs less."""
    moments, some = tracking.decision_moments, [23, 40, 52]
    raw, config, _ = races.load_before_race(AUSTIN, files.load_config(AUSTIN))
    cars, every = list(config["lap_time"]["base"]["cars"]), moments(raw, CAR)
    mean = policies.mean_parameters(config, 56)
    kept, losses = {}, {}
    for lap in some:
        known = tracking.known_at(raw, every[lap])
        table = calibration.build_lap_table(AUSTIN, known)
        state = tracking.track(known, table, cars, CAR, lap, every, mean).state
        losses[lap] = mean.typical_loss[0, state.z[0]]
        kept[lap] = analysis.around(state, cars, CAR, losses[lap])
        out = tracking.after_pitting(state, cars.index(CAR), losses[lap], cars)
        place = {one["place"]: one["car"] for one in kept[lap]}
        mine = next(one for one in kept[lap] if one["car"] == CAR)
        assert (mine["place"], mine["gap"]) == (out["position"], 0)
        assert (place.get(mine["place"] - 1), place.get(mine["place"] + 1)) == (out["ahead"], out["behind"])
        assert len(kept[lap]) == int(state.alive[0].sum()) and len(kept[lap]) > 5
        for one in kept[lap]:
            own, other = state.H[0, cars.index(CAR)], state.H[0, cars.index(one["car"])]
            assert one["car"] == CAR or one["gap"] == pytest.approx(other - own - losses[lap])
            assert state.alive[0, cars.index(one["car"])]
    assert losses[52] < losses[23] == losses[40]
    whole = Laps(every, some)
    monkeypatch.setattr(tracking, "decision_moments", lambda raw, car: whole)
    found = analysis.exits(AUSTIN, CAR)
    assert found == {str(lap): files.json_ready(kept[lap]) for lap in some}
    assert analysis.exits(AUSTIN, CAR) == found  # the second time, from the disk
    assert store.latest("exits") == [{"calibration": AUSTIN, "car": str(CAR)}]


def test_u15_the_clean_laps_are_those_of_the_stored_race():
    found, table = analysis.laps(AUSTIN), files.load_lap_table(AUSTIN).set_index(["car", "lap"])
    for car, laps in found.items():
        for lap, (seconds, clean) in enumerate(zip(laps["time"], laps["clean"]), 1):
            row = table.loc[(car, lap)]
            assert seconds == row["lap_time_s"]
            assert clean == (lap > 1 and row["track_status"] == "green" and not row["pit_entry"] and not row["pit_exit"])
    # Russell: enters the pits on lap 22, leaves them on 23, a VSC on 2 and from 51 to 53, and yellow flags.
    assert [lap for lap in range(1, 57) if not found[CAR]["clean"][lap - 1]] == [
        *(1, 2, 3, 4, 22, 23, 25, 50, 51, 52, 53)
    ]


@needs_node
def test_u15_the_analysis_of_a_real_race(tmp_path):
    found = answers.real_race(AUSTIN, CAR)
    table = files.load_lap_table(AUSTIN)
    pace = {}
    for lap, last in ((21, [19, 20, 21]), (24, [24]), (40, [38, 39, 40])):  # on 24, only one since his stop
        mine = table[(table["car"] == CAR) & table["lap"].isin(last)]
        pace[lap] = {"mean": mine["lap_time_s"].mean(), "last": mine["lap_time_s"].iloc[-1], "few": len(last) < 3}
    # Expected battle table for three laps of Russell in Austin, from the stored lap table.
    battle_ref = {}
    for lap in (21, 24, 40):
        at = table.loc[(table["car"] == CAR) & (table["lap"] == lap), "H"].iloc[0]
        seen = table[table["H"].notna() & (table["H"] <= at)]
        latest = seen.sort_values("lap").groupby("car").last()
        out_now = {c for c, t in found["race"]["out_at"].items() if t <= at}
        running = latest[~latest.index.isin(out_now)]
        running = running.sort_values(["lap", "H"], ascending=[False, True])
        own = list(running.index).index(CAR)
        near = running.iloc[max(0, own - 2) : own + 3]
        battle_ref[lap] = []
        for other, row in near.iterrows():
            place = list(running.index).index(other) + 1
            common = int(min(latest.loc[CAR, "lap"], row["lap"]))
            gap = float(
                table.loc[(table["car"] == other) & (table["lap"] == common), "H"].iloc[0]
                - table.loc[(table["car"] == CAR) & (table["lap"] == common), "H"].iloc[0]
            )
            ahead = place < own + 1
            swapped = other != CAR and ((ahead and gap > 0) or (not ahead and gap < 0))
            battle_ref[lap].append(
                {
                    "car": int(other),
                    "place": place,
                    "gap": 0.0 if other == CAR else (None if swapped else gap),
                    "last": float(row["lap_time_s"]),
                    "compound": str(row["compound"]).upper(),
                    "age": int(row["tyre_age"]) + 1,
                }
            )
    run_in_page(tmp_path, ANALYSIS, race=found["race"], laps=analysis.laps(AUSTIN), pace=pace, battle_ref=battle_ref)


ANALYSIS = r"""
import { readFileSync } from "fs";
import assert from "assert";
import { visible } from "./race_view.js";
import { battle, battleAround, battleWords, lastLap, lostByLap, meeting, paceOf, recentLaps } from "./analysis.js";
import { inWords } from "./panels/stop_now.js";
import { clock } from "./lib.js";
const [race, laps, pace, battleRef] = ["race", "laps", "pace", "battle_ref"].map((name) => JSON.parse(readFileSync(`${name}.json`)));
const near = (a, b) => assert(Math.abs(a - b) < 1e-6, `${a} ${b}`);
const after = (car, lap) => visible(race, race.crossed[car][lap - 1]);

// Three laps, against the stored data.
for (const [lap, { mean, last, few }] of Object.entries(pace)) {
  const found = paceOf({ laps, shown: after(63, Number(lap)), car: 63 });
  near(found.seconds, mean);
  assert.strictEqual(found.few, few);
  assert.deepStrictEqual(lastLap({ laps, shown: after(63, Number(lap)), car: 63 }), { seconds: last, clean: true });
}
// The stop, its out lap, and the VSC are not clean, and do not count for the pace.
for (const lap of [22, 23, 52]) assert.strictEqual(lastLap({ laps, shown: after(63, lap), car: 63 }).clean, false);
assert.strictEqual(paceOf({ laps, shown: after(63, 23), car: 63 }), null);
assert.deepStrictEqual(paceOf({ laps, shown: after(63, 53), car: 63 }).times, [47, 48, 49].map((lap) => laps[63].time[lap - 1]));

// The battle, with a car that is lapped and one that retires, and nothing from later.
const end = Math.max(...Object.values(race.crossed).flat());
for (const car of [63, 5, 43]) for (let i = 0; i <= 40; i++) {
  const now = (end * i) / 40, cut = structuredClone(race), times = structuredClone(laps);
  for (const other of Object.keys(race.crossed)) race.crossed[other].forEach((second, lap) => {
    if (second > now) { cut.crossed[other][lap] = 1e9 + lap; times[other].time[lap] = 1; times[other].clean[lap] = true; }
  });
  const whole = battle({ race, car, now });
  assert.deepStrictEqual(battle({ race: cut, car, now }), whole);
  const shown = visible(race, now);
  for (const other of Object.keys(race.crossed)) for (const of of [paceOf, lastLap])
    assert.deepStrictEqual(of({ laps: times, shown, car: other }), of({ laps, shown, car: other }));
  whole.forEach(({ lap, ahead, behind, stop }) => {
    if (ahead) assert.strictEqual(race.position[ahead.car][lap - 1], race.position[car][lap - 1] - 1);
    if (behind) assert.strictEqual(race.position[behind.car][lap - 1], race.position[car][lap - 1] + 1);
    assert.strictEqual(stop, race.stops[car].includes(lap));
  });
}
assert.strictEqual(battle({ race, car: 43, now: Infinity }).length, 35);

// The cars that he would meet. The retired one has no later lap, and keeps what was known.
const shown = after(63, 21), exit = [{ car: 81, place: 9, gap: -3.5 }, { car: 63, place: 10, gap: 0 }, { car: 10, place: 11, gap: 0.3 }];
const rows = meeting({ exit, laps, shown, car: 63 }), mean = (car) => paceOf({ laps, shown, car }).seconds;
near(rows[0].slower, mean(81) - mean(63));
assert.strictEqual(rows[1].slower, null);
assert.strictEqual(rows[2].age, shown.age[10].at(-1));
const circuit = { drivers: [{ car: 81, name: "Ahead" }, { car: 63, name: "Him" }, { car: 10, name: "Behind" }] };
const size = Math.abs(rows[0].slower).toFixed(1);
assert.strictEqual(inWords(rows, circuit), `Comes out 10th, 3.5 s behind Ahead, who is ${size} s per lap ${rows[0].slower > 0 ? "slower" : "faster"}.`);
assert.match(inWords(rows.slice(1).map((one) => ({ ...one, place: one.place - 9 })), circuit), /^Comes out 1st, 0.3 s ahead of Behind, who/);
assert.match(inWords([{ ...rows[0], slower: null }, rows[1]], circuit), /cannot be compared yet/);

// The points that each option loses.
const advice = (at, values, close) => ({ lap: at, at, advice: { action: 0, values, close } });
const lost = lostByLap([advice(1, [5, 4.95, 3, null], [1]), advice(2, [1, 2, 3, 4], [])], 1);
assert.strictEqual(lost.length, 1);
near(lost[0].lost[1], 0.05);
assert.deepStrictEqual([lost[0].lost[0], lost[0].lost[3], lost[0].close], [0, null, [1]]);
assert.deepStrictEqual([clock(100.207), clock(99.96, 1), clock(119.96, 1), clock(61.04, 1)], ["1:40.207", "1:40.0", "2:00.0", "1:01.0"]);

// Battle around: three laps of Russell in Austin against the stored data.
for (const [lap, expected] of Object.entries(battleRef)) {
  const shownAt = after(63, Number(lap));
  const got = battleAround({ race, laps, shown: shownAt, car: 63 });
  assert.strictEqual(got.length, expected.length);
  expected.forEach((exp, i) => {
    assert.strictEqual(got[i].car, exp.car);
    assert.strictEqual(got[i].place, exp.place);
    if (exp.gap === null) assert.strictEqual(got[i].gap, null);
    else near(got[i].gap, exp.gap);
    near(got[i].last.seconds, exp.last);
    assert.strictEqual(got[i].compound, exp.compound);
    assert.strictEqual(got[i].age, exp.age);
    const p = paceOf({ laps, shown: shownAt, car: exp.car }), myP = paceOf({ laps, shown: shownAt, car: 63 });
    if (exp.car === 63 || !p || !myP) assert.strictEqual(got[i].slower, null);
    else near(got[i].slower, p.seconds - myP.seconds);
  });
}

// First place, last place, retired car, lapped car, and fewer than 3 clean laps.
const at40 = after(63, 40), running40 = at40.order.filter((one) => !at40.out.includes(one));
const firstCar = running40[0], lastCar = running40.at(-1);
const firstRows = battleAround({ race, laps, shown: at40, car: firstCar });
assert.strictEqual(firstRows.length, 3);
assert.strictEqual(firstRows[0].car, firstCar);
assert.strictEqual(firstRows[0].place, 1);
const drivers = { drivers: running40.map((c) => ({ car: c, name: `Car${c}` })) };
assert.match(battleWords(firstRows, drivers), /^1st, \d+\.\d s ahead of Car\d+/);

const lastRows = battleAround({ race, laps, shown: at40, car: lastCar });
assert.strictEqual(lastRows.length, 3);
assert.strictEqual(lastRows.at(-1).car, lastCar);
assert.strictEqual(lastRows.at(-1).place, running40.length);
assert(!lastRows.some((one) => at40.out.includes(one.car)));
assert(lastRows.at(-1).lapped >= 1); // last car on lap 40 in Austin is lapped
assert.match(battleWords(lastRows, drivers), /behind Car\d+/);

// Retired car: excluded from others, and empty when he himself is out.
assert.deepStrictEqual(battleAround({ race, laps, shown: at40, car: 43 }), []);

// Car without three clean laps (lap 24: only 1 clean lap since stop) and without any clean lap (lap 23).
const at24 = after(63, 24), rows24 = battleAround({ race, laps, shown: at24, car: 63 });
assert.strictEqual(rows24.find((one) => one.mine).pace.few, true);
const at23 = after(63, 23), rows23 = battleAround({ race, laps, shown: at23, car: 63 });
assert.strictEqual(rows23.find((one) => one.mine).pace, null);
assert.match(battleWords(rows23, drivers), /^\d+(?:st|nd|rd|th), \d+\.\d s (?:behind|ahead of) Car\d+\.$/);

// Recent 15 laps chart data: gaps on non-clean laps, and nothing from later.
const recent = recentLaps({ laps, shown: at24, cars: rows24.map((one) => one.car) });
assert.strictEqual(recent.laps.length, 15);
assert.strictEqual(recent.laps.at(-1), at24.leader);
const ownSeries = recent.series.find((one) => one.car === 63);
assert.strictEqual(ownSeries.values[recent.laps.indexOf(22)], null); // pit entry
assert.strictEqual(ownSeries.values[recent.laps.indexOf(23)], null); // pit exit
near(ownSeries.values[recent.laps.indexOf(24)], laps[63].time[23]);

// No looking ahead in battleAround and recentLaps.
const cut40 = structuredClone(race), lapsCut40 = structuredClone(laps), now40 = race.crossed[63][39];
for (const other of Object.keys(race.crossed)) race.crossed[other].forEach((second, idx) => {
  if (second > now40) { cut40.crossed[other][idx] = 1e9 + idx; lapsCut40[other].time[idx] = 1; lapsCut40[other].clean[idx] = true; }
});
assert.deepStrictEqual(battleAround({ race: cut40, laps: lapsCut40, shown: visible(cut40, now40), car: 63 }), battleAround({ race, laps, shown: at40, car: 63 }));
assert.deepStrictEqual(recentLaps({ laps: lapsCut40, shown: visible(cut40, now40), cars: [63] }), recentLaps({ laps, shown: at40, cars: [63] }));
"""

ORDER = """
import assert from "assert";
import { ordered } from "./tabs/simulate.js";
const circuit = {
  drivers: [
    { car: 101, name: "Driver A", grid: null, simulated: true },
    { car: 102, name: "Driver B", grid: 10, simulated: true },
    { car: 103, name: "Driver C", grid: 2, simulated: true },
    { car: 104, name: "Driver D", grid: null, simulated: true },
    { car: 105, name: "Driver E", grid: 9, simulated: true },
    { car: 106, name: "Driver F", grid: 1, simulated: true },
  ],
};
const cars = [
  { car: 101, grid: 1, positions: [0.5] },
  { car: 102, grid: 2, positions: [0.4] },
  { car: 103, grid: 3, positions: [0.3] },
  { car: 104, grid: 4, positions: [0.2] },
  { car: 105, grid: 5, positions: [0.1] },
  { car: 106, grid: 6, positions: [0.0] },
];
const carsBefore = structuredClone(cars), circuitBefore = structuredClone(circuit);
const byFinish = ordered(cars, circuit, "finish");
const byGrid = ordered(cars, circuit, "grid");
assert.notStrictEqual(byFinish, cars);
assert.notStrictEqual(byGrid, cars);
assert.deepStrictEqual(byFinish.map((one) => one.car), [101, 102, 103, 104, 105, 106]);
assert.deepStrictEqual(byGrid.map((one) => one.car), [106, 103, 105, 102, 101, 104]);
assert.deepStrictEqual(cars, carsBefore);
assert.deepStrictEqual(circuit, circuitBefore);
"""

GAPS = """
import assert from "assert";
import { gapsAt, gapWords } from "./moment.js";

const crossed = {
  1: [90, 180, 270, 360],
  2: [92.5, 185, 277.5],
  3: [95, 190.5, 285, 375.5],
  4: [100, 275, 380],
};

// Leader
const leader = gapsAt(crossed, 1, 1);
assert.deepStrictEqual(leader, { gap: 0, interval: null, lapsDown: 0, lapsBehind: null, ahead: null });
assert.strictEqual(gapWords(leader, "gap"), "Leader");
assert.strictEqual(gapWords(leader, "interval"), "–");
assert.deepStrictEqual(gapsAt(crossed, "1", 2), leader);

// Normal car
const normal = gapsAt(crossed, 3, 2);
assert.deepStrictEqual(normal, { gap: 10.5, interval: 5.5, lapsDown: 0, lapsBehind: 0, ahead: 2 });
assert.strictEqual(gapWords(normal, "gap"), "+10.5");
assert.strictEqual(gapWords(normal, "interval"), "+5.5");

// Car one lap down
const lapped = gapsAt(crossed, 4, 2);
assert.deepStrictEqual(lapped, { gap: 95, interval: 84.5, lapsDown: 1, lapsBehind: 0, ahead: 3 });
assert.strictEqual(gapWords(lapped, "gap"), "+1 lap");
assert.strictEqual(gapWords(lapped, "interval"), "+84.5");
assert.strictEqual(gapWords({ gap: 190, interval: 185, lapsDown: 2, lapsBehind: 2, ahead: 1 }, "gap"), "+2 laps");
assert.strictEqual(gapWords({ gap: 190, interval: 185, lapsDown: 2, lapsBehind: 2, ahead: 1 }, "interval"), "+2 laps");

// Car ahead has retired, without and with `out`
const withoutOut = gapsAt(crossed, 3, 3);
assert.deepStrictEqual(withoutOut, { gap: 15, interval: 7.5, lapsDown: 0, lapsBehind: 0, ahead: 2 });
const withOut = gapsAt(crossed, 3, 3, [2]);
assert.deepStrictEqual(withOut, { gap: 15, interval: 15, lapsDown: 0, lapsBehind: 0, ahead: 1 });
const behindRetiredLeader = gapsAt(crossed, 2, 1, [1]);
assert.deepStrictEqual(behindRetiredLeader, { gap: 2.5, interval: null, lapsDown: 0, lapsBehind: null, ahead: null });
assert.strictEqual(gapWords(behindRetiredLeader, "interval"), "–");

// Lap not ended and missing `crossed`
assert.strictEqual(gapsAt(crossed, 2, 4), null);
assert.strictEqual(gapsAt(crossed, 1, 5), null);
assert.strictEqual(gapsAt(crossed, 1, 0), null);
assert.strictEqual(gapsAt(null, 1, 1), null);
assert.strictEqual(gapsAt(undefined, 1, 1), null);
assert.strictEqual(gapWords(null, "gap"), "–");
assert.strictEqual(gapWords(null, "interval"), "–");

// Nothing later than the car's crossing time changes the result
for (const [car, times] of Object.entries(crossed)) {
  for (let lap = 1; lap <= times.length; lap++) {
    const now = times[lap - 1];
    const cut = structuredClone(crossed);
    for (const [other, list] of Object.entries(cut)) {
      cut[other] = list.map((second, i) => (second > now ? 1e6 + i * 10 + Number(other) : second));
    }
    for (const out of [[], [2]]) {
      assert.deepStrictEqual(gapsAt(cut, car, lap, out), gapsAt(crossed, car, lap, out));
      assert.deepStrictEqual(gapsAt(cut, Number(car), lap, out), gapsAt(crossed, car, lap, out));
    }
  }
}
"""


# U16: static export


def test_u16_export_has_every_file_the_page_asks_for_and_matches_russell(tmp_path, results, monkeypatch):
    """Exporting stored results writes every file the page asks for, refuses non-empty non-export
    folders, and produces numbers identical to the program for Russell."""
    moments = tracking.decision_moments
    monkeypatch.setattr(tracking, "decision_moments", lambda raw, car: Laps(moments(raw, car), [2, 23]))
    made_with = store.fingerprint(AUSTIN)

    explain_opts = {"calibration": AUSTIN, "pace": "race", "car": CAR, "target": "podium", "races": 100, "seed": 0}
    sim_opts = {"calibration": AUSTIN, "pace": "race", "races": 100, "seed": 0}
    pw_opts = {"calibration": AUSTIN, "car": CAR, "seed": 0}

    exp_ans = answers.what_has_to_happen(explain_opts, nothing)
    sim_ans = answers.simulate(sim_opts, nothing)
    pw_ans = answers.pitwall(pw_opts, nothing)
    store.save("explain", explain_opts, made_with, exp_ans)
    store.save("simulate", sim_opts, made_with, sim_ans)
    store.save("pitwall", pw_opts, made_with, pw_ans)

    # Refuses a non-empty folder that is not an earlier export.
    not_empty = tmp_path / "occupied"
    not_empty.mkdir()
    (not_empty / "keep.txt").write_text("hello")
    with pytest.raises(ValueError, match="not empty"):
        export.export(not_empty)
    assert (not_empty / "keep.txt").read_text() == "hello"

    out = tmp_path / "demo"
    export.export(out, calibration=AUSTIN, pace="race", races=100, seed=0, targets=["podium"])

    # Static files, relative paths, demo marker, and fonts with their licenses.
    html = (out / "index.html").read_text()
    assert 'data-demo="1"' in html
    assert 'href="style.css"' in html and 'href="page.css"' in html and 'src="app.js"' in html
    for font in server.FONTS.glob("*.ttf"):
        assert (out / "fonts" / font.name).is_file()
        assert (out / "fonts" / f"{font.stem}-OFL.txt").is_file()

    # Every JSON file the page asks for exists under data/.
    cat = json.loads((out / export.static_path("catalog")).read_text())
    assert cat["demo"] is True and [c["calibration"] for c in cat["circuits"]] == [AUSTIN]
    for tab in tabs.TABS:
        latest = json.loads((out / export.static_path("latest", {"tab": tab.name})).read_text())
        assert latest == cat["available"][tab.name] and len(latest) == 1
        for opt in latest:
            assert (out / export.static_path("answer", {"tab": tab.name, **opt})).is_file()

    # Gaps for every explain story, and pitwall race / exits / laps.
    exp_exported = json.loads((out / export.static_path("answer", {"tab": "explain", **explain_opts})).read_text())
    for one in exp_exported["answer"]["races"]:
        gaps_file = out / export.static_path(
            "gaps", {"calibration": AUSTIN, "pace": "race", "seed": 0, "scenario": one["scenario"]}
        )
        assert gaps_file.is_file()
    assert (out / export.static_path("race", {"calibration": AUSTIN, "car": CAR})).is_file()
    assert (out / export.static_path("exits", {"calibration": AUSTIN, "car": CAR})).is_file()
    assert (out / export.static_path("laps", {"calibration": AUSTIN})).is_file()

    # Three numbers of Russell match the program exactly.
    sim_exported = json.loads((out / export.static_path("answer", {"tab": "simulate", **sim_opts})).read_text())
    pw_exported = json.loads((out / export.static_path("answer", {"tab": "pitwall", **pw_opts})).read_text())
    live_exp = server.get_answer({"tab": "explain", **{k: str(v) for k, v in explain_opts.items()}})
    live_sim = server.get_answer({"tab": "simulate", **{k: str(v) for k, v in sim_opts.items()}})
    live_pw = server.get_answer({"tab": "pitwall", **{k: str(v) for k, v in pw_opts.items()}})

    # 1. Russell's podium probability in Explain
    assert exp_exported["answer"]["probability"]["value"] == live_exp["answer"]["probability"]["value"]
    # 2. Russell's expected finish in Simulate
    exp_russell = next(c for c in sim_exported["answer"]["cars"] if c["car"] == CAR)
    live_russell = next(c for c in live_sim["answer"]["cars"] if c["car"] == CAR)
    assert exp_russell["position"] == live_russell["position"]
    # 3. Russell's pitwall advice value on lap 23
    exp_lap23 = next(d for d in pw_exported["answer"]["decisions"] if d["lap"] == 23)
    live_lap23 = next(d for d in live_pw["answer"]["decisions"] if d["lap"] == 23)
    assert exp_lap23["advice"]["values"] == live_lap23["advice"]["values"]

    # Re-exporting over an earlier export succeeds and removes stale files.
    (out / "stale.txt").write_text("old")
    export.export(out, calibration=AUSTIN, pace="race", races=100, seed=0, targets=["podium"])
    assert not (out / "stale.txt").exists() and (out / "index.html").is_file()


@needs_node
def test_u16_static_path_matches_between_python_and_js(tmp_path):
    """The JS `staticPath` in `lib.js` produces the exact same relative paths as Python `export.static_path`."""
    cases = [
        ("catalog", None),
        ("latest", {"tab": "explain"}),
        ("answer", {"tab": "pitwall", "calibration": AUSTIN, "car": 63, "seed": 0}),
        ("gaps", {"calibration": AUSTIN, "pace": "race", "seed": 0, "scenario": 38111}),
        ("exits", {"calibration": AUSTIN, "car": 63}),
    ]
    expected = [export.static_path(ep, given) for ep, given in cases]
    script = """
import { readFileSync } from "fs";
import assert from "assert";
import { staticPath } from "./lib.js";
const { cases, expected } = JSON.parse(readFileSync("check.json"));
cases.forEach(([ep, given], i) => assert.strictEqual(staticPath(ep, given), expected[i]));
"""
    run_in_page(tmp_path, script, check={"cases": cases, "expected": expected})

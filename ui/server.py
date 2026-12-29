"""Local server of the visual interface, with the standard library. It only listens on 127.0.0.1, only
answers to its own page, and checks every value before using it."""

import json
import subprocess
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from pitwall.io import files
from ui import analysis, answers, catalog, gaps, options, store
from ui.jobs import Busy, Jobs
from ui.tabs import MAP, TABS

HOST = "127.0.0.1"
STATIC = Path(__file__).resolve().parent / "static"
FONTS = Path(__file__).resolve().parent / "fonts"
TYPES = {
    ".html": "text/html",
    ".css": "text/css",
    ".js": "text/javascript",
    ".svg": "image/svg+xml",
    ".ttf": "font/ttf",
}
STARTED_WITH = store.code_now(store.ALL_CODE)  # the page is read from disk each time, but the code only once
RESTART = "Restart the server: python main.py ui"
LONGEST = 10_000  # bytes of a request
SAFE = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' blob: data:; style-src 'self' "
    "'unsafe-inline'; font-src 'self' data:; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
}


class NotFound(Exception):
    pass


def tab_called(name):
    """A tab, or the download of the map, by its name."""
    for tab in (*TABS, MAP):
        if tab.name == name:
            return tab
    raise NotFound(f"there is no tab called {str(name)[:40]!r}")


# What the page can ask for. Each function takes the values of the address, still not checked.


def get_catalog(_):
    tabs = [{"name": t.name, "title": t.title, "says": t.says, "options": list(t.options)} for t in TABS]
    return {"tabs": tabs, "circuits": catalog.everything(), "most_races": options.MOST_RACES}


def is_fresh():
    """False if the files have changed since the server started: its page would then be newer than its code."""
    return store.code_now(store.ALL_CODE) == STARTED_WITH


def get_answer(given):
    tab = tab_called(given.pop("tab", None))
    found = store.load(tab.name, options.check(given, tab.options))
    if found is None:
        raise NotFound("it has not been calculated yet")
    return found


def get_latest(given):
    return store.latest(tab_called(given.get("tab")).name)


def get_race(given):
    checked = options.check(given, {"calibration": options.calibration, "car": options.car})
    return files.json_ready(answers.real_race(checked["calibration"], checked["car"]))


def get_gaps(given):
    checks = {"calibration": options.calibration, "pace": options.pace}
    checks |= {"seed": options.seed, "scenario": options.scenario}
    return files.json_ready(gaps.of_race(**options.check(given, checks)))


def get_laps(given):
    return files.json_ready(analysis.laps(options.check(given, {"calibration": options.calibration})["calibration"]))


def get_exits(given):
    checked = options.check(given, {"calibration": options.calibration, "car": options.car})
    return analysis.exits(checked["calibration"], checked["car"])


def get_map(given):
    found = answers.track_map(options.check(given, MAP.options)["calibration"])
    if found is None:
        raise NotFound("the positions of the cars are not stored")
    return found


class Handler(BaseHTTPRequestHandler):
    jobs: Jobs  # set by `serve`
    phone_host: str | None = None
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        self._answer(self._get)

    def do_POST(self):
        self._answer(self._post)

    def _get(self):
        url = urlsplit(self.path)
        given = dict(parse_qsl(url.query, keep_blank_values=True))
        asked = {
            "/api/catalog": get_catalog,
            "/api/answer": get_answer,
            "/api/latest": get_latest,
            "/api/race": get_race,
            "/api/gaps": get_gaps,
            "/api/laps": get_laps,
            "/api/exits": get_exits,
            "/api/map": get_map,
            "/api/job": lambda _: self.jobs.now(),
            "/api/fresh": lambda _: is_fresh(),
        }
        if url.path in asked:
            return asked[url.path](given)
        if url.path.startswith("/api/"):
            raise NotFound("there is nothing at this address")
        return self._file(url.path)

    def _post(self):
        size = self.headers.get("Content-Length", "")
        if not size.isdecimal() or int(size) > LONGEST:
            self.close_connection = True
            raise ValueError("the request is too long or does not say its length")
        body = self.rfile.read(int(size))
        if self.headers.get_content_type() != "application/json":
            raise ValueError("the request must be JSON")
        given = json.loads(body)
        if self.path == "/api/cancel":
            self.jobs.cancel()
            return self.jobs.now()
        if self.path != "/api/jobs":
            raise NotFound("there is nothing at this address")
        if not isinstance(given, dict) or not isinstance(given.get("options"), dict):
            raise ValueError("the request must have a tab and its options")  # noqa: TRY004
        if not is_fresh():
            raise ValueError(RESTART)  # it would be stored as a result of the new code
        tab = tab_called(given.get("tab"))
        checked = options.check(given["options"], tab.options)
        return self.jobs.start({"tab": tab.name, "options": checked}, lambda p: calculate(tab, checked, p))

    def _file(self, path):
        """A file of the page, only if it is one of those inside its folder."""
        wanted = "index.html" if path == "/" else path.lstrip("/")
        known = {p.relative_to(STATIC).as_posix(): p for p in STATIC.rglob("*") if p.suffix in TYPES}
        known |= {f"fonts/{p.name}": p for p in FONTS.glob("*.ttf")}
        if wanted not in known:
            raise NotFound("there is nothing at this address")
        return known[wanted]

    def _answer(self, find):
        try:
            self._check_origin()
            found, status = find(), 200
        except NotFound as error:
            found, status = {"error": str(error)}, 404
        except Busy:
            found, status = {"error": "another calculation is running: wait or cancel it"}, 409
        except PermissionError as error:
            found, status = {"error": str(error)}, 403
        except ValueError as error:
            found, status = {"error": str(error)}, 400
        if isinstance(found, Path):
            body, kind = found.read_bytes(), TYPES[found.suffix]
        else:
            body, kind = json.dumps(found, allow_nan=False).encode(), "application/json"
        if status != 200:
            self.close_connection = True  # what is left of a refused request is not read
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for name, value in SAFE.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _check_origin(self):
        """Another page open in the browser could send requests here, also under another name."""
        mine = f"{HOST}:{self.server.server_address[1]}"
        host, origin = self.headers.get("Host"), self.headers.get("Origin")
        if host == mine and origin in (None, f"http://{mine}"):
            return
        if self.phone_host and host == self.phone_host and origin in (None, f"https://{self.phone_host}"):
            return
        raise PermissionError("only the page of this server can ask for this")

    def log_message(self, *_):
        """Nothing: the terminal is for errors."""


def calculate(tab, checked, progress):
    """Calculate and store. If the files change in the meantime, the result is out of date."""
    made_with = store.fingerprint(checked["calibration"])
    answer = tab.run(checked, progress)
    if tab is not MAP:
        store.save(tab.name, checked, made_with, answer)


def _valid_host(name: str | None) -> str | None:
    """An exact hostname without trailing dot, wildcards, port, path, or whitespace."""
    if not isinstance(name, str):
        return None
    clean = name.rstrip(".")
    if not clean or any(ch in clean for ch in "*/:?# \t\r\n"):
        return None
    return clean


def tailscale_host() -> tuple[str | None, str | None]:
    """Read this computer's Tailscale DNS name from `tailscale status --json` without touching its config."""
    try:
        ran = subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True, timeout=5, check=False)
    except FileNotFoundError:
        return None, "Tailscale is not installed; opening only on this computer."
    except (OSError, subprocess.TimeoutExpired):
        return None, "Tailscale is not connected; opening only on this computer."
    try:
        data = json.loads(ran.stdout) if ran.returncode == 0 else None
    except json.JSONDecodeError:
        data = None
    if not isinstance(data, dict) or data.get("BackendState") not in (None, "Running"):
        return None, "Tailscale is not connected; opening only on this computer."
    name = _valid_host((data.get("Self") or {}).get("DNSName"))
    if not name:
        return None, "Tailscale is not connected; opening only on this computer."
    return name, None


def create(port: int, phone_host: str | None = None) -> ThreadingHTTPServer:
    handler = type("Handler", (Handler,), {"jobs": Jobs(), "phone_host": _valid_host(phone_host)})
    return ThreadingHTTPServer((HOST, port), handler)


def serve(port: int, open_browser: bool = True, phone: bool = False) -> None:
    phone_host = None
    if phone:
        phone_host, reason = tailscale_host()
        if reason:
            print(reason, flush=True)
    with create(port, phone_host=phone_host) as server:
        address = f"http://{HOST}:{server.server_address[1]}/"
        print(f"The interface is open at {address}  (Ctrl+C to close it)", flush=True)
        if phone_host:
            print(f"Also on your phone at https://{phone_host}/", flush=True)
        if open_browser:
            webbrowser.open(address)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print()

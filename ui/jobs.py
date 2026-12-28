"""One long calculation at a time, in a thread, with its progress and a way to stop it."""

import threading
import time
import traceback


class Cancelled(Exception):
    pass


class Busy(Exception):
    pass


class Jobs:
    def __init__(self):
        self._lock, self._cancel = threading.Lock(), threading.Event()
        self._now = {"id": 0, "state": "idle"}

    def start(self, what: dict, work) -> dict:
        """Run `work(progress)` if nothing else is running. `what` describes it, for the page."""
        with self._lock:
            if self._now["state"] == "running":
                raise Busy
            self._cancel.clear()
            number = self._now["id"] + 1
            self._now = what | {"id": number, "state": "running", "done": 0, "total": None}
            self._started = time.monotonic()
        threading.Thread(target=self._run, args=(work,), daemon=True).start()
        return self.now()

    def now(self) -> dict:
        with self._lock:
            found = dict(self._now)
        if found["state"] == "running":
            found["seconds"] = round(time.monotonic() - self._started, 1)
        return found

    def cancel(self) -> None:
        self._cancel.set()

    def _progress(self, done, total):
        """What a calculation calls from time to time. It is where it stops if it was cancelled."""
        if self._cancel.is_set():
            raise Cancelled
        with self._lock:
            self._now |= {"done": int(done), "total": int(total)}

    def _run(self, work):
        try:
            work(self._progress)
            end = {"state": "done"}
        except Cancelled:
            end = {"state": "cancelled"}
        except Exception as error:  # noqa: BLE001, the page has to know, whatever it was
            traceback.print_exc()
            end = {"state": "failed", "error": f"{type(error).__name__}: {error}"}
        with self._lock:
            self._now |= end

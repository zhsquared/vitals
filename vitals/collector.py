"""The collector: runs each check when its interval comes due and keeps one state file every view reads.

The file is $XDG_RUNTIME_DIR/vitals/state.json, replaced whole on each write so a reader never sees half of it.
"""

import json
import os
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .core import overall, run_check

DEFAULT_EVERY = 15
HISTORY = 60
TICK = 1
# A view that is open touches the watching file this often; the collector speeds up while it is this fresh.
WATCHING_FRESH = 10


def state_path():
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/vitals-{os.getuid()}"
    return Path(runtime) / "vitals" / "state.json"


def watching_path():
    return state_path().parent / "watching"


def mark_watching():
    """Tells the collector a view is open, so checks with every_open run at that pace."""
    path = watching_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()


def someone_watching():
    try:
        return time.time() - watching_path().stat().st_mtime <= WATCHING_FRESH
    except OSError:
        return False


def read_state(max_age):
    """The collector's last state, or None when there is none or it is older than max_age seconds."""
    try:
        state = json.loads(state_path().read_text())
    except (OSError, ValueError):
        return None
    return state if time.time() - state.get("written", 0) <= max_age else None


def write_state(rows):
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"written": round(time.time()), "overall": overall(rows), "rows": rows},
                              ensure_ascii=False))
    tmp.replace(path)


class Collector:
    def __init__(self, checks):
        self.checks = checks
        self.rows = {}  # check id -> its latest rows
        self.started = {c["id"]: 0.0 for c in checks}
        self.running = {}  # check id -> future
        self.history = {}  # row id -> the last HISTORY numeric values

    def _record(self, check_id, rows):
        for r in rows:
            if isinstance(r["value"], (int, float)):
                self.history.setdefault(r["id"], deque(maxlen=HISTORY)).append(r["value"])
            r["history"] = list(self.history.get(r["id"], ()))
        self.rows[check_id] = rows

    def tick(self, pool):
        """Starts every due check that isn't already running, takes in finished ones; True when rows changed."""
        now = time.time()
        watched = someone_watching()
        for c in self.checks:
            # From the last start, so opening a view brings a slow check forward at once.
            every = c.get("every", DEFAULT_EVERY)
            if watched:
                every = min(every, c.get("every_open", every))
            if c["id"] not in self.running and now >= self.started[c["id"]] + every:
                self.running[c["id"]] = pool.submit(run_check, c)
                self.started[c["id"]] = now
        changed = False
        for check_id, future in list(self.running.items()):
            if future.done():
                del self.running[check_id]
                self._record(check_id, future.result())
                changed = True
        return changed

    def all_rows(self):
        # In the check list's order, so every view groups rows the same way.
        return [r for c in self.checks for r in self.rows.get(c["id"], [])]


def collect(checks, once=False):
    collector = Collector(checks)
    with ThreadPoolExecutor(max_workers=16) as pool:
        while True:
            if collector.tick(pool):
                write_state(collector.all_rows())
            if once and not collector.running and len(collector.rows) == len(checks):
                return
            time.sleep(TICK if not once else 0.1)

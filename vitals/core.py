"""Loads the check list and runs every check into rows: one per check, or one per thing a collection finds."""

import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .kinds import FAIL, KINDS, OK, UNKNOWN, WARN, result

REPO_CHECKS = Path(__file__).resolve().parent.parent / "checks.toml"
USER_CHECKS = Path.home() / ".config/vitals/checks.toml"
LEVELS = ("bar", "panel", "hidden")
WORST = {FAIL: 3, WARN: 2, UNKNOWN: 1}


def load_checks(path=None):
    path = Path(path) if path else (USER_CHECKS if USER_CHECKS.exists() else REPO_CHECKS)
    checks = tomllib.loads(path.read_text())["check"]
    for c in checks:
        if c.get("kind") not in KINDS:
            raise SystemExit(f"{path}: check {c.get('id')!r} has unknown kind {c.get('kind')!r}")
        if c.get("level") not in LEVELS:
            raise SystemExit(f"{path}: check {c.get('id')!r} needs a level, one of {', '.join(LEVELS)}")
    return checks


def run_check(check):
    started = time.time()
    try:
        found = KINDS[check["kind"]](check)
    except Exception as e:  # noqa: BLE001 (one broken check must not hide the others)
        found = [result(UNKNOWN, f"{type(e).__name__}: {e}")]
    rows = []
    for r in found:
        level = check["level"]
        # A healthy row of a quiet collection hides; a failing row always shows.
        if check.get("quiet_ok") and r["state"] == OK:
            level = "hidden"
        if check.get("bar_when") == r["state"]:
            level = "bar"
        rows.append({
            "id": check["id"] + (f"/{r['key']}" if "key" in r else ""),
            "group": check["group"],
            "label": r.get("label") or check["label"],
            "level": level,
            "omarchy_bar": check.get("omarchy_bar", False),
            "state": r["state"],
            "value": r["value"],
            "unit": r["unit"],
            "detail": r["detail"],
            "checked": round(started),
            "took_ms": round((time.time() - started) * 1000),
        })
    return rows


def run_all(checks):
    with ThreadPoolExecutor(max_workers=16) as pool:
        per_check = list(pool.map(run_check, checks))
    return [row for rows in per_check for row in rows]


def visible(row, show_all=False):
    return show_all or row["level"] != "hidden" or row["state"] in (FAIL, WARN)


def overall(rows):
    """The bar light: the worst state among bar-level rows Omarchy doesn't already show, and any failing row."""
    worst = OK
    for r in rows:
        counts = (r["level"] == "bar" and not r["omarchy_bar"]) or r["state"] == FAIL
        if counts and WORST.get(r["state"], 0) > WORST.get(worst, 0):
            worst = r["state"]
    return worst

"""vitals: every status from one list of checks.

  vitals            the bar and panel rows, plus anything failing
  vitals --all      every row, hidden ones included
  vitals --json     every row as JSON, for the panel and for agents
  vitals --checks   a different check list
"""

import argparse
import json
import os
import sys
import time

from .core import load_checks, overall, run_all, visible

LIGHT = {"ok": "32", "warn": "33", "fail": "31", "off": "90", "unknown": "35"}


def paint(text, code, color):
    return f"\033[{code}m{text}\033[0m" if color else text


def show(value, unit):
    if value is None:
        return ""
    return f"{value}{unit}" if unit in ("%", "°C") else f"{value} {unit}".strip()


def print_rows(rows, show_all, color):
    groups = {}
    for r in rows:
        if visible(r, show_all):
            groups.setdefault(r["group"], []).append(r)
    width = min(28, max((len(r["label"]) for rs in groups.values() for r in rs), default=10))
    state = overall(rows)
    print(paint("●", LIGHT[state], color), paint(f"vitals: {state}", "1", color),
          time.strftime("%H:%M:%S"))
    for group, rs in groups.items():
        print()
        print(paint(group, "1", color))
        for r in rs:
            light = paint("●", LIGHT.get(r["state"], "0"), color)
            value = show(r["value"], r["unit"])
            label = r["label"] if len(r["label"]) <= width else r["label"][: width - 1] + "…"
            line = f"  {light} {label:<{width}}  {value:>6}  {r['detail']}".rstrip()
            print(line)
    hidden = sum(1 for r in rows if not visible(r, show_all))
    if hidden:
        print(paint(f"\n{hidden} healthy background rows hidden; vitals --all shows them", "90", color))


def main(argv=None):
    p = argparse.ArgumentParser(prog="vitals", description="Every status from one list of checks.")
    p.add_argument("--all", action="store_true", help="show hidden rows too")
    p.add_argument("--json", action="store_true", help="print every row as JSON")
    p.add_argument("--checks", help="the check list to use (default: ~/.config/vitals/checks.toml, else the repo's)")
    args = p.parse_args(argv)

    rows = run_all(load_checks(args.checks))
    if args.json:
        json.dump({"overall": overall(rows), "rows": rows}, sys.stdout, indent=1, ensure_ascii=False)
        print()
        return
    color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    print_rows(rows, args.all, color)


if __name__ == "__main__":
    main()

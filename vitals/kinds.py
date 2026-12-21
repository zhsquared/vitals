"""Check kinds. Each takes a check's settings and returns a list of results:
{"state", "value", "unit", "detail"}, plus "key" and "label" for a collection's rows."""

import json
import os
import shutil
import subprocess
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

OK, WARN, FAIL, OFF, UNKNOWN = "ok", "warn", "fail", "off", "unknown"


def result(state, detail="", value=None, unit=""):
    return {"state": state, "value": value, "unit": unit, "detail": detail}


def run(cmd, timeout=10):
    """(exit code, output); 127 when the program is missing, 124 when it ran out of time."""
    if not shutil.which(cmd[0]):
        return 127, f"{cmd[0]} not installed"
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL, check=False)
    except subprocess.TimeoutExpired:
        return 124, f"no answer in {timeout} s"
    return p.returncode, (p.stdout + p.stderr).strip()


def first_line(text, limit=80):
    line = text.splitlines()[0] if text else ""
    return line[:limit]


def by_threshold(value, cfg, higher_is_worse=True):
    warn, fail = cfg.get("warn"), cfg.get("fail")
    if not higher_is_worse:
        value, warn, fail = -value, (-warn if warn is not None else None), (-fail if fail is not None else None)
    if fail is not None and value >= fail:
        return FAIL
    if warn is not None and value >= warn:
        return WARN
    return OK


def command(cfg):
    rc, out = run(cfg["cmd"], cfg.get("timeout", 10))
    if rc == 127:
        return [result(UNKNOWN, out)]
    if cfg.get("off_when") and cfg["off_when"] in out:
        return [result(OFF, cfg["off_when"])]
    expect = cfg.get("expect")
    good = rc == 0 and (expect is None or expect in out)
    detail = "" if cfg.get("quiet") and good else first_line(out)
    return [result(OK if good else FAIL, detail)]


def systemd(cfg):
    unit = cfg["unit"]
    _, active = run(["systemctl", "--user", "is-active", unit])
    expect = cfg.get("expect", "active")
    state = OK if active == expect else (FAIL if expect == "active" else WARN)
    return [result(state, active)]


def power(cfg):
    base = Path("/sys/class/power_supply")
    ac = next((p for p in base.glob("A*") if (p / "online").exists()), None)
    bat = next(base.glob("BAT*"), None)
    plugged = ac is not None and (ac / "online").read_text().strip() == "1"
    if bat is None:
        return [result(OK if plugged else UNKNOWN, "no battery")]
    level = int((bat / "capacity").read_text())
    state = OK if plugged else by_threshold(level, {"warn": 25, "fail": 10}, higher_is_worse=False)
    return [result(state, "charger in" if plugged else "on battery", level, "%")]


def stay_awake(cfg):
    rc, out = run(["omarchy", "toggle", "idle", "status"])
    if rc != 0:
        return [result(UNKNOWN, first_line(out))]
    on = json.loads(out).get("enabled", False)
    return [result(OK, "on: no screensaver, lock or screen-off" if on else "off: Omarchy's idle timing")]


def disk(cfg):
    path = cfg["path"]
    if cfg.get("mounted") and not os.path.ismount(path):
        return [result(FAIL, f"{path} not mounted")]
    usage = shutil.disk_usage(path)
    # As df counts it: the space reserved for root is neither used nor free to the user.
    pct = round(usage.used * 100 / (usage.used + usage.free))
    return [result(by_threshold(pct, cfg), f"{usage.free // 2**30} GB free", pct, "%")]


def memory(cfg):
    info = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
    total = int(info["MemTotal"].split()[0])
    avail = int(info["MemAvailable"].split()[0])
    pct = round((total - avail) * 100 / total)
    return [result(by_threshold(pct, cfg), f"{(total - avail) / 2**20:.1f} of {total / 2**20:.0f} GB", pct, "%")]


def temperature(cfg):
    temps = []
    for zone in Path("/sys/class/thermal").glob("thermal_zone*/temp"):
        try:
            temps.append(int(zone.read_text()) / 1000)
        except (OSError, ValueError):
            pass
    if not temps:
        return [result(UNKNOWN, "no sensors")]
    hottest = round(max(temps))
    return [result(by_threshold(hottest, cfg), "hottest sensor", hottest, "°C")]


def updates(cfg):
    # checkupdates exits 2 when nothing is pending.
    rc, out = run(["checkupdates"], timeout=60)
    if rc == 2:
        return [result(OK, "up to date", 0)]
    if rc != 0:
        return [result(UNKNOWN, first_line(out))]
    n = len(out.splitlines())
    return [result(by_threshold(n, cfg), "omarchy update installs them", n)]


def network(cfg):
    _, devices = run(["nmcli", "-t", "-f", "TYPE,STATE,CONNECTION", "device"])
    wifi = next((d.split(":", 2)[2] for d in devices.splitlines() if d.startswith("wifi:connected")), None)
    _, conn = run(["nmcli", "networking", "connectivity"])
    via = f"Wi-Fi {wifi}" if wifi else "no Wi-Fi"
    state = {"full": OK, "limited": WARN, "portal": WARN}.get(conn, FAIL)
    return [result(state, f"{via}, internet {conn}")]


def nm_connection(cfg):
    _, active = run(["nmcli", "-t", "-f", "NAME", "connection", "show", "--active"])
    up = cfg["connection"] in active.splitlines()
    return [result(OK if up else OFF, "up" if up else "down")]


def ssh(cfg):
    rc, out = run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=3", cfg["host"], "true"], timeout=8)
    return [result(OK if rc == 0 else FAIL, "answers over SSH" if rc == 0 else first_line(out))]


def adb(cfg):
    rc, out = run(["adb", "devices"])
    if rc != 0:
        return [result(UNKNOWN, first_line(out))]
    n = sum(1 for line in out.splitlines()[1:] if line.endswith("\tdevice"))
    return [result(OK if n else OFF, f"{n} connected" if n else "not connected", n)]


def pending(cfg):
    return [result(UNKNOWN, cfg.get("detail", "not checkable yet"))]


# Syncthing ------------------------------------------------------------------

def _syncthing():
    """(GET function, config root) from Syncthing's own config, or None when it isn't set up."""
    conf = Path.home() / ".local/state/syncthing/config.xml"
    if not conf.exists():
        return None
    root = ET.parse(conf).getroot()
    gui = root.find("gui")
    key, address = gui.findtext("apikey"), gui.findtext("address")

    def get(path):
        req = urllib.request.Request(f"http://{address}{path}", headers={"X-API-Key": key})
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.load(r)
    return get, root


def syncthing_devices(cfg):
    st = _syncthing()
    if st is None:
        return [result(UNKNOWN, "Syncthing not set up")]
    get, root = st
    try:
        me = get("/rest/system/status")["myID"]
        conns = get("/rest/system/connections")["connections"]
    except OSError as e:
        return [result(FAIL, f"Syncthing not answering: {e}")]
    rows = []
    for d in root.findall("device"):
        if d.get("id") == me:
            continue
        up = conns.get(d.get("id"), {}).get("connected", False)
        rows.append({**result(OK if up else OFF, "connected" if up else "not connected"),
                     "key": d.get("id")[:7], "label": d.get("name")})
    return rows


def syncthing_folders(cfg):
    st = _syncthing()
    if st is None:
        return [result(UNKNOWN, "Syncthing not set up")]
    get, root = st
    rows = []
    for f in root.findall("folder"):
        try:
            s = get(f"/rest/db/status?folder={f.get('id')}")
        except OSError as e:
            rows.append({**result(FAIL, str(e)), "key": f.get("id"), "label": f.get("label")})
            continue
        errors = s.get("pullErrors", 0) + s.get("errors", 0)
        if s["state"] == "error" or errors:
            state, detail = FAIL, s.get("error") or f"{errors} errors"
        elif s["needFiles"]:
            state, detail = WARN, f"{s['needFiles']} files to fetch"
        else:
            state, detail = OK, s["state"]
        rows.append({**result(state, detail, s["needFiles"] or None), "key": f.get("id"), "label": f.get("label")})
    return rows


# Containers -----------------------------------------------------------------

def _container_state(running, status):
    if "unhealthy" in status:
        return FAIL
    if "restarting" in status.lower():
        return WARN
    return OK if running else OFF


def containers(cfg):
    rows = []
    for engine in cfg.get("engines", ["docker", "podman"]):
        if not shutil.which(engine):
            continue
        rc, out = run([engine, "ps", "-a", "--format", "json"])
        if rc != 0:
            detail = "no access: not in the docker group" if "permission denied" in out else first_line(out)
            rows.append({**result(WARN, detail), "key": engine, "label": engine.capitalize()})
            continue
        # Docker prints one JSON object per line; Podman prints one array.
        items = json.loads(out) if out.startswith("[") else [json.loads(line) for line in out.splitlines() if line]
        for c in items:
            name = c.get("Names") if engine == "docker" else (c.get("Names") or ["?"])[0]
            status = c.get("Status", "")
            running = c.get("State") == "running"
            rows.append({**result(_container_state(running, status), f"{c.get('Image', '')}: {status}"),
                         "key": f"{engine}:{name}", "label": f"{name} ({engine})"})
        if not items:
            rows.append({**result(OFF, "no containers"), "key": engine, "label": engine.capitalize()})
    return rows


# Repos ----------------------------------------------------------------------

def _find_repos(root, skip):
    skip = {os.path.join(root, s) for s in skip}
    for here, dirs, _ in os.walk(root):
        if here in skip:
            dirs[:] = []
            continue
        found = [d for d in dirs if d.endswith(".repo")]
        for d in found:
            yield os.path.join(here, d)
        # A clone's insides hold no further clones, and these never do.
        dirs[:] = [d for d in dirs if not d.endswith(".repo") and d not in (".git", "node_modules", ".venv")]


def repos(cfg):
    rows = []
    for path in sorted(_find_repos(cfg["root"], cfg.get("skip", []))):
        rc, out = run(["git", "-C", path, "status", "--porcelain=v1", "--branch"])
        name = os.path.basename(path)
        if rc != 0:
            rows.append({**result(UNKNOWN, first_line(out)), "key": name, "label": name})
            continue
        lines = out.splitlines()
        changed = len(lines) - 1
        head = lines[0] if lines else ""
        ahead = "ahead" in head
        parts = ([f"{changed} changed"] if changed else []) + (["unpushed commits"] if ahead else [])
        state = WARN if parts else OK
        rows.append({**result(state, ", ".join(parts) or "clean"), "key": name, "label": name})
    return rows


KINDS = {
    "command": command, "systemd": systemd, "power": power, "stay-awake": stay_awake, "disk": disk,
    "memory": memory, "temperature": temperature, "updates": updates, "network": network,
    "nm-connection": nm_connection, "ssh": ssh, "adb": adb, "pending": pending,
    "syncthing-devices": syncthing_devices, "syncthing-folders": syncthing_folders,
    "containers": containers, "repos": repos,
}

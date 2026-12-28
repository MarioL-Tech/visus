"""Read TV session state; only advertised monitor modes can be previewed."""

import contextlib
import json
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path


CONFIG = Path.home() / ".config/visus"
PROC = Path("/proc")
SYS = Path("/sys")
OPTIONS = {
    "homeLayout": ("classic", "dock"),
    "textSize": (90, 80, 100),
    "timeout": (0, 5, 10, 15, 30, 60),
    "saver": (3, 0, 1, 5, 10, 15),
    "saverMusic": (True, False),
    "wallpaper": ("aurora", "solid"),
    "animations": (True, False),
}
SCALES = (1, 1.25, 1.5, 2)
LOCK = threading.Lock()
# Fence a queued recovery against a new appearance write. Unlike LOCK,
# this gate never spans disk I/O or a monitor query.
_publication = threading.Lock()
_appearance = None
PREVIEW_SECONDS = 20
_pending = None


def _run(*args):
    try:
        return subprocess.check_output(args, text=True, timeout=12, stderr=subprocess.DEVNULL,
                                       env={**os.environ, "LC_ALL": "C"}).strip()
    except subprocess.SubprocessError as error:
        raise RuntimeError("System helper failed") from error


def _cpu():
    # /proc/stat includes guest time in user/nice already.
    values = list(map(int, (PROC / "stat").read_text().splitlines()[0].split()[1:9]))
    return sum(values), values[3] + values[4]


def _temperature():
    def read(path):
        try:
            return path.read_text().strip()
        except OSError:
            return ""

    sensors = [z / "temp" for z in (SYS / "class/thermal").glob("thermal_zone*")
               if read(z / "type") in ("x86_pkg_temp", "cpu-thermal")]
    for chip in (SYS / "class/hwmon").glob("hwmon*"):
        if read(chip / "name") in ("coretemp", "k10temp"):
            sensors.extend(chip.glob("temp*_input"))
    values = [int(value) for path in sensors if (value := read(path)).isdigit()]
    return round(max(values) / 1000, 1) if values else None


def status():
    total, idle = _cpu()
    time.sleep(0.25)
    end, idle_end = _cpu()
    cpu = round(100 * (1 - (idle_end - idle) / (end - total)), 1) if end > total else None
    mem = {k.rstrip(":"): int(v) * 1024 for k, v, *_ in
           (line.split() for line in (PROC / "meminfo").read_text().splitlines())}
    disk = shutil.disk_usage("/")
    model = next((line.partition(":")[2].strip() for line in (PROC / "cpuinfo").read_text().splitlines()
                  if line.startswith("model name")), platform.machine())
    return {
        "hostname": socket.gethostname(), "os": platform.freedesktop_os_release()["PRETTY_NAME"],
        "kernel": platform.release(), "cpu": model, "cpuPercent": cpu,
        "ramUsed": mem["MemTotal"] - mem["MemAvailable"], "ramTotal": mem["MemTotal"],
        "diskUsed": disk.used, "diskTotal": disk.total, "cpuTemperature": _temperature(),
        "uptime": int(float((PROC / "uptime").read_text().split()[0])),
    }


def network():
    state = _run("nmcli", "-t", "-f", "STATE", "general")
    lines = _run("nmcli", "-t", "--escape", "no", "-f",
                 "GENERAL.DEVICE,GENERAL.TYPE,GENERAL.STATE,IP4.ADDRESS,IP6.ADDRESS", "device", "show")
    devices = []
    for line in lines.splitlines():
        key, _, value = line.partition(":")
        if key == "GENERAL.DEVICE":
            devices.append({"name": value, "type": "", "state": "unknown", "addresses": []})
        elif key == "GENERAL.TYPE":
            devices[-1]["type"] = value
        elif key == "GENERAL.STATE":
            devices[-1]["state"] = value.partition("(")[2].removesuffix(")") or value
        elif key.startswith(("IP4.ADDRESS", "IP6.ADDRESS")) and value:
            devices[-1]["addresses"].append(value.split("/")[0])
    return {"hostname": socket.gethostname(), "state": state,
            "devices": [d for d in devices if d["type"] in ("ethernet", "wifi")]}


def _save(filename, values):
    CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=CONFIG, mode="w", delete=False) as file:
        json.dump(values, file)
    os.replace(file.name, CONFIG / filename)


def _load(filename):
    try:
        value = json.loads((CONFIG / filename).read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _valid(value, choices):
    return type(value) is type(choices[0]) and value in choices


def preferences():
    saved = _load("appearance.json")
    return {k: saved[k] if _valid(saved.get(k), choices) else choices[0]
            for k, choices in OPTIONS.items()}


def display():
    monitors = json.loads(_run("hyprctl", "-j", "monitors"))
    if not monitors:
        raise ValueError("No active TV output")
    monitor = next((m for m in monitors if m.get("focused")), monitors[0])
    modes = list(dict.fromkeys(m for m in monitor["availableModes"]
                              if re.fullmatch(r"[0-9]+x[0-9]+@[0-9]+(?:\.[0-9]+)?Hz", m)))
    size = f'{monitor["width"]}x{monitor["height"]}'
    rate = monitor["refreshRate"]
    current = min((m for m in modes if m.startswith(size + "@")),
                  key=lambda m: abs(float(m.split("@")[1][:-2]) - rate), default=None)
    if current and abs(float(current.split("@")[1][:-2]) - rate) > 0.02:
        current = None
    profile = _load("output.json")
    return {**preferences(), "output": monitor["name"], "modes": modes, "mode": current,
            "resolution": size, "refreshRate": rate, "scale": monitor["scale"], "scales": SCALES,
            "automatic": profile.get("output") != monitor["name"] or profile.get("mode") not in modes,
            "canAuto": any(m.startswith("1920x1080@") or (m.startswith("3840x2160@") and
                           abs(float(m.split("@")[1][:-2]) - 60) <= 0.1) for m in modes)}


def _restore(previous):
    if previous["mode"] and previous["scale"] in SCALES:
        try:
            _run("visus-display", "test", previous["output"], previous["mode"], str(previous["scale"]))
            return
        except RuntimeError:
            pass
    _run("visus-display", "auto")


def _expired(token):
    with LOCK:
        if _pending and _pending["token"] == token:
            _finish(token, False)


def _end_preview(keep):
    global _pending
    pending, _pending = _pending, None
    pending["timer"].cancel()
    if not keep:
        _restore(pending["previous"])


def _check_deadline():
    # The timer can still be waiting for LOCK while a confirmation runs.
    if time.monotonic() >= _pending["deadline"]:
        _end_preview(False)
        raise ValueError("Display preview expired")


def _finish(token, keep):
    if not _pending or token != _pending["token"]:
        raise ValueError("Display preview expired")
    if keep:
        # Never persist an output that changed during the confirmation prompt.
        _check_deadline()
        current = display()
        _check_deadline()
        for field in ("output", "mode", "scale"):
            if current[field] != _pending["tested"][field]:
                raise ValueError("Display changed during preview")
        _save("output.json", _pending["profile"])
    _end_preview(keep)


def publish_recovery(ticket, values, notify):
    # Called on the session loop. Never wait for a worker or let a stale
    # notification overtake the next write, even if it restores the same layout.
    if not _publication.acquire(blocking=False):
        return
    try:
        if ticket is _appearance:
            notify(values)
    finally:
        _publication.release()


def _change(data, recover):
    global _pending, _appearance
    if _pending:
        raise ValueError("Confirm or cancel the current preview first")
    if data and data.keys() <= OPTIONS.keys():
        if any(not _valid(value, OPTIONS[key]) for key, value in data.items()):
            raise ValueError("Invalid appearance option")
        with _publication:
            _appearance = object()
        _save("appearance.json", {**preferences(), **data})
        try:
            return display()
        except Exception:
            # The replace succeeded but monitor readback failed. Still under
            # LOCK, reread the saved file without preferences()'s defaults.
            if recover is not None:
                with contextlib.suppress(Exception):
                    saved = _load("appearance.json")
                    if all(_valid(saved.get(k), options) for k, options in OPTIONS.items()):
                        recover(_appearance, {k: saved[k] for k in OPTIONS})
            raise
    previous = display()
    if data == {"mode": "auto"} and previous["canAuto"]:
        command = ["visus-display", "default"]
        profile = {}
    elif (data.keys() == {"output", "mode", "scale"} and data["output"] == previous["output"]
          and data["mode"] in previous["modes"] and type(data["scale"]) in (int, float)
          and data["scale"] in SCALES):
        command = ["visus-display", "test", data["output"], data["mode"], str(data["scale"])]
        profile = data.copy()
    else:
        raise ValueError("Invalid display request")
    try:
        _run(*command)
        tested = display()
        if any(tested[k] != v for k, v in profile.items()):
            raise ValueError("Display rejected mode")
    except Exception:
        _restore(previous)
        raise
    token = secrets.token_hex(16)
    timer = threading.Timer(PREVIEW_SECONDS, _expired, args=(token,))
    timer.daemon = True
    _pending = {"token": token, "timer": timer, "previous": previous, "tested": tested,
                "profile": profile, "deadline": time.monotonic() + PREVIEW_SECONDS}
    timer.start()
    return {**tested, "preview": token, "seconds": PREVIEW_SECONDS}


def handle(action: str, data: dict, *, recover=None) -> dict:
    if not isinstance(data, dict):
        raise ValueError("Expected an object")
    if action == "status":
        return status()
    if action == "network":
        return network()
    if action == "preferences":
        return preferences()
    with LOCK:
        if action == "setDisplay":
            return _change(data, recover)
        if action in ("confirmDisplay", "cancelDisplay"):
            _finish(data.get("preview"), action == "confirmDisplay")
        elif action != "display":
            raise ValueError("Unknown system action")
        return display()

"""Choose only advertised TV modes. Keep the preferred mode on unknown panels."""

import json
import re
import subprocess
import sys
import time
from pathlib import Path


PROFILE = Path.home() / ".config/visus/output.json"
SCALES = (1, 1.25, 1.5, 2)


def choose(modes, full_hd=False):
    candidates = []
    for mode in modes:
        match = re.fullmatch(r"(3840x2160|1920x1080)@([0-9]+(?:\.[0-9]+)?)Hz", mode)
        if not match:
            continue
        size, rate = match.groups()
        distance = abs(float(rate) - 60)
        uhd = size == "3840x2160"
        if uhd and (full_hd or distance > 0.1):
            continue
        candidates.append((not uhd, distance, size, rate))
    if candidates:
        _, _, size, rate = min(candidates)
        return size, rate
    return None


def outputs():
    return json.loads(subprocess.check_output(["hyprctl", "-j", "monitors"], timeout=3))


def apply(name, size, rate, scale=1):
    # The connector and mode are validated before constructing a Lua expression.
    if (not re.fullmatch(r"[\w.-]+", name)
            or not re.fullmatch(r"[0-9]+x[0-9]+", size)
            or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", rate)
            or type(scale) not in (int, float) or scale not in SCALES):
        return False
    command = (
        f'hl.monitor({{ output = "{name}", mode = "{size}@{rate}", '
        f'position = "auto", scale = {scale} }})'
    )
    result = subprocess.run(["hyprctl", "eval", command], capture_output=True, text=True, timeout=3)
    if result.returncode or result.stdout.strip() != "ok":
        return False
    time.sleep(1)
    return any(
        m["name"] == name
        and f'{m["width"]}x{m["height"]}' == size
        and abs(m["refreshRate"] - float(rate)) < 0.02
        and abs(m["scale"] - scale) < 0.01
        for m in outputs()
    )


def configure(monitor, full_hd):
    modes = monitor["availableModes"]
    target = choose(modes, full_hd)
    if not target:
        return not full_hd
    if apply(monitor["name"], *target):
        return True
    fallback = choose(modes, True)
    return bool(fallback and fallback != target and apply(monitor["name"], *fallback))


def manual(monitor, mode, scale):
    if not isinstance(mode, str) or mode not in monitor["availableModes"]:
        return False
    match = re.fullmatch(r"([0-9]+x[0-9]+)@([0-9]+(?:\.[0-9]+)?)Hz", mode)
    return bool(match and apply(monitor["name"], *match.groups(), scale))


def restore(monitor):
    try:
        profile = json.loads(PROFILE.read_text())
    except (OSError, ValueError):
        profile = {}
    if isinstance(profile, dict) and profile.get("output") == monitor["name"]:
        if manual(monitor, profile.get("mode"), profile.get("scale")):
            return True
    return configure(monitor, False)


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) == 4 and args[0] == "test":
        success = any(m["name"] == args[1] and manual(m, args[2], float(args[3])) for m in outputs())
    elif args in (["auto"], ["fullhd"], ["default"]):
        results = [restore(m) if args == ["auto"] else configure(m, args == ["fullhd"]) for m in outputs()]
        success = results and all(results)
    else:
        sys.exit("Usage: visus-display auto|fullhd|default|test OUTPUT MODE SCALE")
    sys.exit(0 if success else 1)

"""One local keyboard insertion. No page access, clipboard or command-line text."""
import json
import os
import resource
import subprocess
import sys
import time


def focused(pid, address):
    raw = subprocess.check_output(["hyprctl", "-j", "activewindow"], timeout=1)
    window = json.loads(raw)
    return window.get("pid") == pid and window.get("address") == address


def insert(mode, pid, address, text):
    if (mode not in ("address", "field") or not address or pid <= 0
            or not text.isprintable() or not 1 <= len(text) <= 512):
        return False
    # Wait for the layer to yield focus. Reject even another Chrome window
    # of the same process. Never synthesize Enter or follow a redirect.
    time.sleep(.18)
    if not focused(pid, address):
        return False
    if mode == "address":
        subprocess.run(["wtype", "-s", "65", "-M", "ctrl", "-k", "l", "-m", "ctrl", "-s", "80"],
                       check=True, timeout=2)
    if not focused(pid, address):
        return False
    subprocess.run(["wtype", "-s", "65", "-"], input=text.encode("utf-8"), timeout=4,
                   env={**os.environ, "LC_ALL": "C.UTF-8"}, check=True)
    return True


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    try:
        if insert(sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.stdin.buffer.read(2049).decode("utf-8")):
            sys.exit(0)
    except (ValueError, OSError, subprocess.SubprocessError, IndexError):
        pass
    sys.exit(1)

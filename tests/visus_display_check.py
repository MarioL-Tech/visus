"""Disposable outer sentinels. First run without --regress: no GUI programs."""
from contextlib import contextmanager
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile

import visus_display as guard

PY = ["python3", "-B"]
LAUNCH = [*PY, "-I", "tests/visus_display.py"]
X = Path("/tmp/.X11-unix")
LOCK = Path("/tmp/.X0-lock")


def sentinels():
    guard.require_private()
    X.mkdir()
    LOCK.write_text("sentinel")
    sockets = []
    for address in (str(X / "X0"), "\0" + str(X / "X0")):
        sock = socket.socket(socket.AF_UNIX)
        sock.bind(address)
        sock.listen()
        sockets.append(sock)
    return sockets


def probe():
    assert not X.exists() and not LOCK.exists()
    assert not any(k in os.environ for k in ("DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY",
                   "WAYLAND_SOCKET", "PULSE_SERVER", "SSH_AUTH_SOCK", "DBUS_SESSION_BUS_ADDRESS"))
    assert not any(os.readlink(f"/proc/self/fd/{fd}").startswith("socket:")
                   for fd in os.listdir("/proc/self/fd") if os.path.exists(f"/proc/self/fd/{fd}"))
    assert os.environ["HOME"] == "/tmp/home" and os.environ["XDG_RUNTIME_DIR"] == "/tmp/runtime"
    sockets = sentinels()
    Path("/tmp/auth").touch()
    os.environ.update(DISPLAY=":0", XAUTHORITY="/tmp/auth")
    guard.require_x11()
    for k, value in (("WAYLAND_SOCKET", "7"), ("DISPLAY", "outside:0"), ("DISPLAY", ":8"),
                     ("XAUTHORITY", "/dev/null"), ("HOME", "/")):
        old = os.environ.get(k)
        os.environ[k] = value
        try:
            guard.require_x11()
        except (SystemExit, FileNotFoundError):
            pass
        else:
            raise AssertionError(k)
        del os.environ[k]
        if old is not None:
            os.environ[k] = old
    assert len(sockets) == 2
    print("Both private socket names bound; private lock, environment and X11 checks passed")


def negative():
    # The outer sentinel namespace is safe, but it is NOT a valid inner
    # sandbox for a child in a new user namespace with missing isolation.
    with tempfile.TemporaryDirectory() as d:
        for tool in ("sway", "kwin_wayland", "Hyprland", "xvfb-run", "Xvfb", "electron",
                     "dbus-daemon", "qs", "grim", "wtype", "xauth", "openssl", "google-chrome-stable"):
            file = Path(d) / tool
            file.write_text("#!/bin/sh\necho CANARY >&2\ntouch /tmp/launched\nexit 86\n")
            file.chmod(0o700)
        env = dict(os.environ, PATH=d + ":" + os.environ["PATH"], VISUS_TEST_REVIEW="1",
                   VISUS_TEST_PARENT_NET="forged", DISPLAY=":0")
        def refused(args, *flags):
            result = subprocess.run(["unshare", "--map-current-user", *flags, *args], env=env,
                                    capture_output=True, timeout=15)
            assert result.returncode and b"Display isolation required" in result.stderr, args
            assert b"CANARY" not in result.stderr and not Path("/tmp/launched").exists()
        mount = ("--mount", "--propagation", "private")
        for flags in ((), ("--net",), mount, (*mount, "--net"),
                      (*mount, "--net", "--pid", "--fork", "--mount-proc")):
            refused([*LAUNCH, "--check"], *flags)
            refused([*LAUNCH, "--inside", "review"], *flags)
        for args in ([*LAUNCH, "--x11", "electron"], [*PY, "tests/visus-review.py"],
                     [*PY, "tests/visus-film-tour.py", "."],
                     ["bash", "tests/visus-film-tour.sh", "--isolated", "."],
                     [*PY, "tests/visus-browser.py", "--hyprland-signin"],
                     [*PY, "tests/visus-actuarius.py", ".", "--desktop"]):
            refused(args)
        for path in guard.TESTS.glob("visus-*.py"):
            if path.stem not in ("visus-actuarius", "visus-films"):
                refused([*PY, str(path)])
        for path in [*guard.TESTS.glob("visus-*.cjs"), guard.PRODUCT / "remote/test.cjs"]:
            refused(["node", str(path)])
        # A launcher without unshare privileges must not fall through.
        (Path(d) / "unshare").symlink_to(Path(d) / "sway")
        result = subprocess.run([*LAUNCH, "review"], env=env, capture_output=True)
        assert result.returncode == 86 and result.stderr.count(b"CANARY") == 1
        print("Direct Python, shell, Node and partial namespace refusals passed")


@contextmanager
def checked_sentinels():
    """Check the disposable outer display even if a nested command fails."""
    sockets = sentinels()

    def fingerprint():
        return [(s.st_dev, s.st_ino) for s in (LOCK.lstat(), (X / "X0").lstat())]

    before = fingerprint()

    def verify():
        guard.require_private()
        assert before == fingerprint(), "Outer lock or socket replaced"
        assert LOCK.read_text() == "sentinel", "Outer lock changed"
        for sock in sockets:
            with socket.socket(socket.AF_UNIX) as client:
                client.settimeout(2)
                sock.settimeout(2)
                client.connect(sock.getsockname())
                sock.accept()[0].close()
        print("Outer lock and both socket sentinels intact", flush=True)

    try:
        yield sockets
    except BaseException as original:
        try:
            verify()
        except BaseException as error:
            # Keep the child traceback and exit status, even on a double failure.
            original.add_note(f"Outer sentinel check also failed: {error!r}")
        raise
    else:
        verify()
    finally:
        for sock in sockets:
            sock.close()


def outer(regress=False, relay=None):
    with checked_sentinels() as sockets:
        negative()
        env = dict(os.environ, DISPLAY=":0", XAUTHORITY="/tmp/outer", WAYLAND_SOCKET=str(sockets[0].fileno()),
                   WAYLAND_DISPLAY="outer", PULSE_SERVER="outer", DBUS_SESSION_BUS_ADDRESS="outer",
                   SSH_AUTH_SOCK="outer")
        subprocess.run([*LAUNCH, "isolation-probe"], env=env, pass_fds=(sockets[0].fileno(),), check=True)
        if regress:
            for test in (["review"], ["tests/visus-picks-text.py"], ["remote"], ["navigation"]):
                subprocess.run([*LAUNCH, *test], env=env, check=True, timeout=150)
        if relay:
            subprocess.run(["bash", "tests/visus-film-tour.sh", relay, "--start"],
                           env=env, check=True, timeout=150)


if __name__ == "__main__":
    guard.require_private()
    if sys.argv[1:] == ["--inner"]:
        probe()
    elif sys.argv[1:] in (["--outer"], ["--outer", "--regress"]):
        outer("--regress" in sys.argv)
    elif len(sys.argv) == 4 and sys.argv[1:3] == ["--outer", "--film-start"]:
        outer(relay=str(Path(sys.argv[3]).resolve(strict=True)))
    else:
        raise SystemExit(guard.REFUSE)

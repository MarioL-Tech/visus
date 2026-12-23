"""Only launcher for Visus display fixtures. Linux, unprivileged user namespaces."""
import fcntl
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import sys

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
PRODUCT = ROOT / ("machines/visus" if (ROOT / "machines/visus").is_dir() else "visus")
REFUSE = "Display isolation required: run python3 -I -B tests/visus_display.py TEST [ARGS...]"


def namespace(kind):
    return os.stat("/proc/self/ns/" + kind).st_ino


def require_private():
    uid = os.getuid()
    mapping = Path("/proc/self/uid_map").read_text().split()
    if not uid or mapping != [str(uid), str(uid), "1"] or not __debug__:
        raise SystemExit(REFUSE)
    for kind in ("mnt", "net", "pid"):
        with open("/proc/self/ns/" + kind, "rb") as ns:
            try:
                owner = fcntl.ioctl(ns, 0xb701)  # Linux NS_GET_USERNS
            except OSError:
                raise SystemExit(REFUSE) from None
            try:
                if os.fstat(owner).st_ino != namespace("user"):
                    raise SystemExit(REFUSE)
            finally:
                os.close(owner)
    # The new tmpfs superblocks are named for BOTH actual kernel namespaces.
    # No env flag, TMPDIR, generic tmpfs or inherited outer sandbox suffices.
    expected = f"visus-{namespace('mnt')}-{namespace('net')}"
    mounts = {"/tmp", "/run/user", "/dev/shm"}
    # A previous mount can remain listed underneath a new overmount.
    # Check the effective IDs, not the first or last line for a path.
    visible = {}
    for path in mounts:
        fd = os.open(path, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            info = Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines()
            mid, = [line.split()[1] for line in info if line.startswith("mnt_id:")]
            visible[mid] = path
        finally:
            os.close(fd)
    seen = set()
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        left, right = line.split(" - ", 1)
        fields = left.split()
        path = fields[4]
        if any(tag.startswith(("shared:", "master:", "propagate_from:")) for tag in fields[6:]):
            raise SystemExit(REFUSE)
        if fields[0] in visible:
            if (path != visible[fields[0]] or fields[3] != "/" or right.split()[:2] != ["tmpfs", expected]
                    or not {"nodev", "nosuid"} <= set(fields[5].split(","))):
                raise SystemExit(REFUSE)
            seen.add(path)
        elif fields[1] in visible:
            raise SystemExit(REFUSE)
    if seen != mounts or socket.if_nameindex() != [(1, "lo")]:
        raise SystemExit(REFUSE)


def require_x11():
    require_private()
    display = re.fullmatch(r":([0-9]{1,5})(?:\.0)?", os.getenv("DISPLAY", ""))
    if not display or any(k in os.environ for k in (
            "WAYLAND_DISPLAY", "WAYLAND_SOCKET", "XAUTHLOCALHOSTNAME", "DBUS_SESSION_BUS_ADDRESS",
            "PULSE_SERVER", "SSH_AUTH_SOCK")):
        raise SystemExit(REFUSE)
    for key in ("HOME", "XDG_RUNTIME_DIR", "TMPDIR", "XAUTHORITY"):
        path = Path(os.environ[key]).resolve(strict=True)
        if not path.is_relative_to("/tmp") or not (path.is_file() if key == "XAUTHORITY" else path.is_dir()):
            raise SystemExit(REFUSE)
    directory = Path("/tmp/.X11-unix")
    if directory.is_symlink() or not stat.S_ISSOCK((directory / ("X" + display[1])).lstat().st_mode):
        raise SystemExit(REFUSE)


# This setup is never a separate script or callable "inside" mount mode.
# Check both transitions before any mount or network change. Do not retain
# the caller's runtime, credentials, display/audio settings or open handles.
SETUP = """
umask 077
ulimit -c 0
mnt=$(stat -Lc %i /proc/self/ns/mnt)
net=$(stat -Lc %i /proc/self/ns/net)
test "$mnt" != "$1"
test "$net" != "$2"
shift 2
mount -in --make-rprivate /
for path in /tmp /run/user /dev/shm; do
    mount -in -t tmpfs -o mode=1777,nodev,nosuid "visus-$mnt-$net" "$path"
done
test "$(stat -Lc %d /tmp)" != "$1"
shift
ip link set lo up
mkdir -m 700 /tmp/home /tmp/runtime
exec setpriv --bounding-set=-all --inh-caps=-all --ambient-caps=-all "$@"
"""


def launch(args):
    if (not os.getuid() or not args or ROOT.is_relative_to("/tmp")
            or any(stat.S_ISSOCK(os.fstat(i).st_mode) for i in (1, 2))):
        raise SystemExit(REFUSE)
    env = dict(PATH=os.environ["PATH"], LANG="C.UTF-8", HOME="/tmp/home",
               TMPDIR="/tmp", XDG_RUNTIME_DIR="/tmp/runtime",
               DBUS_SYSTEM_BUS_ADDRESS="unix:path=/tmp/no-system",
               VISUS_TEST_PARENT_NET=os.readlink("/proc/self/ns/net"))
    # Optional Python dependencies from an immutable Nix shell only.
    libs = [p for p in os.getenv("PYTHONPATH", "").split(":")
            if p.startswith("/nix/store/") and ".." not in Path(p).parts]
    if libs:
        env["PYTHONPATH"] = ":".join(libs)
    cmd = ["unshare", "--map-current-user", "--mount", "--propagation", "private",
           "--net", "--pid", "--fork", "--mount-proc", "--keep-caps",
           "bash", "-euc", SETUP, "--", str(namespace("mnt")),
           str(namespace("net")), str(os.stat("/tmp").st_dev), sys.executable, "-I", "-B",
           str(Path(__file__).resolve()), "--inside", *args]
    return subprocess.run(cmd, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, close_fds=True).returncode


def inside(name, *args):
    require_private()
    if any(k in os.environ for k in ("DISPLAY", "WAYLAND_DISPLAY", "WAYLAND_SOCKET", "XAUTHORITY")):
        raise SystemExit(REFUSE)
    python = ["python3", "-s", "-B"]
    xvfb = ["xvfb-run", "-a", "-s", "-screen 0 1280x1024x24 -nolisten tcp",
            "python3", "-I", "-B", str(TESTS / "visus_display.py"), "--x11"]
    if name == "isolation-check" and (args in ((), ("--regress",))
                                     or (len(args) == 2 and args[0] == "--film-start")):
        cmd = [*python, "tests/visus_display_check.py", "--outer", *args]
    elif name == "isolation-probe" and not args:
        cmd = [*python, "tests/visus_display_check.py", "--inner"]
    elif name in ("navigation", "remote") and not args:
        file = TESTS / "visus-navigation.cjs" if name == "navigation" else PRODUCT / "remote/test.cjs"
        cmd = [*xvfb, "electron", "--ozone-platform=x11", "--force-device-scale-factor=1", str(file)]
    elif name == "review" and not args:
        cmd = [*xvfb, *python, "tests/visus-review.py"]
    elif name == "films":
        cmd = ["bash", "tests/visus-film-tour.sh", "--isolated", *args]
    elif (Path(name).parent == Path("tests") and Path(name).match("visus-*.py")
          and name not in ("tests/visus-film-tour.py", "tests/visus-review.py")):
        cmd = [*python, name, *args]
    else:
        raise SystemExit(REFUSE)
    os.execvp(cmd[0], cmd)


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        require_private()
    elif sys.argv[1:2] == ["--x11"]:
        require_x11()
        os.execvp(sys.argv[2], sys.argv[2:])
    elif sys.argv[1:2] == ["--inside"]:
        inside(*sys.argv[2:])
    else:
        sys.exit(launch(sys.argv[1:]))

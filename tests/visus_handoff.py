"""Disposable process in place of SSH. No real network, host keys or login."""
from pathlib import Path
import sys

from visus_wayland import DASHBOARD


def stand_in(root, origin, target, pairing, *, outcome="success"):
    import handoff

    # These are inert placeholders. Only the test TV's TLS is real.
    ssh = root / "synthetic-transport"
    host = origin.split("/")[2].split(":")[0]
    helper = DASHBOARD.parent / "companion/issue_link.py"
    client = DASHBOARD.parent / "core/client.py"
    ssh.write_text(f"""#!{sys.executable} -IB
import os, runpy, subprocess, sys, time
from pathlib import Path

args = sys.argv[1:]
root = Path({str(root)!r})
with (root / "attempts").open("a") as out:
    print("start", file=out)
if args != [
    "-F", "/dev/null", "-S", "none", "-nT", "-a", "-x",
    "-oBatchMode=yes", "-oConnectionAttempts=1", "-oConnectTimeout=5",
    "-oClearAllForwardings=yes", "-oTunnel=no", "-oPermitLocalCommand=no",
    "-oStrictHostKeyChecking=yes", "-oGlobalKnownHostsFile=/dev/null",
    "-oUserKnownHostsFile=" + str(root / "host-pin"), "-oUpdateHostKeys=no",
    "-oVerifyHostKeyDNS=no", "-oIdentitiesOnly=yes", "-oIdentityAgent=none",
    "-oPreferredAuthentications=publickey", "-i", str(root / "identity"),
    "tv@" + {host!r}, "visus-film-link",
]:
    sys.exit(1)
outcome = {outcome!r}
if outcome == "host-denied":
    sys.exit(1)
if outcome == "stall":
    time.sleep(20)
    sys.exit(1)
os.environ["SSH_ORIGINAL_COMMAND"] = args[-1]
sys.argv = ["issue_link"]
# Substitute only the NixOS installation paths, not the action or payload.
run = subprocess.run
def local(command, **kwargs):
    if (command[0] != "/run/current-system/sw/bin/visusctl"
            or kwargs["env"] != {{"XDG_RUNTIME_DIR": f"/run/user/{{os.getuid()}}"}}):
        sys.exit(1)
    kwargs["env"]["XDG_RUNTIME_DIR"] = str(root)
    return run([sys.executable, "-IB", {str(client)!r}, *command[1:]], **kwargs)
subprocess.run = local
status = runpy.run_path({str(helper)!r})["issue"]()
sys.exit(1 if outcome == "lost" else status)
""")
    ssh.chmod(0o700)
    return handoff.Binding(target, pairing, origin, str(root / "cert"), str(root / "host-pin"),
                           str(root / "identity"), str(ssh))

"""Opt-in forced command on the TV. No login, shell or forwarding policy here."""
import os
import stat
import subprocess
import sys


def issue():
    # sshd must independently enforce the key restrictions even for channels
    # that never request an exec. Do not parse or execute the client's text.
    if (len(sys.argv) != 1 or os.environ.get("SSH_ORIGINAL_COMMAND") != "visus-film-link"
            or any(key in os.environ for key in ("SSH_TTY", "SSH_AUTH_SOCK", "DISPLAY"))
            or not os.getuid() or not stat.S_ISFIFO(os.fstat(1).st_mode)):
        return 1
    result = subprocess.run(
        ["/run/current-system/sw/bin/visusctl", "assistant.link", '{"ifIdle":true}'],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        env={"XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}"}, cwd="/", timeout=5)
    line = result.stdout
    if result.returncode or len(line) > 1024 or not line.endswith(b"\n") or line.count(b"\n") != 1:
        return 1
    return int(os.write(1, line) != len(line))


if __name__ == "__main__":
    try:
        sys.exit(issue())
    except (OSError, subprocess.TimeoutExpired):
        sys.exit(1)

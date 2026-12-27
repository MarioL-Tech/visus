"""Local command client. Authentication is by Unix peer UID."""
import http.client
import json
import os
import socket
import stat
import sys


class Local(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(45)
        self.sock.connect(os.path.join(os.environ["XDG_RUNTIME_DIR"], "visus", "core.sock"))


def main():
    if len(sys.argv) == 1 or sys.argv[1] in ("-h", "--help"):
        print("Usage: visusctl ACTION [JSON] | visusctl watch\n"
              "Uses the current user's local Visus Core socket. See CORE.md.",
              file=sys.stdout if len(sys.argv) > 1 else sys.stderr)
        return 0 if len(sys.argv) > 1 else 2
    if not os.path.isabs(os.environ.get("XDG_RUNTIME_DIR", "")):
        sys.stderr.write("Run visusctl in the Visus session with an absolute XDG_RUNTIME_DIR.\n")
        return 1
    client = Local("localhost")
    action = sys.argv[1]
    if action == "assistant.link" and not stat.S_ISFIFO(os.fstat(sys.stdout.fileno()).st_mode):
        sys.stderr.write("Pipe the one-use link directly to the trusted companion.\n")
        return 1
    if action == "watch":
        client.request("GET", "/api/v1/watch")
        response = client.getresponse()
        if response.status != 200:
            return 1
        for line in response:
            sys.stdout.buffer.write(line)
            sys.stdout.flush()
        return 0
    payload = sys.argv[2] if len(sys.argv) > 2 else ""
    if not payload and action in {"app.server", "ha.configure", "ha.control", "ha.favorite"}:
        payload = sys.stdin.readline(131073)
    body = json.dumps({"action": action, "data": json.loads(payload or "{}")})
    client.request("POST", "/api/v1/action", body, {"Content-Type": "application/json"})
    response = client.getresponse()
    result = response.read().decode()
    print(result)
    # Keep stdout and zero/nonzero semantics. Only the exact Core response
    # distinguishes an absent app from a generic failure on the dashboard.
    if (action == "app.launch" and response.status == 400
            and result == json.dumps({"error": "App not installed. Check Settings → Applications."})):
        return 42
    return int(response.status != 200)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, http.client.HTTPException):
        print('{"error":"Visus Core is unavailable or the request was invalid"}')
        sys.exit(1)

#!/usr/bin/env bash
# Test only. No listener on the host network, real display, account or profile.
set -euo pipefail
umask 077
ulimit -c 0
if [[ $# -lt 1 || $EUID -eq 0 ]]; then
  echo 'Run as a regular user: bash tests/visus-film-tour.sh TRUSTED_RELAY_CHECKOUT [--mode all]' >&2
  exit 2
fi
for tool in python3 openssl dbus-daemon sway qs grim wtype electron xvfb-run Xvfb xauth unshare setpriv ip; do
  command -v "$tool" >/dev/null || { echo "Missing tool: $tool" >&2; exit 2; }
done
relay=$(realpath "$1")
shift
cd "$(dirname "$0")/.."
home=$(mktemp -d)
trap 'rm -rf "$home"' EXIT
env -i PATH="$PATH" HOME="$home" LANG=C.UTF-8 VISUS_TEST_PARENT_NET="$(readlink /proc/self/ns/net)" \
  unshare --map-current-user --net --keep-caps bash -ec '
    ip link set lo up
    exec setpriv --bounding-set=-all --inh-caps=-all --ambient-caps=-all \
      python3 -B tests/visus-film-tour.py "$@"
  ' -- "$relay" "$@"

# Visus

A remote-first TV shell for a dedicated Linux seat. The [Quickshell dashboard](visus/dashboard/README.md)
and [phone remote](visus/remote/README.md) talk to the unprivileged [Core](visus/CORE.md).
The right-side quick settings menu is a native overlay, not part of Jellyfin.

See the [roadmap](docs/roadmap.md) for open tasks and device test criteria.

## What belongs here

- `visus/dashboard/`: QML, icons and the supplied aurora artwork.
- `visus/core/`: app lifecycle, input, overlays, API and hardware adapters.
- `visus/remote/`: smartphone app and offline browser test.
- `visus/hyprland.lua`, `display.py`, `pair.py`: compositor and seat helpers.
- `visus/tv.nix`: dedicated NixOS TV seat, audio and locked TV account.
- `visus/graphics.nix`: optional Intel acceleration packages.
- `visus/phone.nix`: optional LAN-only phone access and runtime TLS setup.

## Standalone tools (Linux)

The existing flake packages two user commands for x86_64 Linux. Neither
starts a service, creates a TV user, configures trust or opens a listener.
The default package is the local client, **not** the NixOS TV seat.

```sh
nix build --no-link --print-out-paths .#visusctl .#visus-check-link
nix run .#visusctl -- --help
nix run .#visus-check-link -- --help
nix flake check
nix develop
```

The development shell includes Python, aiohttp, dbus-next and OpenSSL for the Core
and link checks. Browser and compositor tests require additional tools.
The flake check exercises both packaged commands together on a disposable
Unix socket and loopback TLS receiver, not a physical TV.

**Without Nix** the same source commands need no build step. Use Python
3.11+; the client uses only the standard library. The checker also needs
aiohttp (tested with 3.13.5) from your distribution or virtual environment.

```sh
python3 -B visus/core/client.py --help
python3 -B visus/companion/check_link.py --help
# Optional Core smoke test, also requires dbus-next and the openssl command:
PYTHONPATH=tests python3 -B -m unittest test_visus_core.CoreTest.test_private_film_pipe
```

Run [visusctl](visus/CORE.md) as the user of an existing local Core
session. The [connection checker](visus/OVERLAYS.md#actuarius-companion-trial)
uses a one-use ticket from a private pipe and independently trusted TV
certificate. Never put the ticket in a command line or file.
These tools do not make the entire TV seat portable to other distributions.

## NixOS

Use a **dedicated TV machine**. This configuration takes over greetd, logs
in a locked, non-admin `tv` user automatically, starts Hyprland, enables
[Power-key suspend](visus/CEC.md#remote-power-and-system-sleep) but not
idle sleep, and enables NetworkManager, Bluetooth and PipeWire/WirePlumber.
Do not install over a desktop display manager or an existing personal
`tv` account. Keep boot, disks, hardware configuration, administrator
access, Wi-Fi credentials and state version in your host configuration.

For a checkout named `visus` next to your NixOS configuration, import
[the example](examples/tv.nix) or copy its settings into your host module.
With a flake input named `visus`, use `visus.nixosModules.default` instead
of the TV file and optionally `visus.nixosModules.intelGraphics`. The
modules use the host's nixpkgs; tested with x86_64 NixOS 26.05. Google
Chrome requires unfree package permission. Build before switching.

For an existing TV seat, `visus.nixosModules.session` (or `default.nix`)
only installs the session and Core. Supply the TV user, audio, graphics
and network yourself. Do not combine it with the dedicated seat module.

Phone access is **off by default**. See the example for the optional
iptables configuration, also available as `visus.lib.phoneLAN`. Reserve
the chosen private address and restrict access to a trusted LAN. After
activation and reboot, securely transfer only the public certificate
`/var/lib/visus-phone/tls/Visus-LAN.crt` from the TV. Verify its fingerprint
before trusting it on the phone. Never transfer server.key. The signing key
is discarded; arrange certificate replacement and re-trust before the
365-day server certificate expires. See [pairing](visus/remote/README.md).

## Before redistribution

Choose a code license and verify redistribution rights for the reference
backdrop (`visus/dashboard/aurora.jpg`), service marks and third-party
material. Replace assets if necessary. No license for those assets is implied.

### Release asset inventory

This inventory records what the source tree says, not a rights clearance.
The [runtime lists](visus/session.nix) and [remote files](visus/core.nix)
include 33 image files. The [logo recipe](visus/logos.nix) separately
declares seven fixed-content inputs. No upstream files were fetched for
this inventory.

| Asset under `visus/` | Use and provenance in the repository | Release decision still needed |
| --- | --- | --- |
| `dashboard/aurora.jpg` (1) | Reference backdrop used by Horizon. No source credit or grant identified. | Obtain provenance and permission or replace it. |
| `dashboard/light/*.jpg` (9) | Settings and category backgrounds. The [roadmap](docs/roadmap.md) describes them as original illustrations. | Confirm authorship and distribution terms. |
| `dashboard/scenes/*.jpg` (20) | Four mood panoramas and 16 offline film illustrations for Ask AI and Picks. Described as original artwork, not official posters. | Confirm authorship and distribution terms; do not imply provider endorsement. |
| `remote/icon.svg`, `remote/icon-{192,512}.png` (3) | Browser and installed web app icons referenced by the page, manifest and cache. No documented origin or export chain identified. | Verify source and permission for each format. |
| Jellyfin, YouTube, Netflix, Prime, Disney, Spotify and Joyn logos (7) | The recipe identifies site assets by URL and hash. Five are copied; Spotify and Joyn are processed with ImageMagick. AppIcon uses the packaged directory. | Check reuse, modification, attribution and trademark conditions individually, including for built outputs and screenshots. |

Record evidence for each group before release. A hash proves neither
ownership nor permission. Also review bundled software and provider terms
separately; this table only inventories the image assets.

Run `python3 -B tests/public_source.py` from the standalone checkout. It
checks tracked worktree files, not ignored files, history or release archives.
It reports counts only. Checkout inputs must be regular files with one
link, at most 1 MiB each, with no symlink components. Run
`python3 -B tests/test_public_source.py` for synthetic substitution and
recovery checks. Do not apply the checkout rule to Nix store paths or
build outputs: deduplication can legitimately create multiple links.
Review any new assets manually before adding them:
the metadata check cannot identify people, on-screen text or licensing.
Run a separate redacted secret scan and review history before publication.

Build releases from reviewed files only, never by archiving a working
directory. A flake source itself may enter the Nix store before module
filters run. Keep credentials, deployment settings, captures, profiles
and local notes outside the checkout. The Core, remote and dashboard
runtime file lists in `visus/core.nix` and `visus/session.nix` are explicit;
update them when adding a runtime file.

## Checks

From this directory with Python 3.11+, aiohttp, dbus-next and OpenSSL:

    python3 -B -m unittest discover -s tests -p 'test_visus*.py'
    Hyprland --verify-config -c "$PWD/visus/hyprland.lua"

After the isolation check below, test playback routing with
`python3 -IB tests/visus_display.py tests/visus-recipients.py`. This requires
`dbus-daemon` and Linux pidfds. It runs only disposable fake players on a
private session bus; it does not start a desktop player or play audio.

See [applications](visus/APPS.md), [system](visus/SYSTEM.md),
[HDMI-CEC](visus/CEC.md), [Home Assistant](visus/HOMEASSISTANT.md)
and [overlays](visus/OVERLAYS.md) for integration details. Test the UI in an
isolated Wayland session with temporary HOME and mocked system commands.
The dashboard can change network, audio, display and power state.

### Offline dashboard checks without Relay

These Linux fixtures start their own headless Sway session and private
D-Bus. They need Quickshell (`qs`), Sway, `dbus-daemon`, `grim` and
`wtype`. The two transfer checks also need aiohttp and OpenSSL;
the photo check needs dbus-next and the screen check needs Electron. Run
as a normal user with unprivileged user namespaces, util-linux and
iproute2. Follow the [mandatory display isolation checks](visus/SYSTEM.md#offline-keyboard-checks).
Never start a display or browser outside the launcher. Skip if unavailable:

```sh
clock=$(nix build --no-link --print-out-paths .#visus-picks-clock) || exit 1
for check in picks-text picks external-picks picks-expiry prompts settings wifi share-approval photo screen; do
  case "$check" in
    external-picks) set -- tests/visus-picks.py --external --picks-clock "$clock" ;;
    picks-expiry|prompts|settings) set -- "tests/visus-$check.py" --picks-clock "$clock" ;;
    photo) set -- tests/visus-screen.py --photo ;;
    *) set -- "tests/visus-$check.py" ;;
  esac
  python3 -I -B tests/visus_display.py "$@" || exit 1
done
```

The film checks use local artwork, fictional suggestions and simulated
broker events. External Picks uses `swaymsg` on the test compositor only,
checking 720p, 1080p and 4K, motion preferences and Back from details.
Use a matching Qt build for Quickshell and the clock. The expiry check
injects sleep-inclusive time without suspending the machine. See
[Picks expiry and compatibility](visus/OVERLAYS.md) before upgrading.
The photo check interrupts a generated image while a
mock music player runs on the private bus. The screen check uses disposable pairings, a temporary
loopback TLS certificate and generated canvas pixels, not a desktop
picker. These checks do not require a TV, a provider login or a camera.

### Optional Actuarius walkthrough

[Run the isolated TV and private owner tour](visus/companion/films.md#walk-through-both-interfaces)
for four TV preview frames and eleven automated scenarios. This uses a separate
Relay checkout and fictional answers. The dashboard still works without it.
